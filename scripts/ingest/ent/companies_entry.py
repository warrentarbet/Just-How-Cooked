#!/usr/bin/env python3
import csv
import json
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import titles_lib
from lib import company, net, paths, site, stage
from lib.norm import normalize

SELF = "scripts/ingest/ent/companies_entry.py"
REPOS = {
    "new_grad": ("vanshb03/New-Grad-2027", "https://raw.githubusercontent.com/vanshb03/New-Grad-2027/dev/.github/scripts/listings.json"),
    "internship": ("vanshb03/Summer2027-Internships", "https://raw.githubusercontent.com/vanshb03/Summer2027-Internships/dev/.github/scripts/listings.json"),
}
LICENSE = "MIT"


def day(stamp):
    try:
        return datetime.fromtimestamp(int(stamp), tz=timezone.utc).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OSError, OverflowError):
        return ""


def main():
    directory = paths.source_dir("entry_listings")
    companies = site.companies()
    by_key = {}
    for item in companies:
        by_key.setdefault(company.strict_key(item["name"]), []).append((item["norm"], 0.95, item["weight"]))
        for alias in item["aliases"]:
            key = company.strict_key(alias)
            if key and (len(key.split()) >= 2 or len(key) >= 6) and alias.strip() != alias.strip().upper():
                by_key.setdefault(key, []).append((item["norm"], 0.9, item["weight"]))
    resolver = titles_lib.load_staged()
    rows = []
    fetched = []
    today = datetime.now(timezone.utc)
    for kind, (repo, url) in REPOS.items():
        path = os.path.join(directory, kind + ".json")
        try:
            listings = net.fetch_json(url, path, max_age_days=1)
        except (net.FetchError, ValueError) as error:
            sys.stderr.write(f"entry listings {repo}: {error}\n")
            continue
        fetched.append(path)
        for listing in listings:
            if not isinstance(listing, dict) or not listing.get("title") or not listing.get("company_name"):
                continue
            if listing.get("is_visible") is False:
                continue
            claims = sorted(by_key.get(company.strict_key(listing["company_name"]), []), key=lambda c: (-c[1], -c[2]))
            norm, confidence = ("", None)
            if claims and (len(claims) == 1 or claims[0][0] == claims[1][0] or claims[0][1] > claims[1][1]):
                norm, confidence = claims[0][0], claims[0][1]
            resolved = resolver.resolve(listing["title"])
            level = "intern" if kind == "internship" else ("entry" if not resolved["level_explicit"] or resolved["level"] in ("mid", "intern") else resolved["level"])
            locations = [str(x) for x in listing.get("locations") or []]
            rows.append([kind, repo, str(listing.get("id") or ""), listing["company_name"].strip(), norm, confidence, listing["title"].strip(), resolved["soc"], level, round(resolved["confidence"], 3),
                         "; ".join(locations)[:160], day(listing.get("date_posted")), day(listing.get("date_updated")), bool(listing.get("active")), str(listing.get("sponsorship") or "")])
    rows.sort(key=lambda r: (r[0], r[11], r[3], r[6], r[2]))
    header = ["kind", "repository", "listing_id", "company", "norm", "match_confidence", "title", "soc", "seniority", "soc_confidence", "locations", "date_posted", "date_updated", "active", "sponsorship"]
    count = stage.write_csv("companies/entry_listings.csv", header, rows)
    meta = stage.source_meta(*fetched)
    latest = max((r[11] for r in rows if r[11]), default="")
    stage.register(
        "companies/entry_listings", "companies/entry_listings.csv", ["kind", "listing_id"],
        stage.columns(
            ("kind", "string", "", "new_grad (full-time roles for new graduates) or internship"), ("repository", "string", "", "GitHub repository the listing comes from"), ("listing_id", "string", "", "the repository's listing id"),
            ("company", "string", "", "company name as listed"), ("norm", "string", "", "normalized company name of the site index when the listed name equals the company name or a name-like alias; empty otherwise"),
            ("match_confidence", "float", "0-1", "0.95 the listed name equals the company name, 0.90 it equals an alias; empty when unmatched"),
            ("title", "string", "", "role title as listed"), ("soc", "string", "", "SOC 2018 occupation from the title resolver"), ("seniority", "string", "", "intern for internships, entry for new-graduate roles unless the title states another level"),
            ("soc_confidence", "float", "0-1", "resolver confidence"), ("locations", "string", "", "locations as listed, joined with ;"),
            ("date_posted", "date", "", "day the listing was added"), ("date_updated", "date", "", "day it was last touched"), ("active", "bool", "", "1 while the listing is open"),
            ("sponsorship", "string", "", "visa sponsorship note as listed"),
        ),
        "community-maintained lists of new-graduate roles and internships: vanshb03/New-Grad-2027 and vanshb03/Summer2027-Internships", "https://github.com/vanshb03/New-Grad-2027 ; https://github.com/vanshb03/Summer2027-Internships",
        latest, count, license_name=LICENSE, fetched_at=meta["fetched_at"], built_by=SELF,
        coverage={"listings": count, "new_grad": sum(1 for r in rows if r[0] == "new_grad"), "internship": sum(1 for r in rows if r[0] == "internship"), "active": sum(1 for r in rows if r[13]), "matched_to_index": sum(1 for r in rows if r[4]), "companies_matched": len({r[4] for r in rows if r[4]})},
        notes="Entry-level openings by company, the part of the market a student faces. The lists are curated by volunteers and lean heavily to software, data, quantitative finance and product roles at companies students ask about; absence from the list is not evidence of no hiring.",
    )
    summary = {}
    cutoff = (today - timedelta(days=90)).strftime("%Y-%m-%d")
    prior = (today - timedelta(days=180)).strftime("%Y-%m-%d")
    for row in rows:
        if not row[4]:
            continue
        slot = summary.setdefault(row[4], {"new_grad": [0, 0], "internship": [0, 0], "last": "", "recent": 0, "prior": 0, "confidence": 1.0})
        slot[row[0]][0] += 1
        slot[row[0]][1] += 1 if row[13] else 0
        slot["last"] = max(slot["last"], row[11])
        slot["confidence"] = min(slot["confidence"], row[5])
        if row[11] >= cutoff:
            slot["recent"] += 1
        elif row[11] >= prior:
            slot["prior"] += 1
    summary_rows = [[norm, s["new_grad"][0], s["new_grad"][1], s["internship"][0], s["internship"][1], s["recent"], s["prior"], s["last"], s["confidence"]] for norm, s in sorted(summary.items())]
    count = stage.write_csv("companies/entry_listings_summary.csv", ["norm", "new_grad_listings", "new_grad_active", "internship_listings", "internship_active", "listed_last_90d", "listed_prior_90d", "last_listed", "match_confidence"], summary_rows)
    stage.register(
        "companies/entry_listings_summary", "companies/entry_listings_summary.csv", ["norm"],
        stage.columns(
            ("norm", "string", "", "normalized company name"), ("new_grad_listings", "int", "listings", "new-graduate roles listed for the 2027 cycle"), ("new_grad_active", "int", "listings", "of those, still open"),
            ("internship_listings", "int", "listings", "internships listed for the 2027 cycle"), ("internship_active", "int", "listings", "of those, still open"),
            ("listed_last_90d", "int", "listings", "listings of either kind added in the last 90 days"), ("listed_prior_90d", "int", "listings", "added in the 90 days before that"),
            ("last_listed", "date", "", "most recent listing"), ("match_confidence", "float", "0-1", "lowest name match confidence among the company's listings"),
        ),
        "derived from companies/entry_listings", "https://github.com/vanshb03/New-Grad-2027 ; https://github.com/vanshb03/Summer2027-Internships", latest, count, license_name=LICENSE, fetched_at=meta["fetched_at"], built_by=SELF,
        coverage={"companies": count},
        notes="A zero here cannot be told from a company the volunteers do not track; use the presence of listings as a positive signal only.",
    )
    sys.stderr.write(f"entry listings: {len(rows)} listings, {len(summary_rows)} index companies\n")


if __name__ == "__main__":
    main()
