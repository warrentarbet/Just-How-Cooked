#!/usr/bin/env python3
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import company, net, paths, stage

SELF = "scripts/ingest/ent/companies_warn.py"
HIGH = 0.9
TAIL = {"bank", "services", "service", "stores", "store", "distribution", "fulfillment", "center", "centers", "technologies", "technology", "usa", "us", "america", "north", "corporation", "healthcare", "health", "medical",
        "financial", "logistics", "supply", "chain", "manufacturing", "operations", "retail", "wholesale", "restaurants", "hotels", "hotel", "airlines", "foods", "brands", "group", "holdings", "international", "global",
        "solutions", "systems", "digital", "media", "entertainment", "studios", "pharmaceuticals", "labs", "laboratories", "hospital", "hospitals", "clinic", "insurance", "mortgage", "advisors", "securities", "capital",
        "warehouse", "plant", "facility", "division", "dc", "fc", "and", "of", "the", "com", "energy", "automotive", "motors", "aerospace", "defense", "sciences", "networks", "communications", "wireless", "home", "direct"}


PLACE_WORDS = {"university", "state", "city", "county", "college", "school", "national", "american", "united", "us", "u", "federal", "department", "los", "las", "new", "san", "santa", "north", "south", "east", "west",
               "saint", "st", "first", "general", "international", "global", "pacific", "atlantic", "central", "southern", "northern", "eastern", "western", "midwest", "texas", "california", "florida", "ohio", "michigan"}


def note(message):
    sys.stderr.write(message + "\n")


def shift_month(month, delta):
    index = int(month[:4]) * 12 + int(month[5:7]) - 1 + delta
    return f"{index // 12}-{index % 12 + 1:02d}"


