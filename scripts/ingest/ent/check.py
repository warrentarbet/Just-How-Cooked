#!/usr/bin/env python3
import csv
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import titles_lib
from lib import geo, paths, site, soc
from lib.norm import normalize

csv.field_size_limit(1 << 24)
MANIFEST = os.path.join(paths.STAGE, "MANIFEST.json")
REPORT = os.path.join(paths.STAGE, "CHECK.json")
UNLISTED_OK = {"MANIFEST.json", "CHECK.json"}
DATE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")
INT = re.compile(r"^-?\d+$")
FLOAT = re.compile(r"^-?\d+(\.\d+)?$")
MONTH = re.compile(r"^\d{4}-\d{2}$")
CIP = re.compile(r"^\d{2}\.\d{4}$")
NAICS = re.compile(r"^(\d{2,6}|31-33|44-45|48-49)$")
CBSA = re.compile(r"^\d{5}$")
LEVELS = {"intern", "entry", "mid", "senior", "lead", "executive"}
TERRITORIES = {"PR", "VI", "GU", "AS", "MP"}
SOC_COLUMNS = {"soc", "soc1", "soc2", "soc3", "soc4", "soc5", "alt_soc"}
ALLOWED = {("companies/lca_trend", "soc"): {"all"}, ("companies/ats_summary", "soc"): {"all"}}
IN_FLIGHT_SECONDS = 300
SHARE_COLUMNS = {"match_confidence", "confidence", "soc_confidence", "p", "alt_p", "minor_p", "major_p", "p1", "p2", "p3", "p4", "p5", "junior_share", "ai_share"}
PERCENT_0_100 = {"unemployment_rate", "ai_use_pct", "ai_use_next_6m_pct", "use_now_pct", "estimate_pct", "level_1_pct", "level_2_pct", "level_3_pct", "level_4_pct", "junior_share_pct", "ai_cited_share_pct"}
COMPANY_TABLES_PREFIX = "companies/"
REFERENCES = [
    ("degrees/cip_soc_fit", "cip", "degrees/cip_codes", "cip", 0.0),
    ("degrees/school_programs", "cip", "degrees/cip_codes", "cip", 0.0),
    ("place/place_names", "cbsa", "place/metros", "cbsa", 0.0),
    ("place/laus_metro_monthly", "cbsa", "place/metros", "cbsa", 0.02),
    ("market/naics_map", "jolts_industry", "market/jolts_industry_latest", "jolts_industry", 0.0),
    ("market/naics_map", "challenger_industry", "market/challenger_industry_monthly", "challenger_industry", 0.0),
    ("market/sector_map", "naics", "market/naics_map", "naics", 0.0),
    ("companies/identity", "naics", "market/industry_signals", "naics", 0.0),
    ("companies/lca_entities", "naics", "market/naics_map", "naics", 0.02),
    ("market/indeed_sector_soc", "indeed_sector", "market/indeed_sector_latest", "indeed_sector", 0.0),
    ("companies/lca_pay", "norm", "companies/identity", "norm", 0.0),
    ("companies/lca_trend", "norm", "companies/identity", "norm", 0.0),
    ("companies/lca_entities", "norm", "companies/identity", "norm", 0.0),
    ("companies/warn", "norm", "companies/identity", "norm", 0.0),
    ("companies/warn", "notice_id", "market/warn_notices", "notice_id", 0.0),
    ("companies/warn_summary", "norm", "companies/identity", "norm", 0.0),
    ("companies/aliases", "norm", "companies/identity", "norm", 0.0),
    ("companies/ats_boards", "norm", "companies/identity", "norm", 0.0),
    ("companies/ats_postings", "norm", "companies/identity", "norm", 0.0),
    ("companies/ats_summary", "norm", "companies/identity", "norm", 0.0),
    ("companies/ats_positions", "norm", "companies/ats_boards", "norm", 0.0),
    ("companies/edgar_identity", "norm", "companies/identity", "norm", 0.0),
    ("companies/edgar_facts", "norm", "companies/edgar_identity", "norm", 0.0),
    ("companies/edgar_events", "norm", "companies/edgar_identity", "norm", 0.0),
    ("companies/edgar_fulltext", "norm", "companies/edgar_identity", "norm", 0.0),
    ("companies/entry_listings_summary", "norm", "companies/identity", "norm", 0.0),
    ("titles/role_map", "soc", "titles/soc_groups", "soc", 0.0),
    ("market/lca_soc_area", "soc", "titles/soc_groups", "soc", 0.0),
    ("market/indeed_sector_soc", "soc", "titles/soc_groups", "soc", 0.0),
]


