#!/usr/bin/env python3
import csv
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import oflc_build
from lib import geo, net, paths, stage
from lib.norm import normalize

SELF = "scripts/ingest/ent/place_build.py"
HERE = os.path.dirname(os.path.abspath(__file__))
MIN_CITY_POPULATION = 2500


def note(message):
    sys.stderr.write(message + "\n")
    sys.stderr.flush()


def table(relative):
    path = os.path.join(paths.STAGE, *relative.split("/"))
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def number(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def shift_month(month, delta):
    index = int(month[:4]) * 12 + int(month[5:7]) - 1 + delta
    return f"{index // 12}-{index % 12 + 1:02d}"


def lca_places():
    cache = os.path.join(paths.SOURCES, "dol_oflc", "place_counts.json")
    filings_file = os.path.join(paths.SOURCES, "dol_oflc", "filings.tsv.gz")
    if os.path.exists(cache) and os.path.getmtime(cache) >= os.path.getmtime(filings_file):
        with open(cache, "r", encoding="utf-8") as handle:
            return json.load(handle)
    states, metros, cities = {}, {}, {}
    for position, row in oflc_build.filings(kinds=("LCA",)):
        year = row[position["fiscal_year"]]
        if year not in ("2025", "2026") or not row[position["status"]].startswith("Certified"):
            continue
        state = row[position["worksite_state"]]
        cbsa = row[position["cbsa"]]
        if state:
            slot = states.setdefault(state, {"2025": 0, "2026": 0})
            slot[year] += 1
        if cbsa:
            slot = metros.setdefault(cbsa, {"2025": 0, "2026": 0})
            slot[year] += 1
        city = normalize(row[position["worksite_city"]])
        county = row[position["county_fips"]]
        if city and state and county:
            slot = cities.setdefault(city + "|" + state, {})
            slot[county] = slot.get(county, 0) + 1
    out = {"states": states, "metros": metros, "cities": {key: max(value, key=lambda c: (value[c], c)) for key, value in cities.items()}, "city_filings": {key: sum(value.values()) for key, value in cities.items()}}
    with open(cache, "w", encoding="utf-8") as handle:
        json.dump(out, handle)
    return out


PLACE_POPULATION = "https://www2.census.gov/programs-surveys/popest/datasets/2020-{year}/cities/totals/sub-est{year}.csv"
COUNTY_POPULATION = "https://www2.census.gov/programs-surveys/popest/datasets/2020-{year}/counties/totals/co-est{year}-alldata.csv"


def populations():
    directory = paths.source_dir("census_geo")
    places, counties, vintage = {}, {}, ""
    for year in (2025, 2024):
        try:
            place_file = net.fetch(PLACE_POPULATION.format(year=year), os.path.join(directory, f"sub-est{year}.csv"), max_age_days=200, tries=1)
            county_file = net.fetch(COUNTY_POPULATION.format(year=year), os.path.join(directory, f"co-est{year}-alldata.csv"), max_age_days=200, tries=1)
        except net.FetchError:
            continue
        column = f"POPESTIMATE{year}"
        with open(place_file, "r", encoding="latin-1", newline="") as handle:
            for row in csv.DictReader(handle):
                if row["SUMLEV"] == "162" and row[column].isdigit():
                    places[row["STATE"].zfill(2) + row["PLACE"].zfill(5)] = int(row[column])
        with open(county_file, "r", encoding="latin-1", newline="") as handle:
            for row in csv.DictReader(handle):
                if row["SUMLEV"] == "050" and row[column].isdigit():
                    counties[row["STATE"].zfill(2) + row["COUNTY"].zfill(3)] = int(row[column])
        vintage = str(year)
        break
    return places, counties, vintage


def build_states(lca):
    names = geo.state_names()
    fips = geo.usps_to_fips()
    rows = {code: {"state": code, "state_name": names[code], "fips": fips[code]} for code in names}

    laus = {}
    for row in table("place/laus_state_monthly.csv"):
        laus.setdefault(row["state"], {})[row["month"]] = number(row["unemployment_rate"])
    for code, series in laus.items():
        if code not in rows or not series:
            continue
        latest = max(series)
        base_month = next((m for m in (shift_month(latest, -12), shift_month(latest, -13), shift_month(latest, -11)) if series.get(m) is not None), "")
        rows[code].update({"unemployment_rate": series[latest], "unemployment_month": latest, "unemployment_rate_year_ago": series.get(base_month), "unemployment_year_ago_month": base_month,
                           "unemployment_change_pts": (series[latest] - series[base_month]) if base_month else None})

    jolts = {}
    for row in table("place/jolts_state_monthly.csv"):
        jolts.setdefault(row["state"], {})[row["month"]] = row
    for code, series in jolts.items():
        if code not in rows:
            continue
        latest = max(series)
        for field in ("openings_rate", "hires_rate", "layoffs_rate", "quits_rate"):
            window = [number(series[m][field]) for m in (latest, shift_month(latest, -1), shift_month(latest, -2)) if m in series]
            prior = [number(series[m][field]) for m in (shift_month(latest, -12), shift_month(latest, -13), shift_month(latest, -14)) if m in series]
            window = [v for v in window if v is not None]
            prior = [v for v in prior if v is not None]
            rows[code]["jolts_" + field + "_3m"] = sum(window) / len(window) if window else None
            rows[code]["jolts_" + field + "_3m_year_ago"] = sum(prior) / len(prior) if prior else None
        rows[code]["jolts_month"] = latest

    claims = {}
    for row in table("place/ui_claims_state_weekly.csv"):
        claims.setdefault(row["state"], []).append((row["week_ending"], int(row["initial_claims"]), int(row["continued_claims"]), number(row["insured_unemployment_rate"])))
    for code, series in claims.items():
        if code not in rows:
            continue
        series.sort()
        recent = series[-4:]
        year_ago = series[-56:-52]
        mean = lambda items, index: sum(i[index] for i in items) / len(items) if items else None
        now_initial, then_initial = mean(recent, 1), mean(year_ago, 1)
        rows[code].update({"ui_initial_claims_4wk": now_initial, "ui_initial_claims_yoy_pct": (now_initial / then_initial - 1) * 100 if now_initial and then_initial else None,
                           "ui_continued_claims_4wk": mean(recent, 2), "ui_insured_unemployment_rate": recent[-1][3], "ui_week": recent[-1][0]})

    for row in table("market/btos_ai_latest.csv"):
        if row["geo_type"] == "state" and row["geo"] in rows:
            rows[row["geo"]].update({"ai_use_pct": number(row["use_now_avg6_pct"]), "ai_use_se": number(row["use_now_avg6_se"]), "ai_use_next_6m_pct": number(row["use_next_6m_avg6_pct"]),
                                     "ai_use_change_pts": number(row["use_now_change_pts"]), "ai_use_ref_end": row["latest_ref_end"]})
    for row in table("place/indeed_place_latest.csv"):
        if row["geo_type"] == "state" and row["geo"] in rows:
            rows[row["geo"]].update({"postings_index": number(row["total_index"]), "postings_yoy_pct": number(row["total_yoy_pct"]), "postings_as_of": row["as_of"]})
    for row in table("market/qcew_industry_area.csv"):
        if row["area_type"] != "state" or row["area"] not in rows:
            continue
        target = rows[row["area"]]
        if row["naics"] == "10" and row["own"] == "0":
            target.update({"employment": number(row["employment"]), "employment_yoy_pct": number(row["employment_yoy_pct"]), "avg_weekly_wage": number(row["avg_weekly_wage"]), "wage_yoy_pct": number(row["wage_yoy_pct"]), "qcew_period": row["period"]})
        elif row["own"] == "5" and row["naics"] in ("51", "54", "5415", "52"):
            target["lq_" + row["naics"]] = number(row["employment_lq"])
            if row["naics"] == "5415":
                target["computer_systems_design_employment_yoy_pct"] = number(row["employment_yoy_pct"])
    warn = {}
    today = net.now_iso()[:7]
    for row in table("place/warn_state_monthly.csv"):
        warn.setdefault(row["state"], {})[row["month"]] = (int(row["notices"]), int(row["employees"] or 0))
    window = [shift_month(today, -k) for k in range(1, 13)]
    prior = [shift_month(today, -k) for k in range(13, 25)]
    for code, series in warn.items():
        if code not in rows:
            continue
        rows[code].update({"warn_notices_12m": sum(series.get(m, (0, 0))[0] for m in window), "warn_workers_12m": sum(series.get(m, (0, 0))[1] for m in window),
                           "warn_workers_prior_12m": sum(series.get(m, (0, 0))[1] for m in prior), "warn_window_end": window[0]})
        employment = rows[code].get("employment")
        if employment:
            rows[code]["warn_workers_12m_per_100k_jobs"] = rows[code]["warn_workers_12m"] / employment * 100000
    cuts = {}
    for row in table("place/challenger_state_monthly.csv"):
        cuts.setdefault(row["state"], {})[row["month"]] = (int(row["job_cuts"] or 0), number(row["job_cuts_ytd"]))
    for code, series in cuts.items():
        if code not in rows:
            continue
        latest = max(series)
        months = [shift_month(latest, -k) for k in range(12)]
        rows[code].update({"challenger_cuts_12m": sum(series.get(m, (0, None))[0] for m in months) if all(m in series for m in months) else None, "challenger_cuts_ytd": series[latest][1], "challenger_month": latest})
    for code, counts in lca["states"].items():
        if code in rows:
            rows[code].update({"lca_filings_fy2026": counts.get("2026", 0), "lca_filings_fy2025": counts.get("2025", 0)})
    header = ["state", "state_name", "fips", "unemployment_rate", "unemployment_rate_year_ago", "unemployment_change_pts", "unemployment_month", "unemployment_year_ago_month",
              "jolts_openings_rate_3m", "jolts_openings_rate_3m_year_ago", "jolts_hires_rate_3m", "jolts_hires_rate_3m_year_ago", "jolts_layoffs_rate_3m", "jolts_layoffs_rate_3m_year_ago", "jolts_quits_rate_3m", "jolts_quits_rate_3m_year_ago", "jolts_month",
              "ui_initial_claims_4wk", "ui_initial_claims_yoy_pct", "ui_continued_claims_4wk", "ui_insured_unemployment_rate", "ui_week",
              "ai_use_pct", "ai_use_se", "ai_use_next_6m_pct", "ai_use_change_pts", "ai_use_ref_end",
              "postings_index", "postings_yoy_pct", "postings_as_of",
              "employment", "employment_yoy_pct", "avg_weekly_wage", "wage_yoy_pct", "lq_51", "lq_52", "lq_54", "lq_5415", "computer_systems_design_employment_yoy_pct", "qcew_period",
              "warn_notices_12m", "warn_workers_12m", "warn_workers_prior_12m", "warn_workers_12m_per_100k_jobs", "warn_window_end",
              "challenger_cuts_12m", "challenger_cuts_ytd", "challenger_month", "lca_filings_fy2026", "lca_filings_fy2025"]
    out = [[rows[code].get(h) for h in header] for code in sorted(rows)]
    count = stage.write_csv("place/states.csv", header, out)
    pct = "percent"
    stage.register(
        "place/states", "place/states.csv", ["state"],
        stage.columns(
            ("state", "string", "", "USPS state code (50 states and DC)"), ("state_name", "string", "", ""), ("fips", "string", "", "two-digit FIPS code"),
            ("unemployment_rate", "float", "percent, seasonally adjusted", "LAUS unemployment rate, latest month"), ("unemployment_rate_year_ago", "float", "percent, seasonally adjusted", "same month a year earlier"),
            ("unemployment_change_pts", "float", "percentage points", "latest minus year ago"), ("unemployment_month", "string", "YYYY-MM", "month of the LAUS figure"),
            ("unemployment_year_ago_month", "string", "YYYY-MM", "month used as the year-ago base: twelve months back, or thirteen where that month was never published (October 2025, when the household survey was not collected)"),
            ("jolts_openings_rate_3m", "float", pct, "JOLTS job openings rate, mean of the latest three months"), ("jolts_openings_rate_3m_year_ago", "float", pct, "same three months a year earlier"),
            ("jolts_hires_rate_3m", "float", pct, "hires rate"), ("jolts_hires_rate_3m_year_ago", "float", pct, ""),
            ("jolts_layoffs_rate_3m", "float", pct, "layoffs and discharges rate"), ("jolts_layoffs_rate_3m_year_ago", "float", pct, ""),
            ("jolts_quits_rate_3m", "float", pct, "quits rate"), ("jolts_quits_rate_3m_year_ago", "float", pct, ""), ("jolts_month", "string", "YYYY-MM", "last month of the JOLTS window"),
            ("ui_initial_claims_4wk", "float", "claims per week, not seasonally adjusted", "mean of the latest four weeks of initial unemployment claims"),
            ("ui_initial_claims_yoy_pct", "float", pct, "change from the same four weeks a year earlier"),
            ("ui_continued_claims_4wk", "float", "weeks claimed per week", "mean of the latest four weeks of continued claims"),
            ("ui_insured_unemployment_rate", "float", pct, "13-week insured unemployment rate, latest week"), ("ui_week", "date", "", "latest claims week"),
            ("ai_use_pct", "float", "percent of firms", "BTOS share of firms using AI in any business function, mean of the last six waves"), ("ai_use_se", "float", "percentage points", "standard error of that mean"),
            ("ai_use_next_6m_pct", "float", "percent of firms", "share expecting to use AI within six months, mean of the last six waves"),
            ("ai_use_change_pts", "float", "percentage points", "change in ai_use_pct since the first six waves of the current wording (2025-11)"), ("ai_use_ref_end", "date", "", "end of the latest BTOS reference period"),
            ("postings_index", "float", "index, 1 Feb 2020 = 100", "Indeed job postings index"), ("postings_yoy_pct", "float", pct, "change from a year earlier"), ("postings_as_of", "date", "", ""),
            ("employment", "float", "jobs", "QCEW covered employment, all industries and ownerships"), ("employment_yoy_pct", "float", pct, "over-the-year change"),
            ("avg_weekly_wage", "float", "USD per week", "QCEW average weekly wage"), ("wage_yoy_pct", "float", pct, "over-the-year change"),
            ("lq_51", "float", "ratio", "location quotient of private employment in information (NAICS 51)"), ("lq_52", "float", "ratio", "finance and insurance (52)"),
            ("lq_54", "float", "ratio", "professional, scientific and technical services (54)"), ("lq_5415", "float", "ratio", "computer systems design (5415)"),
            ("computer_systems_design_employment_yoy_pct", "float", pct, "over-the-year change in private employment in NAICS 5415"), ("qcew_period", "string", "YYYYQn", ""),
            ("warn_notices_12m", "int", "notices", "WARN notices in the twelve months ending warn_window_end"), ("warn_workers_12m", "int", "workers", "workers on those notices"),
            ("warn_workers_prior_12m", "int", "workers", "workers on notices in the twelve months before"), ("warn_workers_12m_per_100k_jobs", "float", "workers per 100,000 covered jobs", ""),
            ("warn_window_end", "string", "YYYY-MM", "last full month of the WARN window"),
            ("challenger_cuts_12m", "int", "announced job cuts", "Challenger announced cuts located in the state, latest twelve months; empty when twelve reports are not on hand"),
            ("challenger_cuts_ytd", "float", "announced job cuts", "year to date"), ("challenger_month", "string", "YYYY-MM", ""),
            ("lca_filings_fy2026", "int", "filings", "certified LCA filings with a worksite in the state, fiscal year 2026"), ("lca_filings_fy2025", "int", "filings", "fiscal year 2025"),
        ),
        "joined from the place and market tables of this stage: BLS LAUS, JOLTS and QCEW, DOL ETA 539, Census BTOS, Indeed Hiring Lab, WARN notices, Challenger, DOL LCA", "", net.now_iso()[:10], count,
        license_name="public domain and CC BY 4.0 sources; see each source table", built_by=SELF,
        coverage={"states": count, "with_unemployment": sum(1 for r in out if r[header.index("unemployment_rate")] is not None), "with_ai_use": sum(1 for r in out if r[header.index("ai_use_pct")] is not None), "with_warn": sum(1 for r in out if r[header.index("warn_notices_12m")] is not None)},
        notes="One row per state: every place signal at its latest value, each with its own date column. Sources publish on different clocks, so the dates differ by design.",
    )
    return rows


def build_metros(lca, county_population):
    by_county, areas = geo.cbsa_table()
    rows = {code: {"cbsa": code, "title": info["title"], "kind": info["kind"], "states": "|".join(info["states"]), "primary_state": info["states"][0] if info["states"] else "", "csa": info["csa"], "counties": len(info["counties"])} for code, info in areas.items()}
    laus = {}
    for row in table("place/laus_metro_monthly.csv"):
        laus.setdefault(row["cbsa"], {})[row["month"]] = (number(row["unemployment_rate"]), number(row["labor_force"]))
    for code, series in laus.items():
        if code not in rows:
            continue
        latest = max(series)
        year_ago = series.get(shift_month(latest, -12)) or series.get(shift_month(latest, -13))
        rows[code].update({"unemployment_rate": series[latest][0], "unemployment_rate_year_ago": year_ago[0] if year_ago else None,
                           "unemployment_change_pts": series[latest][0] - year_ago[0] if year_ago and year_ago[0] is not None and series[latest][0] is not None else None,
                           "labor_force": series[latest][1], "unemployment_month": latest})
    for row in table("place/indeed_place_latest.csv"):
        if row["geo_type"] == "metro" and row["geo"] in rows:
            rows[row["geo"]].update({"postings_index": number(row["total_index"]), "postings_yoy_pct": number(row["total_yoy_pct"]), "postings_as_of": row["as_of"]})
    for row in table("market/btos_ai_latest.csv"):
        if row["geo_type"] == "msa" and row["geo"] in rows:
            rows[row["geo"]].update({"ai_use_pct": number(row["use_now_avg6_pct"]), "ai_use_se": number(row["use_now_avg6_se"]), "ai_use_next_6m_pct": number(row["use_next_6m_avg6_pct"]), "ai_use_ref_end": row["latest_ref_end"]})
    for row in table("market/qcew_industry_area.csv"):
        if row["area_type"] != "msa" or row["area"] not in rows:
            continue
        if row["naics"] == "10" and row["own"] == "0":
            rows[row["area"]].update({"employment": number(row["employment"]), "employment_yoy_pct": number(row["employment_yoy_pct"]), "avg_weekly_wage": number(row["avg_weekly_wage"]), "wage_yoy_pct": number(row["wage_yoy_pct"]), "qcew_period": row["period"]})
    for code, counts in lca["metros"].items():
        if code in rows:
            rows[code].update({"lca_filings_fy2026": counts.get("2026", 0), "lca_filings_fy2025": counts.get("2025", 0)})
    header = ["cbsa", "title", "kind", "states", "primary_state", "csa", "counties", "unemployment_rate", "unemployment_rate_year_ago", "unemployment_change_pts", "labor_force", "unemployment_month",
              "postings_index", "postings_yoy_pct", "postings_as_of", "ai_use_pct", "ai_use_se", "ai_use_next_6m_pct", "ai_use_ref_end",
              "employment", "employment_yoy_pct", "avg_weekly_wage", "wage_yoy_pct", "qcew_period", "lca_filings_fy2026", "lca_filings_fy2025", "population"]
    for code, info in areas.items():
        total = sum(county_population.get(county, 0) for county in info["counties"])
        rows[code]["population"] = total or None
    out = [[rows[code].get(h) for h in header] for code in sorted(rows)]
    count = stage.write_csv("place/metros.csv", header, out)
    stage.register(
        "place/metros", "place/metros.csv", ["cbsa"],
        stage.columns(
            ("cbsa", "string", "", "CBSA code, July 2023 delineation"), ("title", "string", "", "CBSA title"), ("kind", "string", "", "metro or micro"), ("states", "string", "", "states the area touches, joined with |"),
            ("primary_state", "string", "", "first state of the title"), ("csa", "string", "", "combined statistical area code, where the CBSA belongs to one"), ("counties", "int", "counties", "counties in the area"),
            ("unemployment_rate", "float", "percent, not seasonally adjusted", "LAUS unemployment rate, latest month on hand"), ("unemployment_rate_year_ago", "float", "percent, not seasonally adjusted", "same month a year earlier"),
            ("unemployment_change_pts", "float", "percentage points", ""), ("labor_force", "float", "persons", ""), ("unemployment_month", "string", "YYYY-MM", ""),
            ("postings_index", "float", "index, 1 Feb 2020 = 100", "Indeed job postings index"), ("postings_yoy_pct", "float", "percent", ""), ("postings_as_of", "date", "", ""),
            ("ai_use_pct", "float", "percent of firms", "BTOS AI use, mean of the last six waves; the 25 largest metros only"), ("ai_use_se", "float", "percentage points", ""), ("ai_use_next_6m_pct", "float", "percent of firms", ""), ("ai_use_ref_end", "date", "", ""),
            ("employment", "float", "jobs", "QCEW covered employment, all industries"), ("employment_yoy_pct", "float", "percent", ""), ("avg_weekly_wage", "float", "USD per week", ""), ("wage_yoy_pct", "float", "percent", ""),
            ("qcew_period", "string", "YYYYQn", ""),
            ("lca_filings_fy2026", "int", "filings", "certified LCA filings with a worksite in the area, fiscal year 2026"), ("lca_filings_fy2025", "int", "filings", ""),
            ("population", "int", "residents", "resident population, Census estimate, summed over the area's counties"),
        ),
        "Census Bureau CBSA delineation (July 2023) joined with BLS LAUS and QCEW, Indeed Hiring Lab, Census BTOS and DOL LCA", "https://www.census.gov/geographies/reference-files/time-series/demo/metro-micro/delineation-files.html", net.now_iso()[:10], count,
        license_name="public domain and CC BY 4.0 sources", built_by=SELF,
        coverage={"cbsas": count, "metro": sum(1 for r in out if r[2] == "metro"), "with_unemployment": sum(1 for r in out if r[7] is not None), "with_postings": sum(1 for r in out if r[12] is not None), "with_ai_use": sum(1 for r in out if r[15] is not None), "with_qcew": sum(1 for r in out if r[19] is not None), "with_population": sum(1 for r in out if r[-1])},
        notes="LAUS, QCEW and Indeed publish metropolitan areas only and sometimes under older delineations; a CBSA whose code changed in 2023 (Connecticut's planning regions, Cleveland, Dayton and a few others) can lack a row there. QCEW industry detail is staged for states, not metros. Fall back to the primary state.",
    )
    return areas, by_county


def build_names(lca, areas, by_county, place_population, county_population, vintage):
    state_names = geo.state_names()
    with open(os.path.join(HERE, "config", "place_aliases.json"), "r", encoding="utf-8") as handle:
        aliases = json.load(handle)
    entries = {}

    def add(name, kind, display, state, cbsa, weight):
        key = normalize(name)
        if not key:
            return
        current = entries.get((key, kind, state, cbsa))
        if current is None or weight > current[1]:
            entries[(key, kind, state, cbsa)] = (display, weight)

    for code, name in state_names.items():
        add(name, "state", name, code, "", 10 ** 9)
        add(code, "state_code", name, code, "", 9 * 10 ** 8)
    for code, info in areas.items():
        people = sum(county_population.get(county, 0) for county in info["counties"])
        state = info["states"][0] if info["states"] else ""
        add(info["title"], "metro", info["title"], state, code, people)
        cities, _, tail = info["title"].partition(",")
        add(cities, "metro", info["title"], state, code, people)
        for part in cities.split("-"):
            add(part, "metro", info["title"], state, code, people)
            for area_state in info["states"]:
                add(f"{part} {area_state}", "metro", info["title"], state, code, people)
    places = geo.places()
    principal = {entry["place_fips"]: entry["cbsa"] for entry in geo.principal_cities()}
    for (state, place_fips), place in places.items():
        if state not in state_names:
            continue
        people = place_population.get(place_fips, 0)
        key = normalize(place["name"]) + "|" + state
        filings = lca["city_filings"].get(key, 0)
        if people < MIN_CITY_POPULATION and filings < 25 and place_fips not in principal:
            continue
        county = lca["cities"].get(key)
        if county not in place["counties"]:
            county = place["counties"][0]
        cbsa = principal.get(place_fips) or by_county.get(county, "")
        weight = people + 20 * filings
        add(place["name"], "city", f"{place['name']}, {state}", state, cbsa, weight)
        add(f"{place['name']} {state}", "city_state", f"{place['name']}, {state}", state, cbsa, weight)
        add(f"{place['name']} {state_names[state]}", "city_state", f"{place['name']}, {state}", state, cbsa, weight)
    _, county_names = geo.counties()
    for fips, (state, name) in county_names.items():
        if state not in state_names or not re.search(r"(County|Parish|Borough|Census Area|Municipality)$", name):
            continue
        people = county_population.get(fips, 0)
        cbsa = by_county.get(fips, "")
        display = f"{name}, {state}"
        add(name, "county", display, state, cbsa, people)
        add(f"{name} {state}", "county", display, state, cbsa, people)
        add(f"{name} {state_names[state]}", "county", display, state, cbsa, people)
    for alias, target in aliases["aliases"].items():
        add(alias, "nickname", target.get("display", alias), target.get("state", ""), target.get("cbsa", ""), 2 * 10 ** 9 if target.get("first") else 5 * 10 ** 8)
    rows = []
    by_key = {}
    for (key, kind, state, cbsa), (display, weight) in entries.items():
        by_key.setdefault(key, []).append((weight, kind, display, state, cbsa))
    order = {"state": 0, "state_code": 1, "nickname": 2, "city": 3, "city_state": 4, "county": 5, "metro": 6}
    for key in sorted(by_key):
        seen = set()
        named = set()
        options = []
        for weight, kind, display, state, cbsa in sorted(by_key[key], key=lambda o: (order[o[1]], -o[0])):
            place_key = (state, cbsa) if kind not in ("state", "state_code") else (state, "state")
            if place_key in seen:
                continue
            if kind == "metro" and cbsa in named:
                continue
            seen.add(place_key)
            if kind in ("city", "city_state", "nickname") and cbsa:
                named.add(cbsa)
            options.append((weight, kind, display, state, cbsa))
        options.sort(key=lambda o: (-o[0], order[o[1]], o[3], o[4]))
        for rank, (weight, kind, display, state, cbsa) in enumerate(options[:4]):
            rows.append([key, rank + 1, kind, display, state, cbsa, weight if weight < 10 ** 8 else None, len(options)])
    count = stage.write_csv("place/place_names.csv", ["name_norm", "rank", "kind", "display", "state", "cbsa", "weight", "candidates"], rows)
    stage.register(
        "place/place_names", "place/place_names.csv", ["name_norm", "rank"],
        stage.columns(
            ("name_norm", "string", "", "what a visitor might type, after the site normalize: a state name or code, a metro title or one of its cities, a city, 'city state', or a nickname"),
            ("rank", "int", "", "1 is the most likely reading; up to four readings are kept"),
            ("kind", "string", "", "state, state_code, nickname, city, city_state, county or metro"), ("display", "string", "", "how to show the place"),
            ("state", "string", "", "USPS state code"), ("cbsa", "string", "", "CBSA code the place belongs to; empty outside any metropolitan or micropolitan area and for states"),
            ("weight", "float", "residents", "what the readings are ranked by: for a city its population estimate plus twenty times recent LCA filings at that worksite city, for a metro the population of its counties; empty for states and nicknames, which rank first"),
            ("candidates", "int", "", "how many distinct places share the name"),
        ),
        f"Census Bureau 2020 place and county codes, vintage {vintage} population estimates, CBSA delineation July 2023; DOL LCA worksites; scripts/ingest/ent/config/place_aliases.json", "https://www2.census.gov/geo/docs/reference/codes2020/ ; https://www2.census.gov/programs-surveys/popest/datasets/", vintage or "2023", count,
        license_name="U.S. government work, public domain; aliases are a project file", built_by=SELF,
        coverage={"names": len(by_key), "rows": count, "cities": sum(1 for r in rows if r[2] == "city"), "nicknames": len(aliases["aliases"]), "ambiguous_names": sum(1 for k, v in by_key.items() if len({(o[3], o[4]) for o in v}) > 1)},
        notes="Cities are Census places with at least 2,500 residents, a principal-city designation or 25 recent LCA worksite filings; unincorporated places have no population estimate and rank by filings alone. A two-letter code that is also a word (IN, OR, ME, OK, HI, LA, PA, MA, DE, ID, AL, CO, MO) should be read as a state only when typed in capitals or after a comma. A metro reading is dropped when a city or nickname of the same name already points at that metro, so the state shown is the city's own (Newark, NJ; Arlington, VA). Counties are listed by name, 'name ST' and 'name State'.",
    )
    return count


def build_zips(areas, by_county):
    path = os.path.join(paths.SOURCES, "census_geo", "tab20_zcta520_county20_natl.txt")
    if not os.path.exists(path):
        note("place: no ZCTA to county file; run employers_fetch.py")
        return 0
    fips_state = geo.state_fips()
    best = {}
    with open(path, "r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle, delimiter="|"):
            code = row["GEOID_ZCTA5_20"]
            county = row["GEOID_COUNTY_20"]
            if not re.fullmatch(r"\d{5}", code or "") or county[:2] not in fips_state:
                continue
            land = int(row["AREALAND_PART"] or 0) + int(row["AREAWATER_PART"] or 0)
            current = best.get(code)
            if current is None or land > current[0]:
                best[code] = (land, county, row["NAMELSAD_COUNTY_20"])
    rows = []
    for code in sorted(best):
        _, county, county_name = best[code]
        state = fips_state[county[:2]]
        cbsa = by_county.get(county, "")
        rows.append([code, state, county, county_name, cbsa, f"{county_name}, {state}"])
    count = stage.write_csv("place/zip_codes.csv", ["zip", "state", "county_fips", "county", "cbsa", "display"], rows)
    stage.register(
        "place/zip_codes", "place/zip_codes.csv", ["zip"],
        stage.columns(
            ("zip", "string", "", "five-digit ZIP code tabulation area, 2020"), ("state", "string", "", "USPS state of the county holding most of the area"), ("county_fips", "string", "", "that county"), ("county", "string", "", "its name"),
            ("cbsa", "string", "", "CBSA code of that county, July 2023; empty outside any metropolitan or micropolitan area"), ("display", "string", "", "how to show the place: the county and state"),
        ),
        "Census Bureau 2020 ZCTA to county relationship file; CBSA delineation July 2023", "https://www2.census.gov/geo/docs/maps-data/data/rel2020/zcta520/tab20_zcta520_county20_natl.txt", "2020", count,
        license_name="U.S. government work, public domain", built_by=SELF,
        coverage={"zip_codes": count, "in_a_cbsa": sum(1 for r in rows if r[4]), "states": len({r[1] for r in rows})},
        notes="A ZIP code that crosses a county line is given to the county holding most of its area. ZIP codes that are only post office boxes or single buildings have no tabulation area and are absent.",
    )
    return count


def main():
    lca = lca_places()
    place_population, county_population, vintage = populations()
    build_states(lca)
    areas, by_county = build_metros(lca, county_population)
    names = build_names(lca, areas, by_county, place_population, county_population, vintage)
    zips = build_zips(areas, by_county)
    note(f"place: states, {len(areas)} metros, {names} place name rows, {zips} ZIP codes")


if __name__ == "__main__":
    main()
