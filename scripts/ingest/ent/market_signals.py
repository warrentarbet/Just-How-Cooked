#!/usr/bin/env python3
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import net, stage

SELF = "scripts/ingest/ent/market_signals.py"
OWNERSHIPS = ("5", "1", "2", "3")
SIGNALS = [
    ("ai_use_pct", "float", "percent of firms", "firms using AI in any business function, mean of the six latest BTOS waves"),
    ("ai_use_next_6m_pct", "float", "percent of firms", "firms expecting to use AI in the next six months, mean of the six latest waves"),
    ("ai_use_change_pts", "float", "percentage points", "change in AI use between the first six and the latest six waves of the current question wording (about one year)"),
    ("ai_headcount_decreased_pct", "float", "percent of firms", "firms reporting that AI decreased their headcount, latest wave; a share of all firms"),
    ("ai_hiring_decreased_pct", "float", "percent of firms", "firms reporting that AI decreased their hiring, latest wave; a share of all firms"),
    ("openings_rate", "float", "percent of employment", "JOLTS job openings rate, three-month mean"),
    ("openings_rate_year_ago", "float", "percent of employment", "same three months a year earlier"),
    ("openings_rate_2019", "float", "percent of employment", "2019 mean"),
    ("hires_rate", "float", "percent of employment", "JOLTS hires rate, three-month mean"),
    ("hires_rate_year_ago", "float", "percent of employment", "same three months a year earlier"),
    ("hires_rate_2019", "float", "percent of employment", "2019 mean"),
    ("layoffs_rate", "float", "percent of employment", "JOLTS layoffs and discharges rate, three-month mean"),
    ("layoffs_rate_year_ago", "float", "percent of employment", "same three months a year earlier"),
    ("layoffs_rate_2019", "float", "percent of employment", "2019 mean"),
    ("quits_rate", "float", "percent of employment", "JOLTS quits rate, three-month mean"),
    ("quits_rate_2019", "float", "percent of employment", "2019 mean"),
    ("employment", "int", "jobs", "QCEW employment, all ownerships, latest quarter"),
    ("employment_yoy_pct", "float", "percent", "QCEW employment change over the year"),
    ("wage_yoy_pct", "float", "percent", "QCEW average weekly wage change over the year, employment-weighted across ownerships"),
    ("employment_change_3y_pct", "float", "percent", "QCEW annual average employment, latest year against three years earlier"),
]


def number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def load():
    btos = {row["geo"]: row for row in stage.read_csv("market/btos_ai_latest.csv") if row["geo_type"] == "sector"}
    national = next((row for row in stage.read_csv("market/btos_ai_latest.csv") if row["geo_type"] == "national"), None)
    jolts = {row["jolts_industry"]: row for row in stage.read_csv("market/jolts_industry_latest.csv")}
    qcew = {}
    period = ""
    for row in stage.read_csv("market/qcew_industry_area.csv"):
        if row["area_type"] == "us" and row["own"] in OWNERSHIPS and row["suppressed"] != "1":
            qcew.setdefault(row["naics"], []).append(row)
            period = max(period, row["period"])
    annual = {}
    for row in stage.read_csv("market/qcew_industry_annual.csv"):
        if row["area_type"] == "us" and row["own"] in OWNERSHIPS and row["employment"]:
            slot = annual.setdefault(row["naics"], {})
            slot[row["year"]] = slot.get(row["year"], 0) + int(row["employment"])
    challenger = {}
    for row in stage.read_csv("market/challenger_industry_monthly.csv"):
        challenger.setdefault(row["challenger_industry"], {})[row["month"]] = row
    return btos, national, jolts, qcew, annual, challenger, period


def qcew_figures(rows, years):
    out = {"employment": None, "employment_yoy_pct": None, "wage_yoy_pct": None, "employment_change_3y_pct": None}
    usable = [(int(r["employment"]), number(r["employment_yoy_pct"]), number(r["wage_yoy_pct"])) for r in rows or [] if r["employment"]]
    if usable:
        total = sum(u[0] for u in usable)
        out["employment"] = total
        with_change = [u for u in usable if u[1] is not None and u[1] > -100]
        if with_change:
            now = sum(u[0] for u in with_change)
            before = sum(u[0] / (1 + u[1] / 100.0) for u in with_change)
            out["employment_yoy_pct"] = round((now / before - 1) * 100, 2) if before else None
        with_wage = [u for u in usable if u[2] is not None]
        if with_wage:
            out["wage_yoy_pct"] = round(sum(u[0] * u[2] for u in with_wage) / sum(u[0] for u in with_wage), 2)
    if years:
        latest = max(years)
        base = str(int(latest) - 3)
        if base in years and years[base]:
            out["employment_change_3y_pct"] = round((years[latest] / years[base] - 1) * 100, 2)
    return out


