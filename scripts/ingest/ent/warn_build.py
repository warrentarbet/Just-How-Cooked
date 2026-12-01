#!/usr/bin/env python3
import csv
import hashlib
import io
import json
import os
import re
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import company, geo, net, paths, stage, xlsx

SELF = "scripts/ingest/ent/warn_build.py"
OPEN_URL = "https://raw.githubusercontent.com/APVentureEngine/warn-act-notices/main/data/warn_notices.csv"
OPEN_COVERAGE = "https://raw.githubusercontent.com/APVentureEngine/warn-act-notices/main/data/coverage.json"
MONITOR_URL = "https://raw.githubusercontent.com/bilalahamad0/warn/main/data/warn_national.json"
CA_URL = "https://edd.ca.gov/siteassets/files/jobs_and_training/warn/warn_report1.xlsx"
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")
TYPE_WORDS = [("clos", "closure"), ("layoff", "layoff"), ("lay off", "layoff"), ("reduction", "layoff"), ("relocation", "relocation")]


def fetch():
    out = {}
    out["open"] = net.fetch(OPEN_URL, os.path.join(paths.source_dir("warn_open"), "warn_notices.csv"), max_age_days=1)
    net.fetch(OPEN_COVERAGE, os.path.join(paths.source_dir("warn_open"), "coverage.json"), max_age_days=1)
    out["monitor"] = net.fetch(MONITOR_URL, os.path.join(paths.source_dir("warn_monitor"), "warn_national.json"), max_age_days=1)
    out["ca"] = net.fetch(CA_URL, os.path.join(paths.source_dir("warn_ca"), "warn_report1.xlsx"), max_age_days=1)
    return out


def day(value):
    text = str(value or "").strip()
    return text[:10] if DATE.match(text) and "1985" <= text[:4] <= "2030" else ""


def count(value):
    try:
        number = int(float(str(value).replace(",", "")))
    except (TypeError, ValueError):
        return None
    return number if 0 < number < 200000 else None


def kind(text):
    lowered = str(text or "").lower()
    found = ""
    for word, label in TYPE_WORDS:
        if word in lowered:
            found = label
            break
    if "temporar" in lowered:
        found = (found or "layoff") + ", temporary"
    return found


def clean_company(name):
    text = re.sub(r"\s+", " ", str(name or "")).strip()
    return text


