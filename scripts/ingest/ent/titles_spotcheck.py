#!/usr/bin/env python3
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import net, stage
from lib.norm import normalize

HERE = os.path.dirname(os.path.abspath(__file__))
SELF = "scripts/ingest/ent/titles_spotcheck.py"
SAMPLES = ["top", "random", "fresh"]
BANDS = [(0.9, "0.9 or better"), (0.7, "0.7 to 0.9"), (0.5, "0.5 to 0.7"), (0.0, "under 0.5")]


def band(confidence):
    for floor, label in BANDS:
        if confidence >= floor:
            return label
    return BANDS[-1][1]


def main():
    with open(os.path.join(HERE, "config", "spotcheck.json"), "r", encoding="utf-8") as handle:
        document = json.load(handle)
    passes = document["passes"]
    current = {row["norm"]: row for row in stage.read_csv("titles/role_map.csv") if row["kind"] == "title"}
    first = {}
    for review in passes:
        for title, entry in review["verdicts"].items():
            first.setdefault(title, dict(entry, pass_name=review["name"]))
    rows = []
    tally_first = {}
    tally_now = {}
    by_band = {}
    for title, start in first.items():
        now = current.get(normalize(title))
        latest = None
        if now:
            for review in reversed(passes):
                entry = review["verdicts"].get(title)
                if entry and entry["soc"] == now["soc"] and entry["seniority"] == now["seniority"]:
                    latest = (review["name"], entry)
                    break
        verdict_now = latest[1]["verdict"] if latest else ("not in the index" if not now else "not reviewed since it changed")
        changed = bool(now) and (now["soc"] != start["soc"] or now["seniority"] != start["seniority"])
        rows.append([
            title, now["family"] if now else "", start["sample"], start["soc"], start["seniority"], start["confidence"], start["method"], start["verdict"], start["note"],
            now["soc"] if now else "", now["soc_title"] if now else "", now["seniority"] if now else "", now["confidence"] if now else None, now["method"] if now else "",
            changed, verdict_now, latest[1].get("note", "") if latest and latest[0] != start["pass_name"] else "",
        ])
        key = (start["sample"], start["verdict"])
        tally_first[key] = tally_first.get(key, 0) + 1
        key = (start["sample"], verdict_now)
        tally_now[key] = tally_now.get(key, 0) + 1
        if now and verdict_now in ("right", "debatable", "wrong"):
            slot = by_band.setdefault(band(float(now["confidence"])), {"right": 0, "debatable": 0, "wrong": 0})
            slot[verdict_now] += 1
    rows.sort(key=lambda r: (SAMPLES.index(r[2]), r[0]))
    header = ["title", "family", "sample", "soc_first", "seniority_first", "confidence_first", "method_first", "verdict_first", "note_first",
              "soc", "soc_title", "seniority", "confidence", "method", "changed", "verdict", "note"]
    count = stage.write_csv("titles/spotcheck.csv", header, rows)
    summary = lambda tally: {sample: {verdict: n for (s, verdict), n in sorted(tally.items()) if s == sample} for sample in SAMPLES}
    stage.register(
        "titles/spotcheck", "titles/spotcheck.csv", ["title"],
        stage.columns(
            ("title", "string", "", "role title of the index"), ("family", "string", "", "role family"),
            ("sample", "string", "", "top: one of the 110 heaviest titles; random: one of 140 more, taken in the order of the SHA-1 of the normalized title; fresh: the next 80 in that order, judged only after the fixes"),
            ("soc_first", "string", "", "occupation when the title was first judged"), ("seniority_first", "string", "", "level when first judged"),
            ("confidence_first", "float", "0-1", "confidence the mapping carried then"), ("method_first", "string", "", "method then (shortened)"),
            ("verdict_first", "string", "", "right, debatable (another occupation is as defensible, or the title does not say enough) or wrong"), ("note_first", "string", "", "why, for debatable and wrong"),
            ("soc", "string", "", "occupation in titles/role_map now"), ("soc_title", "string", "", ""), ("seniority", "string", "", "level now"), ("confidence", "float", "0-1", "confidence now"), ("method", "string", "", "method now"),
            ("changed", "bool", "", "1 when the occupation or level changed after the title was first judged"),
            ("verdict", "string", "", "verdict on the mapping as it stands, from the latest pass that judged this occupation and level; 'not reviewed since it changed' otherwise"),
            ("note", "string", "", "note of the later pass"),
        ),
        "hand review recorded in scripts/ingest/ent/config/spotcheck.json", "", passes[-1]["date"], count, license_name="project file", built_by=SELF,
        coverage={"reviewed": count, "when_first_judged": summary(tally_first), "now": summary(tally_now), "now_by_confidence": by_band, "passes": [{"name": p["name"], "date": p["date"], "note": p.get("note", "")} for p in passes]},
        notes="One reviewer, no second opinion: read the verdicts as a careful estimate, not a gold standard. when_first_judged on the random sample is the fair estimate of the index before the fixes; the fresh sample is the fair estimate after them, because its titles were never used to choose a fix. The top sample is what most visitors pick. Fixes are in scripts/ingest/ent/config/role_overrides.json and the seniority rules.",
    )
    sys.stderr.write(f"spotcheck: {count} titles; when first judged {summary(tally_first)}; now {summary(tally_now)}; by confidence {by_band}\n")


if __name__ == "__main__":
    main()