class Report:
    def __init__(self):
        self.errors = []
        self.warnings = []
        self.passed = 0

    def error(self, where, message):
        self.errors.append(f"{where}: {message}")

    def warn(self, where, message):
        self.warnings.append(f"{where}: {message}")

    def ok(self, count=1):
        self.passed += count


def read_table(path):
    with open(path, "r", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, [])
        for row in reader:
            yield header, row


def check_cell(kind, value):
    if kind == "string":
        return True
    if kind == "int":
        return bool(INT.match(value))
    if kind == "float":
        return bool(FLOAT.match(value))
    if kind == "bool":
        return value in ("0", "1")
    if kind == "date":
        return bool(DATE.match(value))
    if kind == "json":
        try:
            json.loads(value)
            return True
        except ValueError:
            return False
    return False


def check_csv(name, table, report, socs, states, keep):
    path = os.path.join(paths.STAGE, *table["file"].split("/"))
    columns = table["columns"]
    names = [c["name"] for c in columns]
    kinds = [c["type"] for c in columns]
    required = [not c.get("nullable", True) for c in columns]
    key_at = [names.index(k) for k in table["key"]]
    seen_keys = set()
    duplicates = 0
    bad_type = {}
    missing = {}
    domain = {}
    rows = 0
    kept = {column: set() for column in keep}
    kept_at = {column: names.index(column) for column in keep if column in names}
    width = len(names)
    with open(path, "rb") as handle:
        raw = handle.read()
    if b"\r" in raw:
        report.error(name, "file contains carriage returns")
    if raw and not raw.endswith(b"\n"):
        report.error(name, "file does not end with a line feed")
    del raw
    header = None
    for header, row in read_table(path):
        rows += 1
        if len(row) != width:
            report.error(name, f"row {rows} has {len(row)} fields, expected {width}")
            if len(report.errors) > 200:
                return kept
            continue
        for index in range(width):
            value = row[index]
            if value == "":
                if required[index]:
                    missing[names[index]] = missing.get(names[index], 0) + 1
                continue
            if "\n" in value:
                report.error(name, f"row {rows} column {names[index]} holds a line break")
            if not check_cell(kinds[index], value):
                bad_type[names[index]] = bad_type.get(names[index], 0) + 1
                continue
            column = names[index]
            problem = None
            if column in SOC_COLUMNS:
                if value not in socs and value not in ALLOWED.get((name, column), ()):
                    problem = "not a SOC 2018 detailed code"
            elif column == "state" or column in ("worksite_state", "hq_state", "last_notice_state", "largest_notice_state"):
                if value not in states and value not in TERRITORIES:
                    problem = "not a state code"
            elif column == "cbsa":
                if not CBSA.match(value):
                    problem = "not a CBSA code"
            elif column == "cip":
                if not CIP.match(value):
                    problem = "not a CIP code"
            elif column == "naics":
                if not NAICS.match(value):
                    problem = "not a NAICS code"
            elif column == "month":
                if not MONTH.match(value):
                    problem = "not YYYY-MM"
            elif column == "seniority":
                if value not in LEVELS:
                    problem = "not a seniority level"
            elif column in SHARE_COLUMNS and kinds[index] == "float":
                if not 0.0 <= float(value) <= 1.0:
                    problem = "outside 0-1"
            elif column in PERCENT_0_100 and kinds[index] == "float":
                if not 0.0 <= float(value) <= 100.0:
                    problem = "outside 0-100"
            elif column in ("wage_median", "wage_p25", "wage_p75", "oews_median", "prevailing_wage_median"):
                if not 10000 <= float(value) <= 5000000:
                    problem = "implausible annual wage"
            if problem:
                slot = domain.setdefault((column, problem), [0, value])
                slot[0] += 1
        if key_at:
            key = tuple(row[i] for i in key_at)
            if key in seen_keys:
                duplicates += 1
            else:
                seen_keys.add(key)
        for column, index in kept_at.items():
            if row[index] != "":
                kept[column].add(row[index])
    if header is None:
        with open(path, "r", encoding="utf-8", newline="") as handle:
            header = next(csv.reader(handle), [])
    if header != names:
        report.error(name, f"header differs from the manifest: {header} against {names}")
    if rows != table["rows"]:
        report.error(name, f"{rows} rows in the file, {table['rows']} in the manifest")
    if os.path.getsize(path) != table["bytes"]:
        report.error(name, f"{os.path.getsize(path)} bytes in the file, {table['bytes']} in the manifest")
    if duplicates:
        report.error(name, f"{duplicates} rows repeat the key {table['key']}")
    for column, count in missing.items():
        report.error(name, f"column {column} is declared not nullable and is empty in {count} rows")
    for column, count in bad_type.items():
        report.error(name, f"column {column} has {count} values that are not {kinds[names.index(column)]}")
    for (column, problem), (count, example) in domain.items():
        report.error(name, f"column {column}: {count} values {problem}, for example {example!r}")
    report.ok()
    return kept


