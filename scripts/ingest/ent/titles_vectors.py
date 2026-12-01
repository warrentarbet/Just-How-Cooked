#!/usr/bin/env python3
import gzip
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import titles_build
import titles_lib
from lib import net, paths, site, stage

SELF = "scripts/ingest/ent/titles_vectors.py"
HERE = os.path.dirname(os.path.abspath(__file__))
INDEX_TITLES = 300
INDEX_ALIASES = 120
FILED_TITLES = 600
WRITE_INS = 150


def fold(text):
    return int(hashlib.sha1(text.encode("utf-8")).hexdigest()[:12], 16)


def pick(items, count, key):
    return sorted(items, key=lambda item: (fold(key(item)), key(item)))[:count]


def filed_titles(count):
    path = os.path.join(paths.SOURCES, "dol_oflc", "filings.tsv.gz")
    if not os.path.exists(path):
        return []
    chosen = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        header = handle.readline().rstrip("\n").split("\t")
        at = header.index("title")
        for line in handle:
            parts = line.rstrip("\n").split("\t")
            if len(parts) <= at:
                continue
            title = parts[at].strip()
            if not title or len(title) > 120 or title in chosen:
                continue
            value = fold(title)
            if value % 997 == 0:
                chosen[title] = value
    return [title for title, _ in sorted(chosen.items(), key=lambda item: (item[1], item[0]))[:count]]


def expected(result):
    return {
        "norm": result["norm"], "core": result["core"], "seniority": result["level"], "seniority_explicit": bool(result["level_explicit"]), "seniority_rule": result["level_rule"] or "",
        "method": result["method"], "soc": result["soc"], "p": round(result["p"], 4), "confidence": result["confidence"], "alt_soc": result["alt_soc"], "matched": result["matched"],
    }


def main():
    resolver = titles_lib.load_staged()
    with open(os.path.join(HERE, "config", "resolver_cases.json"), "r", encoding="utf-8") as handle:
        cases = json.load(handle)["titles"]
    roles = site.roles()
    records = []
    seen = set()

    def add(group, title, family=None):
        key = (title, family or "")
        if key in seen:
            return
        seen.add(key)
        record = {"set": group, "input": title}
        if family:
            record["family"] = family
        record["expect"] = expected(resolver.resolve(title, family=family))
        records.append(record)

    for title in cases:
        add("case", title)
    for role in pick(roles, INDEX_TITLES, lambda r: r["name"]):
        add("index", role["name"])
        add("index with family", role["name"], role["group"])
    aliases = [(alias, role["group"]) for role in roles for alias in role["aliases"]]
    for alias, family in pick(aliases, INDEX_ALIASES, lambda a: a[0]):
        add("alias", alias)
    for title in filed_titles(FILED_TITLES):
        add("filed title", title)
    write_ins_file = os.path.join(paths.SOURCES, "census_occ", "pub-io-write-ins-acs2024.xlsx")
    if os.path.exists(write_ins_file):
        for title, _ in pick(titles_build.census_writeins(), WRITE_INS, lambda w: w[0]):
            add("census write-in", title)
    count = stage.write_ndjson("titles/resolver_vectors.ndjson", records)
    groups = {}
    methods = {}
    for record in records:
        groups[record["set"]] = groups.get(record["set"], 0) + 1
        methods[record["expect"]["method"]] = methods.get(record["expect"]["method"], 0) + 1
    stage.register(
        "titles/resolver_vectors", "titles/resolver_vectors.ndjson", ["input", "family"],
        stage.columns(
            ("set", "string", "", "where the input comes from: case (hand-written), index, index with family, alias, filed title (as employers wrote it on labor filings), census write-in"),
            ("input", "string", "", "the title exactly as typed"), ("family", "string", "", "role family passed to the resolver; absent for free-typed titles"),
            ("expect", "json", "", "expected output: norm (site normalization), core (core title looked up), seniority, seniority_explicit, seniority_rule (id of the rule that matched), method (exact, suffix, grams or none), soc, p (rounded to 4 places), confidence, alt_soc, matched (the table key that hit)"),
        ),
        "reference resolver scripts/ingest/ent/titles_lib.py run over the staged tables", "", net.now_iso()[:10], count, fmt="ndjson", license_name="project file", built_by=SELF,
        coverage={"vectors": count, "sets": groups, "methods": methods},
        notes="A port of the resolver passes when every vector gives the same norm, core, seniority, method and soc, and p within 0.0002. Inputs are picked by a hash of the text, so the set is stable between runs; expected values change whenever the resolver tables are rebuilt. check.py re-runs the reference resolver over this file.",
    )
    sys.stderr.write(f"vectors: {count} ({groups}); methods {methods}\n")


if __name__ == "__main__":
    main()
