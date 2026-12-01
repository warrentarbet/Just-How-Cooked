import json
import os
import socket
import statistics
import subprocess
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FLOW = ROOT / ".bench" / "flow"
INST = FLOW / "inst"
RUNS = FLOW / "runs"
LIVE_PORT = 7470
CLK_TCK = os.sysconf(os.sysconf_names["SC_CLK_TCK"])

PROFILES = {
    "desktop": {
        "viewport": {"width": 1440, "height": 900},
        "scale": 1,
        "mobile": False,
        "cpu": 1,
        "net": None,
    },
    "phone": {
        "viewport": {"width": 390, "height": 844},
        "scale": 3,
        "mobile": True,
        "cpu": 4,
        "net": {"down_kbps": 9000, "up_kbps": 1500, "latency_ms": 60},
    },
    "cheap": {
        "viewport": {"width": 360, "height": 780},
        "scale": 2,
        "mobile": True,
        "cpu": 6,
        "net": {"down_kbps": 1600, "up_kbps": 750, "latency_ms": 150},
    },
}

MOBILE_UA = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"


def free_port() -> int:
    for _ in range(50):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        if port != LIVE_PORT:
            return port
    raise RuntimeError("no free port")


def inside(path: Path, parent: Path) -> bool:
    try:
        Path(os.path.realpath(path)).relative_to(Path(os.path.realpath(parent)))
        return True
    except ValueError:
        return False


class Instance:
    def __init__(self, tag: str):
        self.tag = tag
        self.dir = INST / tag
        self.proc = None
        self.port = 0
        self.log = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> "Instance":
        server = self.dir / "app" / "server" / "server.js"
        live = self.dir / "data" / "engine" / "store" / "live"
        if not server.is_file():
            raise RuntimeError(f"{self.tag}: no build at {server}; run build.sh {self.tag}")
        if server.is_symlink() or not inside(server, self.dir):
            raise RuntimeError(f"{self.tag}: server build resolves outside its instance directory")
        if live.is_symlink() or not live.is_dir() or not inside(live, FLOW):
            raise RuntimeError(f"{self.tag}: journal directory is not a scratch directory of this instance")
        if inside(live, ROOT / "data"):
            raise RuntimeError(f"{self.tag}: journal directory points into the live data root")
        self.port = free_port()
        self.log = open(self.dir / "server.log", "ab")
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "NODE_ENV": "production", "PORT": str(self.port), "HOSTNAME": "127.0.0.1"}
        self.proc = subprocess.Popen(["node", str(server)], cwd=str(self.dir), env=env, stdout=self.log, stderr=self.log, stdin=subprocess.DEVNULL)
        (self.dir / "server.pid").write_text(f"{self.proc.pid}\n")
        deadline = time.monotonic() + 30
        health = None
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"{self.tag}: server exited with {self.proc.returncode}, see {self.dir / 'server.log'}")
            try:
                with urllib.request.urlopen(f"{self.url}/health", timeout=2) as r:
                    health = json.loads(r.read())
                if health.get("ok"):
                    break
            except Exception:
                time.sleep(0.15)
        if not health or not health.get("ok"):
            self.stop()
            raise RuntimeError(f"{self.tag}: server did not become healthy")
        self.health = health
        return self

    def stop(self) -> None:
        p = self.proc
        self.proc = None
        if p is not None and p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(timeout=5)
        if self.log:
            self.log.close()
            self.log = None
        try:
            (self.dir / "server.pid").unlink()
        except FileNotFoundError:
            pass


def find_browser_pid(marker: str) -> int:
    try:
        out = subprocess.check_output(["ps", "-eo", "pid=,args="], text=True)
    except Exception:
        return 0
    for line in out.splitlines():
        if marker in line and "--type=" not in line:
            return int(line.split()[0])
    return 0


