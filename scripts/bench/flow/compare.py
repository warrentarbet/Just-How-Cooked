import argparse
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import load_runs

HEAD = {
    "landing_cold": ["first_paint_ms", "fcp_ms", "interactive_ms", "transfer_kb", "transfer_js_kb", "transfer_css_kb", "transfer_data_kb", "requests", "script_ms", "long_tasks", "long_task_max_ms", "task_ms", "elements", "dom_nodes"],
    "landing_choice": ["commit_max_ms", "paint_max_ms", "focus_ms", "entrance_ms", "raf_over_33", "raf_max_ms", "dropped", "partial", "long_task_max_ms", "task_ms", "cpu_gpu_ms", "mut_nodes", "elements"],
    "landing_idle": ["task_ms", "cpu_gpu_ms", "frames", "layers", "layer_mpx"],
    "cold": ["first_paint_ms", "fcp_ms", "interactive_ms", "transfer_kb", "transfer_data_kb", "requests", "script_ms", "long_tasks", "long_task_max_ms", "task_ms"],
    "type": ["commit_p50_ms", "commit_p95_ms", "commit_max_ms", "paint_p50_ms", "paint_p95_ms", "paint_max_ms", "first_match_ms", "long_task_max_ms", "task_ms", "cpu_gpu_ms", "dropped", "partial"],
    "step": ["commit_max_ms", "paint_max_ms", "focus_ms", "entrance_ms", "raf_over_33", "raf_max_ms", "dropped", "partial", "long_task_max_ms", "task_ms", "cpu_gpu_ms"],
    "add_past": ["commit_max_ms", "paint_max_ms", "dropped", "task_ms"],
    "back_x3": ["commit_p95_ms", "paint_p95_ms", "raf_over_33", "dropped", "partial", "task_ms", "cpu_gpu_ms"],
    "again": ["commit_max_ms", "paint_max_ms", "raf_over_33", "dropped", "partial", "task_ms", "cpu_gpu_ms"],
    "processing": ["commit_max_ms", "paint_max_ms", "raf_p95_ms", "raf_max_ms", "raf_over_33", "raf_over_50", "frames", "dropped", "partial", "long_task_max_ms", "task_ms", "recalc_ms", "cpu_gpu_ms"],
    "reveal": ["raf_p95_ms", "raf_max_ms", "raf_over_33", "raf_over_50", "frames", "dropped", "partial", "checker", "long_task_max_ms", "task_ms", "recalc_ms", "layout_ms", "cpu_gpu_ms"],
    "scroll_result": ["raf_p95_ms", "raf_max_ms", "raf_over_33", "frames", "dropped", "dropped_pct", "partial", "checker", "frame_latency_p95_ms", "task_ms", "cpu_gpu_ms"],
    "form_idle": ["task_ms", "cpu_gpu_ms", "frames", "layers", "layer_mpx"],
    "result_idle": ["task_ms", "cpu_gpu_ms", "frames", "layers", "layer_mpx", "layer_max_mpx", "animations_held", "pss_mb", "dom_nodes", "elements", "listeners"],
}


def group(name: str) -> str:
    if name.startswith("have_"):
        name = name[5:]
    if name.startswith("type_"):
        return "type"
    if name.startswith("step_"):
        return "step"
    return name


def collect(runs: list) -> dict:
    out = {}
    for run in runs:
        for prof, body in run.get("profiles", {}).items():
            for win, metrics in body.get("windows", {}).items():
                for k, v in metrics.items():
                    if isinstance(v, bool) or not isinstance(v, (int, float)):
                        continue
                    out.setdefault(prof, {}).setdefault(win, {}).setdefault(k, []).append(v)
    return out


def verdict(a: list, b: list) -> str:
    if len(a) < 3 or len(b) < 3:
        return "n<3"
    ma, mb = statistics.median(a), statistics.median(b)
    if ma == mb:
        return ""
    if max(b) < min(a) or min(b) > max(a):
        return "clear"
    if (mb < min(a) and ma > max(b)) or (mb > max(a) and ma < min(b)):
        return "likely"
    return "noise"


def fmt(x: float) -> str:
    return f"{x:.0f}" if abs(x) >= 100 else f"{x:.1f}" if abs(x) >= 10 else f"{x:.2f}"


def line(key: str, a: list, b: list) -> str:
    ma, mb = statistics.median(a), statistics.median(b)
    change = f"{(mb - ma) / ma * 100:+.0f}%" if ma else ("0%" if mb == 0 else "new")
    return f"  {key:28s} {fmt(ma):>8s} [{fmt(min(a))}..{fmt(max(a))}]".ljust(62) + f"{fmt(mb):>8s} [{fmt(min(b))}..{fmt(max(b))}]".ljust(32) + f"{change:>7s}  {verdict(a, b)}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--profiles", default="")
    ap.add_argument("--windows", default="")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--changed", action="store_true")
    args = ap.parse_args()
    ra, rb = load_runs(args.a), load_runs(args.b)
    if not ra or not rb:
        raise SystemExit("no runs for one of the tags")
    ca, cb = collect(ra), collect(rb)
    want = [p for p in args.profiles.split(",") if p]
    wins = [w for w in args.windows.split(",") if w]
    print(f"{args.a} ({len(ra)} files) -> {args.b} ({len(rb)} files): median [min..max], change of the median, and whether the two sets of runs separate")
    print("clear: no overlap between the runs of the two tags. likely: each median lies outside the other's range. noise: neither.")
    for prof in ca:
        if prof not in cb or (want and prof not in want):
            continue
        n = len(next(iter(next(iter(ca[prof].values())).values())))
        m = len(next(iter(next(iter(cb[prof].values())).values())))
        print(f"\n##### {prof}  ({n} runs vs {m} runs)")
        for win in ca[prof]:
            if win not in cb[prof] or (wins and win not in wins and group(win) not in wins):
                continue
            keys = list(ca[prof][win]) if args.all or group(win) not in HEAD else HEAD[group(win)]
            rows = []
            for k in keys:
                a, b = ca[prof][win].get(k), cb[prof][win].get(k)
                if not a or not b:
                    continue
                if args.changed and verdict(a, b) not in ("clear", "likely"):
                    continue
                rows.append(line(k, a, b))
            if rows:
                print(f"=== {win}")
                print("\n".join(rows))
        for label, x, y in ((args.a, ca, cb), (args.b, cb, ca)):
            for win in x[prof]:
                if win in y[prof] or (wins and win not in wins):
                    continue
                keys = list(x[prof][win]) if args.all or group(win) not in HEAD else [k for k in HEAD[group(win)] if k in x[prof][win]]
                print(f"=== {win} (only in {label})")
                for k in keys:
                    v = x[prof][win][k]
                    print(f"  {k:28s} {fmt(statistics.median(v)):>8s} [{fmt(min(v))}..{fmt(max(v))}]")


if __name__ == "__main__":
    main()
