import argparse
import os
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bench import FIXTURE, capture_fixture, headline, run_profile, save
from lib import PROFILES, Instance


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tags", nargs="+")
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--profiles", default="desktop,phone")
    ap.add_argument("--flows", default="want")
    ap.add_argument("--until", default="", choices=["", "choice"])
    args = ap.parse_args()
    flows = tuple(f for f in args.flows.split(",") if f in ("want", "have"))
    profiles = [p for p in args.profiles.split(",") if p]
    for p in profiles:
        if p not in PROFILES:
            raise SystemExit(f"unknown profile {p}")
    tags = list(args.tags)
    insts = {}
    try:
        for t in tags:
            insts[t] = Instance(t).start()
        if not FIXTURE.is_file():
            capture_fixture(insts[tags[0]].url)
        with sync_playwright() as pw:
            for r in range(args.rounds):
                stamp = time.strftime("%Y%m%dT%H%M%S", time.gmtime())
                results = {t: {"tag": t, "ts": stamp, "url": insts[t].url, "profiles": {}} for t in tags}
                for p in profiles:
                    k = r % len(tags)
                    order = tags[k:] + tags[:k]
                    if (r // len(tags)) % 2:
                        order = order[::-1]
                    for t in order:
                        results[t]["profiles"][p] = run_profile(pw, insts[t].url, p, False, None, flows, args.until)
                        print(f"[r{r + 1} {t} {p}] {headline(results[t]['profiles'][p])}", flush=True)
                        save(t, f"{stamp}-{'-'.join(profiles)}-{os.getpid()}-{r}", results[t])
    finally:
        for inst in insts.values():
            inst.stop()


if __name__ == "__main__":
    main()