def tree_pids(root_pid: int) -> set:
    pids = set()
    if not root_pid:
        return pids
    try:
        out = subprocess.check_output(["ps", "-eo", "pid=,ppid="], text=True)
    except Exception:
        return {root_pid}
    children = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2:
            children.setdefault(int(parts[1]), []).append(int(parts[0]))
    stack = [root_pid]
    while stack:
        cur = stack.pop()
        if cur in pids:
            continue
        pids.add(cur)
        stack.extend(children.get(cur, []))
    return pids


def proc_kind(pid: int) -> str:
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            line = f.read().replace(b"\0", b" ").decode("ascii", "replace")
    except Exception:
        return "other"
    at = line.find("--type=")
    if at < 0:
        return "browser"
    kind = line[at + 7:].split(" ", 1)[0]
    if kind == "renderer":
        return "renderer"
    if kind == "gpu-process":
        return "gpu"
    return "other"


def tree_stats(root_pid: int, memory: bool = False) -> dict:
    out = {"cpu_ms": 0.0, "cpu_renderer_ms": 0.0, "cpu_gpu_ms": 0.0, "cpu_browser_ms": 0.0, "procs": 0, "threads": 0}
    rss_kb = 0
    pss_kb = 0
    for pid in tree_pids(root_pid):
        try:
            with open(f"/proc/{pid}/stat", "r") as f:
                s = f.read()
            fields = s[s.rfind(")") + 2:].split()
            ms = (int(fields[11]) + int(fields[12])) * 1000.0 / CLK_TCK
            out["threads"] += int(fields[17])
        except Exception:
            continue
        out["procs"] += 1
        out["cpu_ms"] += ms
        kind = proc_kind(pid)
        if kind in ("renderer", "gpu", "browser"):
            out[f"cpu_{kind}_ms"] += ms
        if memory:
            try:
                with open(f"/proc/{pid}/smaps_rollup", "r") as f:
                    for line in f:
                        if line.startswith("Rss:"):
                            rss_kb += int(line.split()[1])
                        elif line.startswith("Pss:"):
                            pss_kb += int(line.split()[1])
            except Exception:
                pass
    for k in ("cpu_ms", "cpu_renderer_ms", "cpu_gpu_ms", "cpu_browser_ms"):
        out[k] = round(out[k], 1)
    if memory:
        out["rss_mb"] = round(rss_kb / 1024, 1)
        out["pss_mb"] = round(pss_kb / 1024, 1)
    return out


def cdp_metrics(cdp) -> dict:
    raw = cdp.send("Performance.getMetrics")["metrics"]
    m = {x["name"]: x["value"] for x in raw}
    return {
        "js_heap_mb": round(m.get("JSHeapUsedSize", 0) / 1048576, 2),
        "dom_nodes": int(m.get("Nodes", 0)),
        "listeners": int(m.get("JSEventListeners", 0)),
        "layout_count": int(m.get("LayoutCount", 0)),
        "recalc_count": int(m.get("RecalcStyleCount", 0)),
        "layout_ms": round(m.get("LayoutDuration", 0) * 1000, 2),
        "recalc_ms": round(m.get("RecalcStyleDuration", 0) * 1000, 2),
        "script_ms": round(m.get("ScriptDuration", 0) * 1000, 2),
        "task_ms": round(m.get("TaskDuration", 0) * 1000, 2),
    }


def delta(before: dict, after: dict) -> dict:
    out = {}
    for k in ("layout_count", "recalc_count"):
        out[k] = after[k] - before[k]
    for k in ("layout_ms", "recalc_ms", "script_ms", "task_ms"):
        out[k] = round(after[k] - before[k], 2)
    return out