def challenger_figures(by_month):
    if not by_month:
        return {"cuts_12m": None, "cuts_ytd": None, "cuts_ytd_prior_year": None}, ""
    latest = max(by_month)
    months = sorted(by_month)[-12:]
    row = by_month[latest]
    return {
        "cuts_12m": sum(int(by_month[m]["job_cuts"] or 0) for m in months) if len(months) == 12 else None,
        "cuts_ytd": int(row["job_cuts_ytd"]) if row["job_cuts_ytd"] else None,
        "cuts_ytd_prior_year": int(row["job_cuts_ytd_prior_year"]) if row["job_cuts_ytd_prior_year"] else None,
    }, latest


def signals_for(btos_row, jolts_row, qcew_part):
    out = {}
    out["ai_use_pct"] = number(btos_row["use_now_avg6_pct"]) if btos_row else None
    out["ai_use_next_6m_pct"] = number(btos_row["use_next_6m_avg6_pct"]) if btos_row else None
    out["ai_use_change_pts"] = number(btos_row["use_now_change_pts"]) if btos_row else None
    out["ai_headcount_decreased_pct"] = number(btos_row["headcount_decreased_pct"]) if btos_row else None
    out["ai_hiring_decreased_pct"] = number(btos_row["hiring_decreased_pct"]) if btos_row else None
    for prefix in ("openings", "hires", "layoffs"):
        out[prefix + "_rate"] = number(jolts_row[prefix + "_rate_3m"]) if jolts_row else None
        out[prefix + "_rate_year_ago"] = number(jolts_row[prefix + "_rate_3m_year_ago"]) if jolts_row else None
        out[prefix + "_rate_2019"] = number(jolts_row[prefix + "_rate_2019"]) if jolts_row else None
    out["quits_rate"] = number(jolts_row["quits_rate_3m"]) if jolts_row else None
    out["quits_rate_2019"] = number(jolts_row["quits_rate_2019"]) if jolts_row else None
    out.update(qcew_part)
    return out