def check_other(name, table, report):
    path = os.path.join(paths.STAGE, *table["file"].split("/"))
    if os.path.getsize(path) != table["bytes"]:
        report.error(name, f"{os.path.getsize(path)} bytes in the file, {table['bytes']} in the manifest")
    try:
        if table["format"] == "json":
            with open(path, "r", encoding="utf-8") as handle:
                json.load(handle)
        else:
            count = 0
            with open(path, "r", encoding="utf-8") as handle:
                for line in handle:
                    if line.strip():
                        json.loads(line)
                        count += 1
            if count != table["rows"]:
                report.error(name, f"{count} records in the file, {table['rows']} in the manifest")
    except ValueError as error:
        report.error(name, f"does not parse: {error}")
    report.ok()


def staged_files():
    found = set()
    for base, directories, files in os.walk(paths.STAGE):
        directories[:] = [d for d in directories if not d.startswith("_")]
        for file in files:
            relative = os.path.relpath(os.path.join(base, file), paths.STAGE).replace(os.sep, "/")
            if relative not in UNLISTED_OK and not file.endswith(".tmp"):
                found.add(relative)
    return found


def check_vectors(report):
    path = os.path.join(paths.STAGE, "titles", "resolver_vectors.ndjson")
    if not os.path.exists(path):
        report.error("titles/resolver_vectors", "file is missing")
        return {}
    resolver = titles_lib.load_staged()
    total = 0
    mismatches = []
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            vector = json.loads(line)
            total += 1
            result = resolver.resolve(vector["input"], family=vector.get("family"))
            expect = vector["expect"]
            got = {"norm": result["norm"], "core": result["core"], "seniority": result["level"], "seniority_explicit": result["level_explicit"], "seniority_rule": result["level_rule"] or "",
                   "method": result["method"], "soc": result["soc"], "p": round(result["p"], 4), "confidence": result["confidence"]}
            for key, value in expect.items():
                if key not in got:
                    continue
                same = abs(float(got[key]) - float(value)) <= 0.0002 if key in ("p", "confidence") else got[key] == value
                if not same:
                    mismatches.append((vector["input"], key, value, got[key]))
                    break
    if mismatches:
        report.error("titles/resolver_vectors", f"{len(mismatches)} of {total} vectors no longer match the staged resolver, for example {mismatches[0]}; rebuild with titles_vectors.py")
    else:
        report.ok()
    return {"vectors": total, "mismatches": len(mismatches)}