def pct(values, p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    return round(s[min(len(s) - 1, int(len(s) * p))], 2)


def median(values) -> float:
    return round(statistics.median(values), 2) if values else 0.0


def load_runs(tag: str) -> list:
    d = RUNS / tag
    if not d.is_dir():
        return []
    out = []
    for f in sorted(d.glob("*.json")):
        try:
            out.append(json.loads(f.read_text()))
        except Exception:
            pass
    return out


ROW = ".sx-list:not([hidden]) .sx-row:not([hidden]):not([data-free])"
ANSWERS = [("company", "goldman s"), ("role", "software eng"), ("school", "ohio state"), ("degree", "finan")]


def open_page(pw, url: str, profile: str, init: str = ""):
    p = PROFILES[profile]
    browser = pw.chromium.launch()
    ctx = browser.new_context(
        viewport=p["viewport"],
        device_scale_factor=p["scale"],
        is_mobile=p["mobile"],
        has_touch=p["mobile"],
        user_agent=MOBILE_UA if p["mobile"] else None,
    )
    if init:
        ctx.add_init_script(init)
    page = ctx.new_page()
    return browser, ctx, page


READY = "() => { const i = document.querySelector('.fm-ctl input'); if (i) return !!i.$$input; const b = document.querySelector('[class*=\"ld-\"] button, button[class*=\"ld-\"], [class*=\"ld-\"] a, a[class*=\"ld-\"]'); return !!(b && (b.$$click || b.href)); }"
HAS_FORM = "() => !!document.querySelector('.fm-step')"
CHOICE = """() => {
  if (document.querySelector('.fm-step')) return null;
  const all = [...document.querySelectorAll('[class*="ld-"] button, button[class*="ld-"], [class*="ld-"] a, a[class*="ld-"]')].filter((e) => e.getClientRects().length && !e.disabled);
  if (!all.length) return null;
  const text = (e) => [e.className, e.id, e.textContent, e.getAttribute('href') || '', ...Object.values(e.dataset || {})].join(' ');
  const pick = document.querySelector('[class*="ld-"][data-mode="want"]') || all.find((e) => /want|applicant|apply|seek/i.test(text(e))) || all[1] || all[0];
  const b = pick.getBoundingClientRect();
  return [b.left + b.width / 2, b.top + b.height / 2];
}"""


def step_of(page) -> str:
    return page.evaluate("() => { const s = document.querySelector('.fm-step'); return s ? s.dataset.step : ''; }")


def wait_ready(page) -> None:
    try:
        page.wait_for_function(READY, timeout=8000)
    except Exception:
        page.wait_for_timeout(500)


def enter_flow(page, mobile: bool) -> bool:
    box = page.evaluate(CHOICE)
    if not box:
        return False
    if mobile:
        page.touchscreen.tap(box[0], box[1])
    else:
        page.mouse.click(box[0], box[1])
    page.wait_for_function(HAS_FORM, timeout=10000)
    return True


def drive_to_past(page, mobile: bool, on_step=None) -> None:
    wait_ready(page)
    page.wait_for_timeout(300)
    if enter_flow(page, mobile):
        page.wait_for_timeout(500)
        if on_step:
            on_step("company", "after-choice")
    if mobile:
        page.locator(".fm-ctl input").tap()
    for step, text in ANSWERS:
        page.wait_for_function("(s) => document.querySelector('.fm-step').dataset.step === s", arg=step, timeout=10000)
        page.wait_for_timeout(450)
        if on_step:
            on_step(step, "empty")
        page.keyboard.type(text, delay=30)
        page.wait_for_selector(ROW, timeout=15000)
        page.wait_for_timeout(250)
        if on_step:
            on_step(step, "list")
        page.keyboard.press("Enter")
    page.wait_for_function("() => document.querySelector('.fm-step').dataset.step === 'gpa'", timeout=10000)
    page.wait_for_timeout(450)
    page.keyboard.type("3.4", delay=30)
    if on_step:
        on_step("gpa", "filled")
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.querySelector('.fm-step').dataset.step === 'past'", timeout=10000)
    page.wait_for_timeout(450)
    page.keyboard.type("starb", delay=30)
    page.wait_for_selector(ROW, timeout=15000)
    page.wait_for_timeout(250)
    if on_step:
        on_step("past", "list")
    page.keyboard.press("Enter")
    page.wait_for_selector(".fm-chip", timeout=10000)
    page.wait_for_timeout(450)
    if on_step:
        on_step("past", "chip")
