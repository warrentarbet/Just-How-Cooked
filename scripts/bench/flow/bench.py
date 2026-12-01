import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import CHOICE, FLOW, HAS_FORM, MOBILE_UA, PROFILES, RUNS, Instance, cdp_metrics, delta, find_browser_pid, pct, tree_stats

PROBE = (Path(__file__).resolve().parent / "probe.js").read_text()
FIXTURE = FLOW / "fixture" / "score.json"
KEY_MS = 90
TRACE_CATS = ["disabled-by-default-devtools.timeline.frame", "blink.user_timing"]
QUERIES = {
    "company": "goldman s",
    "role": "software eng",
    "school": "university of mich",
    "degree": "computer sci",
    "gpa": "3.4",
    "past": "starb",
    "school2": "ohio state",
    "degree2": "finan",
}
SEARCH_URLS = {"company": "/data/companies.json", "role": "/data/roles.json", "school": "/data/schools.json", "degree": "/data/p/", "past": "/data/companies.json"}

FIRST_ROW = "() => { const r = document.querySelector('.sx-list:not([hidden]) .sx-row:not([hidden])'); if (!r) return null; const b = r.getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2]; }"
CENTER = "(s) => { const r = document.querySelector(s); if (!r) return null; const b = r.getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2]; }"
STEP = "() => { const s = document.querySelector('.fm-step'); return s ? s.dataset.step : null; }"
SETTLED = "() => !!document.querySelector('.uc-card') && document.getAnimations().every((a) => a.playState !== 'running')"
LAST_LINE = "() => document.querySelector('.app').dataset.view === 'result' || __B.anim.some((a) => a[1] === 's' && a[3].startsWith('rs-line') && a[4] === '6')"


def raf_stats(raf: list) -> dict:
    return {
        "raf_frames": len(raf),
        "raf_p50_ms": pct(raf, 0.5),
        "raf_p95_ms": pct(raf, 0.95),
        "raf_max_ms": round(max(raf), 2) if raf else 0.0,
        "raf_over_33": sum(1 for d in raf if d > 33.4),
        "raf_over_50": sum(1 for d in raf if d > 50),
        "raf_over_250": sum(1 for d in raf if d > 250),
    }


def key_stats(raw: dict) -> dict:
    keys = [k for k in raw["keys"] if k[3] > 0]
    commit = [k[3] - k[1] for k in keys]
    groups = {}
    for name, start, dur, ps, pe, iid in raw["ev"]:
        if not iid or start < raw["t0"] - 1:
            continue
        g = groups.setdefault(iid, [start, start + dur, ps - start])
        g[0] = min(g[0], start)
        g[1] = max(g[1], start + dur)
        g[2] = max(g[2], ps - start)
    paint = [g[1] - g[0] for g in groups.values()]
    delay = [g[2] for g in groups.values()]
    return {
        "inputs": len(keys),
        "commit_p50_ms": pct(commit, 0.5),
        "commit_p95_ms": pct(commit, 0.95),
        "commit_max_ms": round(max(commit), 2) if commit else 0.0,
        "paint_n": len(paint),
        "paint_p50_ms": pct(paint, 0.5),
        "paint_p95_ms": pct(paint, 0.95),
        "paint_max_ms": round(max(paint), 2) if paint else 0.0,
        "input_delay_max_ms": round(max(delay), 2) if delay else 0.0,
    }


def parse_trace(data: bytes) -> list:
    try:
        doc = json.loads(data)
    except Exception:
        return []
    evs = doc["traceEvents"] if isinstance(doc, dict) else doc
    marks = [e for e in evs if e.get("name") == "bench:w" and e.get("ph") in ("I", "R", "i") and "data" in e.get("args", {})]
    if not marks:
        return []
    off = statistics.median(e["ts"] - e["args"]["data"]["startTime"] * 1000 for e in marks)
    pid = marks[0]["pid"]
    open_ = {}
    frames = []
    for e in evs:
        if e.get("name") != "PipelineReporter" or e.get("pid") != pid:
            continue
        key = json.dumps(e.get("id2") or e.get("id"))
        if e["ph"] == "b":
            open_[key] = e
        elif e["ph"] == "e" and key in open_:
            b = open_.pop(key)
            fr = b.get("args", {}).get("frame_reporter", {})
            frames.append(
                {
                    "t": (b["ts"] - off) / 1000,
                    "end": (e["ts"] - off) / 1000,
                    "state": fr.get("state", ""),
                    "smooth": bool(fr.get("affects_smoothness")),
                    "checker": bool(fr.get("checkerboarded_needs_raster") or fr.get("has_missing_content")),
                    "seq": fr.get("frame_sequence", 0),
                }
            )
    frames.sort(key=lambda f: f["t"])
    return frames


