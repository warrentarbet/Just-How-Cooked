#!/usr/bin/env python3
import json
import os
import re
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import net, paths, stage, xlsx

SOURCE = "U.S. Census Bureau, Business Trends and Outlook Survey (BTOS)"
URL = "https://www.census.gov/hfp/btos/data_downloads"
LICENSE = "U.S. government work, public domain"

SECTOR_NAMES = {
    "11": "Agriculture, Forestry, Fishing and Hunting", "21": "Mining, Quarrying, and Oil and Gas Extraction", "22": "Utilities",
    "23": "Construction", "31": "Manufacturing", "42": "Wholesale Trade", "44": "Retail Trade", "48": "Transportation and Warehousing",
    "51": "Information", "52": "Finance and Insurance", "53": "Real Estate and Rental and Leasing",
    "54": "Professional, Scientific, and Technical Services", "55": "Management of Companies and Enterprises",
    "56": "Administrative and Support and Waste Management and Remediation Services", "61": "Educational Services",
    "62": "Health Care and Social Assistance", "71": "Arts, Entertainment, and Recreation", "72": "Accommodation and Food Services",
    "81": "Other Services (except Public Administration)", "XX": "Multi-unit companies operating in several sectors",
}
SIZE_NAMES = {
    "A": "1 to 4 employees", "B": "5 to 9 employees", "C": "10 to 19 employees", "D": "20 to 49 employees",
    "E": "50 to 99 employees", "F": "100 to 249 employees", "G": "250 or more employees",
}
CURRENT = [("national", "National.xlsx"), ("sector", "Sector.xlsx"), ("state", "State.xlsx"), ("msa", "Top 25 MSA.xlsx"), ("empsize", "Employment Size Class.xlsx")]
CORE_SHEETS = [("national", "National"), ("sector", "Sector"), ("state", "State"), ("msa", "Top 25 MSA"), ("empsize", "Employment Size")]
INTELLIGENCE = re.compile(r"Artificial Intelligence|Super Intelligence")


def classify(question):
    text = question.replace("’", "'")
    if not INTELLIGENCE.search(text):
        return None, None
    wording = "goods_services" if "in producing goods or services" in text else "any_function"
    if "next six months" in text and "will be using" in text:
        return "use_next_6m", wording
    if "employees use Generative" in text:
        return "genai_employees_now", "any_function"
    if "affect the number of new employees hired" in text:
        return "effect_hiring_6m", "any_function"
    if "affect the number of employees" in text:
        return "effect_headcount_6m", "any_function"
    if "In the last two weeks, did this business use" in text:
        return "use_now", wording
    return None, None


def percent(value):
    if value is None:
        return None, False
    text = str(value).strip()
    if text in ("", ".", "N/A"):
        return None, False
    if text.upper() in ("S", "D", "X"):
        return None, True
    try:
        return float(text.rstrip("%")), False
    except ValueError:
        return None, False


def iso(value):
    if not value:
        return ""
    text = str(value).strip()
    for pattern in ("%Y-%m-%d", "%m/%d/%Y", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text, pattern).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def period_dates(path, sheet="Collection and Reference Dates"):
    out = {}
    header = None
    for row in xlsx.rows(path, sheet):
        cells = [str(c).strip() if c is not None else "" for c in row]
        if header is None:
            header = [c.lower() for c in cells]
            continue
        record = dict(zip(header, cells))
        period = record.get("smpdt", "")
        if not re.fullmatch(r"\d{6}", period):
            continue
        out[period] = {
            "collection_start": iso(record.get("collection start") or record.get("col start")),
            "collection_end": iso(record.get("col end")),
            "ref_start": iso(record.get("reference period start") or record.get("ref start")),
            "ref_end": iso(record.get("ref end")),
        }
    return out


def read_long(path, estimates_sheet, errors_sheet, stratified):
    tables = {}
    for label, sheet in (("estimate", estimates_sheet), ("se", errors_sheet)):
        header = None
        for row in xlsx.rows(path, sheet):
            if not row:
                continue
            if header is None:
                header = [str(c).strip() if c is not None else "" for c in row]
                continue
            offset = 1 if stratified else 0
            if len(row) < offset + 5:
                continue
            geo = str(row[0]).strip() if stratified else "US"
            question = row[offset + 1]
            if not question:
                continue
            key, wording = classify(question)
            if not key:
                continue
            answer = str(row[offset + 3]).strip()
            for index in range(offset + 4, min(len(row), len(header))):
                period = header[index]
                if not re.fullmatch(r"\d{6}", period):
                    continue
                value, suppressed = percent(row[index])
                if value is None and not suppressed:
                    continue
                slot = tables.setdefault((geo, key, wording, answer, period), {"question": question})
                slot[label] = value
                if label == "estimate":
                    slot["suppressed"] = suppressed
    return tables