def check_contact(report):
    if not os.path.exists(paths.SEC_GATE):
        return {"gate_file": False}
    with open(paths.SEC_GATE, "r", encoding="utf-8") as handle:
        contact = handle.read().strip()
    needles = {contact.encode("utf-8")} if contact else set()
    for token in re.findall(r"[\w.+-]+@[\w.-]+", contact):
        needles.add(token.encode("utf-8"))
    needles = {n for n in needles if len(n) >= 6}
    scanned = 0
    hits = 0
    roots = [paths.STAGE, os.path.join(paths.SOURCES, "_logs"), os.path.join(paths.SOURCES, "sec_edgar"), os.path.dirname(os.path.abspath(__file__)), os.path.join(paths.ROOT, "docs")]
    for root in roots:
        for base, _, files in os.walk(root):
            for file in files:
                full = os.path.join(base, file)
                try:
                    if os.path.getsize(full) > 64 << 20:
                        continue
                    if file.endswith(".agent") and time.time() - os.path.getmtime(full) < IN_FLIGHT_SECONDS:
                        continue
                    with open(full, "rb") as handle:
                        data = handle.read()
                except OSError:
                    continue
                scanned += 1
                if any(n in data for n in needles):
                    hits += 1
                    report.error("contact", f"the declared SEC contact appears in {os.path.relpath(full, paths.ROOT)}")
    if not hits:
        report.ok()
    return {"gate_file": True, "files_scanned": scanned, "files_with_contact": hits}


def weight_share(items, reached):
    total = sum(i["weight"] for i in items) or 1
    return round(sum(i["weight"] for i in items if i["norm"] in reached) / total, 4)


def top_reach(items, reached, count):
    ordered = sorted(items, key=lambda i: (-i["weight"], i["name"]))[:count]
    return sum(1 for i in ordered if i["norm"] in reached)


def company_coverage(tables, companies, report):
    out = {}
    index = {c["norm"] for c in companies}
    for name, table in sorted(tables.items()):
        if not name.startswith(COMPANY_TABLES_PREFIX) or table["format"] != "csv":
            continue
        names = [c["name"] for c in table["columns"]]
        if "norm" not in names:
            continue
        at = names.index("norm")
        confidence_at = names.index("match_confidence") if "match_confidence" in names else names.index("confidence") if "confidence" in names else None
        path = os.path.join(paths.STAGE, *table["file"].split("/"))
        reached, strong = set(), set()
        outside = 0
        for _, row in read_table(path):
            norm = row[at]
            if not norm:
                continue
            if norm not in index:
                outside += 1
                continue
            if name == "companies/identity" and confidence_at is not None and not (row[confidence_at] and float(row[confidence_at]) > 0):
                continue
            reached.add(norm)
            if confidence_at is not None and row[confidence_at] and float(row[confidence_at]) >= 0.9:
                strong.add(norm)
        if outside:
            report.error(name, f"{outside} rows name a company that is not in the index")
        entry = {"companies": len(reached), "share_of_index": round(len(reached) / max(1, len(index)), 4), "share_of_search_weight": weight_share(companies, reached),
                 "of_top_100": top_reach(companies, reached, 100), "of_top_500": top_reach(companies, reached, 500)}
        if confidence_at is not None:
            entry.update({"companies_at_0.9": len(strong), "share_of_index_at_0.9": round(len(strong) / max(1, len(index)), 4), "share_of_search_weight_at_0.9": weight_share(companies, strong),
                          "of_top_100_at_0.9": top_reach(companies, strong, 100), "of_top_500_at_0.9": top_reach(companies, strong, 500)})
        out[name] = entry
    return out


