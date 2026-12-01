#!/usr/bin/env python3
import gzip
import json
import os
import re
import sys
import time
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import archive, net, paths

BTOS_BASE = "https://www.census.gov/hfp/btos/"
BTOS_FILES = [
    "National.xlsx", "Sector.xlsx", "State.xlsx", "Top 25 MSA.xlsx", "Employment Size Class.xlsx",
    "National_v1.xlsx", "Sector_v1.xlsx", "State_v1.xlsx", "Top 25 MSA_v1.xlsx", "Employment Size Class_v1.xlsx",
    "AI Core Questions.xlsx", "AI_Supplement_Table_2026.xlsx", "AI_Supplement_Table.xlsx",
]
BTOS_JSON = ["ai_national.json", "AI_sector.json", "AI_state.json", "AI_empsize.json"]
INDEED = {
    "aggregate_job_postings_US.csv": "https://raw.githubusercontent.com/hiring-lab/job_postings_tracker/master/US/aggregate_job_postings_US.csv",
    "job_postings_by_sector_US.csv": "https://raw.githubusercontent.com/hiring-lab/job_postings_tracker/master/US/job_postings_by_sector_US.csv",
    "state_job_postings_us.csv": "https://raw.githubusercontent.com/hiring-lab/job_postings_tracker/master/US/state_job_postings_us.csv",
    "metro_job_postings_us.csv": "https://raw.githubusercontent.com/hiring-lab/job_postings_tracker/master/US/metro_job_postings_us.csv",
    "sector-job-title-examples.csv": "https://raw.githubusercontent.com/hiring-lab/job_postings_tracker/master/sector-job-title-examples.csv",
    "job_postings_tracker_README.md": "https://raw.githubusercontent.com/hiring-lab/job_postings_tracker/master/README.md",
    "AI_posting.csv": "https://raw.githubusercontent.com/hiring-lab/ai-tracker/main/AI_posting.csv",
    "ai_tracker_README.md": "https://raw.githubusercontent.com/hiring-lab/ai-tracker/main/README.md",
    "posted-wage-growth-by-sector.csv": "https://raw.githubusercontent.com/hiring-lab/indeed-wage-tracker/main/posted-wage-growth-by-sector.csv",
    "wage_tracker_README.md": "https://raw.githubusercontent.com/hiring-lab/indeed-wage-tracker/main/README.md",
}
BLS_SERIES_FILES = {
    "bls_jolts": [
        "https://download.bls.gov/pub/time.series/jt/jt.data.1.AllItems",
        "https://download.bls.gov/pub/time.series/jt/jt.industry",
        "https://download.bls.gov/pub/time.series/jt/jt.dataelement",
        "https://download.bls.gov/pub/time.series/jt/jt.state",
        "https://download.bls.gov/pub/time.series/jt/jt.series",
    ],
    "bls_laus": [
        "https://download.bls.gov/pub/time.series/la/la.data.60.Metro",
        
        "https://download.bls.gov/pub/time.series/la/la.area",
    ],
}
UI_CLAIMS = "https://oui.doleta.gov/unemploy/csv/ar539.csv"
QCEW_BASE = "https://data.bls.gov/cew/data/api"
QCEW_INDUSTRIES = [
    "10", "101", "102", "1011", "1012", "1013", "1021", "1022", "1023", "1024", "1025", "1026", "1027", "1028", "1029",
    "11", "21", "22", "23", "31-33", "42", "44-45", "48-49", "51", "52", "53", "54", "55", "56", "61", "62", "71", "72", "81", "92",
    "5112", "5132", "5182", "518", "519", "5415", "5416", "5417", "5411", "5412", "5413", "5418", "5221", "523", "524", "525",
    "3254", "3341", "3344", "3345", "3361", "3364", "481", "484", "492", "493", "622", "621", "6111", "6113", "512", "515", "516", "711",
    "445", "452", "455", "722", "721", "4541", "4492", "5613", "5614",
]
CHALLENGER_CATEGORY = "https://www.challengergray.com/blog/category/job-cuts-report/"
GEO = {
    "list1_2023.xlsx": "https://www2.census.gov/programs-surveys/metro-micro/geographies/reference-files/2023/delineation-files/list1_2023.xlsx",
    "list2_2023.xlsx": "https://www2.census.gov/programs-surveys/metro-micro/geographies/reference-files/2023/delineation-files/list2_2023.xlsx",
    "national_place_by_county2020.txt": "https://www2.census.gov/geo/docs/reference/codes2020/national_place_by_county2020.txt",
    "national_county2020.txt": "https://www2.census.gov/geo/docs/reference/codes2020/national_county2020.txt",
    "state.txt": "https://www2.census.gov/geo/docs/reference/state.txt",
}


def note(message):
    sys.stderr.write(message + "\n")


def btos():
    directory = paths.source_dir("census_btos")
    for name in BTOS_FILES:
        try:
            net.fetch(BTOS_BASE + "downloads/" + quote(name), os.path.join(directory, name), max_age_days=6)
        except net.FetchError as error:
            note(f"btos: {name}: {error}")
    for name in BTOS_JSON:
        net.fetch(BTOS_BASE + name, os.path.join(directory, name), max_age_days=6)
    for name in ("periods", "strata"):
        net.fetch(BTOS_BASE + "api/" + name, os.path.join(directory, f"api_{name}.json"), max_age_days=6)