def frame_stats(frames: list, t0: float, t1: float) -> dict:
    sel = [f for f in frames if t0 <= f["t"] < t1]
    presented = [f for f in sel if f["state"].startswith("STATE_PRESENTED")]
    dropped = [f for f in sel if f["state"] == "STATE_DROPPED"]
    run = 0
    longest = 0
    for f in sel:
        if f["state"] == "STATE_DROPPED":
            run += 1
            longest = max(longest, run)
        elif f["state"].startswith("STATE_PRESENTED"):
            run = 0
    lat = [f["end"] - f["t"] for f in presented]
    want = len(presented) + len(dropped)
    return {
        "frames": len(presented),
        "dropped": len(dropped),
        "dropped_smooth": sum(1 for f in dropped if f["smooth"]),
        "dropped_pct": round(100.0 * len(dropped) / want, 2) if want else 0.0,
        "drop_run_max": longest,
        "partial": sum(1 for f in presented if f["state"] == "STATE_PRESENTED_PARTIAL"),
        "checker": sum(1 for f in sel if f["checker"]),
        "frame_latency_p95_ms": pct(lat, 0.95),
    }


class Flow:
    def __init__(self, pw, url: str, profile: str, intercept: bool, shots=None, flow: str = "want"):
        self.url = url
        self.flow = flow
        self.prefix = "have_" if flow == "have" else ""
        self.name = profile
        self.p = PROFILES[profile]
        self.mobile = self.p["mobile"]
        self.intercept = intercept
        self.shots = shots
        marker = f"bench-{os.getpid()}-{int(time.time() * 1000)}.invalid"
        self.browser = pw.chromium.launch(args=[f"--host-resolver-rules=MAP {marker} 127.0.0.1:1"])
        self.pid = find_browser_pid(marker)
        self.ctx = self.browser.new_context(
            viewport=self.p["viewport"],
            device_scale_factor=self.p["scale"],
            is_mobile=self.mobile,
            has_touch=self.mobile,
            user_agent=MOBILE_UA if self.mobile else None,
        )
        self.ctx.add_init_script(PROBE)
        self.pg = self.ctx.new_page()
        self.errors = []
        self.console = []
        self.posts = 0
        self.pg.on("pageerror", lambda e: self.errors.append(str(e)[:200]))
        self.pg.on("console", lambda m: self.console.append(m.text[:200]))
        if intercept:
            body = FIXTURE.read_text()

            def fulfil(route):
                self.posts += 1
                route.fulfill(status=200, content_type="application/json; charset=utf-8", body=body)

            self.pg.route("**/api/score", fulfil)
        self.cdp = self.ctx.new_cdp_session(self.pg)
        self.cdp.send("Performance.enable")
        self.cdp.send("Network.enable")
        self.net = {}
        self.cdp.on("Network.responseReceived", self._response)
        self.cdp.on("Network.loadingFinished", self._finished)
        if self.p["cpu"] > 1:
            self.cdp.send("Emulation.setCPUThrottlingRate", {"rate": self.p["cpu"]})
        n = self.p["net"]
        if n:
            self.cdp.send(
                "Network.emulateNetworkConditions",
                {"offline": False, "latency": n["latency_ms"], "downloadThroughput": n["down_kbps"] * 125, "uploadThroughput": n["up_kbps"] * 125},
            )
        self.windows = {}
        self.spans = {}
        self.out = {"profile": profile, "config": self.p, "windows": self.windows}

    def _response(self, ev):
        r = ev["response"]
        self.net[ev["requestId"]] = {"url": r["url"], "type": ev.get("type", ""), "bytes": 0}

    def _finished(self, ev):
        rec = self.net.get(ev["requestId"])
        if rec:
            rec["bytes"] = int(ev.get("encodedDataLength", 0))

    def close(self):
        try:
            self.browser.close()
        except Exception:
            pass

    def shot(self, name: str):
        if self.shots:
            self.pg.screenshot(path=str(self.shots / f"{self.name}-{self.prefix}{name}.png"))

    def point(self, selector: str):
        box = self.pg.evaluate(CENTER, selector)
        if not box:
            raise RuntimeError(f"{selector} not found")
        return box

    def press(self, selector: str):
        x, y = self.point(selector)
        if self.mobile:
            self.pg.touchscreen.tap(x, y)
        else:
            self.pg.mouse.click(x, y)

    def pick(self):
        if self.mobile:
            box = self.pg.evaluate(FIRST_ROW)
            if not box:
                raise RuntimeError("no row to pick")
            self.pg.touchscreen.tap(box[0], box[1])
        else:
            self.pg.keyboard.press("Enter")

    def advance(self):
        if self.mobile:
            self.press(".fm-go")
        else:
            self.pg.keyboard.press("Enter")

    def type(self, text: str):
        self.pg.keyboard.type(text, delay=KEY_MS)

    def window(self, name, act, settle=300, raf=True, watch=False, until=None, timeout=20000):
        name = self.prefix + name
        m0 = cdp_metrics(self.cdp)
        s0 = tree_stats(self.pid)
        self.pg.evaluate("(o) => __B.reset(o)", {"raf": raf, "watch": watch})
        w0 = time.monotonic()
        act()
        if until:
            self.pg.wait_for_function(until, timeout=timeout, polling=50)
        self.pg.wait_for_timeout(settle)
        wall = (time.monotonic() - w0) * 1000
        raw = self.pg.evaluate("() => __B.stop()")
        m1 = cdp_metrics(self.cdp)
        s1 = tree_stats(self.pid)
        lt = [d for (s, d) in raw["lt"] if s >= raw["t0"] - 1]
        w = {"wall_ms": round(wall, 1)}
        w.update(delta(m0, m1))
        w.update(
            {
                "cpu_ms": round(s1["cpu_ms"] - s0["cpu_ms"], 1),
                "cpu_renderer_ms": round(s1["cpu_renderer_ms"] - s0["cpu_renderer_ms"], 1),
                "cpu_gpu_ms": round(s1["cpu_gpu_ms"] - s0["cpu_gpu_ms"], 1),
                "long_tasks": len(lt),
                "long_tasks_ms": round(sum(lt), 1),
                "long_task_max_ms": round(max(lt), 1) if lt else 0.0,
                "mut_nodes": raw["mut"][0],
                "mut_attrs": raw["mut"][1],
                "mut_text": raw["mut"][2],
            }
        )
        if raf:
            w.update(raf_stats(raw["raf"]))
        self.windows[name] = w
        self.spans[name] = (raw["t0"], raw["t1"])
        return w, raw

    def layers(self) -> dict:
        got = {}

        def on(ev):
            got["layers"] = ev.get("layers") or []

        frame = "() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))"
        self.cdp.on("LayerTree.layerTreeDidChange", on)
        self.cdp.send("LayerTree.enable")
        self.pg.evaluate("() => { document.body.style.willChange = 'opacity'; }")
        self.pg.evaluate(frame)
        self.pg.evaluate("() => { document.body.style.willChange = ''; }")
        got.clear()
        for _ in range(20):
            self.pg.evaluate(frame)
            if "layers" in got:
                break
        self.pg.wait_for_timeout(60)
        self.cdp.send("LayerTree.disable")
        self.cdp.remove_listener("LayerTree.layerTreeDidChange", on)
        drawn = [l for l in got.get("layers", []) if l.get("drawsContent")]
        scale = self.p["scale"] ** 2
        area = sum(l["width"] * l["height"] for l in drawn)
        return {"layers": len(drawn), "layer_mpx": round(area * scale / 1e6, 2), "layer_max_mpx": round(max((l["width"] * l["height"] for l in drawn), default=0) * scale / 1e6, 2)}

    def search_window(self, step: str, text: str, raw_before=None):
        w, raw = self.window(f"type_{step}", lambda: self.type(text), settle=300, watch=True)
        w.update(key_stats(raw))
        first = raw["keys"][0][1] if raw["keys"] else raw["t0"]
        w["first_list_ms"] = round(raw["listAt"] - first, 1) if raw["listAt"] else -1
        w["first_match_ms"] = round(raw["matchAt"] - first, 1) if raw["matchAt"] else -1
        want = SEARCH_URLS.get(step.rstrip("2"), "")
        ready = [j for j in raw["json"] if want and want in j[0]]
        if ready:
            j = ready[-1]
            w["index_ready_before_key_ms"] = round(first - (j[3] or j[2]), 1)
        return w, raw

    def step_window(self, name: str, act, expect: str):
        w, raw = self.window(f"step_{name}", act, settle=600)
        w.update(key_stats(raw))
        at = raw["keys"][-1][1] if raw["keys"] else raw["t0"]
        ends = [a[0] for a in raw["anim"] if a[1] == "e" and a[0] >= at]
        focus = [f[0] for f in raw["focus"] if f[1] == "INPUT" and f[0] >= at]
        w["entrance_ms"] = round(max(ends) - at, 1) if ends else 0.0
        w["focus_ms"] = round(focus[0] - at, 1) if focus else -1
        got = self.pg.evaluate(STEP)
        if got != expect:
            raise RuntimeError(f"{self.name}: expected step {expect}, on {got}")
        return w, raw

    def cold(self):
        s0 = tree_stats(self.pid)
        w0 = time.monotonic()
        self.pg.goto(self.url + "/", wait_until="load")
        self.pg.wait_for_function("() => __B.hydEnd > 0", timeout=30000)
        self.pg.wait_for_timeout(1500)
        raw = self.pg.evaluate("() => __B.stop()")
        nav = self.pg.evaluate(
            "() => { const n = performance.getEntriesByType('navigation')[0]; const p = performance.getEntriesByName('first-contentful-paint')[0]; const fp = performance.getEntriesByName('first-paint')[0]; return { ttfb: n.responseStart, dcl: n.domContentLoadedEventEnd, load: n.loadEventEnd, fcp: p ? p.startTime : 0, fp: fp ? fp.startTime : 0, hyd: __B.hyd, hydEnd: __B.hydEnd, lcp: __B.lcp, focus: document.activeElement ? document.activeElement.tagName : '' }; }"
        )
        m = cdp_metrics(self.cdp)
        s1 = tree_stats(self.pid)
        lt = [d for (_, d) in raw["lt"]]
        kinds = {"doc": 0, "js": 0, "css": 0, "font": 0, "data": 0, "other": 0}
        for r in self.net.values():
            u = r["url"]
            k = "data" if "/data/" in u else "js" if ".js" in u else "css" if ".css" in u else "font" if "/fonts/" in u else "doc" if r["type"] == "Document" else "other"
            kinds[k] += r["bytes"]
        w = {
            "wall_ms": round((time.monotonic() - w0) * 1000, 1),
            "ttfb_ms": round(nav["ttfb"], 1),
            "first_paint_ms": round(nav["fp"], 1),
            "fcp_ms": round(nav["fcp"], 1),
            "lcp_ms": round(nav["lcp"], 1),
            "dcl_ms": round(nav["dcl"], 1),
            "load_ms": round(nav["load"], 1),
            "interactive_ms": round(nav["hydEnd"], 1),
            "hydrate_task_ms": round(nav["hydEnd"] - nav["hyd"], 1),
            "requests": len(self.net),
            "transfer_kb": round(sum(r["bytes"] for r in self.net.values()) / 1024, 1),
            "transfer_doc_kb": round(kinds["doc"] / 1024, 1),
            "transfer_js_kb": round(kinds["js"] / 1024, 1),
            "transfer_css_kb": round(kinds["css"] / 1024, 1),
            "transfer_font_kb": round(kinds["font"] / 1024, 1),
            "transfer_data_kb": round(kinds["data"] / 1024, 1),
            "script_ms": m["script_ms"],
            "layout_ms": m["layout_ms"],
            "recalc_ms": m["recalc_ms"],
            "task_ms": m["task_ms"],
            "layout_count": m["layout_count"],
            "recalc_count": m["recalc_count"],
            "cpu_ms": round(s1["cpu_ms"] - s0["cpu_ms"], 1),
            "long_tasks": len(lt),
            "long_tasks_ms": round(sum(lt), 1),
            "long_task_max_ms": round(max(lt), 1) if lt else 0.0,
            "cls": round(raw["cls"], 4),
            "dom_nodes": m["dom_nodes"],
            "elements": raw["elements"],
            "listeners": m["listeners"],
            "js_heap_mb": m["js_heap_mb"],
        }
        self.landing = not self.pg.evaluate(HAS_FORM)
        name = self.prefix + ("landing_cold" if self.landing else "cold")
        self.windows[name] = w
        self.spans[name] = (0.0, raw["t1"])
        self.out["autofocus"] = nav["focus"] == "INPUT"
        self.out["landing"] = self.landing
        self.cold_metrics = m

    def choose(self):
        w, _ = self.window("landing_idle", lambda: None, settle=1000, raf=False)
        w.update(self.layers())
        self.shot("00-landing")

        def act():
            box = self.pg.evaluate(CENTER, 'button.ld-opt[data-mode="have"]') if self.flow == "have" else self.pg.evaluate(CHOICE)
            if not box:
                raise RuntimeError("no choice to press on the landing")
            if self.mobile:
                self.pg.touchscreen.tap(box[0], box[1])
            else:
                self.pg.mouse.click(box[0], box[1])
            self.pg.wait_for_function(HAS_FORM, timeout=10000, polling=50)

        w, raw = self.window("landing_choice", act, settle=600)
        w.update(key_stats(raw))
        at = raw["keys"][-1][1] if raw["keys"] else raw["t0"]
        ends = [a[0] for a in raw["anim"] if a[1] == "e" and a[0] >= at]
        focus = [f[0] for f in raw["focus"] if f[1] == "INPUT" and f[0] >= at]
        w["entrance_ms"] = round(max(ends) - at, 1) if ends else 0.0
        w["focus_ms"] = round(focus[0] - at, 1) if focus else -1
        m = cdp_metrics(self.cdp)
        w["dom_nodes"] = m["dom_nodes"]
        w["elements"] = self.pg.evaluate("() => document.getElementsByTagName('*').length")
        if self.pg.evaluate(STEP) != "company":
            raise RuntimeError("the choice did not open the applicant flow on its first question")

    def finish(self) -> dict:
        frames = parse_trace(self.browser.stop_tracing())
        for name, (t0, t1) in self.spans.items():
            if name in self.windows:
                self.windows[name].update(frame_stats(frames, t0, t1))
        self.out["errors"] = self.errors
        self.out["console"] = self.console
        self.out["score_posts_intercepted"] = self.posts
        return self.out

    def result_stage(self, submit):
        w, proc = self.window("processing", submit, settle=0, until=LAST_LINE)
        w.update(key_stats(proc))
        self.shot("09-processing")
        w, rev = self.window("reveal", lambda: None, settle=300, until=SETTLED, timeout=30000)
        self.shot("10-result")
        self.pacing(proc, rev)
        w, _ = self.window("result_idle", lambda: None, settle=1500, raf=False)
        w.update(self.layers())
        mem = tree_stats(self.pid, memory=True)
        w["rss_mb"] = mem["rss_mb"]
        w["pss_mb"] = mem["pss_mb"]
        after = cdp_metrics(self.cdp)
        w["dom_nodes"] = after["dom_nodes"]
        w["listeners"] = after["listeners"]
        w["js_heap_mb"] = after["js_heap_mb"]
        w["elements"] = self.pg.evaluate("() => document.getElementsByTagName('*').length")
        w["animations_held"] = self.pg.evaluate("() => document.getAnimations().length")
        dims = self.pg.evaluate("() => [document.documentElement.scrollHeight - innerHeight, innerWidth / 2, innerHeight / 2]")

        def scroll():
            for dist in (-dims[0], dims[0]):
                self.cdp.send(
                    "Input.synthesizeScrollGesture",
                    {"x": dims[1], "y": dims[2], "yDistance": dist, "speed": 1400, "gestureSourceType": "mouse", "preventFling": True},
                )
                self.pg.wait_for_timeout(250)

        w, raw = self.window("scroll_result", scroll, settle=200)
        w["scroll_px"] = round(dims[0])
        w["scroll_end_y"] = self.pg.evaluate("() => Math.round(scrollY)")
        self.pg.evaluate("() => scrollTo(0, document.documentElement.scrollHeight)")
        self.pg.wait_for_timeout(200)
        self.shot("11-result-bottom")
        self.pg.evaluate("() => scrollTo(0, 0)")
        self.pg.wait_for_timeout(200)

    def run_have(self) -> dict:
        self.browser.start_tracing(page=self.pg, categories=TRACE_CATS)
        self.cold()
        if not self.landing:
            raise RuntimeError("this build has no landing, so no current-job flow")
        self.choose()
        self.shot("01-form")
        self.search_window("company", QUERIES["company"])
        self.step_window("role", self.pick, "role")
        self.search_window("role", QUERIES["role"])
        self.step_window("years", self.pick, "years")
        w, raw = self.window("type_years", lambda: self.type("3"), settle=300)
        w.update(key_stats(raw))
        self.step_window("place", self.advance, "place")
        w, raw = self.window("type_place", lambda: self.type("new york"), settle=300)
        w.update(key_stats(raw))
        self.shot("06-place")
        self.out["have_answers"] = self.pg.evaluate("() => [...document.querySelectorAll('.fm-sum-v')].map((e) => e.textContent)")
        self.result_stage(self.advance)
        w = self.windows.get("have_reveal", {})
        self.out["have_score"] = self.pg.evaluate("() => { const e = document.querySelector('.rs-score .ui-sr'); return e ? e.textContent : ''; }")
        return self.finish()

    def run(self, until: str = "") -> dict:
        if self.flow == "have":
            return self.run_have()
        self.browser.start_tracing(page=self.pg, categories=TRACE_CATS)
        self.cold()
        if self.landing:
            self.choose()
        if until == "choice":
            return self.finish()
        self.shot("01-form")

        w, _ = self.window("form_idle", lambda: None, settle=1500, raf=False)
        w.update(self.layers())

        if self.mobile or self.landing:
            self.press(".fm-ctl input")
            self.pg.wait_for_timeout(120)
        w, raw = self.search_window("company", QUERIES["company"])
        w.update(self.layers())
        self.shot("02-company-list")
        self.step_window("role", self.pick, "role")
        self.shot("03-role")
        self.search_window("role", QUERIES["role"])
        self.step_window("school", self.pick, "school")
        self.search_window("school", QUERIES["school"])
        self.shot("04-school-list")
        self.step_window("degree", self.pick, "degree")
        self.shot("05-degree-suggest")
        self.search_window("degree", QUERIES["degree"])
        self.step_window("gpa", self.pick, "gpa")
        w, raw = self.window("type_gpa", lambda: self.type(QUERIES["gpa"]), settle=300)
        w.update(key_stats(raw))
        self.shot("06-gpa")
        self.step_window("past", self.advance, "past")
        self.search_window("past", QUERIES["past"])
        w, raw = self.window("add_past", self.pick, settle=500)
        w.update(key_stats(raw))
        self.shot("07-past-chip")

        def back3():
            for _ in range(3):
                self.press(".fm-back")
                self.pg.wait_for_timeout(450)

        w, raw = self.window("back_x3", back3, settle=300)
        w.update(key_stats(raw))
        if self.pg.evaluate(STEP) != "school":
            raise RuntimeError("back did not reach the school step")
        self.shot("08-back-school")

        def retype():
            if self.mobile:
                self.press(".ui-field-x")
            else:
                self.pg.keyboard.press("Control+a")
            self.type(QUERIES["school2"])

        w, raw = self.window("type_school2", retype, settle=300, watch=True)
        w.update(key_stats(raw))
        self.step_window("degree2", self.pick, "degree")
        self.search_window("degree2", QUERIES["degree2"])
        self.step_window("gpa2", self.pick, "gpa")
        self.step_window("past2", self.advance, "past")
        self.out["answers"] = self.pg.evaluate("() => [...document.querySelectorAll('.fm-sum-v')].map((e) => e.textContent)")
        mid = cdp_metrics(self.cdp)

        if self.mobile:
            submit = lambda: self.press(".fm-go")
        else:
            submit = lambda: self.pg.keyboard.press("Enter")
        self.result_stage(submit)

        w, raw = self.window("again", lambda: self.press(".app-again"), settle=700)
        w.update(key_stats(raw))
        self.out["again_lands_on"] = self.pg.evaluate(STEP) or "landing"
        self.cdp.send("HeapProfiler.collectGarbage")
        end = cdp_metrics(self.cdp)
        self.windows["final"] = {
            "dom_nodes": end["dom_nodes"],
            "listeners": end["listeners"],
            "js_heap_mb": end["js_heap_mb"],
            "dom_nodes_growth": end["dom_nodes"] - self.cold_metrics["dom_nodes"],
            "listeners_growth": end["listeners"] - self.cold_metrics["listeners"],
            "elements": self.pg.evaluate("() => document.getElementsByTagName('*').length"),
            "running_animations": self.pg.evaluate("() => document.getAnimations().filter((a) => a.playState === 'running').length"),
            "total_task_ms": end["task_ms"],
            "total_script_ms": end["script_ms"],
            "total_layout_ms": end["layout_ms"],
            "total_recalc_ms": end["recalc_ms"],
            "form_dom_nodes_growth": mid["dom_nodes"] - self.cold_metrics["dom_nodes"],
            "form_listeners_growth": mid["listeners"] - self.cold_metrics["listeners"],
        }
        self.indexes()

        return self.finish()

    def pacing(self, proc: dict, rev: dict):
        anim = proc["anim"] + rev["anim"]
        attrs = proc["attrs"] + rev["attrs"]
        submit = proc["keys"][-1][1] if proc["keys"] else proc["t0"]
        view = {v: t for (t, k, v) in attrs if k == "data-view"}
        t_proc = view.get("processing", submit)
        t_res = view.get("result", 0)

        def first(kind, name, cls):
            hits = [a[0] for a in anim if a[1] == kind and a[2] == name and a[3].startswith(cls)]
            return min(hits) if hits else 0

        def last(kind, name, cls):
            hits = [a[0] for a in anim if a[1] == kind and a[2] == name and a[3].startswith(cls)]
            return max(hits) if hits else 0

        score = self.pg.evaluate(
            "() => { const e = performance.getEntriesByType('resource').filter((r) => r.name.endsWith('/api/score')).pop(); return e ? [e.startTime, e.responseEnd] : null; }"
        )
        lines = sorted(a[0] for a in anim if a[1] == "s" and a[2] in ("ui-rise", "ui-fade") and a[3].startswith("rs-line"))
        p = {
            "submit_to_card_ms": round(first("s", "ui-fade", "rs-proc") - submit, 1) if first("s", "ui-fade", "rs-proc") else -1,
            "score_response_ms": round(score[1] - score[0], 1) if score else -1,
            "score_in_hand_ms": round(score[1] - submit, 1) if score else -1,
            "processing_ms": round(t_res - t_proc, 1) if t_res else -1,
            "processing_wait_after_score_ms": round(t_res - score[1], 1) if t_res and score else -1,
            "line_interval_ms": round(statistics.median(b - a for a, b in zip(lines, lines[1:])), 1) if len(lines) > 1 else -1,
            "lines": len(lines),
            "result_to_roll_start_ms": round(first("s", "rs-roll", "rs-strip") - t_res, 1),
            "result_to_score_settled_ms": round(last("e", "rs-roll", "rs-strip") - t_res, 1),
            "result_to_verdict_ms": round(first("s", "ui-rise", "rs-verdict") - t_res, 1),
            "result_to_first_reason_ms": round(first("s", "ui-rise", "rs-why-row") - t_res, 1),
            "result_to_last_reason_ms": round(last("e", "ui-rise", "rs-why-row") - t_res, 1),
            "result_to_offer_ms": round(last("e", "uc-rise", "uc-card") - t_res, 1),
            "result_to_settled_ms": round(max((a[0] for a in rev["anim"] if a[1] == "e"), default=t_res) - t_res, 1),
        }
        p["submit_to_score_settled_ms"] = round(last("e", "rs-roll", "rs-strip") - submit, 1)
        p["submit_to_settled_ms"] = round(p["result_to_settled_ms"] + t_res - submit, 1)
        self.windows[self.prefix + "pacing"] = p

    def indexes(self):
        res = self.pg.evaluate(
            "() => performance.getEntriesByType('resource').filter((r) => r.name.includes('/data/')).map((r) => [r.name, r.startTime, r.responseEnd, r.transferSize, r.decodedBodySize])"
        )
        js = self.pg.evaluate("() => __B.json")
        cost = self.pg.evaluate(
            """async (urls) => {
              const out = {};
              for (const u of urls) {
                const text = await (await fetch(u)).text();
                const runs = [];
                for (let i = 0; i < 5; i++) { const t = performance.now(); JSON.parse(text); runs.push(performance.now() - t); }
                runs.sort((a, b) => a - b);
                out[u] = runs[2];
              }
              return out;
            }""",
            [r[0] for r in res],
        )
        w = {}
        for name, start, end, transfer, decoded in res:
            key = name.split("/data/")[1].split("?")[0].replace(".json", "").replace("/", "_")
            if key.startswith("p_"):
                key = "programs"
            j = next((x for x in js if x[0] == name), None)
            w[f"{key}_fetch_start_ms"] = round(start, 1)
            w[f"{key}_fetch_ms"] = round(end - start, 1)
            w[f"{key}_transfer_kb"] = round(transfer / 1024, 1)
            w[f"{key}_raw_kb"] = round(decoded / 1024, 1)
            w[f"{key}_parse_ms"] = round(cost.get(name, 0), 2)
            if j:
                w[f"{key}_build_block_ms"] = round((j[3] or j[2]) - j[2], 2)
                w[f"{key}_ready_at_ms"] = round(j[3] or j[2], 1)
        self.windows[self.prefix + "indexes"] = w


