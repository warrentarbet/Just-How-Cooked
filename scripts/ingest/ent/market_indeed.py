#!/usr/bin/env python3
import csv
import json
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import paths, soc, stage

SOURCE = "Indeed Hiring Lab"
LICENSE = "CC BY 4.0"
TRACKER_URL = "https://github.com/hiring-lab/job_postings_tracker"
HERE = os.path.dirname(os.path.abspath(__file__))


def parse_day(text):
    return date(int(text[0:4]), int(text[5:7]), int(text[8:10]))


def number(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


class Series:
    def __init__(self):
        self.days = {}

    def add(self, day, value):
        if value is not None:
            self.days[day] = value

    def last(self):
        return max(self.days) if self.days else None

    def at_or_before(self, day, tolerance=10):
        for back in range(tolerance + 1):
            hit = self.days.get(day - timedelta(days=back))
            if hit is not None:
                return hit
        return None

    def monthly(self):
        buckets = {}
        for day, value in self.days.items():
            bucket = buckets.setdefault(day.strftime("%Y-%m"), [0.0, 0])
            bucket[0] += value
            bucket[1] += 1
        return {month: (total / count, count) for month, (total, count) in buckets.items()}

    def summary(self):
        end = self.last()
        if end is None:
            return None
        now = self.days[end]
        year_ago = self.at_or_before(end - timedelta(days=365))
        quarter_ago = self.at_or_before(end - timedelta(days=91))
        peak_day = max(self.days, key=lambda d: self.days[d])
        peak = self.days[peak_day]
        return {
            "as_of": end.isoformat(),
            "index": now,
            "yoy_pct": (now / year_ago - 1) * 100 if year_ago else None,
            "chg_3m_pct": (now / quarter_ago - 1) * 100 if quarter_ago else None,
            "vs_feb2020_pct": now - 100,
            "peak_index": peak,
            "peak_date": peak_day.isoformat(),
            "vs_peak_pct": (now / peak - 1) * 100 if peak else None,
        }


def load(path, key_columns, value_column):
    out = {}
    with open(path, "r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = tuple(row[c] for c in key_columns)
            out.setdefault(key, Series()).add(parse_day(row["date"]), number(row[value_column]))
    return out


def main():
    directory = os.path.join(paths.SOURCES, "indeed_hiring_lab")
    file = lambda name: os.path.join(directory, name)

    sectors = load(file("job_postings_by_sector_US.csv"), ["display_name", "variable"], "indeed_job_postings_index")
    names = sorted({k[0] for k in sectors})
    wage = {}
    wage_month = {}
    months = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}
    with open(file("posted-wage-growth-by-sector.csv"), "r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["jobcountry"] != "US":
                continue
            label = row["month"]
            stamp = f"20{label[4:6]}-{months[label[:3]]:02d}"
            value = number(row["posted_wage_growth_yoy_3moavg"])
            if value is None:
                continue
            if stamp >= wage_month.get(row["sector"], ""):
                wage_month[row["sector"]] = stamp
                wage[row["sector"]] = value * 100

    monthly_rows = []
    for name in names:
        total = sectors.get((name, "total postings"), Series()).monthly()
        new = sectors.get((name, "new postings"), Series()).monthly()
        for month in sorted(set(total) | set(new)):
            monthly_rows.append([name, month, total.get(month, (None, 0))[0], new.get(month, (None, 0))[0], max(total.get(month, (None, 0))[1], new.get(month, (None, 0))[1])])
    count = stage.write_csv("market/indeed_sector_monthly.csv", ["indeed_sector", "month", "total_index", "new_index", "days"], monthly_rows)
    meta = stage.source_meta(file("job_postings_by_sector_US.csv"))
    as_of = max(s.last() for s in sectors.values()).isoformat()
    stage.register(
        "market/indeed_sector_monthly", "market/indeed_sector_monthly.csv", ["indeed_sector", "month"],
        stage.columns(
            ("indeed_sector", "string", "", "Indeed occupational sector (47 sectors assigned from normalized job titles)"),
            ("month", "string", "YYYY-MM", "calendar month"),
            ("total_index", "float", "index, 1 Feb 2020 = 100", "mean of the daily seasonally adjusted index of all open postings (each daily value is a 7-day trailing average)"),
            ("new_index", "float", "index, 1 Feb 2020 = 100", "same for postings on Indeed 7 days or less"),
            ("days", "int", "days", "daily observations in the month; the latest month is partial"),
        ),
        SOURCE + " job postings tracker", TRACKER_URL, as_of, count, license_name=LICENSE, fetched_at=meta["fetched_at"], built_by="scripts/ingest/ent/market_indeed.py",
        coverage={"sectors": len(names), "first_month": min(r[1] for r in monthly_rows), "latest_month": max(r[1] for r in monthly_rows)},
        notes="US only. Sectors are occupation groups, not industries: join to positions through market/indeed_sector_soc.",
    )

    latest_rows = []
    for name in names:
        total = sectors.get((name, "total postings"), Series()).summary()
        new = sectors.get((name, "new postings"), Series()).summary()
        if not total:
            continue
        latest_rows.append([
            name, total["as_of"], total["index"], total["yoy_pct"], total["chg_3m_pct"], total["vs_feb2020_pct"], total["peak_index"], total["peak_date"], total["vs_peak_pct"],
            new["index"] if new else None, new["yoy_pct"] if new else None, wage.get(name), wage_month.get(name, ""),
        ])
    header = ["indeed_sector", "as_of", "total_index", "total_yoy_pct", "total_3m_pct", "total_vs_feb2020_pct", "total_peak_index", "total_peak_date", "total_vs_peak_pct", "new_index", "new_yoy_pct", "posted_wage_growth_yoy_pct", "posted_wage_month"]
    count = stage.write_csv("market/indeed_sector_latest.csv", header, latest_rows)
    stage.register(
        "market/indeed_sector_latest", "market/indeed_sector_latest.csv", ["indeed_sector"],
        stage.columns(
            ("indeed_sector", "string", "", "Indeed occupational sector"),
            ("as_of", "date", "", "last day in the data"),
            ("total_index", "float", "index, 1 Feb 2020 = 100", "open postings, seasonally adjusted, 7-day trailing average on as_of"),
            ("total_yoy_pct", "float", "percent", "change from the same day a year earlier"),
            ("total_3m_pct", "float", "percent", "change from 91 days earlier"),
            ("total_vs_feb2020_pct", "float", "percent", "change from the 1 Feb 2020 baseline"),
            ("total_peak_index", "float", "index, 1 Feb 2020 = 100", "highest daily value since 2020"),
            ("total_peak_date", "date", "", "day of that peak"),
            ("total_vs_peak_pct", "float", "percent", "change from the peak"),
            ("new_index", "float", "index, 1 Feb 2020 = 100", "postings 7 days old or less on as_of"),
            ("new_yoy_pct", "float", "percent", "change in new postings from a year earlier"),
            ("posted_wage_growth_yoy_pct", "float", "percent", "year-over-year growth in wages advertised in postings, 3-month average, from the Indeed wage tracker; empty where Indeed publishes none for the sector"),
            ("posted_wage_month", "string", "YYYY-MM", "month of that wage figure"),
        ),
        SOURCE + " job postings tracker and wage tracker", TRACKER_URL, as_of, count, license_name=LICENSE, fetched_at=meta["fetched_at"], built_by="scripts/ingest/ent/market_indeed.py",
        coverage={"sectors": len(latest_rows), "with_wage_growth": sum(1 for r in latest_rows if r[11] is not None)},
        notes="The index measures the change in postings volume on Indeed, not a count of jobs. Wage tracker sector names match the postings tracker for most sectors only.",
    )

    with open(os.path.join(HERE, "config", "indeed_sector_soc.json"), "r", encoding="utf-8") as handle:
        rules = json.load(handle)["rules"]
    lookup = soc.longest_prefix(rules)
    crosswalk_rows = []
    for code, title in sorted(soc.detailed().items()):
        rule = lookup(code)
        if rule and rule[1] not in names:
            raise SystemExit(f"crosswalk names an unknown Indeed sector: {rule[1]}")
        crosswalk_rows.append([code, title, rule[1] if rule else "", rule[2] if rule else "", rule[0] if rule else ""])
    count = stage.write_csv("market/indeed_sector_soc.csv", ["soc", "soc_title", "indeed_sector", "confidence", "rule_prefix"], crosswalk_rows)
    mapped = sum(1 for r in crosswalk_rows if r[2])
    stage.register(
        "market/indeed_sector_soc", "market/indeed_sector_soc.csv", ["soc"],
        stage.columns(
            ("soc", "string", "", "SOC 2018 detailed occupation"),
            ("soc_title", "string", "", ""),
            ("indeed_sector", "string", "", "Indeed occupational sector whose postings trend stands in for this occupation; empty when none fits"),
            ("confidence", "string", "", "high or medium (see notes)"),
            ("rule_prefix", "string", "", "the SOC prefix rule that matched"),
        ),
        "curated crosswalk, scripts/ingest/ent/config/indeed_sector_soc.json", TRACKER_URL, as_of, count, license_name="project file", built_by="scripts/ingest/ent/market_indeed.py",
        coverage={"soc_detailed": len(crosswalk_rows), "mapped": mapped, "high": sum(1 for r in crosswalk_rows if r[3] == "high"), "sectors_used": len({r[2] for r in crosswalk_rows if r[2]})},
        notes="Indeed publishes no SOC crosswalk; this one is hand-built from sector names and Indeed's sample titles. high = an example title of the sector or an unambiguous member; medium = plausible, another sector could hold it. Treat the postings trend as evidence about the occupation group, never about one company.",
    )

    us = load(file("aggregate_job_postings_US.csv"), ["variable"], "indeed_job_postings_index_SA")
    us_nsa = load(file("aggregate_job_postings_US.csv"), ["variable"], "indeed_job_postings_index_NSA")
    ai = Series()
    with open(file("AI_posting.csv"), "r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["jobcountry"] == "US":
                ai.add(parse_day(row["date"]), number(row["AI_share_postings"]))
    total_sa = us[("total postings",)].monthly()
    new_sa = us[("new postings",)].monthly()
    total_nsa = us_nsa[("total postings",)].monthly()
    ai_monthly = ai.monthly()
    us_rows = []
    for month in sorted(set(total_sa) | set(ai_monthly)):
        us_rows.append([month, total_sa.get(month, (None,))[0], total_nsa.get(month, (None,))[0], new_sa.get(month, (None,))[0], ai_monthly.get(month, (None,))[0]])
    count = stage.write_csv("market/indeed_us_monthly.csv", ["month", "total_index_sa", "total_index_nsa", "new_index_sa", "ai_share_pct"], us_rows)
    ai_end = ai.last()
    ai_year_ago = ai.at_or_before(ai_end - timedelta(days=365))
    stage.register(
        "market/indeed_us_monthly", "market/indeed_us_monthly.csv", ["month"],
        stage.columns(
            ("month", "string", "YYYY-MM", "calendar month"),
            ("total_index_sa", "float", "index, 1 Feb 2020 = 100", "all US postings, seasonally adjusted, monthly mean of the daily index"),
            ("total_index_nsa", "float", "index, 1 Feb 2020 = 100", "not seasonally adjusted"),
            ("new_index_sa", "float", "index, 1 Feb 2020 = 100", "new postings, seasonally adjusted"),
            ("ai_share_pct", "float", "percent of postings", "share of US postings containing AI terms (machine learning, artificial intelligence, data science and similar), monthly mean of the daily 7-day average; series starts 2019-01"),
        ),
        SOURCE + " job postings tracker and AI tracker", "https://github.com/hiring-lab/ai-tracker", max(as_of, ai_end.isoformat()), count, license_name=LICENSE, fetched_at=stage.source_meta(file("AI_posting.csv"))["fetched_at"], built_by="scripts/ingest/ent/market_indeed.py",
        coverage={"first_month": us_rows[0][0], "latest_month": us_rows[-1][0]},
        notes="The AI share is national only; Indeed does not publish it by sector or place in this repository, and the generative-AI file its README names is not in the repository.",
        extra={"latest": {"ai_share_as_of": ai_end.isoformat(), "ai_share_pct": round(ai.days[ai_end], 3), "ai_share_year_ago_pct": round(ai_year_ago, 3) if ai_year_ago else None, "postings_as_of": as_of, "total_index_sa": us[("total postings",)].summary()["index"], "total_yoy_pct": round(us[("total postings",)].summary()["yoy_pct"], 2)}},
    )

    states = load(file("state_job_postings_us.csv"), ["state"], "indeed_job_postings_index")
    metros = {}
    metro_names = {}
    with open(file("metro_job_postings_us.csv"), "r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            code = row["cbsa_code"].strip()
            metros.setdefault(code, Series()).add(parse_day(row["date"]), number(row["indeed_job_postings_index"]))
            metro_names[code] = row["metro"]
    place_monthly = []
    place_latest = []
    for (state,), series in sorted(states.items()):
        code = state.upper()
        for month, (value, days) in sorted(series.monthly().items()):
            place_monthly.append(["state", code, month, value, days])
        summary = series.summary()
        place_latest.append(["state", code, code, summary["as_of"], summary["index"], summary["yoy_pct"], summary["chg_3m_pct"], summary["vs_feb2020_pct"], summary["vs_peak_pct"]])
    for code, series in sorted(metros.items()):
        for month, (value, days) in sorted(series.monthly().items()):
            place_monthly.append(["metro", code, month, value, days])
        summary = series.summary()
        place_latest.append(["metro", code, metro_names[code], summary["as_of"], summary["index"], summary["yoy_pct"], summary["chg_3m_pct"], summary["vs_feb2020_pct"], summary["vs_peak_pct"]])
    count = stage.write_csv("place/indeed_place_monthly.csv", ["geo_type", "geo", "month", "total_index", "days"], place_monthly)
    place_meta = stage.source_meta(file("metro_job_postings_us.csv"), file("state_job_postings_us.csv"))
    stage.register(
        "place/indeed_place_monthly", "place/indeed_place_monthly.csv", ["geo_type", "geo", "month"],
        stage.columns(
            ("geo_type", "string", "", "state or metro"),
            ("geo", "string", "", "USPS state code, or CBSA code"),
            ("month", "string", "YYYY-MM", "calendar month"),
            ("total_index", "float", "index, 1 Feb 2020 = 100", "all postings in the place, seasonally adjusted, monthly mean of the daily index"),
            ("days", "int", "days", "daily observations in the month"),
        ),
        SOURCE + " job postings tracker", TRACKER_URL, as_of, count, license_name=LICENSE, fetched_at=place_meta["fetched_at"], built_by="scripts/ingest/ent/market_indeed.py",
        coverage={"states": len(states), "metros": len(metros)},
        notes="All occupations combined; Indeed does not publish sector by place.",
    )
    count = stage.write_csv("place/indeed_place_latest.csv", ["geo_type", "geo", "geo_name", "as_of", "total_index", "total_yoy_pct", "total_3m_pct", "total_vs_feb2020_pct", "total_vs_peak_pct"], place_latest)
    stage.register(
        "place/indeed_place_latest", "place/indeed_place_latest.csv", ["geo_type", "geo"],
        stage.columns(
            ("geo_type", "string", "", "state or metro"),
            ("geo", "string", "", "USPS state code, or CBSA code"),
            ("geo_name", "string", "", "state code or Indeed's metro name"),
            ("as_of", "date", "", "last day in the data"),
            ("total_index", "float", "index, 1 Feb 2020 = 100", "all postings, seasonally adjusted, 7-day trailing average"),
            ("total_yoy_pct", "float", "percent", "change from a year earlier"),
            ("total_3m_pct", "float", "percent", "change from 91 days earlier"),
            ("total_vs_feb2020_pct", "float", "percent", "change from the 1 Feb 2020 baseline"),
            ("total_vs_peak_pct", "float", "percent", "change from the place's own peak"),
        ),
        SOURCE + " job postings tracker", TRACKER_URL, as_of, count, license_name=LICENSE, fetched_at=place_meta["fetched_at"], built_by="scripts/ingest/ent/market_indeed.py",
        coverage={"states": len(states), "metros": len(metros)},
    )
    sys.stderr.write(f"indeed: {len(names)} sectors, {len(states)} states, {len(metros)} metros, as of {as_of}; AI share {ai.days[ai_end]:.2f}% on {ai_end}\n")


if __name__ == "__main__":
    main()