def main():
    with open(os.path.join(paths.SOURCES, "dol_oflc", "company_keys.json"), "r", encoding="utf-8") as handle:
        keys = json.load(handle)
    owners = {}
    ambiguous = 0
    for key, claims in keys.items():
        claims = sorted(claims, key=lambda c: (-c[1], -c[3], c[0]))
        if len(claims) > 1 and claims[0][1] == claims[1][1] and claims[0][0] != claims[1][0]:
            names = {c[2] for c in claims if c[1] == claims[0][1]}
            if "company name" in names and sum(1 for c in claims if c[2] == "company name") == 1:
                claims = [c for c in claims if c[2] == "company name"]
            else:
                ambiguous += 1
                continue
        owners[key] = (claims[0][0], claims[0][1], claims[0][2], claims[0][4] if len(claims[0]) > 4 else "")
    by_first = {}
    for key, owner in owners.items():
        tokens = key.split()
        if len(tokens) >= 2 and owner[1] >= HIGH and "alias" not in owner[2] and owner[3] != "public" and tokens[0] not in PLACE_WORDS and tokens[-1] not in ("county", "university", "college"):
            by_first.setdefault(tokens[0], []).append((tokens, owner))
    for options in by_first.values():
        options.sort(key=lambda o: -len(o[0]))

    matched = []
    with open(os.path.join(paths.STAGE, "market", "warn_notices.csv"), "r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            hit = None
            candidates = [row["company_key"]]
            canonical = company.strict_key(row["company_canonical"]) if row["company_canonical"] else ""
            if canonical and canonical != row["company_key"]:
                candidates.append(canonical)
            for key in candidates:
                owner = owners.get(key)
                if owner:
                    hit = (owner[0], owner[1], f"notice employer equals a known name of the company ({owner[2]})")
                    break
            if hit is None:
                tokens = row["company_key"].split()
                for prefix, owner in by_first.get(tokens[0] if tokens else "", []):
                    if company.is_prefix(prefix, tokens):
                        tail = tokens[len(prefix):]
                        strong = len(prefix) >= 3 or all(t in TAIL or t.isdigit() or len(t) <= 4 and any(ch.isdigit() for ch in t) for t in tail)
                        hit = (owner[0], min(owner[1], 0.9 if strong else 0.85), "notice employer starts with a known name of the company" + ("" if strong else "; the rest of the name is specific"))
                        break
            if hit:
                matched.append((hit, row))
    rows = []
    for (norm, confidence, method), row in matched:
        rows.append([norm, row["notice_id"], row["state"], row["notice_date"], row["effective_date"], row["employees"], row["notice_type"], row["company"], row["city"], row["county"], row["industry"], confidence, method, row["sources"]])
    rows.sort(key=lambda r: (r[0], r[3] or r[4], r[2], r[1]))
    header = ["norm", "notice_id", "state", "notice_date", "effective_date", "employees", "notice_type", "company_as_published", "city", "county", "industry", "match_confidence", "match_method", "sources"]
    count = stage.write_csv("companies/warn.csv", header, rows)
    latest = max((r[3] for r in rows if r[3] and r[3] <= net.now_iso()[:10]), default="")
    stage.register(
        "companies/warn", "companies/warn.csv", ["norm", "notice_id"],
        stage.columns(
            ("norm", "string", "", "normalized company name"), ("notice_id", "string", "", "notice id of market/warn_notices"), ("state", "string", "", "USPS state code"),
            ("notice_date", "date", "", "date of the notice"), ("effective_date", "date", "", "first separation date"), ("employees", "int", "workers", "workers affected, where stated"),
            ("notice_type", "string", "", "layoff, closure or relocation"), ("company_as_published", "string", "", "employer name exactly as the state published it"),
            ("city", "string", "", ""), ("county", "string", "", ""), ("industry", "string", "", ""),
            ("match_confidence", "float", "0-1", "confidence that the notice belongs to this company: 0.90-0.95 the notice employer equals the company name, the SEC or Wikidata name, an employer name on its labor filings, or an alias that starts like the company name; 0.86 it equals a brand or subsidiary alias (franchise sites file under such names); 0.90 it starts with a known non-alias name of three or more words or continues with generic site words; 0.85 it starts with a known name and continues with something specific"),
            ("match_method", "string", "", ""), ("sources", "string", "", "sources carrying the notice"),
        ),
        "market/warn_notices matched to the company index through companies/identity and companies/lca_entities", "https://github.com/APVentureEngine/warn-act-notices ; https://github.com/bilalahamad0/warn ; https://edd.ca.gov/en/jobs_and_training/layoff_services_warn", latest, count,
        license_name="CC BY 4.0 and MIT compilations of public state records", built_by=SELF,
        coverage={"notices": count, "companies": len({r[0] for r in rows}), "notices_at_0.9": sum(1 for r in rows if r[11] >= HIGH), "companies_at_0.9": len({r[0] for r in rows if r[11] >= HIGH}), "names_claimed_by_two_companies_and_dropped": ambiguous},
        notes="A notice is matched only when its employer name equals, or starts with, a name known for the company: the index name, an alias, the SEC registrant name, the Wikidata label, or an employer name on the company's labor filings. Show a notice under a company name only at 0.9 or better. Hotels, restaurants and stores run by franchisees file under the brand's name, so a match on a brand alias alone stays at 0.86 and out of the summary.",
    )
    today = net.now_iso()[:7]
    window_start = shift_month(today, -12) + "-01"
    prior_start = shift_month(today, -24) + "-01"
    summary = {}
    for row in rows:
        if row[11] < HIGH:
            slot = summary.setdefault(row[0], {"low": 0, "notices": []})
            slot["low"] += 1
            continue
        slot = summary.setdefault(row[0], {"low": 0, "notices": []})
        slot["notices"].append(row)
    summary_rows = []
    for norm, slot in sorted(summary.items()):
        notices = [n for n in slot["notices"] if (n[3] or n[4]) and (n[3] or n[4]) <= net.now_iso()[:10]]
        if not notices and not slot["low"]:
            continue
        since_2019 = [n for n in notices if (n[3] or n[4]) >= "2019-01-01"]
        recent = [n for n in notices if (n[3] or n[4]) >= window_start]
        prior = [n for n in notices if prior_start <= (n[3] or n[4]) < window_start]
        workers = lambda items: sum(int(n[5]) for n in items if n[5])
        last = max(notices, key=lambda n: (n[3] or n[4], int(n[5] or 0))) if notices else None
        big_pool = [n for n in notices if n[5] and (n[3] or n[4]) >= "2023-01-01"]
        biggest = max(big_pool, key=lambda n: int(n[5])) if big_pool else None
        summary_rows.append([
            norm, len(since_2019), workers(since_2019), len(recent), workers(recent), len(prior), workers(prior),
            (last[3] or last[4]) if last else "", last[2] if last else "", last[5] if last else None,
            int(biggest[5]) if biggest else None, (biggest[3] or biggest[4]) if biggest else "", biggest[2] if biggest else "",
            len({n[2] for n in since_2019}), min(n[11] for n in notices) if notices else None, slot["low"],
        ])
    summary_header = ["norm", "notices_since_2019", "workers_since_2019", "notices_12m", "workers_12m", "notices_prior_12m", "workers_prior_12m", "last_notice_date", "last_notice_state", "last_notice_workers",
                      "largest_notice_workers", "largest_notice_date", "largest_notice_state", "states_since_2019", "match_confidence", "notices_below_0.9"]
    count = stage.write_csv("companies/warn_summary.csv", summary_header, summary_rows)
    stage.register(
        "companies/warn_summary", "companies/warn_summary.csv", ["norm"],
        stage.columns(
            ("norm", "string", "", "normalized company name"), ("notices_since_2019", "int", "notices", "WARN notices matched at 0.9 or better since 2019-01-01"), ("workers_since_2019", "int", "workers", "workers on those notices that state a headcount"),
            ("notices_12m", "int", "notices", "notices in the twelve months before the current month"), ("workers_12m", "int", "workers", ""),
            ("notices_prior_12m", "int", "notices", "notices in the twelve months before that"), ("workers_prior_12m", "int", "workers", ""),
            ("last_notice_date", "date", "", "most recent notice"), ("last_notice_state", "string", "", ""), ("last_notice_workers", "int", "workers", ""),
            ("largest_notice_workers", "int", "workers", "largest single notice since 2023"), ("largest_notice_date", "date", "", ""), ("largest_notice_state", "string", "", ""),
            ("states_since_2019", "int", "states", "states with a notice since 2019"), ("match_confidence", "float", "0-1", "lowest confidence among the notices counted"),
            ("notices_below_0.9", "int", "notices", "further notices matched under 0.9, not counted above"),
        ),
        "derived from companies/warn", "https://github.com/APVentureEngine/warn-act-notices ; https://github.com/bilalahamad0/warn", latest, count, license_name="CC BY 4.0 and MIT compilations of public state records", built_by=SELF,
        coverage={"companies": count, "with_notice_last_12m": sum(1 for r in summary_rows if r[3])},
        notes="A company absent from this table has no WARN notice on record under any name we could tie to it, which is common: notices cover mass layoffs at sites of covered size only, and several states publish late or not at all.",
    )
    note(f"warn: {len(rows)} notices matched to {len({r[0] for r in rows})} companies ({sum(1 for r in rows if r[11] >= HIGH)} at 0.9+); {ambiguous} shared names dropped")


if __name__ == "__main__":
    main()