def capture_fixture(url: str) -> None:
    import urllib.request

    body = {
        "company": {"name": "Goldman Sachs"},
        "role": {"name": "Software Engineer", "family": "swe"},
        "school": {"name": "Ohio State University"},
        "degree": {"name": "Finance", "level": "B"},
        "gpa": 3.4,
        "past": ["Starbucks"],
    }
    req = urllib.request.Request(url + "/api/score", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=10) as r:
        data = r.read()
    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    FIXTURE.write_text(data.decode())


def run_profile(pw, url: str, profile: str, intercept: bool, shots=None, flows=("want",), until: str = "") -> dict:
    merged = None
    for flow in flows:
        last = None
        got = None
        for attempt in range(2):
            f = Flow(pw, url, profile, intercept, shots, flow)
            try:
                got = f.run(until) if flow == "want" else f.run()
                break
            except Exception as e:
                last = e
                print(f"  {profile} {flow}: attempt {attempt + 1} failed: {str(e)[:200]}", flush=True)
            finally:
                f.close()
        if got is None:
            if flow == "want":
                raise last
            continue
        if merged is None:
            merged = got
        else:
            merged["windows"].update(got["windows"])
            for k in ("have_answers", "have_score"):
                if k in got:
                    merged[k] = got[k]
            merged["errors"] = merged.get("errors", []) + got.get("errors", [])
            merged["console"] = merged.get("console", []) + got.get("console", [])
    return merged


