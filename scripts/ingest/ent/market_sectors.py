#!/usr/bin/env python3
import csv
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import net, paths, stage, xlsx

HERE = os.path.dirname(os.path.abspath(__file__))
SELF = "scripts/ingest/ent/market_sectors.py"
NAICS_URL = "https://www.census.gov/naics/2022NAICS/2-6%20digit_2022_Codes.xlsx"
CONCORDANCE_URL = "https://www.census.gov/naics/concordances/2017_to_2022_NAICS.xlsx"
SITE_SECTORS = ["tech", "ai", "finance", "consulting", "healthcare", "consumer", "industrial", "media", "transport", "public"]


def naics_titles():
    directory = paths.source_dir("census_naics")
    path = net.fetch(NAICS_URL, os.path.join(directory, "naics_2022_codes.xlsx"), max_age_days=300)
    out = {}
    for row in xlsx.rows(path):
        cells = [str(c).strip() if c is not None else "" for c in row] + ["", "", ""]
        code = cells[1]
        if re.fullmatch(r"\d{2,6}(-\d{2})?", code) and cells[2]:
            title = re.sub(r"T$", "", cells[2]).strip()
            if "-" in code:
                low, high = int(code[:2]), int(code[3:5])
                for value in range(low, high + 1):
                    out[str(value)] = title
            else:
                out[code] = title
    return out, path


def concordance():
    directory = paths.source_dir("census_naics")
    path = net.fetch(CONCORDANCE_URL, os.path.join(directory, "naics_2017_to_2022.xlsx"), max_age_days=300)
    out = {}
    for row in xlsx.rows(path):
        cells = [str(c).strip() if c is not None else "" for c in row] + ["", "", "", ""]
        if re.fullmatch(r"\d{6}", cells[0]) and re.fullmatch(r"\d{6}", cells[2]):
            out.setdefault(cells[0], [])
            if cells[2] not in out[cells[0]]:
                out[cells[0]].append(cells[2])
    return out


def resolver(rules):
    ordered = sorted(rules, key=lambda rule: -len(rule["naics"]))

    def lookup(code):
        for rule in ordered:
            if code.startswith(rule["naics"]):
                return rule
        return None

    return lookup


