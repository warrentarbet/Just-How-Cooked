#!/usr/bin/env python3
import csv
import hashlib
import json
import math
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import oflc_build
import titles_lib
from lib import net, paths, soc, stage, xlsx
from lib.norm import normalize

HERE = os.path.dirname(os.path.abspath(__file__))
SELF = "scripts/ingest/ent/titles_build.py"
AUTHORITY = {"soc_title": 10.0, "direct": 9.0, "reported": 7.0, "onet": 5.0, "census": 4.0, "curated": 25.0}
SOURCE_BITS = {"lca": 1, "perm": 2, "onet": 4, "reported": 8, "direct": 16, "census": 32, "soc_title": 64, "curated": 128}
PERM_WEIGHT = 1.5
VINTAGE_WEIGHT = {"2018": 1.0, "2010": 0.7, "2010s": 0.3, "2010p": 0.15}
FOLDS = 20
TEST_FOLD = 0
DEV_FOLD = 1
MIN_EXACT = 1.9
MIN_GRAM = 2.5
TITLE_POWER = 0.5
SHIFT_CAP = 10.0
SHIFT_EXACT = 0.0
SHIFT_GRAM = 0.5
BLIND_FOLDS = 5


def note(message):
    sys.stderr.write(message + "\n")
    sys.stderr.flush()


def fold_of(text):
    return int(hashlib.md5(text.encode("utf-8")).hexdigest()[:8], 16) % FOLDS


def blind_slice(title):
    return int(hashlib.md5(normalize(title).encode("utf-8")).hexdigest()[:8], 16) % BLIND_FOLDS == 0


