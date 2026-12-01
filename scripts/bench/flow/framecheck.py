import argparse
import asyncio
import base64
import io
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image
from playwright.async_api import async_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import ANSWERS, CHOICE, FLOW, HAS_FORM, MOBILE_UA, PROFILES, READY, ROW, Instance

OUT = FLOW / "frames"
BLOCK = 16
STEP = 40
FRAME = "() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))"
SETTLED = "() => !!document.querySelector('.uc-card') && document.getAnimations().every((a) => a.playState !== 'running')"
RUN = "([d, n]) => new Promise((ok) => { let k = n; const f = () => { if (k-- <= 0) return ok(); scrollBy(0, d); requestAnimationFrame(f); }; requestAnimationFrame(f); })"


def decode(jpg: bytes, size) -> np.ndarray:
    im = Image.open(io.BytesIO(jpg)).convert("L")
    if im.size != size:
        im = im.resize(size, Image.BILINEAR)
    return np.asarray(im, dtype=np.int16)


def blocks(a: np.ndarray) -> np.ndarray:
    h, w = (a.shape[0] // BLOCK) * BLOCK, (a.shape[1] // BLOCK) * BLOCK
    return a[:h, :w].reshape(h // BLOCK, BLOCK, w // BLOCK, BLOCK)


def ink(a: np.ndarray) -> float:
    return float((blocks(a).max(axis=(1, 3)) > 40).mean())


def sharp(a: np.ndarray) -> float:
    lap = np.abs(4 * a[1:-1, 1:-1] - a[:-2, 1:-1] - a[2:, 1:-1] - a[1:-1, :-2] - a[1:-1, 2:])
    return float(lap.mean())


def residual(a: np.ndarray, b: np.ndarray) -> float:
    d = np.abs(blocks(a) - blocks(b)).mean(axis=(1, 3))
    return float((d > 12).mean())


class Cast:
    def __init__(self, cdp, size):
        self.cdp = cdp
        self.size = size
        self.frames = []
        cdp.on("Page.screencastFrame", lambda ev: asyncio.ensure_future(self._frame(ev)))

    async def _frame(self, ev):
        self.frames.append((float(ev.get("metadata", {}).get("timestamp", 0)), base64.b64decode(ev["data"])))
        try:
            await self.cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]})
        except Exception:
            pass

    async def start(self):
        self.frames = []
        await self.cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 85, "everyNthFrame": 1, "maxWidth": self.size[0], "maxHeight": self.size[1]})

    async def stop(self):
        await asyncio.sleep(0.15)
        await self.cdp.send("Page.stopScreencast")
        got = self.frames
        self.frames = []
        return [(t, decode(f, self.size)) for t, f in got], [f for _, f in got]


async def to_past(page, mobile: bool):
    try:
        await page.wait_for_function(READY, timeout=8000)
    except Exception:
        pass
    await page.wait_for_timeout(300)
    box = await page.evaluate(CHOICE)
    if box:
        if mobile:
            await page.touchscreen.tap(box[0], box[1])
        else:
            await page.mouse.click(box[0], box[1])
        await page.wait_for_function(HAS_FORM, timeout=10000)
        await page.wait_for_timeout(500)
    if mobile:
        await page.locator(".fm-ctl input").tap()
    for step, text in ANSWERS:
        await page.wait_for_function("(s) => document.querySelector('.fm-step').dataset.step === s", arg=step, timeout=10000)
        await page.wait_for_timeout(400)
        await page.keyboard.type(text, delay=30)
        await page.wait_for_selector(ROW, timeout=15000)
        await page.wait_for_timeout(200)
        await page.keyboard.press("Enter")
    await page.wait_for_function("() => document.querySelector('.fm-step').dataset.step === 'gpa'", timeout=10000)
    await page.wait_for_timeout(400)
    await page.keyboard.type("3.4", delay=30)
    await page.keyboard.press("Enter")
    await page.wait_for_function("() => document.querySelector('.fm-step').dataset.step === 'past'", timeout=10000)
    await page.wait_for_timeout(400)


def reveal_stats(frames: list) -> dict:
    if len(frames) < 4:
        return {"frames": len(frames)}
    ref = frames[-1]
    inks = [ink(f) for f in frames]
    sharps = [sharp(f) for f in frames]
    res = [residual(f, ref) for f in frames]
    first = next((i for i, r in enumerate(res) if r <= 0.01), len(res) - 1)
    peak = 0.0
    dips = 0
    for v in inks:
        if peak > 0.02 and v < 0.6 * peak:
            dips += 1
        peak = max(peak, v)
    return {
        "frames": len(frames),
        "ink_settled_pct": round(100 * inks[-1], 1),
        "ink_dips": dips,
        "sharp_settled": round(sharps[-1], 2),
        "sharp_peak_ratio": round(max(sharps) / sharps[-1], 3) if sharps[-1] else 0.0,
        "flicker_after_settle": sum(1 for r in res[first:] if r > 0.03),
        "worst_after_settle_pct": round(100 * max(res[first:]), 2),
    }


