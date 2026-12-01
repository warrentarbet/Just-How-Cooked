#!/usr/bin/env python3
import csv
import glob
import gzip
import json
import os
import re
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import geo, net, paths, stage

PUBLIC_DOMAIN = "U.S. government work, public domain"
API_URL = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
SELF = "scripts/ingest/ent/market_bls.py"


def note(message):
    sys.stderr.write(message + "\n")


def read_series(path, wanted):
    out = {}
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        handle.readline()
        for line in handle:
            parts = line.split("\t")
            if len(parts) < 4:
                continue
            series = parts[0].strip()
            if not wanted(series):
                continue
            period = parts[2].strip()
            if not (period.startswith("M") and period != "M13"):
                continue
            try:
                value = float(parts[3])
            except ValueError:
                continue
            out.setdefault(series, {})[f"{parts[1].strip()}-{period[1:]}"] = value
    return out


def mean(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def shift_month(month, delta):
    year, mon = int(month[:4]), int(month[5:7])
    index = year * 12 + (mon - 1) + delta
    return f"{index // 12}-{index % 12 + 1:02d}"


def window(series, end, width):
    return [series.get(shift_month(end, -k)) for k in range(width)]


def jolts():
    directory = os.path.join(paths.SOURCES, "bls_jolts")
    data_file = os.path.join(directory, "jt.data.1.AllItems")
    industries = {}
    with open(os.path.join(directory, "jt.industry"), "r", encoding="utf-8") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            industries[row["industry_code"].strip()] = row["industry_text"].strip()
    states = {}
    with open(os.path.join(directory, "jt.state"), "r", encoding="utf-8") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            states[row["state_code"].strip()] = row["state_text"].strip()
    elements = {"JO": "openings", "HI": "hires", "LD": "layoffs", "QU": "quits", "TS": "separations"}
    pattern = re.compile(r"^JTS(\d{6})(\d{2})00000" + "00" + r"(JO|HI|LD|QU|TS)([LR])$")
    series = read_series(data_file, lambda s: bool(pattern.match(s)))
    national = {}
    by_state = {}
    for sid, points in series.items():
        industry, state, element, kind = pattern.match(sid).groups()
        column = elements[element] + ("_k" if kind == "L" else "_rate")
        target = national.setdefault(industry, {}) if state == "00" else (by_state.setdefault(state, {}) if industry == "000000" else None)
        if target is None:
            continue
        for month, value in points.items():
            target.setdefault(month, {})[column] = value
    measure_columns = ["openings_k", "openings_rate", "hires_k", "hires_rate", "layoffs_k", "layoffs_rate", "quits_k", "quits_rate", "separations_k", "separations_rate"]
    rows = []
    for industry in sorted(national):
        for month in sorted(national[industry]):
            if month < "2015-01":
                continue
            rows.append([industry, industries.get(industry, ""), month] + [national[industry][month].get(c) for c in measure_columns])
    count = stage.write_csv("market/jolts_industry_monthly.csv", ["jolts_industry", "industry_name", "month"] + measure_columns, rows)
    meta = net.read_meta(data_file) or {}
    latest_month = max(r[2] for r in rows)
    via = f"Internet Archive capture {meta.get('capture', '')} of download.bls.gov" if meta.get("capture") else "download.bls.gov"
    unit_k = "thousands, seasonally adjusted"
    unit_rate = "percent, seasonally adjusted"
    stage.register(
        "market/jolts_industry_monthly", "market/jolts_industry_monthly.csv", ["jolts_industry", "month"],
        stage.columns(
            ("jolts_industry", "string", "", "JOLTS industry code (000000 total nonfarm, 100000 total private, 510000 information, 540099 professional and business services, ...)"),
            ("industry_name", "string", "", ""),
            ("month", "string", "YYYY-MM", ""),
            ("openings_k", "float", unit_k, "job openings on the last business day"),
            ("openings_rate", "float", unit_rate, "openings as a percent of employment plus openings"),
            ("hires_k", "float", unit_k, "hires during the month"),
            ("hires_rate", "float", unit_rate, "hires as a percent of employment"),
            ("layoffs_k", "float", unit_k, "layoffs and discharges during the month"),
            ("layoffs_rate", "float", unit_rate, "layoffs and discharges as a percent of employment"),
            ("quits_k", "float", unit_k, "quits during the month"),
            ("quits_rate", "float", unit_rate, "quits as a percent of employment"),
            ("separations_k", "float", unit_k, "total separations"),
            ("separations_rate", "float", unit_rate, "total separations as a percent of employment"),
        ),
        "BLS Job Openings and Labor Turnover Survey (JOLTS), jt.data.1.AllItems", "https://download.bls.gov/pub/time.series/jt/", latest_month, count,
        license_name=PUBLIC_DOMAIN, fetched_at=meta.get("fetched_at"), built_by=SELF,
        coverage={"industries": len(national), "first_month": min(r[2] for r in rows), "latest_month": latest_month},
        notes=f"National, all establishment sizes, from 2015. Obtained through {via}: the BLS download hosts refuse clients that carry no owner contact. The latest month is preliminary.",
    )

    def summarize(table):
        end = max(table)
        out = {"month": end}
        for column in ("openings_rate", "hires_rate", "layoffs_rate", "quits_rate"):
            current = {m: v.get(column) for m, v in table.items()}
            now3 = mean(window(current, end, 3))
            prior3 = mean(window(current, shift_month(end, -12), 3))
            base = mean([v for m, v in current.items() if m.startswith("2019")])
            out[column + "_3m"] = now3
            out[column + "_3m_year_ago"] = prior3
            out[column + "_2019"] = base
        return out

    latest_rows = []
    for industry in sorted(national):
        info = summarize(national[industry])
        latest_rows.append([
            industry, industries.get(industry, ""), info["month"],
            info["openings_rate_3m"], info["openings_rate_3m_year_ago"], info["openings_rate_2019"],
            info["hires_rate_3m"], info["hires_rate_3m_year_ago"], info["hires_rate_2019"],
            info["layoffs_rate_3m"], info["layoffs_rate_3m_year_ago"], info["layoffs_rate_2019"],
            info["quits_rate_3m"], info["quits_rate_3m_year_ago"], info["quits_rate_2019"],
        ])
    header = ["jolts_industry", "industry_name", "latest_month"]
    specs = [("jolts_industry", "string", "", "JOLTS industry code"), ("industry_name", "string", "", ""), ("latest_month", "string", "YYYY-MM", "last month in the three-month window")]
    for label, words in (("openings", "job openings rate"), ("hires", "hires rate"), ("layoffs", "layoffs and discharges rate"), ("quits", "quits rate")):
        header += [f"{label}_rate_3m", f"{label}_rate_3m_year_ago", f"{label}_rate_2019"]
        specs += [
            (f"{label}_rate_3m", "float", unit_rate, f"{words}, mean of the latest three months"),
            (f"{label}_rate_3m_year_ago", "float", unit_rate, "same three months one year earlier"),
            (f"{label}_rate_2019", "float", unit_rate, "mean of calendar 2019"),
        ]
    count = stage.write_csv("market/jolts_industry_latest.csv", header, latest_rows)
    stage.register(
        "market/jolts_industry_latest", "market/jolts_industry_latest.csv", ["jolts_industry"], stage.columns(*specs),
        "BLS JOLTS", "https://download.bls.gov/pub/time.series/jt/", latest_month, count, license_name=PUBLIC_DOMAIN, fetched_at=meta.get("fetched_at"), built_by=SELF,
        coverage={"industries": len(latest_rows)},
        notes="One row per JOLTS industry, derived from market/jolts_industry_monthly. Hires falling while layoffs stay flat is the low-hire, low-fire pattern that hits entrants first.",
    )

    fips = geo.state_fips()
    state_rows = []
    for code in sorted(by_state):
        usps = fips.get(code)
        if not usps:
            continue
        for month in sorted(by_state[code]):
            if month < "2019-01":
                continue
            point = by_state[code][month]
            state_rows.append([usps, month, point.get("openings_rate"), point.get("hires_rate"), point.get("layoffs_rate"), point.get("quits_rate"), point.get("openings_k"), point.get("hires_k"), point.get("layoffs_k")])
    if state_rows:
        count = stage.write_csv("place/jolts_state_monthly.csv", ["state", "month", "openings_rate", "hires_rate", "layoffs_rate", "quits_rate", "openings_k", "hires_k", "layoffs_k"], state_rows)
        stage.register(
            "place/jolts_state_monthly", "place/jolts_state_monthly.csv", ["state", "month"],
            stage.columns(
                ("state", "string", "", "USPS state code"), ("month", "string", "YYYY-MM", ""),
                ("openings_rate", "float", unit_rate, "total nonfarm job openings rate"), ("hires_rate", "float", unit_rate, "total nonfarm hires rate"),
                ("layoffs_rate", "float", unit_rate, "total nonfarm layoffs and discharges rate"), ("quits_rate", "float", unit_rate, "total nonfarm quits rate"),
                ("openings_k", "float", unit_k, "job openings"), ("hires_k", "float", unit_k, "hires"), ("layoffs_k", "float", unit_k, "layoffs and discharges"),
            ),
            "BLS JOLTS state estimates", "https://download.bls.gov/pub/time.series/jt/", max(r[1] for r in state_rows), count, license_name=PUBLIC_DOMAIN, fetched_at=meta.get("fetched_at"), built_by=SELF,
            coverage={"states": len({r[0] for r in state_rows}), "latest_month": max(r[1] for r in state_rows)},
            notes="Total nonfarm only; BLS models state JOLTS and publishes them later than the national series.",
        )
    note(f"jolts: {len(national)} industries, {len(by_state)} states, latest {latest_month}")


def bls_api(series_ids, start_year, end_year, cache_name):
    directory = paths.source_dir("bls_api")
    out = {}
    for index in range(0, len(series_ids), 25):
        batch = series_ids[index:index + 25]
        dest = os.path.join(directory, f"{cache_name}_{index // 25}.json")
        try:
            payload = net.fetch_json(API_URL, dest, max_age_days=6, method="POST", headers={"Content-Type": "application/json"},
                                     data=json.dumps({"seriesid": batch, "startyear": str(start_year), "endyear": str(end_year)}).encode("utf-8"), tries=2)
        except (net.FetchError, ValueError) as error:
            note(f"bls api: {error}")
            continue
        if payload.get("status") != "REQUEST_SUCCEEDED":
            note(f"bls api: {payload.get('status')} {payload.get('message')}")
            os.remove(dest)
            continue
        for item in payload.get("Results", {}).get("series", []):
            points = {}
            for datum in item.get("data", []):
                period = datum.get("period", "")
                if period.startswith("M") and period != "M13":
                    try:
                        points[f"{datum['year']}-{period[1:]}"] = float(datum["value"])
                    except (ValueError, KeyError):
                        continue
            out[item["seriesID"]] = points
    return out


def laus():
    directory = os.path.join(paths.SOURCES, "bls_laus")
    fips = geo.state_fips()
    year = date.today().year
    ids = [f"LASST{code}0000000000003" for code in sorted(fips) if fips[code] != "PR"]
    api = bls_api(ids, year - 9, year, "laus_state_rate")
    state_rows = []
    for sid, points in sorted(api.items()):
        usps = fips.get(sid[5:7])
        for month, value in sorted(points.items()):
            state_rows.append([usps, month, value])
    if state_rows:
        latest = max(r[1] for r in state_rows)
        count = stage.write_csv("place/laus_state_monthly.csv", ["state", "month", "unemployment_rate"], state_rows)
        api_meta = stage.source_meta(*glob.glob(os.path.join(paths.SOURCES, "bls_api", "laus_state_rate_*.json")))
        stage.register(
            "place/laus_state_monthly", "place/laus_state_monthly.csv", ["state", "month"],
            stage.columns(("state", "string", "", "USPS state code"), ("month", "string", "YYYY-MM", ""), ("unemployment_rate", "float", "percent, seasonally adjusted", "unemployed as a percent of the labor force")),
            "BLS Local Area Unemployment Statistics (LAUS), public data API v1", API_URL, latest, count, license_name=PUBLIC_DOMAIN, fetched_at=api_meta["fetched_at"], built_by=SELF,
            coverage={"states": len({r[0] for r in state_rows}), "first_month": min(r[1] for r in state_rows), "latest_month": latest},
            notes="Ten years of monthly rates for the 50 states and DC through the keyless API (25 queries a day per address, three used per refresh). The latest month is preliminary.",
        )
    else:
        note("laus: state series unavailable from the API; place/laus_state_monthly not rebuilt")

    metro_file = os.path.join(directory, "la.data.60.Metro")
    names = {}
    with open(os.path.join(directory, "la.area"), "r", encoding="utf-8", errors="replace") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            if row["area_type_code"].strip() == "B":
                names[row["area_code"].strip()] = row["area_text"].strip()
    pattern = re.compile(r"^LAUMT(\d{2})(\d{5})000000(0[3-6])$")
    series = read_series(metro_file, lambda s: bool(pattern.match(s)))
    metros = {}
    for sid, points in series.items():
        state_code, cbsa, measure = pattern.match(sid).groups()
        column = {"03": "rate", "04": "unemployed", "05": "employed", "06": "labor_force"}[measure]
        for month, value in points.items():
            if month >= "2017-01":
                metros.setdefault((cbsa, state_code), {}).setdefault(month, {})[column] = value
    metro_rows = []
    for (cbsa, state_code) in sorted(metros):
        name = names.get(f"MT{state_code}{cbsa}000000", "")
        name = re.sub(r" (Metropolitan|Micropolitan) (Statistical Area|NECTA).*$", "", name)
        for month in sorted(metros[(cbsa, state_code)]):
            point = metros[(cbsa, state_code)][month]
            metro_rows.append([cbsa, name, month, point.get("rate"), point.get("unemployed"), point.get("employed"), point.get("labor_force")])
    count = stage.write_csv("place/laus_metro_monthly.csv", ["cbsa", "metro_name", "month", "unemployment_rate", "unemployed", "employed", "labor_force"], metro_rows)
    meta = net.read_meta(metro_file) or {}
    latest = max(r[2] for r in metro_rows)
    via = f"Internet Archive capture {meta.get('capture', '')} of download.bls.gov" if meta.get("capture") else "download.bls.gov"
    stage.register(
        "place/laus_metro_monthly", "place/laus_metro_monthly.csv", ["cbsa", "month"],
        stage.columns(
            ("cbsa", "string", "", "CBSA code of the metropolitan area (New England areas use NECTA codes in older vintages)"),
            ("metro_name", "string", "", "BLS area title"), ("month", "string", "YYYY-MM", ""),
            ("unemployment_rate", "float", "percent, not seasonally adjusted", "unemployed as a percent of the labor force"),
            ("unemployed", "float", "persons", ""), ("employed", "float", "persons", ""), ("labor_force", "float", "persons", ""),
        ),
        "BLS Local Area Unemployment Statistics (LAUS), la.data.60.Metro", "https://download.bls.gov/pub/time.series/la/", latest, count, license_name=PUBLIC_DOMAIN, fetched_at=meta.get("fetched_at"), built_by=SELF,
        coverage={"metros": len(metros), "first_month": min(r[2] for r in metro_rows), "latest_month": latest},
        notes=f"Metropolitan areas only, not seasonally adjusted: compare a month with the same month a year earlier. Obtained through {via}; the capture is older than the current BLS file, so the latest month here trails BLS by one or two releases.",
    )
    note(f"laus: {len({r[0] for r in state_rows})} states (latest {max((r[1] for r in state_rows), default='none')}), {len(metros)} metros (latest {latest})")


def ui_claims():
    path = os.path.join(paths.SOURCES, "dol_ui", "ar539.csv")
    states = set(geo.state_fips().values())
    rows = []
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as handle:
        for row in csv.DictReader(handle):
            state = row["st"].strip()
            week = row["rptdate"].strip()
            if state not in states or state == "PR" or week < "2019-01-01":
                continue
            try:
                initial = int(float(row["c3"]))
                continued = int(float(row["c8"]))
                covered = int(float(row["c18"]))
                rate = float(row["c19"])
            except ValueError:
                continue
            rows.append([state, week, initial, continued, covered, rate])
    rows.sort()
    count = stage.write_csv("place/ui_claims_state_weekly.csv", ["state", "week_ending", "initial_claims", "continued_claims", "covered_employment", "insured_unemployment_rate"], rows)
    meta = net.read_meta(path) or {}
    latest = max(r[1] for r in rows)
    stage.register(
        "place/ui_claims_state_weekly", "place/ui_claims_state_weekly.csv", ["state", "week_ending"],
        stage.columns(
            ("state", "string", "", "USPS state code"),
            ("week_ending", "date", "", "Saturday ending the filing week for initial claims"),
            ("initial_claims", "int", "claims, not seasonally adjusted", "new regular state unemployment insurance claims filed in the week (ETA 539 column c3)"),
            ("continued_claims", "int", "weeks claimed, not seasonally adjusted", "continued weeks claimed, regular state programs, for the week before (c8)"),
            ("covered_employment", "int", "jobs", "employment covered by unemployment insurance (c18)"),
            ("insured_unemployment_rate", "float", "percent", "13-week insured unemployment as a percent of covered employment (c19)"),
        ),
        "U.S. Department of Labor, Employment and Training Administration, ETA 539 weekly claims", "https://oui.doleta.gov/unemploy/csv/ar539.csv", latest, count,
        license_name=PUBLIC_DOMAIN, fetched_at=meta.get("fetched_at"), built_by=SELF,
        coverage={"states": len({r[0] for r in rows}), "first_week": rows[0][1], "latest_week": latest},
        notes="From 2019. Not seasonally adjusted: use the four-week mean against the same four weeks a year earlier (place/states carries the latest four-week mean and its year-ago value).",
    )
    note(f"ui: {len(rows)} state-weeks, latest {latest}")


def qcew():
    directory = os.path.join(paths.SOURCES, "bls_qcew")
    with open(os.path.join(directory, "_latest.json"), "r", encoding="utf-8") as handle:
        latest = json.load(handle)
    year, quarter = latest["quarter"]
    fips = geo.state_fips()

    def area_of(code):
        if code == "US000":
            return "us", "US"
        if code.endswith("000") and code[:2] in fips:
            return "state", fips[code[:2]]
        if code[0] == "C" and code[1] != "S":
            return "msa", code[1:] + "0"
        return None, None

    def integer(text):
        try:
            return int(float(text))
        except (TypeError, ValueError):
            return None

    def decimal(text):
        try:
            return float(text)
        except (TypeError, ValueError):
            return None

    quarter_rows = []
    fetched = []
    for path in sorted(glob.glob(os.path.join(directory, f"{year}_q{quarter}_*.csv.gz"))):
        meta = net.read_meta(path) or {}
        if meta.get("fetched_at"):
            fetched.append(meta["fetched_at"])
        with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                kind, area = area_of(row["area_fips"])
                if not kind or row["own_code"] not in ("0", "1", "2", "3", "5"):
                    continue
                hidden = row["disclosure_code"].strip() == "N"
                quarter_rows.append([
                    kind, area, row["industry_code"], int(row["own_code"]), f"{year}Q{quarter}",
                    None if hidden else integer(row["month3_emplvl"]), None if hidden else integer(row["avg_wkly_wage"]), integer(row["qtrly_estabs"]),
                    None if hidden or row["oty_disclosure_code"].strip() == "N" else decimal(row["oty_month3_emplvl_pct_chg"]),
                    None if hidden or row["oty_disclosure_code"].strip() == "N" else decimal(row["oty_avg_wkly_wage_pct_chg"]),
                    None if hidden or row["lq_disclosure_code"].strip() == "N" else decimal(row["lq_month3_emplvl"]),
                    hidden,
                ])
    quarter_rows.sort(key=lambda r: (r[0], r[1], r[2], r[3]))
    header = ["area_type", "area", "naics", "own", "period", "employment", "avg_weekly_wage", "establishments", "employment_yoy_pct", "wage_yoy_pct", "employment_lq", "suppressed"]
    count = stage.write_csv("market/qcew_industry_area.csv", header, quarter_rows)
    own_note = "0 total covered, 1 federal government, 2 state government, 3 local government, 5 private"
    stage.register(
        "market/qcew_industry_area", "market/qcew_industry_area.csv", ["area_type", "area", "naics", "own"],
        stage.columns(
            ("area_type", "string", "", "us, state or msa"), ("area", "string", "", "US, USPS state code, or CBSA code"),
            ("naics", "string", "", "QCEW industry code: 10 all industries, 101/102 goods/service domains, 1011-1029 supersectors, NAICS sectors (31-33, 44-45, 48-49 written with a hyphen) and selected three- and four-digit NAICS 2022 industries"),
            ("own", "int", "", own_note), ("period", "string", "YYYYQn", "reference quarter"),
            ("employment", "int", "jobs", "employment in the third month of the quarter"),
            ("avg_weekly_wage", "int", "USD per week", "average weekly wage in the quarter"),
            ("establishments", "int", "establishments", ""),
            ("employment_yoy_pct", "float", "percent", "over-the-year change in third-month employment"),
            ("wage_yoy_pct", "float", "percent", "over-the-year change in the average weekly wage"),
            ("employment_lq", "float", "ratio", "location quotient of employment against the US (1 = the national share)"),
            ("suppressed", "bool", "", "1 when BLS withheld the cell"),
        ),
        "BLS Quarterly Census of Employment and Wages (QCEW), open data industry slices", "https://data.bls.gov/cew/data/api/", f"{year}Q{quarter}", count,
        license_name=PUBLIC_DOMAIN, fetched_at=max(fetched) if fetched else None, built_by=SELF,
        coverage={"industries": len({r[2] for r in quarter_rows}), "states": len({r[1] for r in quarter_rows if r[0] == "state"}), "msas": len({r[1] for r in quarter_rows if r[0] == "msa"})},
        notes="A complete count of jobs covered by unemployment insurance. Use own = 5 for private-sector industries and own 1, 2, 3 with naics 10 for government. Industry slices carry the US and the states; metropolitan areas appear only for all industries combined (naics 10).",
    )

    annual_rows = []
    for annual_year in sorted(latest["annual_years"]):
        for path in sorted(glob.glob(os.path.join(directory, f"{annual_year}_a_*.csv.gz"))):
            with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
                for row in csv.DictReader(handle):
                    kind, area = area_of(row["area_fips"])
                    if kind not in ("us", "state") or row["own_code"] not in ("0", "1", "2", "3", "5"):
                        continue
                    if row["disclosure_code"].strip() == "N":
                        continue
                    annual_rows.append([kind, area, row["industry_code"], int(row["own_code"]), annual_year, integer(row["annual_avg_emplvl"]), integer(row["avg_annual_pay"]), integer(row["annual_avg_estabs"])])
    annual_rows.sort(key=lambda r: (r[0], r[1], r[2], r[3], r[4]))
    count = stage.write_csv("market/qcew_industry_annual.csv", ["area_type", "area", "naics", "own", "year", "employment", "avg_annual_pay", "establishments"], annual_rows)
    stage.register(
        "market/qcew_industry_annual", "market/qcew_industry_annual.csv", ["area_type", "area", "naics", "own", "year"],
        stage.columns(
            ("area_type", "string", "", "us or state"), ("area", "string", "", "US or USPS state code"), ("naics", "string", "", "QCEW industry code as in market/qcew_industry_area"),
            ("own", "int", "", own_note), ("year", "int", "", "calendar year"),
            ("employment", "int", "jobs", "annual average employment"), ("avg_annual_pay", "int", "USD per year", "average annual pay"), ("establishments", "int", "establishments", "annual average"),
        ),
        "BLS QCEW annual averages, open data industry slices", "https://data.bls.gov/cew/data/api/", str(max(latest["annual_years"])), count,
        license_name=PUBLIC_DOMAIN, fetched_at=max(fetched) if fetched else None, built_by=SELF,
        coverage={"years": sorted(latest["annual_years"]), "industries": len({r[2] for r in annual_rows})},
        notes="Six annual averages per industry and state, for multi-year employment trends. Suppressed cells are left out.",
    )
    note(f"qcew: {len(quarter_rows)} quarter rows ({year}Q{quarter}), {len(annual_rows)} annual rows")


STEPS = {"jolts": jolts, "laus": laus, "ui": ui_claims, "qcew": qcew}


def main():
    wanted = [a for a in sys.argv[1:] if a in STEPS] or list(STEPS)
    for name in wanted:
        STEPS[name]()


if __name__ == "__main__":
    main()