def employment_shares():
    path = os.path.join(paths.ROOT, "data", "engine", "stage", "occ", "occupations.csv")
    counts = {}
    with open(path, "r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            try:
                value = float(row["emp_oews"])
            except (KeyError, ValueError):
                continue
            if value > 0:
                counts[row["soc"]] = value
    total = sum(counts.values())
    return {code: value / total for code, value in counts.items()}


def shift_factors(evidence, shares, cap=SHIFT_CAP):
    mass = {}
    for key, count in evidence.cells.items():
        soc_id = (key >> 24) & 0xFFFF
        mass[soc_id] = mass.get(soc_id, 0.0) + math.sqrt(count)
    total = sum(mass.values()) or 1.0
    out = {}
    for code, target in shares.items():
        seen = mass.get(evidence.soc_ids.get(code, -1), 0.0) / total
        ratio = cap if seen <= 0 else target / seen
        out[code] = min(cap, max(1.0 / cap, ratio))
    return out


def singular_title(title):
    text = re.sub(r"\s*\(.*?\)", "", title).strip()
    out = [text]
    words = text.split()
    if words:
        last = words[-1]
        if last.endswith("ies") and len(last) > 4:
            out.append(" ".join(words[:-1] + [last[:-3] + "y"]))
        elif last.endswith("s") and not last.endswith("ss") and len(last) > 3:
            out.append(" ".join(words[:-1] + [last[:-1]]))
    return out


def authority_titles():
    detailed = soc.detailed()
    onet_map = soc.onet_to_soc()
    rows = []
    for code, title in detailed.items():
        if "All Other" in title:
            continue
        for variant in singular_title(title):
            rows.append((variant, code, "", "soc_title"))
    for onet_code, title in soc.onet_titles().items():
        code = onet_map.get(onet_code)
        if code in detailed and "All Other" not in title:
            for variant in singular_title(title):
                rows.append((variant, code, onet_code, "soc_title"))
    for code, title, _ in soc.direct_match_titles():
        if code in detailed:
            rows.append((title, code, "", "direct"))
    onet_dir = os.path.join(paths.SOURCES, "onet_titles")
    titles_file = os.path.join(onet_dir, "Job Titles.txt")
    if not os.path.exists(titles_file):
        titles_file = os.path.join(onet_dir, "Alternate Titles.txt")
    with open(titles_file, "r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            code = onet_map.get(row["O*NET-SOC Code"].strip())
            title = row.get("Job Title") or row.get("Alternate Title") or ""
            if code in detailed and title:
                rows.append((title, code, row["O*NET-SOC Code"].strip(), "onet"))
                short = (row.get("Short Title") or "").strip()
                if short and short.lower() != "n/a":
                    rows.append((short, code, row["O*NET-SOC Code"].strip(), "onet"))
    with open(os.path.join(onet_dir, "Sample of Reported Titles.txt"), "r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            code = onet_map.get(row["O*NET-SOC Code"].strip())
            if code in detailed:
                rows.append((row["Reported Job Title"], code, row["O*NET-SOC Code"].strip(), "reported"))
    census_file = os.path.join(paths.SOURCES, "census_occ", "Census-2022-Occupation-Index_Final.xlsx")
    if os.path.exists(census_file):
        started = False
        for row in xlsx.rows(census_file):
            cells = [str(c).strip() if c is not None else "" for c in row] + ["", "", "", ""]
            if not started:
                started = cells[0] == "2022 Occupation Title"
                continue
            if cells[3] in detailed and cells[0] and not cells[1]:
                rows.append((cells[0], cells[3], "", "census"))
    with open(os.path.join(HERE, "config", "title_curated.json"), "r", encoding="utf-8") as handle:
        for title, code in json.load(handle)["titles"].items():
            if code not in detailed:
                raise SystemExit(f"title_curated.json: {title} names an unknown SOC code {code}")
            rows.append((title, code, "", "curated"))
    return rows


def census_code_map():
    path = os.path.join(paths.SOURCES, "census_occ", "2018-occupation-code-list-and-crosswalk.xlsx")
    patterns = []
    for row in xlsx.rows(path, "2018 Census Occ Code List"):
        cells = [str(c).strip() if c is not None else "" for c in row] + ["", "", "", ""]
        code, soc_code = cells[2], cells[3]
        if re.fullmatch(r"\d{4}", code) and re.match(r"\d\d-", soc_code):
            patterns.append((code, soc_code))
    detailed = soc.detailed()
    out = {}
    for census, pattern in patterns:
        if pattern in detailed:
            out[pattern] = census
    for census, pattern in patterns:
        if pattern in detailed:
            continue
        stem = re.sub(r"[X0]+$", "", pattern)
        for code in detailed:
            if code.startswith(stem) and code not in out:
                out[code] = census
    return out


class Evidence:
    def __init__(self, spec):
        self.spec = spec
        self.core_ids = {}
        self.cores = []
        self.soc_ids = {}
        self.socs = []
        self.employer_ids = {}
        self.cells = {}
        self.authority = {}
        self.onet_detail = {}
        self.raw_n = {}

    def core_id(self, core):
        hit = self.core_ids.get(core)
        if hit is None:
            hit = len(self.cores)
            self.core_ids[core] = hit
            self.cores.append(core)
        return hit

    def soc_id(self, code):
        hit = self.soc_ids.get(code)
        if hit is None:
            hit = len(self.socs)
            self.soc_ids[code] = hit
            self.socs.append(code)
        return hit

    def add_filing(self, core, code, employer, weight, kind):
        employer_id = self.employer_ids.setdefault(employer, len(self.employer_ids))
        key = (self.core_id(core) << 40) | (self.soc_id(code) << 24) | (employer_id & 0xFFFFFF)
        self.cells[key] = self.cells.get(key, 0.0) + weight
        pair = (self.core_ids[core] << 16) | self.soc_ids[code]
        slot = self.raw_n.get(pair)
        if slot is None:
            slot = [0, 0]
            self.raw_n[pair] = slot
        slot[0 if kind == "LCA" else 1] += 1

    def add_authority(self, core, code, source, onet_code=""):
        pair = (self.core_id(core) << 16) | self.soc_id(code)
        slot = self.authority.setdefault(pair, {})
        slot[source] = max(slot.get(source, 0.0), AUTHORITY[source])
        if onet_code:
            self.onet_detail.setdefault(pair, onet_code)

    def distributions(self):
        effective = {}
        for key, count in self.cells.items():
            pair = key >> 24
            effective[pair] = effective.get(pair, 0.0) + math.sqrt(count)
        table = {}
        for pair, value in effective.items():
            core_id, soc_id = pair >> 16, pair & 0xFFFF
            slot = table.setdefault(core_id, {})
            slot[soc_id] = slot.get(soc_id, 0.0) + value
        bits = {}
        for pair, slot in self.raw_n.items():
            core_id = pair >> 16
            bits[core_id] = bits.get(core_id, 0) | (SOURCE_BITS["lca"] if slot[0] else 0) | (SOURCE_BITS["perm"] if slot[1] else 0)
        for pair, sources in self.authority.items():
            core_id, soc_id = pair >> 16, pair & 0xFFFF
            slot = table.setdefault(core_id, {})
            slot[soc_id] = slot.get(soc_id, 0.0) + sum(sources.values())
            for source in sources:
                bits[core_id] = bits.get(core_id, 0) | SOURCE_BITS[source]
        return table, bits


def collect(spec, holdout_cores=False, holdout_filings=False, limit=None, core_cache=None):
    evidence = Evidence(spec)
    held = []
    started = time.time()
    seen = 0
    core_cache = core_cache if core_cache is not None else {}
    for position, row in oflc_build.filings():
        code = row[position["soc"]]
        if not code:
            continue
        seen += 1
        if limit and seen > limit:
            break
        title = row[position["title"]]
        core = core_cache.get(title)
        if core is None:
            core = spec.parse(title)["core"]
            core_cache[title] = core
        if not core:
            continue
        kind = row[position["kind"]]
        vintage = row[position["soc_vintage"]]
        weight = VINTAGE_WEIGHT.get(vintage, 0.0) * (PERM_WEIGHT if kind == "PERM" else 1.0)
        fold = fold_of(core)
        if holdout_cores and fold in (TEST_FOLD, DEV_FOLD):
            if vintage in ("2018", "2010"):
                held.append((title, code, "test_core" if fold == TEST_FOLD else "dev_core", kind))
            continue
        if holdout_filings and fold_of(row[position["case_number"]]) == TEST_FOLD:
            if vintage in ("2018", "2010"):
                held.append((title, code, "test_filing", kind))
            continue
        evidence.add_filing(core, code, row[position["employer_norm"]], weight, kind)
    note(f"collected {seen:,d} filings into {len(evidence.cores):,d} core titles, {len(evidence.cells):,d} cells in {time.time() - started:.0f}s")
    for title, code, onet_code, source in authority_titles():
        parsed = spec.parse(title)
        if parsed["core"]:
            evidence.add_authority(parsed["core"], code, source, onet_code)
    note(f"with authority lists: {len(evidence.cores):,d} core titles")
    return evidence, held


def plural_map(spec, evidence):
    table, _ = evidence.distributions()
    counts = {}
    last_counts = {}
    for core_id, slot in table.items():
        weight = sum(slot.values())
        tokens = evidence.cores[core_id].split()
        for token in tokens:
            counts[token] = counts.get(token, 0.0) + weight
        last_counts[tokens[-1]] = last_counts.get(tokens[-1], 0.0) + weight
    exceptions = set(spec.spec["plural_exceptions"])
    out = {}
    for token, count in counts.items():
        if len(token) < 5 or not token.endswith("s") or token.endswith(("ss", "us", "is")) or token in exceptions:
            continue
        candidates = []
        if token.endswith("ies"):
            candidates.append(token[:-3] + "y")
        if token.endswith(("ches", "shes", "xes", "sses")):
            candidates.append(token[:-2])
        candidates.append(token[:-1])
        for singular in candidates:
            if counts.get(singular, 0.0) >= 3 * count and last_counts.get(singular, 0.0) >= 20 and singular not in exceptions:
                out[token] = singular
                break
    return out


def build_tables(evidence, min_exact=MIN_EXACT, min_gram=MIN_GRAM, top_grams=5, factors=None, shift_exact=SHIFT_EXACT, shift_gram=SHIFT_GRAM):
    table, bits = evidence.distributions()
    exact = {}
    title_rows = []
    prior = {}
    exact_factor = {evidence.soc_ids[code]: value ** shift_exact for code, value in (factors or {}).items() if code in evidence.soc_ids}
    gram_factor = {code: value ** shift_gram for code, value in (factors or {}).items()}
    for core_id, slot in table.items():
        total = sum(slot.values())
        if exact_factor and len(slot) > 1:
            slot = {soc_id: value * exact_factor.get(soc_id, 1.0) for soc_id, value in slot.items()}
            scale = total / sum(slot.values())
            slot = {soc_id: value * scale for soc_id, value in slot.items()}
        ranked = sorted(slot.items(), key=lambda item: (-item[1], evidence.socs[item[0]]))
        distribution = [(evidence.socs[soc_id], value / total) for soc_id, value in ranked]
        title_rows.append((core_id, total, distribution))
        weight = total ** TITLE_POWER
        for code, p in distribution:
            prior[code] = prior.get(code, 0.0) + weight * p * gram_factor.get(code, 1.0)
        if total >= min_exact:
            exact[evidence.cores[core_id]] = (total, [(code, p) for code, p in distribution[:5] if p >= 0.02] or distribution[:1])
    mass = sum(prior.values())
    prior = {code: value / mass for code, value in prior.items()}
    gram_total = {}
    for core_id, total, distribution in title_rows:
        weight = total ** TITLE_POWER
        for gram, _, _ in titles_lib.grams_of(evidence.cores[core_id].split()):
            gram_total[gram] = gram_total.get(gram, 0.0) + weight
    keep = {gram for gram, value in gram_total.items() if value >= min_gram}
    accumulator = {gram: {} for gram in keep}
    for core_id, total, distribution in title_rows:
        weight = total ** TITLE_POWER
        for gram, _, _ in titles_lib.grams_of(evidence.cores[core_id].split()):
            slot = accumulator.get(gram)
            if slot is None:
                continue
            for code, p in distribution:
                slot[code] = slot.get(code, 0.0) + weight * p * gram_factor.get(code, 1.0)
    grams = {}
    for gram, slot in accumulator.items():
        total = sum(slot.values())
        ranked = sorted(slot.items(), key=lambda item: (-item[1], item[0]))[:top_grams]
        distribution = [(code, value / total) for code, value in ranked if value / total >= 0.02] or [(ranked[0][0], ranked[0][1] / total)]
        grams[gram] = (gram_total[gram], distribution)
    return {"exact": exact, "grams": grams, "bits": bits, "table": table, "prior": prior}


EDGES = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99, 1.0]


THIN = {"exact": {"n_eff_below": 10.0, "p_above": 0.9}, "suffix": {"n_eff_below": 20.0, "p_above": 0.9}, "grams": {"n_eff_below": 1.5, "p_above": 0.9}}


def bucket_of(probability):
    for index, edge in enumerate(EDGES):
        if probability <= edge:
            return index
    return len(EDGES) - 1


def group_keys(code):
    return code, code[:6], soc.minor(code), code[:2]


def evaluate(resolver, held, label, census=None):
    by_title = {}
    for title, code, split, kind in held:
        slot = by_title.setdefault((split, title), {})
        slot[code] = slot.get(code, 0) + 1
    metrics = {}
    for (split, title), codes in by_title.items():
        outcome = resolver.resolve(title)
        count = sum(codes.values())
        gold = max(sorted(codes), key=lambda c: codes[c])
        predicted = outcome["soc"]
        top3 = [c for c, _ in outcome["candidates"][:3]]
        slot = metrics.setdefault(split, {"titles": 0, "filings": 0, "t_soc6": 0, "t_broad": 0, "t_minor": 0, "t_major": 0, "t_top3": 0, "f_soc6": 0, "f_broad": 0, "f_minor": 0, "f_major": 0, "f_top3": 0, "f_any": 0, "none": 0, "exact_titles": 0, "bins": {}})
        slot["titles"] += 1
        slot["filings"] += count
        if not predicted:
            slot["none"] += 1
            continue
        if outcome["method"] in ("exact", "suffix"):
            slot["exact_titles"] += 1
        gold_keys = group_keys(gold)
        predicted_keys = group_keys(predicted)
        for name, index in (("soc6", 0), ("broad", 1), ("minor", 2), ("major", 3)):
            if gold_keys[index] == predicted_keys[index]:
                slot["t_" + name] += 1
        if gold in top3:
            slot["t_top3"] += 1
        for code, n in codes.items():
            keys = group_keys(code)
            for name, index in (("soc6", 0), ("broad", 1), ("minor", 2), ("major", 3)):
                if keys[index] == predicted_keys[index]:
                    slot["f_" + name] += n
            if code in top3:
                slot["f_top3"] += n
        bucket = (outcome["method"], bucket_of(outcome["p"]))
        cell = slot["bins"].setdefault(bucket, [0, 0, 0, 0])
        cell[0] += 1
        cell[1] += 1 if predicted == gold else 0
        cell[2] += count
        cell[3] += codes.get(predicted, 0)
    report = {}
    for split, slot in metrics.items():
        titles = max(1, slot["titles"])
        filings = max(1, slot["filings"])
        report[split] = {
            "unique_titles": slot["titles"], "filings": slot["filings"], "unresolved_titles": slot["none"], "resolved_by_exact_table": slot["exact_titles"],
            "by_title": {k: round(slot["t_" + k] / titles, 4) for k in ("soc6", "broad", "minor", "major", "top3")},
            "by_filing": {k: round(slot["f_" + k] / filings, 4) for k in ("soc6", "broad", "minor", "major", "top3")},
            "bins": {f"{m}:{b}": v for (m, b), v in sorted(slot["bins"].items())},
        }
    return report


def census_writeins():
    path = os.path.join(paths.SOURCES, "census_occ", "pub-io-write-ins-acs2024.xlsx")
    if not os.path.exists(path):
        return []
    out = []
    started = False
    for row in xlsx.rows(path):
        cells = [str(c).strip() if c is not None else "" for c in row] + ["", "", "", ""]
        if not started:
            started = cells[0].startswith("Obs")
            continue
        if re.fullmatch(r"\d{4}", cells[1]) and cells[2]:
            out.append((cells[2], cells[1]))
    return out


def evaluate_census(resolver, blind=False):
    mapping = census_code_map()
    major_of = {}
    for code, census in mapping.items():
        major_of.setdefault(census, code[:2])
    rows = [row for row in census_writeins() if blind_slice(row[0]) == blind]
    total = hit = major = resolved = top3 = 0
    by_method = {}
    bins = {}
    thin = {name: [0, 0] for name in THIN}
    for title, census in rows:
        if census not in major_of:
            continue
        total += 1
        outcome = resolver.resolve(title)
        if not outcome["soc"]:
            continue
        resolved += 1
        predicted = mapping.get(outcome["soc"], "")
        slot = by_method.setdefault(outcome["method"], [0, 0])
        slot[0] += 1
        cell = bins.setdefault(f"{outcome['method']}:{bucket_of(outcome['p'])}", [0, 0])
        cell[0] += 1
        rule = THIN.get(outcome["method"])
        weak = rule and outcome["n_eff"] < rule["n_eff_below"] and outcome["p"] > rule["p_above"]
        if weak:
            thin[outcome["method"]][0] += 1
        if predicted == census:
            hit += 1
            slot[1] += 1
            cell[1] += 1
            if weak:
                thin[outcome["method"]][1] += 1
        if any(mapping.get(c, "") == census for c, _ in outcome["candidates"][:3]):
            top3 += 1
        if outcome["soc"][:2] == major_of[census]:
            major += 1
    return {"write_ins": total, "resolved": resolved, "census_code_match": round(hit / max(1, total), 4), "top3_match": round(top3 / max(1, total), 4), "major_group_match": round(major / max(1, total), 4),
            "by_method": {m: {"n": v[0], "match": round(v[1] / max(1, v[0]), 4)} for m, v in by_method.items()}, "bins": bins,
            "thin_evidence": {m: {"n_eff_below": THIN[m]["n_eff_below"], "p_above": THIN[m]["p_above"], "n": v[0], "match": round(v[1] / max(1, v[0]), 4)} for m, v in thin.items()}}


def merge_bins(report_bins):
    merged = {}
    for key, cell in report_bins.items():
        method, bucket = key.split(":")
        slot = merged.setdefault(method, {})
        current = slot.setdefault(int(bucket), [0, 0])
        current[0] += cell[0]
        current[1] += cell[1]
    return merged


def calibration_from(report_bins, second_bins=None):
    merged = merge_bins(report_bins)
    second = merge_bins(second_bins or {})
    out = {}
    for method, buckets in merged.items():
        table = []
        running = 0.0
        other = second.get(method, {})
        for bucket, edge in enumerate(EDGES):
            n, correct = buckets.get(bucket, [0, 0])
            value = (correct + 1.0) / (n + 2.0) if n >= 20 else None
            m, also = other.get(bucket, [0, 0])
            check = (also + 1.0) / (m + 2.0) if m >= 20 else None
            if value is not None and check is not None:
                value = min(value, check)
            elif value is None:
                value = check
            value = running if value is None else max(value, running)
            running = value
            table.append([edge, round(value, 3)])
        out[method] = table
    return out


def make_spec(spec, plurals):
    title_spec = dict(spec.spec)
    title_spec["plurals"] = plurals
    return title_spec


def run_eval(limit=None, reuse_params=False):
    spec = titles_lib.TitleSpec()
    evidence, _ = collect(spec, limit=limit)
    plurals = plural_map(spec, evidence)
    note(f"plural map: {len(plurals)} tokens")
    spec = titles_lib.TitleSpec(plurals=plurals)
    soc_titles = soc.detailed()
    results = {}
    cache = {}
    evidence, held_cores = collect(spec, holdout_cores=True, limit=limit, core_cache=cache)
    shares = employment_shares()
    built = build_tables(evidence, factors=shift_factors(evidence, shares))
    note(f"unseen-title model: {len(built['exact']):,d} exact rows, {len(built['grams']):,d} grams")
    resolver = titles_lib.Resolver(spec, built["exact"], built["grams"], soc_titles=soc_titles, prior=built["prior"])
    dev = [h for h in held_cores if h[2] == "dev_core"]
    test = [h for h in held_cores if h[2] == "test_core"]
    tuning = [h for h in dev if fold_of("tune " + h[0]) < 6]
    best = None
    grid = []
    previous = os.path.join(paths.SOURCES, "dol_oflc", "titles_eval.json")
    if reuse_params and os.path.exists(previous):
        earlier = titles_lib.load_json(previous)
        best = (0.0, earlier["params"])
        grid = earlier.get("grid", [])
    for head in (() if best else (1.0, 1.5, 2.5)):
        for purity in (1.0, 2.0):
            for sharp in (2.0, 3.0, 5.0):
                for exact_purity in (0.0, 0.5, 1.0):
                    choice = {"head_multiplier": head, "purity_power": purity, "sharpness": sharp, "exact_purity_power": exact_purity}
                    resolver.params.update(choice)
                    report = evaluate(resolver, tuning, "dev")["dev_core"]
                    census = evaluate_census(resolver)["census_code_match"] if os.path.exists(os.path.join(paths.SOURCES, "census_occ", "pub-io-write-ins-acs2024.xlsx")) else 0.0
                    score = report["by_title"]["soc6"] + report["by_filing"]["soc6"] + 2 * census
                    grid.append(dict(choice, dev_title_soc6=report["by_title"]["soc6"], dev_filing_soc6=report["by_filing"]["soc6"], census_code_match=census))
                    if best is None or score > best[0]:
                        best = (score, choice)
    resolver.params.update(best[1])
    note(f"best params on dev: {best[1]}")
    results["params"] = best[1]
    results["grid"] = grid
    results["unseen_titles"] = evaluate(resolver, test, "test")
    results["unseen_titles_dev"] = evaluate(resolver, dev, "dev")
    results["census_write_ins_unseen_model"] = evaluate_census(resolver)
    by_title = {}
    for title, code, split, kind in test:
        slot = by_title.setdefault(title, {})
        slot[code] = slot.get(code, 0) + 1
    results["label_noise_ceiling_unseen"] = round(sum(max(v.values()) for v in by_title.values()) / max(1, sum(sum(v.values()) for v in by_title.values())), 4)
    evidence, held_filings = collect(spec, holdout_filings=True, limit=limit, core_cache=cache)
    built = build_tables(evidence, factors=shift_factors(evidence, shares))
    resolver = titles_lib.Resolver(spec, built["exact"], built["grams"], params=best[1], soc_titles=soc_titles, prior=built["prior"])
    results["held_out_filings"] = evaluate(resolver, held_filings, "filings")
    results["census_write_ins"] = evaluate_census(resolver)
    by_title = {}
    for title, code, split, kind in held_filings:
        slot = by_title.setdefault(title, {})
        slot[code] = slot.get(code, 0) + 1
    results["label_noise_ceiling_filings"] = round(sum(max(v.values()) for v in by_title.values()) / max(1, sum(sum(v.values()) for v in by_title.values())), 4)
    bins = {}
    for source in (results["unseen_titles"]["test_core"]["bins"], results["unseen_titles_dev"]["dev_core"]["bins"]):
        for key, cell in source.items():
            if key.startswith(("grams", "suffix")):
                current = bins.setdefault(key, [0, 0, 0, 0])
                bins[key] = [a + b for a, b in zip(current, cell)]
    for key, cell in results["held_out_filings"]["test_filing"]["bins"].items():
        if key.startswith("exact"):
            bins[key] = cell
    census_bins = results["census_write_ins"].get("bins", {})
    results["calibration"] = calibration_from(bins, census_bins)
    results["calibration_filings_only"] = calibration_from(bins)
    results["calibration_census_only"] = calibration_from(census_bins)
    results["confidence_caps"] = [
        {"method": method, "n_eff_below": cell["n_eff_below"], "cap": cell["match"], "measured_on": f"{cell['n']} Census write-ins resolved by this method with p above {cell['p_above']} and n_eff below {cell['n_eff_below']}"}
        for method, cell in sorted(results["census_write_ins"].get("thin_evidence", {}).items()) if cell["n"] >= 30
    ]
    results["plurals"] = len(plurals)
    results["evaluated_at"] = net.now_iso()
    out = os.path.join(paths.SOURCES, "dol_oflc", "titles_eval.json")
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(results, handle, indent=1)
    summary = {k: results[k] for k in ("params", "census_write_ins", "census_write_ins_unseen_model", "label_noise_ceiling_unseen", "label_noise_ceiling_filings")}
    summary["unseen"] = {k: v for k, v in results["unseen_titles"]["test_core"].items() if k != "bins"}
    summary["filings"] = {k: v for k, v in results["held_out_filings"]["test_filing"].items() if k != "bins"}
    note(json.dumps(summary, indent=1))
    return results


def seniority_evidence(spec, core_cache=None):
    levels = {}
    cache = {}
    for position, row in oflc_build.filings():
        title = row[position["title"]]
        parsed = cache.get(title)
        if parsed is None:
            full = spec.parse(title)
            parsed = (full["level"], full["explicit"])
            cache[title] = parsed
        level, explicit = parsed
        key = level if explicit else "unmarked"
        slot = levels.setdefault(key, {"lca": 0, "wage_levels": [0, 0, 0, 0], "wage_sum": 0.0, "wage_n": 0, "ratio_sum": 0.0, "ratio_n": 0, "perm": 0, "experience": []})
        if row[position["kind"]] == "LCA":
            slot["lca"] += 1
            pw_level = row[position["pw_level"]]
            if pw_level in ("1", "2", "3", "4"):
                slot["wage_levels"][int(pw_level) - 1] += 1
            wage = row[position["wage_annual"]]
            prevailing = row[position["pw_annual"]]
            if wage:
                slot["wage_sum"] += float(wage)
                slot["wage_n"] += 1
                if prevailing and float(prevailing) > 0:
                    ratio = float(wage) / float(prevailing)
                    if 0.5 <= ratio <= 5:
                        slot["ratio_sum"] += ratio
                        slot["ratio_n"] += 1
        else:
            slot["perm"] += 1
            months = row[position["experience_months"]]
            if months and months.replace(".", "").isdigit() and len(slot["experience"]) < 400000:
                slot["experience"].append(float(months))
    rows = []
    for level in ["intern", "entry", "unmarked", "mid", "senior", "lead", "executive"]:
        slot = levels.get(level)
        if not slot:
            continue
        with_level = sum(slot["wage_levels"])
        experience = sorted(slot["experience"])
        rows.append([
            level, slot["lca"], with_level,
            round(100.0 * slot["wage_levels"][0] / with_level, 2) if with_level else None, round(100.0 * slot["wage_levels"][1] / with_level, 2) if with_level else None,
            round(100.0 * slot["wage_levels"][2] / with_level, 2) if with_level else None, round(100.0 * slot["wage_levels"][3] / with_level, 2) if with_level else None,
            round(sum((i + 1) * n for i, n in enumerate(slot["wage_levels"])) / with_level, 3) if with_level else None,
            round(slot["wage_sum"] / slot["wage_n"]) if slot["wage_n"] else None, round(slot["ratio_sum"] / slot["ratio_n"], 4) if slot["ratio_n"] else None,
            slot["perm"], len(experience), experience[len(experience) // 2] if experience else None,
        ])
    return rows


SPEC_ABOUT = "Everything the title resolver needs besides its two tables. Algorithm, in order: (1) parse the typed title as title_spec.about says, which yields one or more core titles, a seniority level and qualifier titles; when every word of the main title was stripped by the seniority rules (New Grad 2025: Design Engineer; Intern - Data Science), the qualifier titles become the core titles; when there is no qualifier title and the rule is one of level_only_rules (Intern, Summer Intern, Co-op), the title names no occupation, the method is none and soc is empty; (2) look every core title up in titles/resolver_exact and keep the hit with the largest n_eff; when no core title hits, a qualifier title may stand in if its n_eff >= params.qualifier_min_n and its p1 >= params.qualifier_min_p; (3) score the first core title with titles/resolver_grams: take every run of one, two or three adjacent tokens, plus the same runs prefixed with '$ ' when they end the title; each gram found has weight w = gram_length_weight[length] * (head_multiplier if it ends the title else 1) * n_eff / (n_eff + gram_reliability_k) * p1 ^ purity_power; for every SOC code listed by any found gram, L(code) = sum over found grams of w * ln(p(code | gram) * (1 - prior_mix) + prior_mix * prior[code] + 1e-9), using p = 0 when the gram does not list the code and prior = 1e-6 when the prior does not; with S = sum of w, score(code) = exp((L(code) - max L) * sharpness / S), normalized to sum to 1; (4) when step 2 found nothing, back off along the head of the first core title: drop leading tokens one at a time and take the first remainder found in titles/resolver_exact with n_eff >= suffix_min_n (a one-token remainder also needs p1 >= suffix_single_token_min_p); the method is then suffix and a = suffix_reliability, otherwise a = 1; (5) with an exact or suffix hit, r = a * n_eff / (n_eff + exact_reliability_k) * p1 ^ exact_purity_power (r = 1 when step 3 found no gram), final(code) = r * p_exact(code) + (1 - r) * score(code); without a hit, final = score and the method is grams; before any lookup, a core title that ends with a key of title_spec.field_heads is replaced by its practitioner form (aerospace engineering becomes aerospace engineer) when the field form is not in titles/resolver_exact, or when the practitioner form is and has at least params.field_min_ratio times its n_eff; (6) codes of SOC major group 11 (management) are multiplied by management_boost when the seniority rule that matched is one of management_rules, left alone when it is one of supervisor_rules, and multiplied by management_penalty otherwise; (7) for a title from the role index, multiply final(code) by 1 + family_boost when the code starts with one of family_socs[family]; renormalize; (7a) compound titles: when no core title is on record and the parse gave two or more segments, the first job named is tried before step 4: first segment plus the last word of the last segment when the first has at most two words and the last at least two ('payroll and tax manager' reads 'payroll manager'), then the first segment alone; a form found in titles/resolver_exact with n_eff >= suffix_min_n (and p1 >= suffix_single_token_min_p when it is one word) is used with a = compound_reliability and the method is suffix; (7b) spelling: before parsing, a token of spell_min_length to spell_max_length letters that is in none of the spec's word lists and whose own one-word n_eff in titles/resolver_grams is below spell_rare_n is replaced by the word one edit away (insert, delete, substitute, transpose adjacent) with the largest weight, where a spec word weighs spell_fixed_weight and any other word its one-word n_eff as a 32-bit float, ties to the alphabetically first, provided that weight is at least max(spell_min_n, spell_ratio times the token's own); at most spell_budget tokens per title are tried; (8) the answer is the code with the largest final value, ties broken by the smaller code; p is that value; confidence = the calibration entry of the method (exact, suffix or grams) for the first upper bound that p does not exceed, lowered to the cap of confidence_caps for that method when n_eff (the row's n_eff for exact and suffix, S for grams) is below its bound."


def run_final():
    eval_path = os.path.join(paths.SOURCES, "dol_oflc", "titles_eval.json")
    evaluation = titles_lib.load_json(eval_path) if os.path.exists(eval_path) else {}
    spec = titles_lib.TitleSpec()
    evidence, _ = collect(spec)
    plurals = plural_map(spec, evidence)
    spec = titles_lib.TitleSpec(plurals=plurals)
    evidence, _ = collect(spec)
    factors = shift_factors(evidence, employment_shares())
    built = build_tables(evidence, factors=factors)
    exact, grams = built["exact"], built["grams"]
    raw = {}
    for pair, slot in evidence.raw_n.items():
        current = raw.setdefault(pair >> 16, [0, 0])
        current[0] += slot[0]
        current[1] += slot[1]
    names = {v: k for k, v in SOURCE_BITS.items()}
    exact_rows = []
    for core in sorted(exact):
        total, distribution = exact[core]
        core_id = evidence.core_ids[core]
        counts = raw.get(core_id, [0, 0])
        bits = built["bits"].get(core_id, 0)
        sources = "+".join(names[b] for b in sorted(names) if bits & b)
        row = [core, round(total, 3), counts[0], counts[1], sources]
        for index in range(5):
            row += [distribution[index][0], round(distribution[index][1], 4)] if index < len(distribution) else ["", None]
        exact_rows.append(row)
    header = ["core", "n_eff", "lca_filings", "perm_filings", "sources", "soc1", "p1", "soc2", "p2", "soc3", "p3", "soc4", "p4", "soc5", "p5"]
    exact_count = stage.write_csv("titles/resolver_exact.csv", header, exact_rows)
    gram_rows = []
    for gram in sorted(grams):
        total, distribution = grams[gram]
        row = [gram, round(total, 3)]
        for index in range(5):
            row += [distribution[index][0], round(distribution[index][1], 4)] if index < len(distribution) else ["", None]
        gram_rows.append(row)
    gram_header = ["gram", "n_eff", "soc1", "p1", "soc2", "p2", "soc3", "p3", "soc4", "p4", "soc5", "p5"]
    gram_count = stage.write_csv("titles/resolver_grams.csv", gram_header, gram_rows)

    with open(os.path.join(HERE, "config", "family_socs.json"), "r", encoding="utf-8") as handle:
        families = json.load(handle)
    params = dict(titles_lib.DEFAULT_PARAMS)
    params.update(evaluation.get("params", {}))
    spec_doc = {
        "version": 1,
        "about": SPEC_ABOUT,
        "params": params,
        "title_spec": make_spec(spec, plurals),
        "prior": {code: round(value, 6) for code, value in sorted(built["prior"].items())},
        "calibration": evaluation.get("calibration", {}),
        "calibration_meaning": "For each method, pairs [upper bound of p, measured share right]. Two measurements are taken at each level of p and the lower one is kept, then made non-decreasing: (a) held-out labor filings, where right means the answer equals the SOC code employers filed most for the title (exact on filings of titles seen in training; suffix and grams on titles never seen); (b) the tuning slice (four fifths, by a hash of the title) of 10,360 occupation write-ins from the 2024 American Community Survey coded by Census staff, where right means the answer falls in the Census occupation code; the other fifth is never used to build, tune or calibrate anything. confidence_caps then lower the confidence of an answer that rests on thin evidence: when n_eff is below the bound, confidence is at most the cap, which is the share right measured on the write-ins for such answers.",
        "confidence_caps": evaluation.get("confidence_caps", []),
        "family_socs": families["families"],
        "family_accepted": families.get("accepted", {}),
        "family_boost": families["boost"],
        "soc_titles": soc.detailed(),
        "levels": titles_lib.LEVELS,
        "management_rules": sorted(titles_lib.MANAGEMENT_RULES),
        "supervisor_rules": sorted(titles_lib.SUPERVISOR_RULES),
        "level_only_rules": sorted(titles_lib.LEVEL_ONLY_RULES),
        "prior_shift": {
            "about": "Visa filings over-represent computing, engineering, finance and medicine. Each occupation's evidence is multiplied by (its share of OEWS employment / its share of filing evidence), held within 1/cap..cap, raised to exact_power inside a title's own distribution and to gram_power in the word table and the prior. Chosen on unseen filed titles and the tuning slice of the Census write-ins together.",
            "cap": SHIFT_CAP, "exact_power": SHIFT_EXACT, "gram_power": SHIFT_GRAM, "occupations": len(factors),
        },
    }
    spec_doc["params"]["family_boost"] = families["boost"]
    stage.write_json("titles/resolver_spec.json", spec_doc)
    stage.write_json("titles/seniority_rules.json", spec.rules_doc)
    stage.write_json("titles/resolver_eval.json", eval_report(evaluation))

    seniority_rows = seniority_evidence(spec)
    seniority_header = ["level", "lca_filings", "lca_with_wage_level", "wage_level_1_pct", "wage_level_2_pct", "wage_level_3_pct", "wage_level_4_pct", "mean_wage_level", "mean_offered_wage", "mean_wage_to_prevailing", "perm_filings", "perm_with_experience", "median_required_experience_months"]
    seniority_count = stage.write_csv("titles/seniority_evidence.csv", seniority_header, seniority_rows)

    structure = soc.structure()
    group_rows = []
    for code, info in sorted(structure.items()):
        if info["level"] == "detailed":
            group_rows.append([code, info["title"], info["broad"], structure[info["broad"]]["title"], info["minor"], structure[info["minor"]]["title"], info["major"], structure[info["major"]]["title"]])
    group_count = stage.write_csv("titles/soc_groups.csv", ["soc", "soc_title", "broad", "broad_title", "minor", "minor_title", "major", "major_title"], group_rows)

    with open(os.path.join(paths.SOURCES, "dol_oflc", "filings.json"), "r", encoding="utf-8") as handle:
        filings_meta = json.load(handle)
    latest_file = max((f for f in filings_meta["files"] if f["kind"] == "LCA"), key=lambda f: (f["fiscal_year"], f["quarter"]))
    source = "DOL OFLC LCA and PERM disclosure data FY2021-FY2026; O*NET 31.0 job titles and reported titles; BLS SOC 2018 direct match title file; Census 2022 alphabetical index of occupations"
    urls = "https://www.dol.gov/agencies/eta/foreign-labor/performance ; https://www.onetcenter.org/database.html ; https://www.bls.gov/soc/2018/ ; https://www2.census.gov/programs-surveys/demo/guidance/industry-occupation/"
    source_date = f"FY{latest_file['fiscal_year']} Q{latest_file['quarter']}"
    summary = accuracy_summary(evaluation)
    stage.register(
        "titles/resolver_exact", "titles/resolver_exact.csv", ["core"],
        stage.columns(
            ("core", "string", "", "core job title: normalized, abbreviations expanded, plural heads made singular, seniority words and noise removed (titles/resolver_spec.json)"),
            ("n_eff", "float", "evidence units", "weight of evidence behind the row: per SOC code, the sum over employers of the square root of that employer's filings (PERM x1.5, filings coded under SOC 2010 x0.7 or less), plus 10 for a SOC or O*NET occupation title, 9 for a BLS direct match title, 7 for an O*NET reported title, 5 for an O*NET job title and 4 for a Census index title"),
            ("lca_filings", "int", "filings", "LCA filings with this core title"), ("perm_filings", "int", "filings", "PERM filings with this core title"),
            ("sources", "string", "", "sources that carry the title, joined with +: lca, perm, onet, reported, direct, census, soc_title"),
            ("soc1", "string", "", "most supported SOC 2018 code"), ("p1", "float", "share 0-1", "its share of n_eff"),
            ("soc2", "string", "", "second"), ("p2", "float", "share 0-1", ""), ("soc3", "string", "", "third"), ("p3", "float", "share 0-1", ""),
            ("soc4", "string", "", "fourth"), ("p4", "float", "share 0-1", ""), ("soc5", "string", "", "fifth"), ("p5", "float", "share 0-1", ""),
        ),
        source, urls, source_date, exact_count, license_name="U.S. government works, public domain; O*NET under CC BY 4.0", built_by=SELF,
        coverage={"core_titles": exact_count, "with_lca_or_perm": sum(1 for r in exact_rows if r[2] or r[3]), "authority_only": sum(1 for r in exact_rows if not r[2] and not r[3]), "soc_codes": len({r[5] for r in exact_rows}), "min_n_eff": MIN_EXACT},
        notes="The general resolver for free-typed titles, part one. Rows with n_eff under 1.9 are dropped: a title one employer filed once is left to the gram table. H-1B and PERM filings lean toward computing, engineering, finance and medicine, so a title shared by an IT role and a non-IT role (business analyst, project manager) leans IT here.",
        extra={"measured_accuracy": summary},
    )
    stage.register(
        "titles/resolver_grams", "titles/resolver_grams.csv", ["gram"],
        stage.columns(
            ("gram", "string", "", "one, two or three adjacent tokens of a core title; a leading '$ ' marks a gram that ends the title (its head)"),
            ("n_eff", "float", "evidence units", "sum over core titles containing the gram of the square root of the title's n_eff"),
            ("soc1", "string", "", "most likely SOC 2018 code given the gram"), ("p1", "float", "share 0-1", ""),
            ("soc2", "string", "", ""), ("p2", "float", "share 0-1", ""), ("soc3", "string", "", ""), ("p3", "float", "share 0-1", ""),
            ("soc4", "string", "", ""), ("p4", "float", "share 0-1", ""), ("soc5", "string", "", ""), ("p5", "float", "share 0-1", ""),
        ),
        source, urls, source_date, gram_count, license_name="U.S. government works, public domain; O*NET under CC BY 4.0", built_by=SELF,
        coverage={"grams": gram_count, "head_grams": sum(1 for r in gram_rows if r[0].startswith("$ ")), "min_n_eff": MIN_GRAM},
        notes="The general resolver, part two: token evidence for titles the exact table does not hold. Shares below 0.02 are dropped, so a row's shares can sum to less than 1.",
        extra={"measured_accuracy": summary},
    )
    stage.register(
        "titles/resolver_spec", "titles/resolver_spec.json", [], [], "project file built from scripts/ingest/ent/config and the evaluation run", urls, source_date, 1, fmt="json", license_name="project file", built_by=SELF,
        coverage={"plural_map": len(plurals), "abbreviations": len(spec_doc["title_spec"]["abbreviations"]), "prior_codes": len(spec_doc["prior"])},
        notes="Parameters, tokenizer tables, SOC prior, calibration and the algorithm in words. titles/resolver_vectors.ndjson holds inputs with the expected outputs of the reference implementation (scripts/ingest/ent/titles_lib.py) for checking a port.",
    )
    stage.register(
        "titles/seniority_rules", "titles/seniority_rules.json", [], [], "project file, scripts/ingest/ent/config/seniority_rules.json", "", source_date, len(spec.rules_doc["rules"]), fmt="json", license_name="project file", built_by=SELF,
        coverage={"rules": len(spec.rules_doc["rules"]), "levels": titles_lib.LEVELS},
        notes="Ordered rules that read intern, entry, mid, senior, lead or executive from a title and say which words to strip before the occupation is resolved. titles/seniority_evidence shows how the levels line up with DOL wage levels.",
    )
    stage.register(
        "titles/resolver_eval", "titles/resolver_eval.json", [], [], "evaluation run of scripts/ingest/ent/titles_build.py", urls, source_date, 1, fmt="json", license_name="project file", built_by=SELF,
        coverage=summary,
        notes="Held-out measurement. unseen_titles: one core title in twenty was removed from training with all its filings and resolved from token evidence alone. held_out_filings: one filing in twenty was removed; titles may be known. census_write_ins: a public sample of occupation write-ins from the 2024 American Community Survey, coded by Census staff, compared at the Census occupation code. label_noise_ceiling is the best any resolver could score against filings, because employers file the same title under different codes.",
    )
    stage.register(
        "titles/seniority_evidence", "titles/seniority_evidence.csv", ["level"],
        stage.columns(
            ("level", "string", "", "level the rules read from the filed title; unmarked = no rule matched (the default, mid)"),
            ("lca_filings", "int", "filings", "LCA filings FY2021-FY2026 with a title at this level"),
            ("lca_with_wage_level", "int", "filings", "of those, filings that state a DOL prevailing wage level"),
            ("wage_level_1_pct", "float", "percent", "share filed at wage level I (entry)"), ("wage_level_2_pct", "float", "percent", "level II (qualified)"),
            ("wage_level_3_pct", "float", "percent", "level III (experienced)"), ("wage_level_4_pct", "float", "percent", "level IV (fully competent)"),
            ("mean_wage_level", "float", "1-4", "mean wage level"),
            ("mean_offered_wage", "int", "USD per year", "mean annualized offered wage"),
            ("mean_wage_to_prevailing", "float", "ratio", "mean of offered wage over the prevailing wage of the filing"),
            ("perm_filings", "int", "filings", "PERM filings at this level"), ("perm_with_experience", "int", "filings", "of those, filings that state required experience"),
            ("median_required_experience_months", "float", "months", "median experience the employer required"),
        ),
        "DOL OFLC LCA and PERM disclosure data FY2021-FY2026", "https://www.dol.gov/agencies/eta/foreign-labor/performance", source_date, seniority_count, license_name="U.S. government work, public domain", built_by=SELF,
        coverage={"levels": seniority_count},
        notes="A check on the seniority rules: the wage level an employer picked and the experience it required rise with the level read from the title. Interns are nearly absent from visa filings.",
    )
    stage.register(
        "titles/soc_groups", "titles/soc_groups.csv", ["soc"],
        stage.columns(
            ("soc", "string", "", "SOC 2018 detailed occupation"), ("soc_title", "string", "", ""), ("broad", "string", "", "broad occupation"), ("broad_title", "string", "", ""),
            ("minor", "string", "", "minor group"), ("minor_title", "string", "", ""), ("major", "string", "", "major group"), ("major_title", "string", "", ""),
        ),
        "BLS Standard Occupational Classification 2018 structure", "https://www.bls.gov/soc/2018/soc_structure_2018.xlsx", "2018", group_count, license_name="U.S. government work, public domain", built_by=SELF,
        coverage={"detailed": group_count},
        notes="The ladder to degrade along when a title resolves with low confidence: detailed, broad, minor, major.",
    )
    note(f"final: {exact_count:,d} exact rows, {gram_count:,d} grams, {len(plurals)} plurals")


def accuracy_summary(evaluation):
    if not evaluation:
        return {}
    filings_report = evaluation["held_out_filings"]["test_filing"]
    unseen_report = evaluation["unseen_titles"]["test_core"]
    census = evaluation.get("census_write_ins")
    if isinstance(census, dict):
        census = {k: v for k, v in census.items() if k != "bins"}
    return {
        "held_out_filings": {"filings": filings_report["filings"], "unique_titles": filings_report["unique_titles"], "by_filing": filings_report["by_filing"], "by_title": filings_report["by_title"], "label_noise_ceiling": evaluation.get("label_noise_ceiling_filings")},
        "titles_never_seen": {"filings": unseen_report["filings"], "unique_titles": unseen_report["unique_titles"], "by_filing": unseen_report["by_filing"], "by_title": unseen_report["by_title"], "label_noise_ceiling": evaluation.get("label_noise_ceiling_unseen")},
        "census_write_ins": census,
    }


def eval_report(evaluation):
    report = {k: v for k, v in evaluation.items() if k not in ("grid",)}
    for key in ("census_write_ins", "census_write_ins_unseen_model"):
        if isinstance(report.get(key), dict):
            report[key] = {k: v for k, v in report[key].items() if k != "bins"}
    return report


def run_spec():
    path = os.path.join(paths.STAGE, "titles", "resolver_spec.json")
    staged = titles_lib.load_json(path)
    spec = titles_lib.TitleSpec(plurals=staged["title_spec"].get("plurals", {}))
    with open(os.path.join(HERE, "config", "family_socs.json"), "r", encoding="utf-8") as handle:
        families = json.load(handle)
    staged["title_spec"] = make_spec(spec, staged["title_spec"].get("plurals", {}))
    staged["family_socs"] = families["families"]
    staged["family_accepted"] = families.get("accepted", {})
    staged["family_boost"] = families["boost"]
    staged["params"]["family_boost"] = families["boost"]
    staged["management_rules"] = sorted(titles_lib.MANAGEMENT_RULES)
    staged["supervisor_rules"] = sorted(titles_lib.SUPERVISOR_RULES)
    staged["level_only_rules"] = sorted(titles_lib.LEVEL_ONLY_RULES)
    staged["about"] = SPEC_ABOUT
    eval_path = os.path.join(paths.SOURCES, "dol_oflc", "titles_eval.json")
    evaluation = titles_lib.load_json(eval_path) if os.path.exists(eval_path) else {}
    summary = accuracy_summary(evaluation)
    if evaluation:
        staged["calibration"] = evaluation.get("calibration", staged.get("calibration", {}))
        staged["confidence_caps"] = evaluation.get("confidence_caps", staged.get("confidence_caps", []))
        stage.write_json("titles/resolver_eval.json", eval_report(evaluation))
    stage.write_json("titles/resolver_spec.json", staged)
    stage.write_json("titles/seniority_rules.json", spec.rules_doc)
    for table in ("titles/resolver_spec", "titles/seniority_rules", "titles/resolver_eval", "titles/resolver_exact", "titles/resolver_grams"):
        fragment = os.path.join(paths.FRAGMENTS, table.replace("/", "__") + ".json")
        if os.path.exists(fragment):
            entry = titles_lib.load_json(fragment)
            entry["bytes"] = os.path.getsize(os.path.join(paths.STAGE, *entry["file"].split("/")))
            entry["built_at"] = net.now_iso()
            if summary and table in ("titles/resolver_exact", "titles/resolver_grams"):
                entry["measured_accuracy"] = summary
            if summary and table == "titles/resolver_eval":
                entry["coverage"] = summary
            with open(fragment, "w", encoding="utf-8") as handle:
                json.dump(entry, handle, ensure_ascii=False, indent=1)
    note("spec: restaged titles/resolver_spec.json, titles/seniority_rules.json and titles/resolver_eval.json from the configuration and the latest evaluation; tables untouched")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "eval":
        run_eval(reuse_params="reuse" in sys.argv[2:])
    elif len(sys.argv) > 1 and sys.argv[1] == "spec":
        run_spec()
    else:
        run_final()