async def run(tag: str, url: str, prof: str, pw) -> dict:
    p = PROFILES[prof]
    size = (p["viewport"]["width"], p["viewport"]["height"])
    out = {}
    keep = OUT / tag
    keep.mkdir(parents=True, exist_ok=True)
    browser = await pw.chromium.launch()
    try:
        for mode in ("top", "lock"):
            ctx = await browser.new_context(viewport=p["viewport"], device_scale_factor=p["scale"], is_mobile=p["mobile"], has_touch=p["mobile"], user_agent=MOBILE_UA if p["mobile"] else None)
            page = await ctx.new_page()
            cdp = await ctx.new_cdp_session(page)
            if p["cpu"] > 1:
                await cdp.send("Emulation.setCPUThrottlingRate", {"rate": p["cpu"]})
            cast = Cast(cdp, size)
            await page.goto(url + "/", wait_until="load")
            await to_past(page, p["mobile"])
            await page.keyboard.press("Enter")
            if mode == "top":
                await page.wait_for_selector(".rs-proc")
                await cast.start()
                await page.wait_for_selector(".rs-card", timeout=20000)
                switched = time.time()
            else:
                await page.wait_for_selector(".uc-card", state="attached", timeout=20000)
                await page.evaluate("() => scrollTo(0, document.querySelector('.uc').getBoundingClientRect().top + scrollY - 120)")
                await page.evaluate(FRAME)
                await cast.start()
                switched = 0.0
            await page.wait_for_function(SETTLED, timeout=30000, polling=50)
            await page.wait_for_timeout(700)
            stamped, raw = await cast.stop()
            if mode == "top":
                before = [f for t, f in stamped if t < switched - 0.15]
                out["processing"] = reveal_stats(before)
                out["processing"].pop("flicker_after_settle", None)
                out["processing"].pop("worst_after_settle_pct", None)
            frames = [f for t, f in stamped if t >= switched + 0.1]
            st = reveal_stats(frames)
            out[f"reveal_{mode}"] = st
            if raw:
                (keep / f"{prof}-reveal-{mode}-last.jpg").write_bytes(raw[-1])
                (keep / f"{prof}-reveal-{mode}-mid.jpg").write_bytes(raw[len(raw) // 2])
            if mode == "top":
                total = await page.evaluate("() => document.documentElement.scrollHeight - innerHeight")
                refs = []
                y = 0
                while y <= total:
                    await page.evaluate("(y) => scrollTo(0, y)", y)
                    await page.evaluate(FRAME)
                    await page.wait_for_timeout(60)
                    shot = await page.screenshot(type="jpeg", quality=90, scale="css")
                    refs.append(decode(shot, size))
                    y += STEP
                await page.evaluate("() => scrollTo(0, 0)")
                await page.evaluate(FRAME)
                await page.wait_for_timeout(300)
                small = [r[::4, ::4] for r in refs]
                steps = (len(refs) - 1)
                for label, mult in (("scroll_80", 2), ("scroll_200", 5)):
                    n = steps // mult
                    await cast.start()
                    await page.evaluate(RUN, [STEP * mult, n])
                    await page.wait_for_timeout(80)
                    await page.evaluate(RUN, [-STEP * mult, n])
                    stamped, raw = await cast.stop()
                    frames = [f for _, f in stamped]
                    worst = 0.0
                    bad = 0
                    worst_i = 0
                    dips = 0
                    floor = min(ink(r) for r in refs)
                    for i, f in enumerate(frames):
                        fs = f[::4, ::4]
                        k = int(np.argmin([np.abs(fs - s).mean() for s in small]))
                        r = min(residual(f, refs[j]) for j in range(max(0, k - 1), min(len(refs), k + 2)))
                        if r > 0.03:
                            bad += 1
                        if r > worst:
                            worst, worst_i = r, i
                        if ink(f) < 0.6 * floor:
                            dips += 1
                    out[label] = {"frames": len(frames), "bad_frames": bad, "worst_mismatch_pct": round(100 * worst, 2), "ink_dips": dips}
                    if raw:
                        (keep / f"{prof}-{label}-worst.jpg").write_bytes(raw[worst_i])
                    await page.evaluate("() => scrollTo(0, 0)")
                    await page.wait_for_timeout(200)
            await ctx.close()
    finally:
        await browser.close()
    return out


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tags", nargs="+")
    ap.add_argument("--profiles", default="desktop,phone")
    args = ap.parse_args()
    profiles = [p for p in args.profiles.split(",") if p]
    results = {}
    async with async_playwright() as pw:
        for tag in args.tags:
            inst = Instance(tag).start()
            try:
                for prof in profiles:
                    results.setdefault(tag, {})[prof] = await run(tag, inst.url, prof, pw)
            finally:
                inst.stop()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{'-'.join(args.tags)}.json").write_text(json.dumps(results, indent=1))
    for prof in profiles:
        print(f"\n##### {prof}")
        phases = list(results[args.tags[0]][prof])
        for ph in phases:
            print(f"=== {ph}")
            for key in results[args.tags[0]][prof][ph]:
                print(f"  {key:26s}" + "".join(f"{tag}: {results[tag][prof].get(ph, {}).get(key, '-')!s:>8s}   " for tag in args.tags))


if __name__ == "__main__":
    asyncio.run(main())