def read_sources(files):
    records = []
    with open(files["open"], "rb") as handle:
        text = handle.read().replace(b"\x00", b"").decode("utf-8", "replace")
    for row in csv.DictReader(io.StringIO(text)):
        state = (row.get("state") or "").strip().upper()
        name = clean_company(row.get("company"))
        if len(state) != 2 or not name:
            continue
        records.append({
            "state": state, "company": name, "canonical": clean_company(row.get("company_canonical")), "notice_date": day(row.get("notice_date")), "effective_date": day(row.get("effective_date")),
            "employees": count(row.get("employees_affected")), "type": kind(row.get("notice_type")), "city": "", "county": "", "location": clean_company(row.get("location")), "industry": "", "source": "open",
        })
    with open(files["monitor"], "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    for row in payload.get("records", []):
        state = (row.get("state") or "").strip().upper()
        name = clean_company(row.get("company"))
        if len(state) != 2 or not name:
            continue
        records.append({
            "state": state, "company": name, "canonical": "", "notice_date": day(row.get("notice_date")), "effective_date": day(row.get("effective_date")),
            "employees": count(row.get("employees")), "type": kind(row.get("layoff_type")), "city": clean_company(row.get("city")), "county": clean_company(row.get("county")),
            "location": clean_company(row.get("address")), "industry": clean_company(row.get("industry")), "source": "monitor",
        })
    header = None
    for row in xlsx.rows(files["ca"], "Detailed WARN Report "):
        cells = [str(c).strip() if c is not None else "" for c in row]
        if header is None:
            if cells and cells[0].startswith("County"):
                header = cells
            continue
        if len(cells) < 7 or not cells[4]:
            continue
        records.append({
            "state": "CA", "company": clean_company(cells[4]), "canonical": "", "notice_date": day(cells[1]), "effective_date": day(cells[3]), "employees": count(cells[6]),
            "type": kind(cells[5]), "city": "", "county": cells[0], "location": cells[7] if len(cells) > 7 else "", "industry": cells[8] if len(cells) > 8 else "", "source": "ca_edd",
        })
    return records, payload.get("last_updated", "")


def merge(records):
    groups = {}
    for record in records:
        anchor = record["notice_date"] or ("eff:" + record["effective_date"])
        if anchor == "eff:":
            continue
        groups.setdefault((record["state"], anchor, record["employees"]), []).append(record)
    merged = []
    for (state, anchor, employees), members in groups.items():
        clusters = []
        for record in members:
            tokens = company.strict_tokens(record["company"].split(" - ")[0])
            placed = False
            for cluster in clusters:
                other = cluster["tokens"]
                if tokens == other or company.is_prefix(tokens, other) or company.is_prefix(other, tokens) or (tokens and other and tokens[0] == other[0] and len(set(tokens) & set(other)) >= min(len(tokens), len(other), 2)):
                    cluster["records"].append(record)
                    if len(tokens) < len(other):
                        cluster["tokens"] = tokens
                    placed = True
                    break
            if not placed:
                clusters.append({"tokens": tokens, "records": [record]})
        for cluster in clusters:
            by_source = {}
            for record in cluster["records"]:
                by_source.setdefault(record["source"], record)
            best = by_source.get("ca_edd") or by_source.get("monitor") or by_source.get("open")
            pick = lambda field: next((r[field] for r in (by_source.get("ca_edd"), by_source.get("monitor"), by_source.get("open")) if r and r[field]), "")
            name = best["company"]
            merged.append({
                "state": state, "company": name, "company_key": company.strict_key(re.sub(r"\s+-\s+.*$", "", name)), "canonical": pick("canonical"),
                "notice_date": pick("notice_date"), "effective_date": pick("effective_date"), "employees": employees, "type": pick("type"),
                "city": pick("city"), "county": pick("county"), "location": pick("location"), "industry": pick("industry"),
                "sources": "+".join(sorted(by_source)), "copies": len(cluster["records"]),
            })
    merged = second_pass(merged)
    for record in merged:
        identity = "|".join([record["state"], record["company_key"], record["notice_date"], record["effective_date"], str(record["employees"] or "")])
        record["notice_id"] = hashlib.sha1(identity.encode("utf-8")).hexdigest()[:16]
    seen = set()
    unique = []
    for record in sorted(merged, key=lambda r: (r["notice_date"] or r["effective_date"], r["state"], r["company_key"], -(r["employees"] or 0))):
        if record["notice_id"] in seen:
            continue
        seen.add(record["notice_id"])
        unique.append(record)
    return unique


def days_between(left, right):
    if not left or not right:
        return 0
    a = date(int(left[:4]), int(left[5:7]), int(left[8:10]))
    b = date(int(right[:4]), int(right[5:7]), int(right[8:10]))
    return abs((a - b).days)


def compatible(left, right):
    a, b = left.split(), right.split()
    if not a or not b:
        return False
    return a == b or company.is_prefix(a, b) or company.is_prefix(b, a) or (a[0] == b[0] and len(set(a) & set(b)) >= min(len(a), len(b), 2))


def second_pass(records):
    priority = {"ca_edd": 0, "monitor": 1, "open": 2}
    groups = {}
    for index, record in enumerate(records):
        if record["employees"] is None:
            continue
        groups.setdefault((record["state"], record["effective_date"], record["employees"]), []).append(index)
    dropped = set()
    for members in groups.values():
        if len(members) < 2:
            continue
        for position, left_index in enumerate(members):
            if left_index in dropped:
                continue
            left = records[left_index]
            for right_index in members[position + 1:]:
                if right_index in dropped:
                    continue
                right = records[right_index]
                left_sources = set(left["sources"].split("+"))
                right_sources = set(right["sources"].split("+"))
                if left_sources & right_sources:
                    continue
                if not compatible(left["company_key"], right["company_key"]):
                    continue
                if days_between(left["notice_date"], right["notice_date"]) > 10:
                    continue
                keep, lose = (left, right) if min(priority[x] for x in left_sources) <= min(priority[x] for x in right_sources) else (right, left)
                for field in ("canonical", "notice_date", "effective_date", "type", "city", "county", "location", "industry"):
                    if not keep[field] and lose[field]:
                        keep[field] = lose[field]
                keep["sources"] = "+".join(sorted(left_sources | right_sources))
                if keep is right:
                    records[left_index] = right
                    left = right
                dropped.add(right_index)
    return [record for index, record in enumerate(records) if index not in dropped]


def main():
    files = fetch()
    records, monitor_updated = read_sources(files)
    notices = merge(records)
    names = geo.state_names()
    notices = [n for n in notices if n["state"] in names]
    header = ["notice_id", "state", "company", "company_key", "company_canonical", "notice_date", "effective_date", "employees", "notice_type", "city", "county", "location", "industry", "sources"]
    rows = [[n["notice_id"], n["state"], n["company"], n["company_key"], n["canonical"], n["notice_date"], n["effective_date"], n["employees"], n["type"], n["city"], n["county"], n["location"], n["industry"], n["sources"]] for n in notices]
    total = stage.write_csv("market/warn_notices.csv", header, rows)
    latest = max((n["notice_date"] for n in notices if n["notice_date"] and n["notice_date"] <= net.now_iso()[:10]), default="")
    by_source = {}
    for n in notices:
        by_source[n["sources"]] = by_source.get(n["sources"], 0) + 1
    latest_by_state = {}
    for n in notices:
        if n["notice_date"] and n["notice_date"] <= net.now_iso()[:10] and n["notice_date"] > latest_by_state.get(n["state"], ""):
            latest_by_state[n["state"]] = n["notice_date"]
    meta = stage.source_meta(files["open"], files["monitor"], files["ca"])
    stage.register(
        "market/warn_notices", "market/warn_notices.csv", ["notice_id"],
        stage.columns(
            ("notice_id", "string", "", "stable hash of state, employer key, dates and headcount"),
            ("state", "string", "", "USPS state code of the agency that received the notice"),
            ("company", "string", "", "employer name as the state published it"),
            ("company_key", "string", "", "employer name normalized with legal suffixes and site qualifiers removed; the join key for companies/warn"),
            ("company_canonical", "string", "", "employer name as resolved by the APVentureEngine dataset, where it has one"),
            ("notice_date", "date", "", "date the notice was received or dated"),
            ("effective_date", "date", "", "first separation date stated in the notice"),
            ("employees", "int", "workers", "workers affected, as stated in the notice; empty when the state does not publish it"),
            ("notice_type", "string", "", "layoff, closure or relocation, with ', temporary' where the state says so"),
            ("city", "string", "", ""), ("county", "string", "", ""), ("location", "string", "", "site address or locality text as published"),
            ("industry", "string", "", "industry text where the state publishes one (California does)"),
            ("sources", "string", "", "which sources carry the notice: open = APVentureEngine/warn-act-notices, monitor = bilalahamad0/warn, ca_edd = California EDD report"),
        ),
        "State WARN Act notices: APVentureEngine/warn-act-notices (CC BY 4.0), bilalahamad0/warn (MIT), California EDD WARN report", "https://github.com/APVentureEngine/warn-act-notices ; https://github.com/bilalahamad0/warn ; " + CA_URL,
        latest, total, license_name="CC BY 4.0 and MIT compilations of public state records", fetched_at=meta["fetched_at"], built_by=SELF,
        coverage={"notices": total, "states": len({n["state"] for n in notices}), "by_source_set": by_source, "first_notice": min(n["notice_date"] for n in notices if n["notice_date"]), "latest_notice": latest,
                  "latest_notice_by_state": dict(sorted(latest_by_state.items())), "monitor_last_updated": monitor_updated},
        notes="One row per notice after merging the three sources on state, date, headcount and compatible employer names. The WARN Act covers employers of 100 or more for mass layoffs and closings, so small cuts and most white-collar trims at large firms never appear; states differ in what they publish and how fast. Texas and Michigan come only from the APVentureEngine file (last refreshed 2026-09-24); the Texas Workforce Commission page refuses automated clients.",
    )

    monthly = {}
    for n in notices:
        date = n["notice_date"] or n["effective_date"]
        if not date or date[:7] < "2015-01" or date > net.now_iso()[:10]:
            continue
        slot = monthly.setdefault((n["state"], date[:7]), [0, 0, 0])
        slot[0] += 1
        slot[1] += n["employees"] or 0
        slot[2] += 1 if n["employees"] else 0
    month_rows = [[state, month, values[0], values[1], values[2]] for (state, month), values in sorted(monthly.items())]
    total_months = stage.write_csv("place/warn_state_monthly.csv", ["state", "month", "notices", "employees", "notices_with_headcount"], month_rows)
    stage.register(
        "place/warn_state_monthly", "place/warn_state_monthly.csv", ["state", "month"],
        stage.columns(
            ("state", "string", "", "USPS state code"), ("month", "string", "YYYY-MM", "month of the notice date (effective date when the state gives no notice date)"),
            ("notices", "int", "notices", "WARN notices in the month"), ("employees", "int", "workers", "workers affected, summed over notices that state a headcount"),
            ("notices_with_headcount", "int", "notices", "notices that state a headcount"),
        ),
        "derived from market/warn_notices", "https://github.com/APVentureEngine/warn-act-notices ; https://github.com/bilalahamad0/warn", latest, total_months,
        license_name="CC BY 4.0 and MIT compilations of public state records", fetched_at=meta["fetched_at"], built_by=SELF,
        coverage={"states": len({r[0] for r in month_rows}), "first_month": min(r[1] for r in month_rows), "latest_month": max(r[1] for r in month_rows)},
        notes="From 2015. A month with no row had no notice on record, which for a state that publishes late is not the same as no layoffs; check latest_notice_by_state in the market/warn_notices manifest entry before reading a recent month as quiet.",
    )
    sys.stderr.write(f"warn: {total} notices after merge (from {len(records)} source rows), latest {latest}, sources {by_source}\n")


if __name__ == "__main__":
    main()