def save(tag: str, label: str, result: dict) -> Path:
    d = RUNS / tag
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{label}.json"
    path.write_text(json.dumps(result, indent=1))
    return path


def headline(profile: dict) -> str:
    w = profile["windows"]
    typing = [w[k]["paint_p95_ms"] for k in w if k.startswith("type_") and "paint_p95_ms" in w[k]]
    steps = [w[k]["dropped"] for k in w if k.startswith("step_") and "dropped" in w[k]]
    p = w.get("pacing", {})
    if "reveal" not in w:
        c = w.get("landing_choice", {})
        return f"interactive {w.get('cold', w.get('landing_cold'))['interactive_ms']:.0f} ms, choice to first question: commit {c.get('commit_max_ms', 0):.0f} ms, paint {c.get('paint_max_ms', 0):.0f} ms"
    return (
        f"interactive {w.get('cold', w.get('landing_cold'))['interactive_ms']:.0f} ms, typing p95 {max(typing) if typing else 0:.0f} ms, "
        f"step dropped {sum(steps)}, reveal dropped {w['reveal'].get('dropped', 0)}, scroll dropped {w['scroll_result'].get('dropped', 0)}, "
        f"submit to score {p.get('submit_to_score_settled_ms', 0):.0f} ms"
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tag")
    ap.add_argument("--rounds", type=int, default=1)
    ap.add_argument("--profiles", default="desktop,phone")
    ap.add_argument("--url", default="")
    ap.add_argument("--shots", action="store_true")
    ap.add_argument("--flows", default="want")
    ap.add_argument("--until", default="", choices=["", "choice"])
    a = ap.parse_args()
    flows = tuple(f for f in a.flows.split(",") if f in ("want", "have"))
    profiles = [p for p in a.profiles.split(",") if p]
    for p in profiles:
        if p not in PROFILES:
            raise SystemExit(f"unknown profile {p}")
    inst = None
    if a.url:
        if not FIXTURE.is_file():
            raise SystemExit("no score fixture yet: run one local tag first so the score request can be answered without reaching the server")
        url = a.url.rstrip("/")
    else:
        inst = Instance(a.tag).start()
        url = inst.url
        if not FIXTURE.is_file():
            capture_fixture(url)
    shots = None
    if a.shots:
        shots = FLOW / "shots" / a.tag
        shots.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as pw:
            for r in range(a.rounds):
                stamp = time.strftime("%Y%m%dT%H%M%S", time.gmtime())
                result = {"tag": a.tag, "ts": stamp, "url": url, "profiles": {}}
                for p in profiles:
                    result["profiles"][p] = run_profile(pw, url, p, bool(a.url), shots, flows, a.until)
                    print(f"[{a.tag} r{r + 1} {p}] {headline(result['profiles'][p])}", flush=True)
                path = save(a.tag, f"{stamp}-{'-'.join(profiles)}-{os.getpid()}-{r}", result)
                print(f"saved {path}", flush=True)
    finally:
        if inst:
            inst.stop()


if __name__ == "__main__":
    main()
