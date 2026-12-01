#!/usr/bin/env python3
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import companies_lca
import oflc_build
import titles_lib
from lib import company, geo, net, paths, soc, stage

SELF = "scripts/ingest/ent/companies_pay.py"
WINDOW = ("2024", "2025", "2026")
WINDOW_LABEL = "FY2024-FY2026"
YEARS = ("2021", "2022", "2023", "2024", "2025", "2026")
MIN_CELL = 5
MIN_CONFIDENCE = 0.9
OCC = os.path.join(paths.ROOT, "data", "engine", "stage", "occ")
SOURCE = "DOL OFLC LCA disclosure data FY2021-FY2026 (H-1B, H-1B1, E-3 labor condition applications)"
URL = "https://www.dol.gov/agencies/eta/foreign-labor/performance"
LICENSE = "U.S. government work, public domain"


def note(message):
    sys.stderr.write(message + "\n")
    sys.stderr.flush()


def quantile(values, q):
    if not values:
        return None
    position = (len(values) - 1) * q
    low = int(position)
    high = min(low + 1, len(values) - 1)
    return values[low] + (values[high] - values[low]) * (position - low)


def oews_medians():
    states, metros = {}, {}
    mapping = {}
    path = os.path.join(OCC, "soc_oews.csv")
    if not os.path.exists(path):
        return states, metros, ""
    with open(path, "r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            mapping.setdefault(row["oews_code"], []).append(row["soc"])
    for name, target, key in (("oews_state.csv", states, "state"), ("oews_metro.csv", metros, "area"), ("oews_national.csv", states, None)):
        file = os.path.join(OCC, name)
        if not os.path.exists(file):
            continue
        with open(file, "r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                if not row.get("a_median") or row["occ_code"] not in mapping:
                    continue
                place = "US" if key is None else row[key] if key == "state" else row[key].lstrip("0").zfill(5)
                for code in mapping[row["occ_code"]]:
                    target[(place, code)] = float(row["a_median"])
    return states, metros, "OEWS May 2025"


def matched_entities():
    out = {}
    path = os.path.join(paths.STAGE, "companies", "lca_entities.csv")
    with open(path, "r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            confidence = float(row["match_confidence"])
            if confidence >= MIN_CONFIDENCE:
                current = out.get(row["entity_id"])
                if current is None or confidence > current[1]:
                    out[row["entity_id"]] = (row["norm"], confidence)
    return out


class Cell:
    __slots__ = ("wages", "prevailing", "ratios", "levels", "positions", "titles", "seniority", "employers")

    def __init__(self):
        self.wages = []
        self.prevailing = []
        self.ratios = []
        self.levels = [0, 0, 0, 0]
        self.positions = 0
        self.titles = {}
        self.seniority = {}
        self.employers = set()


def summarize(cell, with_titles=True):
    wages = sorted(cell.wages)
    prevailing = sorted(cell.prevailing)
    ratios = sorted(cell.ratios)
    leveled = sum(cell.levels)
    out = {
        "filings": len(wages), "positions": cell.positions,
        "wage_p25": quantile(wages, 0.25), "wage_median": quantile(wages, 0.5), "wage_p75": quantile(wages, 0.75),
        "pw_median": quantile(prevailing, 0.5), "premium": (quantile(ratios, 0.5) - 1) * 100 if ratios else None,
        "levels": [round(100.0 * n / leveled, 1) if leveled else None for n in cell.levels],
        "mean_level": round(sum((i + 1) * n for i, n in enumerate(cell.levels)) / leveled, 3) if leveled else None,
    }
    if with_titles:
        out["titles"] = "|".join(title for title, _ in sorted(cell.titles.items(), key=lambda kv: (-kv[1], kv[0]))[:3])
        total = sum(cell.seniority.values()) or 1
        out["junior_share"] = round((cell.seniority.get("intern", 0) + cell.seniority.get("entry", 0)) / total, 4)
        out["senior_share"] = round((cell.seniority.get("senior", 0) + cell.seniority.get("lead", 0) + cell.seniority.get("executive", 0)) / total, 4)
    return out


def main():
    entities = matched_entities()
    index = companies_lca.name_index()
    spec = titles_lib.load_staged().spec
    detailed = soc.detailed()
    state_names = geo.state_names()
    key_cache, level_cache = {}, {}
    company_cells, market_cells = {}, {}
    trend, market_trend, level_wages = {}, {}, {}
    company_filings = {}
    rows_seen = 0
    for position, row in oflc_build.filings(kinds=("LCA",)):
        if not row[position["status"]].startswith("Certified"):
            continue
        code = row[position["soc"]]
        year = row[position["fiscal_year"]]
        if code not in detailed or year not in YEARS:
            continue
        rows_seen += 1
        wage = row[position["wage_annual"]]
        wage = float(wage) if wage else None
        if wage is not None and not 20000 <= wage <= 2000000:
            wage = None
        prevailing = row[position["pw_annual"]]
        prevailing = float(prevailing) if prevailing else None
        level = row[position["pw_level"]]
        level = int(level) if level in ("1", "2", "3", "4") else 0
        state = row[position["worksite_state"]]
        cbsa = row[position["cbsa"]]
        try:
            positions = max(1, min(int(float(row[position["positions"]] or 1)), 500))
        except ValueError:
            positions = 1
        raw = row[position["employer"]]
        key = key_cache.get(raw)
        if key is None:
            key = company.strict_key(raw)
            key_cache[raw] = key
        entity = companies_lca.entity_id(row[position["fein"]], key, index)
        slot = market_trend.setdefault(code, {})
        slot[year] = slot.get(year, 0) + 1
        match = entities.get(entity)
        if match:
            norm = match[0]
            for soc_key in (code, "all"):
                bucket = trend.setdefault((norm, soc_key), {})
                item = bucket.setdefault(year, [0, 0, 0, []])
                item[0] += 1
                item[1] += positions
                try:
                    item[2] += int(float(row[position["new_employment"]] or 0))
                except ValueError:
                    pass
                if wage and soc_key != "all":
                    item[3].append(wage)
            company_filings[norm] = company_filings.get(norm, 0) + 1
        if year not in WINDOW or wage is None:
            continue
        title = row[position["title"]]
        seniority = level_cache.get(title)
        if seniority is None:
            seniority = spec.parse(title)["level"]
            level_cache[title] = seniority
        places = [("us", "US")]
        if state in state_names:
            places.append(("state", state))
        if cbsa:
            places.append(("cbsa", cbsa))
        ratio = wage / prevailing if prevailing and prevailing > 0 and 0.4 <= wage / prevailing <= 6 else None
        for place in places:
            cell = market_cells.get((code,) + place)
            if cell is None:
                cell = Cell()
                market_cells[(code,) + place] = cell
            cell.wages.append(wage)
            cell.positions += positions
            cell.employers.add(entity)
            if prevailing:
                cell.prevailing.append(prevailing)
            if ratio:
                cell.ratios.append(ratio)
            if level:
                cell.levels[level - 1] += 1
                level_wages.setdefault((code,) + place + (level,), []).append(wage)
            if match:
                target = company_cells.get((match[0], code) + place)
                if target is None:
                    target = Cell()
                    company_cells[(match[0], code) + place] = target
                target.wages.append(wage)
                target.positions += positions
                if prevailing:
                    target.prevailing.append(prevailing)
                if ratio:
                    target.ratios.append(ratio)
                if level:
                    target.levels[level - 1] += 1
                target.titles[title.strip().title()[:60]] = target.titles.get(title.strip().title()[:60], 0) + 1
                target.seniority[seniority] = target.seniority.get(seniority, 0) + 1
    note(f"pay: {rows_seen:,d} certified filings, {len(company_cells):,d} company cells, {len(market_cells):,d} market cells")
    oews_state, oews_metro, oews_label = oews_medians()
    confidence_of = {}
    for entity, (norm, confidence) in entities.items():
        confidence_of[norm] = min(confidence_of.get(norm, 1.0), confidence)

    market_summary = {}
    market_rows = []
    for (code, geo_type, place), cell in sorted(market_cells.items()):
        if len(cell.wages) < MIN_CELL:
            continue
        summary = summarize(cell, with_titles=False)
        market_summary[(code, geo_type, place)] = summary
        by_level = []
        for level in (1, 2, 3, 4):
            wages = sorted(level_wages.get((code, geo_type, place, level), []))
            by_level.append(round(quantile(wages, 0.5)) if len(wages) >= 3 else None)
        oews = oews_metro.get((place, code)) if geo_type == "cbsa" else oews_state.get((place, code))
        market_rows.append([code, geo_type, place, WINDOW_LABEL, summary["filings"], len(cell.employers), round(summary["wage_p25"]), round(summary["wage_median"]), round(summary["wage_p75"]),
                            round(summary["pw_median"]) if summary["pw_median"] else None, round(summary["premium"], 2) if summary["premium"] is not None else None] + summary["levels"] + [summary["mean_level"]] + by_level +
                           [round(oews) if oews else None, round((summary["wage_median"] / oews - 1) * 100, 2) if oews else None])
    market_header = ["soc", "geo_type", "geo", "window", "filings", "employers", "wage_p25", "wage_median", "wage_p75", "prevailing_wage_median", "premium_vs_prevailing_pct",
                     "level_1_pct", "level_2_pct", "level_3_pct", "level_4_pct", "mean_wage_level", "wage_median_level_1", "wage_median_level_2", "wage_median_level_3", "wage_median_level_4", "oews_median", "premium_vs_oews_pct"]
    count = stage.write_csv("market/lca_soc_area.csv", market_header, market_rows)
    usd = "USD per year"
    level_note = "share of filings at DOL prevailing wage level"
    stage.register(
        "market/lca_soc_area", "market/lca_soc_area.csv", ["soc", "geo_type", "geo"],
        stage.columns(
            ("soc", "string", "", "SOC 2018 detailed occupation"), ("geo_type", "string", "", "us, state or cbsa"), ("geo", "string", "", "US, USPS state code or CBSA code of the worksite"),
            ("window", "string", "", "fiscal years pooled"), ("filings", "int", "filings", "certified filings with a usable wage"), ("employers", "int", "employers", "distinct filing employers"),
            ("wage_p25", "int", usd, "25th percentile of the offered wage (lower bound of the offered range, annualized)"), ("wage_median", "int", usd, "median offered wage"), ("wage_p75", "int", usd, "75th percentile"),
            ("prevailing_wage_median", "int", usd, "median prevailing wage stated on the filings: the DOL wage for that occupation, area and level"),
            ("premium_vs_prevailing_pct", "float", "percent", "median over filings of offered wage divided by prevailing wage, minus one"),
            ("level_1_pct", "float", "percent", level_note + " I (entry)"), ("level_2_pct", "float", "percent", level_note + " II (qualified)"),
            ("level_3_pct", "float", "percent", level_note + " III (experienced)"), ("level_4_pct", "float", "percent", level_note + " IV (fully competent)"),
            ("mean_wage_level", "float", "1-4", "mean wage level"),
            ("wage_median_level_1", "int", usd, "median offered wage of level I filings; empty under three filings"), ("wage_median_level_2", "int", usd, "level II"),
            ("wage_median_level_3", "int", usd, "level III"), ("wage_median_level_4", "int", usd, "level IV"),
            ("oews_median", "int", usd, "OEWS median annual wage for the occupation in the same state or metro, or the nation for geo US, from data/engine/stage/occ; empty where OEWS publishes none"),
            ("premium_vs_oews_pct", "float", "percent", "wage_median over oews_median, minus one"),
        ),
        SOURCE, URL, "FY2026 Q4", count, license_name=LICENSE, fetched_at=net.now_iso(), built_by=SELF,
        coverage={"cells": count, "soc": len({r[0] for r in market_rows}), "states": len({r[2] for r in market_rows if r[1] == "state"}), "cbsas": len({r[2] for r in market_rows if r[1] == "cbsa"}), "min_filings": MIN_CELL, "oews": oews_label},
        notes="What employers of visa workers offer, by position and place, across all employers: the benchmark a company's own pay is set against. The four wage levels are a seniority ladder for one occupation in one place. Visa filings over-represent computing, engineering, finance and medicine and say little about trades and service work.",
    )

    pay_rows = []
    for (norm, code, geo_type, place), cell in sorted(company_cells.items()):
        minimum = MIN_CELL if geo_type != "cbsa" else MIN_CELL
        if len(cell.wages) < minimum:
            continue
        summary = summarize(cell)
        market = market_summary.get((code, geo_type, place))
        oews = oews_metro.get((place, code)) if geo_type == "cbsa" else oews_state.get((place, code))
        pay_rows.append([norm, code, detailed[code], geo_type, place, WINDOW_LABEL, summary["filings"], summary["positions"], round(summary["wage_p25"]), round(summary["wage_median"]), round(summary["wage_p75"]),
                         round(summary["pw_median"]) if summary["pw_median"] else None, round(summary["premium"], 2) if summary["premium"] is not None else None,
                         round(market["wage_median"]) if market else None, round((summary["wage_median"] / market["wage_median"] - 1) * 100, 2) if market else None,
                         round(oews) if oews else None, round((summary["wage_median"] / oews - 1) * 100, 2) if oews else None] + summary["levels"] + [summary["mean_level"], summary["junior_share"], summary["senior_share"], summary["titles"], confidence_of.get(norm)])
    pay_header = ["norm", "soc", "soc_title", "geo_type", "geo", "window", "filings", "positions", "wage_p25", "wage_median", "wage_p75", "prevailing_wage_median", "premium_vs_prevailing_pct",
                  "market_wage_median", "premium_vs_market_pct", "oews_median", "premium_vs_oews_pct", "level_1_pct", "level_2_pct", "level_3_pct", "level_4_pct", "mean_wage_level", "junior_title_share", "senior_title_share", "top_titles", "match_confidence"]
    count = stage.write_csv("companies/lca_pay.csv", pay_header, pay_rows)
    stage.register(
        "companies/lca_pay", "companies/lca_pay.csv", ["norm", "soc", "geo_type", "geo"],
        stage.columns(
            ("norm", "string", "", "normalized company name"), ("soc", "string", "", "SOC 2018 detailed occupation as filed"), ("soc_title", "string", "", ""),
            ("geo_type", "string", "", "us, state or cbsa"), ("geo", "string", "", "US, USPS state code or CBSA code of the worksite"), ("window", "string", "", "fiscal years pooled"),
            ("filings", "int", "filings", "the company's certified filings for the occupation and place with a usable wage"), ("positions", "int", "positions", "worker positions on those filings"),
            ("wage_p25", "int", usd, "25th percentile of the offered wage"), ("wage_median", "int", usd, "median offered wage"), ("wage_p75", "int", usd, "75th percentile"),
            ("prevailing_wage_median", "int", usd, "median prevailing wage on the filings: the DOL wage for the occupation, area and level, derived from OEWS"),
            ("premium_vs_prevailing_pct", "float", "percent", "the company's wage premium for the position against the local level-matched OEWS wage: median of offered over prevailing, minus one"),
            ("market_wage_median", "int", usd, "median offered wage of all employers for the same occupation and place (market/lca_soc_area)"),
            ("premium_vs_market_pct", "float", "percent", "company median over that market median, minus one"),
            ("oews_median", "int", usd, "OEWS median for the occupation in the state, the metro, or the nation for geo US"), ("premium_vs_oews_pct", "float", "percent", "company median over the OEWS median, minus one; not level-matched"),
            ("level_1_pct", "float", "percent", level_note + " I"), ("level_2_pct", "float", "percent", "level II"), ("level_3_pct", "float", "percent", "level III"), ("level_4_pct", "float", "percent", "level IV"),
            ("mean_wage_level", "float", "1-4", ""), ("junior_title_share", "float", "share 0-1", "filings whose title reads intern or entry"), ("senior_title_share", "float", "share 0-1", "filings whose title reads senior, lead or executive"),
            ("top_titles", "string", "", "the three most filed job titles, joined with |"), ("match_confidence", "float", "0-1", "lowest confidence among the employer entities pooled for the company (all at 0.9 or better)"),
        ),
        SOURCE, URL, "FY2026 Q4", count, license_name=LICENSE, fetched_at=net.now_iso(), built_by=SELF,
        coverage={"cells": count, "companies": len({r[0] for r in pay_rows}), "companies_us_level": len({r[0] for r in pay_rows if r[3] == "us"}), "soc": len({r[1] for r in pay_rows}), "min_filings": MIN_CELL},
        notes="What a company pays, for which positions, where. These are wages offered to visa workers, which by law must meet the prevailing wage, so the premium is a floor on what the company pays for the position; the offered figure is the bottom of the stated range. A company with no row files too few applications for the occupation, not necessarily none.",
    )

    trend_rows = []
    for (norm, code), by_year in sorted(trend.items()):
        total = sum(item[0] for item in by_year.values())
        if total < 10:
            continue
        for year in YEARS:
            item = by_year.get(year)
            wages = sorted(item[3]) if item else []
            trend_rows.append([norm, code, detailed.get(code, "all occupations"), int(year), item[0] if item else 0, item[1] if item else 0, item[2] if item else 0, round(quantile(wages, 0.5)) if len(wages) >= 3 else None])
    count = stage.write_csv("companies/lca_trend.csv", ["norm", "soc", "soc_title", "fiscal_year", "filings", "positions", "new_employment_positions", "wage_median"], trend_rows)
    stage.register(
        "companies/lca_trend", "companies/lca_trend.csv", ["norm", "soc", "fiscal_year"],
        stage.columns(
            ("norm", "string", "", "normalized company name"), ("soc", "string", "", "SOC 2018 detailed occupation, or 'all' for every occupation together"), ("soc_title", "string", "", ""),
            ("fiscal_year", "int", "", "federal fiscal year of the decision (October to September)"), ("filings", "int", "filings", "certified filings; 0 for a year with none"),
            ("positions", "int", "positions", "worker positions on those filings"), ("new_employment_positions", "int", "positions", "positions filed as new employment rather than extensions or amendments"),
            ("wage_median", "int", usd, "median offered wage; empty under three filings and for soc = all"),
        ),
        SOURCE, URL, "FY2026 Q4", count, license_name=LICENSE, fetched_at=net.now_iso(), built_by=SELF,
        coverage={"series": len({(r[0], r[1]) for r in trend_rows}), "companies": len({r[0] for r in trend_rows}), "years": [int(y) for y in YEARS]},
        notes="How a company's filings by occupation move year to year. Filings before July 2022 used the 2010 occupation codes and were moved to 2018 codes with the O*NET crosswalk, by job title where a code split; a jump between FY2022 and FY2023 for a single occupation can be that recoding, so read the 'all' series first. A filing is a request to employ, renew or move a visa worker: not a hire and not a headcount.",
    )

    soc_trend_rows = []
    for code, by_year in sorted(market_trend.items()):
        soc_trend_rows.append([code, detailed[code]] + [by_year.get(year, 0) for year in YEARS])
    count = stage.write_csv("market/lca_soc_trend.csv", ["soc", "soc_title"] + [f"filings_fy{year}" for year in YEARS], soc_trend_rows)
    stage.register(
        "market/lca_soc_trend", "market/lca_soc_trend.csv", ["soc"],
        stage.columns(*([("soc", "string", "", "SOC 2018 detailed occupation"), ("soc_title", "string", "", "")] + [(f"filings_fy{year}", "int", "filings", f"certified LCA filings, all employers, fiscal year {year}") for year in YEARS])),
        SOURCE, URL, "FY2026 Q4", count, license_name=LICENSE, fetched_at=net.now_iso(), built_by=SELF,
        coverage={"soc": count},
        notes="Demand for visa workers by occupation and year across all employers. The same recoding caveat as companies/lca_trend applies to FY2021 and FY2022.",
    )
    note(f"pay: {len(pay_rows):,d} company pay rows for {len({r[0] for r in pay_rows}):,d} companies; {len(market_rows):,d} market rows; {len(trend_rows):,d} trend rows")


if __name__ == "__main__":
    main()