def role_coverage(tables, roles, report):
    table = tables.get("titles/role_map")
    if not table:
        report.error("titles/role_map", "table is missing")
        return {}
    path = os.path.join(paths.STAGE, *table["file"].split("/"))
    names = [c["name"] for c in table["columns"]]
    at = {n: names.index(n) for n in ("norm", "kind", "soc", "confidence", "method", "seniority", "family", "parent_norm", "title")}
    index = {r["norm"]: r for r in roles}
    alias_index = {}
    for role in roles:
        for alias in role["aliases"]:
            key = normalize(alias)
            if key and key not in index:
                alias_index.setdefault(key, set()).add(role["norm"])
    seen = {}
    alias_seen = {}
    methods = {}
    levels = {}
    for _, row in read_table(path):
        if row[at["kind"]] == "title":
            seen[row[at["norm"]]] = row
            methods[row[at["method"]]] = methods.get(row[at["method"]], 0) + 1
            levels[row[at["seniority"]]] = levels.get(row[at["seniority"]], 0) + 1
            if normalize(row[at["title"]]) != row[at["norm"]]:
                report.error("titles/role_map", f"norm of {row[at['title']]!r} is not the site normalization of its title")
        else:
            alias_seen.setdefault(row[at["norm"]], set()).add(row[at["parent_norm"]])
    missing = sorted(set(index) - set(seen))
    extra = sorted(set(seen) - set(index))
    if missing:
        report.error("titles/role_map", f"{len(missing)} role titles of the index have no row, for example {missing[:3]}; run roles_map.py")
    if extra:
        report.error("titles/role_map", f"{len(extra)} rows are not role titles of the index, for example {extra[:3]}; run roles_map.py")
    missing_alias = sorted(key for key, owners in alias_index.items() if alias_seen.get(key, set()) != owners)
    if missing_alias:
        report.error("titles/role_map", f"{len(missing_alias)} aliases of the index differ from the staged rows, for example {missing_alias[:3]}; run roles_map.py")
    unresolved = [row[at["title"]] for row in seen.values() if not row[at["soc"]]]
    bands = {"0.9+": [0, 0], "0.7-0.9": [0, 0], "0.5-0.7": [0, 0], "under 0.5": [0, 0], "unresolved": [0, 0]}
    total_weight = sum(r["weight"] for r in roles) or 1
    for norm, row in seen.items():
        weight = index[norm]["weight"] if norm in index else 0
        if not row[at["soc"]]:
            band = "unresolved"
        else:
            c = float(row[at["confidence"]])
            band = "0.9+" if c >= 0.9 else "0.7-0.9" if c >= 0.7 else "0.5-0.7" if c >= 0.5 else "under 0.5"
        bands[band][0] += 1
        bands[band][1] += weight
    top = sorted(roles, key=lambda r: (-r["weight"], r["name"]))
    def top_at(count, floor):
        return sum(1 for r in top[:count] if r["norm"] in seen and seen[r["norm"]][at["soc"]] and float(seen[r["norm"]][at["confidence"]]) >= floor)
    report.ok()
    return {
        "role_titles": len(index), "rows": len(seen), "aliases": len(alias_seen), "unresolved": unresolved,
        "confidence_bands": {band: {"titles": count, "share_of_titles": round(count / max(1, len(seen)), 4), "share_of_search_weight": round(weight / total_weight, 4)} for band, (count, weight) in bands.items()},
        "top_100_at_0.7": top_at(100, 0.7), "top_100_at_0.9": top_at(100, 0.9), "top_500_at_0.7": top_at(500, 0.7), "top_500_at_0.5": top_at(500, 0.5),
        "methods": methods, "seniority": levels,
    }