def main():
    btos, national, jolts, qcew, annual, challenger, qcew_period = load()
    btos_date = national["latest_ref_end"] if national else ""
    jolts_month = max((row["latest_month"] for row in jolts.values()), default="")
    challenger_month = ""
    cache = {}

    def combo(btos_sector, jolts_industry, qcew_naics):
        key = (btos_sector, jolts_industry, qcew_naics)
        if key not in cache:
            cache[key] = signals_for(btos.get(btos_sector), jolts.get(jolts_industry), qcew_figures(qcew.get(qcew_naics), annual.get(qcew_naics)))
        return cache[key]

    names = [s[0] for s in SIGNALS]
    rows = []
    for row in stage.read_csv("market/naics_map.csv"):
        values = combo(row["btos_sector"], row["jolts_industry"], row["qcew_naics"])
        cuts, month = challenger_figures(challenger.get(row["challenger_industry"]))
        challenger_month = max(challenger_month, month)
        rows.append([row["naics"], row["btos_sector"], row["jolts_industry"], row["qcew_naics"], row["challenger_industry"]] + [values[n] for n in names] + [cuts["cuts_12m"], cuts["cuts_ytd"], cuts["cuts_ytd_prior_year"]])
    header = ["naics", "btos_sector", "jolts_industry", "qcew_naics", "challenger_industry"] + names + ["challenger_cuts_12m", "challenger_cuts_ytd", "challenger_cuts_ytd_prior_year"]
    count = stage.write_csv("market/industry_signals.csv", header, rows)
    dates = {"btos_ref_end": btos_date, "jolts_month": jolts_month, "qcew_period": qcew_period, "challenger_month": challenger_month}
    common = [("challenger_cuts_12m", "int", "announced job cuts", "Challenger announced cuts in the industry over the twelve latest months"),
              ("challenger_cuts_ytd", "int", "announced job cuts", "announced cuts this calendar year through the latest month"),
              ("challenger_cuts_ytd_prior_year", "int", "announced job cuts", "the same months of the prior year")]
    stage.register(
        "market/industry_signals", "market/industry_signals.csv", ["naics"],
        stage.columns(
            ("naics", "string", "", "NAICS code as in market/naics_map: any 2022 code of two to six digits, or a retired 2017 six-digit code"),
            ("btos_sector", "string", "", "BTOS sector the AI figures come from"), ("jolts_industry", "string", "", "JOLTS industry the turnover rates come from"),
            ("qcew_naics", "string", "", "QCEW industry the employment figures come from"), ("challenger_industry", "string", "", "Challenger industry the cut counts come from"),
            *SIGNALS, *common,
        ),
        "derived from market/btos_ai_latest, market/jolts_industry_latest, market/qcew_industry_area, market/qcew_industry_annual and market/challenger_industry_monthly through market/naics_map", "", btos_date, count,
        license_name="U.S. government works, public domain; Challenger figures quoted from its public reports", built_by=SELF, extra={"latest": dates},
        coverage={"naics_codes": count, "with_ai_use": sum(1 for r in rows if r[5] is not None), "with_jolts": sum(1 for r in rows if r[10] is not None), "with_qcew": sum(1 for r in rows if r[21] is not None)},
        notes="One lookup from a company's NAICS code (companies/identity.naics) to every industry signal. Each source publishes at its own grain, so many codes share the same figures: AI use is by NAICS sector (20 values), JOLTS by 28 industries, QCEW by the closest of 75 industries. Public administration has no BTOS figure. Dates of each source are in the manifest field latest.",
    )

    sector_rows = []
    grouped = {}
    for row in stage.read_csv("market/sector_map.csv"):
        grouped.setdefault(row["sector"], []).append(row)
    for sector, parts in grouped.items():
        blended = []
        for name in names:
            pairs = []
            for part in parts:
                value = combo(part["btos_sector"], part["jolts_industry"], part["qcew_naics"])[name]
                if value is not None:
                    pairs.append((float(part["weight"]), value))
            if not pairs:
                blended.append(None)
            elif name == "employment":
                blended.append(int(sum(value for _, value in pairs)))
            else:
                blended.append(round(sum(w * v for w, v in pairs) / sum(w for w, _ in pairs), 3))
        industries = json.loads(parts[0]["challenger_industries"])
        totals = {"cuts_12m": 0, "cuts_ytd": 0, "cuts_ytd_prior_year": 0}
        seen = {"cuts_12m": False, "cuts_ytd": False, "cuts_ytd_prior_year": False}
        for industry in industries:
            cuts, _ = challenger_figures(challenger.get(industry))
            for key, value in cuts.items():
                if value is not None:
                    totals[key] += value
                    seen[key] = True
        sector_rows.append([sector, parts[0]["sector_label"]] + blended + [totals[k] if seen[k] else None for k in ("cuts_12m", "cuts_ytd", "cuts_ytd_prior_year")] + [industries])
    sector_header = ["sector", "sector_label"] + names + ["challenger_cuts_12m", "challenger_cuts_ytd", "challenger_cuts_ytd_prior_year", "challenger_industries"]
    count = stage.write_csv("market/sector_signals.csv", sector_header, sector_rows)
    stage.register(
        "market/sector_signals", "market/sector_signals.csv", ["sector"],
        stage.columns(
            ("sector", "string", "", "one of the site's ten company sectors"), ("sector_label", "string", "", ""),
            *[(n, t, u, d + ("; summed over the sector's NAICS mix, which can overlap with another sector's" if n == "employment" else "; weighted by the sector's default NAICS mix")) for n, t, u, d in SIGNALS],
            *common, ("challenger_industries", "json", "", "Challenger industries summed for the sector"),
        ),
        "derived from market/industry_signals through market/sector_map", "", btos_date, count, license_name="U.S. government works, public domain; Challenger figures quoted from its public reports", built_by=SELF, extra={"latest": dates},
        coverage={"sectors": count},
        notes="The fallback when a company has no NAICS code of its own: the site sector's default industry mix. tech and ai share most of their mix, so their figures are close by construction; a company's own NAICS through market/industry_signals is always the better source.",
    )
    sys.stderr.write(f"signals: {len(rows)} NAICS codes, {len(sector_rows)} sectors; dates {dates}\n")


if __name__ == "__main__":
    main()