def main():
    with open(os.path.join(HERE, "config", "sector_map.json"), "r", encoding="utf-8") as handle:
        config = json.load(handle)
    titles, naics_file = naics_titles()
    old_to_new = concordance()
    lookup = resolver(config["naics_rules"])
    sector_of = {}
    for sector in SITE_SECTORS:
        for prefix, weight in config["sectors"][sector]["naics"]:
            sector_of.setdefault(prefix, []).append(sector)

    rows = []
    for code in sorted(titles):
        rule = lookup(code)
        rows.append([code, titles[code], 2022, rule["btos"] if rule else "", rule["jolts"] if rule else "", rule["qcew"] if rule else "", rule["challenger"] if rule else "", rule["naics"] if rule else ""])
    known = set(titles)
    for old in sorted(old_to_new):
        if old in known:
            continue
        targets = old_to_new[old]
        rule = lookup(targets[0])
        rows.append([old, titles.get(targets[0], ""), 2017, rule["btos"] if rule else "", rule["jolts"] if rule else "", rule["qcew"] if rule else "", rule["challenger"] if rule else "", rule["naics"] if rule else ""])
    listed = {row[0] for row in rows}
    for old in sorted(old_to_new):
        for width in (5, 4, 3):
            prefix = old[:width]
            if prefix in listed:
                continue
            listed.add(prefix)
            targets = old_to_new[old]
            rule = lookup(targets[0])
            rows.append([prefix, titles.get(targets[0][:width], titles.get(targets[0], "")), 2017, rule["btos"] if rule else "", rule["jolts"] if rule else "", rule["qcew"] if rule else "", rule["challenger"] if rule else "", rule["naics"] if rule else ""])
    rows.sort(key=lambda r: r[0])
    count = stage.write_csv("market/naics_map.csv", ["naics", "naics_title", "naics_vintage", "btos_sector", "jolts_industry", "qcew_naics", "challenger_industry", "rule_prefix"], rows)
    meta = stage.source_meta(naics_file)
    stage.register(
        "market/naics_map", "market/naics_map.csv", ["naics"],
        stage.columns(
            ("naics", "string", "", "NAICS code, two to six digits: every 2022 code, plus the 2017 codes of three to six digits that no longer exist"),
            ("naics_title", "string", "", "2022 NAICS title; for a retired 2017 code, the title of its first 2022 successor (for a retired group, of the first successor of its first member)"),
            ("naics_vintage", "int", "", "2022, or 2017 for retired codes carried so that older filings still resolve"),
            ("btos_sector", "string", "", "geo of market/btos_ai rows with geo_type sector; empty for public administration, which BTOS does not survey"),
            ("jolts_industry", "string", "", "jolts_industry of market/jolts_industry_latest; empty for agriculture"),
            ("qcew_naics", "string", "", "naics of market/qcew_industry_area closest to this code"),
            ("challenger_industry", "string", "", "challenger_industry of market/challenger_industry_monthly closest to this code"),
            ("rule_prefix", "string", "", "the NAICS prefix rule that matched"),
        ),
        "U.S. Census Bureau NAICS 2022 code list and 2017-2022 concordance, with a curated crosswalk (scripts/ingest/ent/config/sector_map.json)", NAICS_URL, "2022", count,
        license_name="U.S. government work, public domain; crosswalk is a project file", fetched_at=meta["fetched_at"], built_by=SELF,
        coverage={"codes": count, "with_btos": sum(1 for r in rows if r[3]), "with_jolts": sum(1 for r in rows if r[4]), "with_challenger": sum(1 for r in rows if r[6])},
        notes="Use a company's own NAICS (companies/identity.naics) with this table before falling back to the sector default in market/sector_map. The Challenger column is the weakest link: Challenger assigns whole companies to one of 30 industries by its own judgement.",
    )

    sector_rows = []
    for sector in SITE_SECTORS:
        spec = config["sectors"][sector]
        for position, (prefix, weight) in enumerate(spec["naics"]):
            rule = lookup(prefix)
            sector_rows.append([sector, spec["label"], prefix, titles.get(prefix, ""), weight, position == 0, rule["btos"] if rule else "", rule["jolts"] if rule else "", rule["qcew"] if rule else "", spec["challenger"]])
    count = stage.write_csv("market/sector_map.csv", ["sector", "sector_label", "naics", "naics_title", "weight", "is_primary", "btos_sector", "jolts_industry", "qcew_naics", "challenger_industries"], sector_rows)
    stage.register(
        "market/sector_map", "market/sector_map.csv", ["sector", "naics"],
        stage.columns(
            ("sector", "string", "", "one of the site's ten company sectors (CONTRACT section 2)"),
            ("sector_label", "string", "", "what the sector holds in the company index"),
            ("naics", "string", "", "a NAICS 2022 prefix that makes up the sector"),
            ("naics_title", "string", "", ""),
            ("weight", "float", "share, sums to 1 within a sector", "share of the sector's default mix given to this NAICS"),
            ("is_primary", "bool", "", "1 for the sector's leading NAICS"),
            ("btos_sector", "string", "", "BTOS sector for this NAICS"),
            ("jolts_industry", "string", "", "JOLTS industry for this NAICS"),
            ("qcew_naics", "string", "", "QCEW industry for this NAICS"),
            ("challenger_industries", "json", "", "Challenger industries that belong to the whole sector"),
        ),
        "curated crosswalk, scripts/ingest/ent/config/sector_map.json", NAICS_URL, "2022", count, license_name="project file", built_by=SELF,
        coverage={"sectors": len(SITE_SECTORS), "rows": count},
        notes="The default industry mix of a sector, for companies with no NAICS of their own. Weights are judgement about what the company index holds in each sector, not measured employment shares. market/sector_signals carries the blended figures and market/industry_signals the same figures by NAICS code.",
    )
    sys.stderr.write(f"sectors: {len(rows)} NAICS codes mapped, {len(sector_rows)} sector rows\n")


if __name__ == "__main__":
    main()
