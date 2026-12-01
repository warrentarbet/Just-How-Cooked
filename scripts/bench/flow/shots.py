import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import FLOW, PROFILES, Instance, drive_to_past, open_page

SHOTS = FLOW / "shots"
PROC_AT = [0, 300, 700, 1400, 2800, 3900, 4400]
REVEAL_AT = [0, 100, 300, 600, 1000, 1400, 1600, 1900, 2300, 2600, 3000]
BOX = 4
STILL = "input { caret-color: transparent !important; } .ui-scan { visibility: hidden !important; }"
HOLD = """new MutationObserver(() => {
  const root = document.querySelector('.rs-proc, .rs-card');
  if (!root || window.__held === root) return;
  window.__held = root;
  window.__anims = document.getAnimations();
  for (const a of window.__anims) a.pause();
}).observe(document, { childList: true, subtree: true });"""
SEEK = "(t) => { for (const a of window.__anims) a.currentTime = t; return new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))); }"
FINISH = "() => { for (const a of window.__anims) { try { a.finish(); } catch { a.cancel(); } } return new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))); }"
FRAME = "() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))"


def take(tag: str, profiles: list) -> None:
    inst = Instance(tag).start()
    out = SHOTS / tag
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("s-*.png"):
        old.unlink()
    try:
        with sync_playwright() as pw:
            for prof in profiles:
                mobile = PROFILES[prof]["mobile"]
                browser, ctx, page = open_page(pw, inst.url, prof, HOLD)
                held = []
                page.route("**/api/score", lambda route: held.append(route))
                n = [0]

                def snap(name: str) -> None:
                    n[0] += 1
                    page.screenshot(path=str(out / f"s-{prof}-{n[0]:02d}-{name}.png"))

                page.goto(inst.url + "/", wait_until="load")
                page.add_style_tag(content=STILL)
                page.wait_for_timeout(500)
                snap("form-first")
                drive_to_past(page, mobile, lambda step, state: snap(f"{step}-{state}"))
                page.keyboard.press("Enter")
                page.wait_for_selector(".rs-proc")
                for t in PROC_AT:
                    page.evaluate(SEEK, t)
                    snap(f"processing-{t:04d}")
                page.wait_for_timeout(300)
                for route in held:
                    route.continue_()
                page.wait_for_selector(".uc-card", timeout=20000)
                for t in REVEAL_AT:
                    page.evaluate(SEEK, t)
                    snap(f"reveal-{t:04d}")
                page.evaluate(FINISH)
                page.wait_for_timeout(200)
                total = page.evaluate("() => document.documentElement.scrollHeight - innerHeight")
                y = 0
                while True:
                    page.evaluate("(y) => scrollTo(0, y)", y)
                    page.evaluate(FRAME)
                    page.wait_for_timeout(120)
                    snap(f"result-y{y:04d}")
                    if y >= total:
                        break
                    y = min(total, y + 500)
                page.evaluate("() => scrollTo(0, 0)")
                page.evaluate(FRAME)
                if mobile:
                    page.locator(".app-again").tap()
                else:
                    page.locator(".fm-sum-row[data-id='school']").click()
                page.wait_for_timeout(600)
                page.mouse.move(2, 2)
                snap("after-result")
                browser.close()
                print(f"{tag} {prof}: {n[0]} screenshots in {out}", flush=True)
    finally:
        inst.stop()


def smooth(a: np.ndarray) -> np.ndarray:
    h, w = (a.shape[0] // BOX) * BOX, (a.shape[1] // BOX) * BOX
    return a[:h, :w].reshape(h // BOX, BOX, w // BOX, BOX, 3).mean(axis=(1, 3))


def diff(a: str, b: str) -> int:
    da, db = SHOTS / a, SHOTS / b
    names = sorted(p.name for p in da.glob("s-*.png"))
    worst = 0
    worst_soft = 0
    differing = 0
    print(f"{'screenshot':44s} {'max delta':>9s} {'px over 2':>10s} {'box delta':>10s}  where")
    for name in names:
        fb = db / name
        if not fb.is_file():
            print(f"{name:44s} missing in {b}")
            differing += 1
            continue
        x = np.asarray(Image.open(da / name).convert("RGB"), dtype=np.int16)
        y = np.asarray(Image.open(fb).convert("RGB"), dtype=np.int16)
        if x.shape != y.shape:
            print(f"{name:44s} size {x.shape} vs {y.shape}")
            differing += 1
            continue
        d = np.abs(x - y).max(axis=2)
        mx = int(d.max())
        over2 = int((d > 2).sum())
        soft = int(np.abs(smooth(x) - smooth(y)).max())
        where = ""
        if over2:
            ys, xs = np.nonzero(d > 2)
            where = f"x {xs.min()}..{xs.max()} y {ys.min()}..{ys.max()}"
            differing += 1
        worst = max(worst, mx)
        worst_soft = max(worst_soft, soft)
        print(f"{name:44s} {mx:9d} {over2:10d} {soft:10d}  {where}")
    print(f"\n{len(names)} screenshots, {differing} with any pixel more than 2/255 apart, largest channel difference {worst}/255, largest after averaging each {BOX}x{BOX} neighbourhood {worst_soft}/255")
    return differing


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("take")
    t.add_argument("tag")
    t.add_argument("--profiles", default="desktop,phone")
    d = sub.add_parser("diff")
    d.add_argument("a")
    d.add_argument("b")
    args = ap.parse_args()
    if args.cmd == "take":
        take(args.tag, [p for p in args.profiles.split(",") if p])
    else:
        diff(args.a, args.b)


if __name__ == "__main__":
    main()