def main():
    directory = os.path.join(paths.SOURCES, "census_btos")
    dates = {}
    dates.update(period_dates(os.path.join(directory, "AI Core Questions.xlsx")))
    dates.update(period_dates(os.path.join(directory, "National.xlsx")))
    with open(os.path.join(directory, "api_strata.json"), "r", encoding="utf-8") as handle:
        strata = json.load(handle)
    msa_codes = {s["DETAILS"]: s["STRATA_VALUE"] for s in strata if s.get("STRATA_TYPE") == "msa" and s.get("DETAILS")}
    records = []
    wording_text = {}
    files = []
    for geo_type, name in CURRENT:
        path = os.path.join(directory, name)
        files.append(path)
        table = read_long(path, "Response Estimates", "Response Standard Errors", geo_type != "national")
        for key, slot in table.items():
            records.append((geo_type,) + key + (slot,))
    core = os.path.join(directory, "AI Core Questions.xlsx")
    files.append(core)
    for geo_type, prefix in CORE_SHEETS:
        table = read_long(core, f"{prefix} Estimates", f"{prefix} SE", geo_type != "national")
        for key, slot in table.items():
            records.append((geo_type,) + key + (slot,))
    rows = []
    seen = set()
    for geo_type, geo, key, wording, answer, period, slot in records:
        if "estimate" not in slot and not slot.get("suppressed"):
            continue
        name = geo
        code = geo
        if geo_type == "sector":
            if geo not in SECTOR_NAMES:
                continue
            name = SECTOR_NAMES[geo]
        elif geo_type == "empsize":
            if geo not in SIZE_NAMES:
                continue
            name = SIZE_NAMES[geo]
        elif geo_type == "msa":
            if geo not in msa_codes:
                continue
            code = msa_codes[geo]
            name = geo.replace(" MSA", "")
        elif geo_type == "state":
            if not re.fullmatch(r"[A-Z]{2}", geo):
                continue
        elif geo_type == "national":
            name = "United States"
        identity = (geo_type, code, key, wording, answer, period)
        if identity in seen:
            continue
        seen.add(identity)
        wording_text.setdefault((key, wording), slot["question"])
        when = dates.get(period, {})
        rows.append([geo_type, code, name, period, when.get("ref_start", ""), when.get("ref_end", ""), when.get("collection_end", ""), key, wording, answer, slot.get("estimate"), slot.get("se"), bool(slot.get("suppressed"))])
    rows.sort(key=lambda r: (r[0], r[1], r[7], r[8], r[3], r[9]))
    header = ["geo_type", "geo", "geo_name", "period", "ref_start", "ref_end", "collection_end", "question", "wording", "answer", "estimate_pct", "se_pct", "suppressed"]
    count = stage.write_csv("market/btos_ai.csv", header, rows)
    meta = stage.source_meta(*files)
    latest_period = max(r[3] for r in rows)
    latest_date = dates.get(latest_period, {}).get("ref_end", "")
    geo_counts = {}
    for r in rows:
        geo_counts.setdefault(r[0], set()).add(r[1])
    stage.register(
        "market/btos_ai", "market/btos_ai.csv", ["geo_type", "geo", "period", "question", "wording", "answer"],
        stage.columns(
            ("geo_type", "string", "", "national, sector, state, msa or empsize"),
            ("geo", "string", "", "US; NAICS two-digit sector as BTOS codes it (31 = 31-33, 44 = 44-45, 48 = 48-49, XX = multi-sector); USPS state; CBSA code; size class A-G"),
            ("geo_name", "string", "", "display name of the stratum"),
            ("period", "string", "YYYYFF", "BTOS sample date: ISO year plus fortnight 01-26"),
            ("ref_start", "date", "", "first day of the two-week reference period"),
            ("ref_end", "date", "", "last day of the two-week reference period"),
            ("collection_end", "date", "", "last day of collection"),
            ("question", "string", "", "use_now, use_next_6m, genai_employees_now, effect_headcount_6m or effect_hiring_6m"),
            ("wording", "string", "", "goods_services (asked 2023-09 to 2025-09) or any_function (asked from 2025-11); the two are not comparable in level"),
            ("answer", "string", "", "answer option as published"),
            ("estimate_pct", "float", "percent of firms", "weighted share of firms giving this answer; empty when suppressed"),
            ("se_pct", "float", "percentage points", "standard error of the estimate"),
            ("suppressed", "bool", "", "1 when Census suppressed the cell"),
        ),
        SOURCE, URL, latest_date, count, license_name=LICENSE, fetched_at=meta["fetched_at"], built_by="scripts/ingest/ent/market_btos.py",
        coverage={"strata": {k: len(v) for k, v in sorted(geo_counts.items())}, "periods": len({r[3] for r in rows}), "first_period": min(r[3] for r in rows), "latest_period": latest_period},
        notes="Every wave of every recurring AI question. Level break between wordings: 'in producing goods or services' ended with period 202520, 'in any of its business functions' began with 202524; periods 202521-202523 were not collected (federal funding lapse). From 2026 the questionnaire says 'Super Intelligence or SI (formerly referred to as Artificial Intelligence or AI)'. State and MSA cells have standard errors of 2 to 6 points, so use the smoothed columns of market/btos_ai_latest for scoring.",
        extra={"question_text": {f"{k}/{w}": t for (k, w), t in sorted(wording_text.items())}},
    )

    series = {}
    for r in rows:
        if r[9] not in ("Yes", "Decreased", "Increased") or r[10] is None:
            continue
        series.setdefault((r[0], r[1], r[2]), {}).setdefault((r[7], r[8], r[9]), []).append((r[3], r[5], r[10], r[11]))
    latest_rows = []
    for (geo_type, code, name), by_question in sorted(series.items()):
        def pick(question, wording, answer):
            return sorted(by_question.get((question, wording, answer), []))

        def tail_mean(points, width):
            tail = points[-width:]
            if not tail:
                return None, None, 0
            values = [p[2] for p in tail]
            errors = [p[3] for p in tail if p[3] is not None]
            mean = sum(values) / len(values)
            pooled = (sum(e * e for e in errors) ** 0.5) / len(errors) if errors else None
            return mean, pooled, len(values)

        now = pick("use_now", "any_function", "Yes")
        nxt = pick("use_next_6m", "any_function", "Yes")
        old = pick("use_now", "goods_services", "Yes")
        old_next = pick("use_next_6m", "goods_services", "Yes")
        gen = pick("genai_employees_now", "any_function", "Yes")
        head_down = pick("effect_headcount_6m", "any_function", "Decreased")
        head_up = pick("effect_headcount_6m", "any_function", "Increased")
        hire_down = pick("effect_hiring_6m", "any_function", "Decreased")
        hire_up = pick("effect_hiring_6m", "any_function", "Increased")
        if not now and not old:
            continue
        now_mean, now_se, now_n = tail_mean(now, 6)
        first_mean, _, first_n = tail_mean(now[:6], 6)
        next_mean, _, _ = tail_mean(nxt, 6)
        old_first, _, _ = tail_mean(old[:6], 6)
        old_last, _, _ = tail_mean(old, 6)
        latest_rows.append([
            geo_type, code, name,
            now[-1][0] if now else "", now[-1][1] if now else "", now[-1][2] if now else None, now[-1][3] if now else None,
            now_mean, now_se, now_n,
            now[0][1] if now else "", first_mean, (now_mean - first_mean) if now_mean is not None and first_mean is not None and len(now) >= 12 else None, len(now),
            nxt[-1][2] if nxt else None, next_mean,
            old[0][1] if old else "", old_first, old[-1][1] if old else "", old_last, len(old),
            (old_last / old_first) if old_first and old_last and old_first > 0 and len(old) >= 12 else None,
            old_next[-1][2] if old_next else None,
            gen[-1][2] if gen else None,
            head_down[-1][2] if head_down else None, head_up[-1][2] if head_up else None,
            hire_down[-1][2] if hire_down else None, hire_up[-1][2] if hire_up else None,
        ])
    header = [
        "geo_type", "geo", "geo_name", "latest_period", "latest_ref_end", "use_now_pct", "use_now_se",
        "use_now_avg6_pct", "use_now_avg6_se", "use_now_avg6_n",
        "any_function_first_ref_end", "use_now_first6_pct", "use_now_change_pts", "any_function_waves",
        "use_next_6m_pct", "use_next_6m_avg6_pct",
        "goods_services_first_ref_end", "goods_services_first6_pct", "goods_services_last_ref_end", "goods_services_last6_pct", "goods_services_waves",
        "goods_services_growth_ratio", "goods_services_next_6m_last_pct",
        "genai_employees_pct", "headcount_decreased_pct", "headcount_increased_pct", "hiring_decreased_pct", "hiring_increased_pct",
    ]
    count = stage.write_csv("market/btos_ai_latest.csv", header, latest_rows)
    stage.register(
        "market/btos_ai_latest", "market/btos_ai_latest.csv", ["geo_type", "geo"],
        stage.columns(
            ("geo_type", "string", "", "national, sector, state, msa or empsize"),
            ("geo", "string", "", "same codes as market/btos_ai"),
            ("geo_name", "string", "", ""),
            ("latest_period", "string", "YYYYFF", "latest wave with a published any_function use_now value"),
            ("latest_ref_end", "date", "", "end of that wave's reference period"),
            ("use_now_pct", "float", "percent of firms", "share of firms that used AI in any business function in the last two weeks, latest wave"),
            ("use_now_se", "float", "percentage points", "its standard error"),
            ("use_now_avg6_pct", "float", "percent of firms", "mean of the last six published waves (about twelve weeks); the value to score with"),
            ("use_now_avg6_se", "float", "percentage points", "standard error of that mean assuming independent waves"),
            ("use_now_avg6_n", "int", "waves", "waves in the mean (fewer than six where cells are suppressed)"),
            ("any_function_first_ref_end", "date", "", "first wave of the current wording"),
            ("use_now_first6_pct", "float", "percent of firms", "mean of the first six waves of the current wording"),
            ("use_now_change_pts", "float", "percentage points", "use_now_avg6_pct minus use_now_first6_pct; empty with fewer than twelve waves"),
            ("any_function_waves", "int", "waves", "published waves of the current wording"),
            ("use_next_6m_pct", "float", "percent of firms", "share expecting to use AI in the next six months, latest wave"),
            ("use_next_6m_avg6_pct", "float", "percent of firms", "mean of the last six waves"),
            ("goods_services_first_ref_end", "date", "", "first wave of the earlier wording (use in producing goods or services)"),
            ("goods_services_first6_pct", "float", "percent of firms", "mean of its first six waves"),
            ("goods_services_last_ref_end", "date", "", "last wave of the earlier wording"),
            ("goods_services_last6_pct", "float", "percent of firms", "mean of its last six waves"),
            ("goods_services_waves", "int", "waves", "published waves of the earlier wording"),
            ("goods_services_growth_ratio", "float", "ratio", "goods_services_last6_pct divided by goods_services_first6_pct: growth over the two years 2023-09 to 2025-09; empty with fewer than twelve published waves"),
            ("goods_services_next_6m_last_pct", "float", "percent of firms", "expected use in the next six months, last wave of the earlier wording"),
            ("genai_employees_pct", "float", "percent of firms", "share whose employees used generative AI for work in the last two weeks, latest wave"),
            ("headcount_decreased_pct", "float", "percent of firms", "share reporting AI use decreased total headcount in the last six months, latest wave"),
            ("headcount_increased_pct", "float", "percent of firms", "share reporting it increased headcount"),
            ("hiring_decreased_pct", "float", "percent of firms", "share reporting AI use decreased the number of new hires in the last six months"),
            ("hiring_increased_pct", "float", "percent of firms", "share reporting it increased new hires"),
        ),
        SOURCE, URL, latest_date, count, license_name=LICENSE, fetched_at=meta["fetched_at"], built_by="scripts/ingest/ent/market_btos.py",
        coverage={"strata": {k: sum(1 for r in latest_rows if r[0] == k) for k in sorted({r[0] for r in latest_rows})}},
        notes="One row per stratum, derived from market/btos_ai. MSA rows cover the 25 largest metros only. Headcount and hiring effect questions started in period 202622 and are shares of all firms, not of AI users.",
    )

    supplement = os.path.join(directory, "AI_Supplement_Table_2026.xlsx")
    scopes = {
        "1": "all firms", "2": "firms using AI in any business function", "3": "firms using AI for tasks previously done by employees",
        "4": "firms whose employees use generative AI", "5": "firms planning to use AI in the next six months", "6": "firms not planning to use AI in the next six months",
    }
    supplement_rows = []
    for geo_type, prefix, stratified in (("national", "National", False), ("sector", "Sector", True), ("state", "State", True), ("empsize", "Employment", True)):
        tables = {}
        for label, sheet in (("estimate", f"{prefix} Response Estimates"), ("se", f"{prefix} Standard Errors")):
            first = True
            for row in xlsx.rows(supplement, sheet):
                if first:
                    first = False
                    continue
                offset = 1 if stratified else 0
                if len(row) < offset + 5 or not row[offset + 2]:
                    continue
                geo = str(row[0]).strip() if stratified else "US"
                scope = str(row[offset]).strip()
                question_id = str(row[offset + 1]).strip()
                question = str(row[offset + 2]).strip()
                answer_id = str(row[offset + 3]).strip()
                answer = str(row[offset + 4]).strip()
                values = list(row[offset + 5:]) + [None] * 4
                single, single_suppressed = percent(values[0])
                yes, yes_suppressed = percent(values[1])
                no, _ = percent(values[2])
                unknown, _ = percent(values[3])
                slot = tables.setdefault((geo, scope, question_id, answer_id), {"question": question, "answer": answer})
                slot[label] = single if single is not None else yes
                if label == "estimate":
                    slot["no"] = no
                    slot["unknown"] = unknown
                    slot["suppressed"] = single_suppressed or yes_suppressed
        for (geo, scope, question_id, answer_id), slot in tables.items():
            name = geo
            if geo_type == "sector":
                if geo not in SECTOR_NAMES:
                    continue
                name = SECTOR_NAMES[geo]
            elif geo_type == "empsize":
                if geo not in SIZE_NAMES:
                    continue
                name = SIZE_NAMES[geo]
            elif geo_type == "state" and not re.fullmatch(r"[A-Z]{2}", geo):
                continue
            elif geo_type == "national":
                name = "United States"
            supplement_rows.append([geo_type, geo, name, int(question_id), slot["question"], scope, scopes.get(scope, ""), int(answer_id), slot["answer"], slot.get("estimate"), slot.get("se"), slot.get("no"), slot.get("unknown"), bool(slot.get("suppressed"))])
    supplement_rows.sort(key=lambda r: (r[0], r[1], r[3], r[7]))
    header = ["geo_type", "geo", "geo_name", "question_id", "question", "scope", "scope_text", "answer_id", "answer", "estimate_pct", "se_pct", "no_pct", "dont_know_pct", "suppressed"]
    count = stage.write_csv("market/btos_ai_supplement.csv", header, supplement_rows)
    supplement_meta = stage.source_meta(supplement)
    stage.register(
        "market/btos_ai_supplement", "market/btos_ai_supplement.csv", ["geo_type", "geo", "question_id", "answer_id"],
        stage.columns(
            ("geo_type", "string", "", "national, sector, state or empsize"),
            ("geo", "string", "", "same codes as market/btos_ai"),
            ("geo_name", "string", "", ""),
            ("question_id", "int", "", "supplement question number 1-13"),
            ("question", "string", "", "question text as published"),
            ("scope", "string", "", "population the share is of, code 1-6"),
            ("scope_text", "string", "", "that population in words"),
            ("answer_id", "int", "", ""),
            ("answer", "string", "", "answer option or business function"),
            ("estimate_pct", "float", "percent of firms in scope", "share selecting the answer; for the by-function questions 2 and 12 this is the share answering yes"),
            ("se_pct", "float", "percentage points", "standard error"),
            ("no_pct", "float", "percent of firms in scope", "share answering no (questions 2 and 12 only)"),
            ("dont_know_pct", "float", "percent of firms in scope", "share answering do not know (questions 2 and 12 only)"),
            ("suppressed", "bool", "", "1 when Census suppressed the cell"),
        ),
        SOURCE + ", AI supplement 2026", URL, "2026", count, license_name=LICENSE, fetched_at=supplement_meta["fetched_at"], built_by="scripts/ingest/ent/market_btos.py",
        coverage={"strata": {k: len({r[1] for r in supplement_rows if r[0] == k}) for k in sorted({r[0] for r in supplement_rows})}, "questions": len({r[3] for r in supplement_rows})},
        notes="One-time supplement. Question 2 gives AI use by business function (sales and marketing, finance and accounting, human resources, IT, customer service and so on), which lines up with role families. Question 3 gives the share of AI-using firms that had AI perform a task previously done by an employee; question 6 the effect on total employment. Read the scope before comparing shares.",
    )
    sys.stderr.write(f"btos: {len(rows)} long rows, {len(latest_rows)} strata, {len(supplement_rows)} supplement rows, latest {latest_period} ({latest_date})\n")


if __name__ == "__main__":
    main()