def main():
    report = Report()
    if not os.path.exists(MANIFEST):
        print("FAIL: MANIFEST.json is missing; run build_manifest.py")
        return 1
    with open(MANIFEST, "r", encoding="utf-8") as handle:
        manifest = json.load(handle)
    tables = manifest["tables"]
    declared = {t["file"] for t in tables.values()}
    present = staged_files()
    for file in sorted(present - declared):
        report.error("files", f"{file} is staged and has no manifest entry")
    for file in sorted(declared - present):
        report.error("files", f"{file} is in the manifest and is not staged")
    socs = set(soc.detailed())
    states = set(geo.usps_to_fips())
    wanted = {}
    for child, column, parent, parent_column, _ in REFERENCES:
        wanted.setdefault(child, set()).add(column)
        wanted.setdefault(parent, set()).add(parent_column)
    values = {}
    total_rows = 0
    for name, table in sorted(tables.items()):
        path = os.path.join(paths.STAGE, *table["file"].split("/"))
        if not os.path.exists(path):
            continue
        for field in ("file", "format", "key", "columns", "source", "source_date", "rows", "bytes", "coverage"):
            if field not in table:
                report.error(name, f"manifest entry lacks {field}")
        for column in table["columns"]:
            if column.get("type") not in manifest["types"]:
                report.error(name, f"column {column.get('name')} has no known type")
        if not table.get("source_date"):
            report.error(name, "manifest entry has no source date")
        if table["format"] == "csv":
            values[name] = check_csv(name, table, report, socs, states, wanted.get(name, set()))
            total_rows += table["rows"]
        else:
            check_other(name, table, report)
    for child, column, parent, parent_column, tolerance in REFERENCES:
        if child not in values or parent not in values:
            if child in tables and parent not in tables:
                report.error(child, f"refers to {parent}, which is not staged")
            continue
        loose = values[child][column] - values[parent][parent_column]
        if len(loose) > tolerance * max(1, len(values[child][column])):
            report.error(child, f"{len(loose)} values of {column} have no row in {parent}.{parent_column}, for example {sorted(loose)[:3]}")
        elif loose:
            report.warn(child, f"{len(loose)} values of {column} have no row in {parent}.{parent_column} (within the tolerance set for this pair), for example {sorted(loose)[:3]}")
        else:
            report.ok()
    companies = site.companies()
    roles = site.roles()
    identity = values.get("companies/identity", {}).get("norm", set())
    index = {c["norm"] for c in companies}
    if identity != index:
        report.error("companies/identity", f"{len(index - identity)} companies of the index have no row and {len(identity - index)} rows are not in the index; run companies_identity.py")
    else:
        report.ok()
    roles_report = role_coverage(tables, roles, report)
    companies_report = company_coverage(tables, companies, report)
    vectors = check_vectors(report)
    contact = check_contact(report)
    summary = {
        "checked_at": manifest.get("generated_at"), "tables": len(tables), "csv_rows": total_rows, "bytes": sum(t["bytes"] for t in tables.values()),
        "errors": report.errors, "warnings": report.warnings, "checks_passed": report.passed,
        "roles": roles_report, "companies": companies_report, "resolver_vectors": vectors, "declared_contact": contact,
    }
    with open(REPORT + ".tmp", "w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    os.replace(REPORT + ".tmp", REPORT)
    print(f"{len(tables)} tables, {total_rows:,d} CSV rows, {summary['bytes'] / 1e6:.1f} MB")
    if roles_report:
        print(f"roles: {roles_report['rows']} of {roles_report['role_titles']} titles mapped, {len(roles_report['unresolved'])} unresolved, {roles_report['aliases']} aliases")
        for band, entry in roles_report["confidence_bands"].items():
            print(f"  confidence {band:<10} {entry['titles']:>5} titles  {entry['share_of_titles'] * 100:5.1f}% of titles  {entry['share_of_search_weight'] * 100:5.1f}% of search weight")
        print(f"  top 100 titles at 0.7 or better: {roles_report['top_100_at_0.7']}; top 500 at 0.7: {roles_report['top_500_at_0.7']}; top 500 at 0.5: {roles_report['top_500_at_0.5']}")
    print(f"companies ({len(companies)} in the index):")
    for name, entry in companies_report.items():
        line = f"  {name:<34} {entry['companies']:>5} companies  {entry['share_of_search_weight'] * 100:5.1f}% of search weight  top 100: {entry['of_top_100']:>3}  top 500: {entry['of_top_500']:>3}"
        if "companies_at_0.9" in entry:
            line += f"  | at 0.9+: {entry['companies_at_0.9']:>5}  top 100: {entry['of_top_100_at_0.9']:>3}  top 500: {entry['of_top_500_at_0.9']:>3}"
        print(line)
    if vectors:
        print(f"resolver vectors: {vectors['vectors']} checked, {vectors['mismatches']} mismatches")
    for warning in report.warnings:
        print("warning: " + warning)
    for error in report.errors[:80]:
        print("ERROR: " + error)
    if report.errors:
        print(f"FAIL: {len(report.errors)} errors")
        return 1
    print(f"OK: {report.passed} checks passed, {len(report.warnings)} warnings")
    return 0


if __name__ == "__main__":
    sys.exit(main())