def indeed():
    directory = paths.source_dir("indeed_hiring_lab")
    for name, url in INDEED.items():
        net.fetch(url, os.path.join(directory, name), max_age_days=6)


def bls_series():
    for source, urls in BLS_SERIES_FILES.items():
        directory = paths.source_dir(source)
        for url in urls:
            name = url.rsplit("/", 1)[-1]
            try:
                archive.fetch_official_or_capture(url, os.path.join(directory, name), max_age_days=20)
            except net.FetchError as error:
                note(f"{source}: {name}: {error}")


def ui_claims():
    directory = paths.source_dir("dol_ui")
    net.fetch(UI_CLAIMS, os.path.join(directory, "ar539.csv"), max_age_days=6)


def qcew_slice(part, code, dest, max_age_days):
    if net.is_fresh(dest, max_age_days):
        return True
    raw = dest + ".raw"
    slug = code.replace("-", "_")
    try:
        net.fetch(f"{QCEW_BASE}/{part}/industry/{slug}.csv", raw, tries=2, quiet=True)
    except net.FetchError as error:
        if error.status != 404:
            note(f"qcew: {part} {code}: {error}")
        return False
    kept = 0
    with open(raw, "r", encoding="utf-8", errors="replace") as source, gzip.open(dest + ".tmp", "wt", encoding="utf-8") as sink:
        header = source.readline()
        sink.write(header)
        for line in source:
            area = line[1:6]
            if area.startswith("US") or area.endswith("000") or (area[0] == "C" and area[1] != "S"):
                sink.write(line)
                kept += 1
    os.replace(dest + ".tmp", dest)
    meta = net.read_meta(raw) or {}
    meta["kept_rows"] = kept
    meta["filter"] = "national, state and MSA rows"
    with open(net.meta_path(dest), "w", encoding="utf-8") as handle:
        json.dump(meta, handle, indent=1)
    os.remove(raw)
    os.remove(net.meta_path(raw))
    return True


def qcew():
    directory = paths.source_dir("bls_qcew")
    latest = None
    year = time.gmtime().tm_year
    for candidate_year in (year, year - 1):
        for quarter in (4, 3, 2, 1):
            if qcew_slice(f"{candidate_year}/{quarter}", "10", os.path.join(directory, f"{candidate_year}_q{quarter}_10.csv.gz"), 20):
                latest = (candidate_year, quarter)
                break
        if latest:
            break
    if not latest:
        note("qcew: no quarter found")
        return
    annual_years = []
    for candidate in range(year - 1, year - 9, -1):
        if qcew_slice(f"{candidate}/a", "10", os.path.join(directory, f"{candidate}_a_10.csv.gz"), 60):
            annual_years.append(candidate)
        if len(annual_years) >= 6:
            break
    with open(os.path.join(directory, "_latest.json"), "w", encoding="utf-8") as handle:
        json.dump({"quarter": latest, "annual_years": annual_years}, handle)
    fetched = 0
    for code in QCEW_INDUSTRIES:
        slug = code.replace("-", "_")
        targets = [(f"{latest[0]}/{latest[1]}", f"{latest[0]}_q{latest[1]}_{slug}.csv.gz", 20)]
        targets += [(f"{y}/a", f"{y}_a_{slug}.csv.gz", 60) for y in annual_years]
        for part, name, age in targets:
            if qcew_slice(part, code, os.path.join(directory, name), age):
                fetched += 1
    note(f"qcew: {fetched} slices cached, latest quarter {latest}, annual {annual_years}")


def challenger():
    directory = paths.source_dir("challenger")
    posts = {}
    for page in range(1, 9):
        url = CHALLENGER_CATEGORY if page == 1 else f"{CHALLENGER_CATEGORY}page/{page}/"
        try:
            html_text = net.fetch_text(url, os.path.join(directory, f"category_{page}.html"), max_age_days=3, tries=2)
        except net.FetchError:
            break
        for link in re.findall(r'href="(https://www\.challengergray\.com/blog/[a-z0-9-]+/)"', html_text):
            slug = link.rstrip("/").rsplit("/", 1)[-1]
            if slug in ("blog",) or link.endswith("/feed/"):
                continue
            posts[slug] = link
    kept = 0
    for slug, link in sorted(posts.items()):
        dest = os.path.join(directory, "posts", slug + ".html")
        try:
            net.fetch(link, dest, max_age_days=400, tries=2, quiet=True)
            kept += 1
        except net.FetchError as error:
            note(f"challenger: {slug}: {error}")
    note(f"challenger: {kept} posts cached")


def geo():
    directory = paths.source_dir("census_geo")
    for name, url in GEO.items():
        try:
            net.fetch(url, os.path.join(directory, name), max_age_days=300)
        except net.FetchError as error:
            note(f"geo: {name}: {error}")


STEPS = {"btos": btos, "indeed": indeed, "bls": bls_series, "ui": ui_claims, "qcew": qcew, "challenger": challenger, "geo": geo}


def main():
    wanted = [a for a in sys.argv[1:] if a in STEPS] or list(STEPS)
    for name in wanted:
        note(f"== {name}")
        try:
            STEPS[name]()
        except (net.FetchError, net.Gated) as error:
            note(f"{name}: {error}")


if __name__ == "__main__":
    main()
