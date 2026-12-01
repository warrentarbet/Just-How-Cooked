#!/usr/bin/env python3
import csv
import gzip
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import net, paths, xlsx

INDEX_URL = "https://www.dol.gov/agencies/eta/foreign-labor/performance"
BASE = "https://www.dol.gov"
FIRST_FISCAL_YEAR = 2021

LCA_COLUMNS = [
    ("case_number", ["CASE_NUMBER"]),
    ("case_status", ["CASE_STATUS"]),
    ("received_date", ["RECEIVED_DATE"]),
    ("decision_date", ["DECISION_DATE"]),
    ("visa_class", ["VISA_CLASS"]),
    ("job_title", ["JOB_TITLE"]),
    ("soc_code", ["SOC_CODE"]),
    ("soc_title", ["SOC_TITLE"]),
    ("full_time", ["FULL_TIME_POSITION"]),
    ("begin_date", ["BEGIN_DATE"]),
    ("positions", ["TOTAL_WORKER_POSITIONS"]),
    ("new_employment", ["NEW_EMPLOYMENT"]),
    ("continued_employment", ["CONTINUED_EMPLOYMENT"]),
    ("change_previous", ["CHANGE_PREVIOUS_EMPLOYMENT"]),
    ("new_concurrent", ["NEW_CONCURRENT_EMPLOYMENT"]),
    ("change_employer", ["CHANGE_EMPLOYER"]),
    ("amended", ["AMENDED_PETITION"]),
    ("employer_name", ["EMPLOYER_NAME"]),
    ("trade_name", ["TRADE_NAME_DBA"]),
    ("employer_city", ["EMPLOYER_CITY"]),
    ("employer_state", ["EMPLOYER_STATE"]),
    ("employer_zip", ["EMPLOYER_POSTAL_CODE"]),
    ("employer_fein", ["EMPLOYER_FEIN"]),
    ("naics", ["NAICS_CODE"]),
    ("secondary_entity", ["SECONDARY_ENTITY"]),
    ("secondary_entity_name", ["SECONDARY_ENTITY_BUSINESS_NAME"]),
    ("worksite_city", ["WORKSITE_CITY"]),
    ("worksite_county", ["WORKSITE_COUNTY"]),
    ("worksite_state", ["WORKSITE_STATE"]),
    ("worksite_zip", ["WORKSITE_POSTAL_CODE"]),
    ("wage_from", ["WAGE_RATE_OF_PAY_FROM"]),
    ("wage_to", ["WAGE_RATE_OF_PAY_TO"]),
    ("wage_unit", ["WAGE_UNIT_OF_PAY"]),
    ("pw", ["PREVAILING_WAGE"]),
    ("pw_unit", ["PW_UNIT_OF_PAY"]),
    ("pw_level", ["PW_WAGE_LEVEL"]),
    ("pw_year", ["PW_OES_YEAR"]),
    ("pw_other_source", ["PW_OTHER_SOURCE"]),
    ("worksite_locations", ["TOTAL_WORKSITE_LOCATIONS"]),
    ("h1b_dependent", ["H_1B_DEPENDENT", "H-1B_DEPENDENT", "H1B_DEPENDENT"]),
    ("willful_violator", ["WILLFUL_VIOLATOR"]),
]

PERM_COLUMNS = [
    ("case_number", ["CASE_NUMBER"]),
    ("case_status", ["CASE_STATUS"]),
    ("received_date", ["RECEIVED_DATE"]),
    ("decision_date", ["DECISION_DATE"]),
    ("employer_name", ["EMPLOYER_NAME", "EMP_BUSINESS_NAME"]),
    ("trade_name", ["EMP_TRADE_NAME"]),
    ("employer_city", ["EMPLOYER_CITY", "EMP_CITY"]),
    ("employer_state", ["EMPLOYER_STATE_PROVINCE", "EMP_STATE"]),
    ("employer_zip", ["EMPLOYER_POSTAL_CODE", "EMP_POSTCODE"]),
    ("employer_fein", ["EMPLOYER_FEIN", "EMP_FEIN"]),
    ("naics", ["NAICS_CODE", "EMP_NAICS"]),
    ("employees", ["EMPLOYER_NUM_EMPLOYEES", "EMP_NUM_PAYROLL"]),
    ("year_established", ["EMPLOYER_YEAR_COMMENCED_BUSINESS", "EMP_YEAR_COMMENCED_BUSINESS", "EMP_YEAR_COMMENCED"]),
    ("job_title", ["JOB_TITLE"]),
    ("soc_code", ["PW_SOC_CODE", "PWD_SOC_CODE"]),
    ("soc_title", ["PW_SOC_TITLE", "PWD_SOC_TITLE"]),
    ("pw_level", ["PW_SKILL_LEVEL", "PW_WAGE_LEVEL"]),
    ("pw", ["PW_WAGE", "JOB_OPP_PWD_WAGE"]),
    ("pw_unit", ["PW_UNIT_OF_PAY", "JOB_OPP_PWD_UNIT_OF_PAY"]),
    ("wage_from", ["WAGE_OFFER_FROM", "JOB_OPP_WAGE_FROM"]),
    ("wage_to", ["WAGE_OFFER_TO", "JOB_OPP_WAGE_TO"]),
    ("wage_unit", ["WAGE_OFFER_UNIT_OF_PAY", "JOB_OPP_WAGE_PER"]),
    ("worksite_city", ["WORKSITE_CITY", "PRIMARY_WORKSITE_CITY"]),
    ("worksite_county", ["PRIMARY_WORKSITE_COUNTY"]),
    ("worksite_state", ["WORKSITE_STATE", "PRIMARY_WORKSITE_STATE"]),
    ("worksite_zip", ["WORKSITE_POSTAL_CODE", "PRIMARY_WORKSITE_POSTAL_CODE"]),
    ("min_education", ["MINIMUM_EDUCATION", "OTHER_REQ_JOB_EDUCATION_MIN"]),
    ("major", ["MAJOR_FIELD_OF_STUDY", "OTHER_REQ_JOB_EDUCATION_MAJOR"]),
    ("experience_required", ["REQUIRED_EXPERIENCE", "OTHER_REQ_JOB_EXPERIENCE"]),
    ("experience_months", ["REQUIRED_EXPERIENCE_MONTHS", "OTHER_REQ_JOB_EXPERIENCE_MONTHS"]),
    ("training_required", ["REQUIRED_TRAINING"]),
]


def clean(value):
    if value is None:
        return ""
    text = str(value)
    if "\t" in text or "\n" in text or "\r" in text:
        text = re.sub(r"[\t\r\n]+", " ", text)
    return text.strip()


def list_files(kinds=("LCA", "PERM")):
    directory = paths.source_dir("dol_oflc")
    page = net.fetch_text(INDEX_URL, os.path.join(directory, "performance.html"), max_age_days=7)
    links = re.findall(r'href="([^"]+\.xlsx)"', page)
    wanted = []
    seen = set()
    for link in links:
        url = link if link.startswith("http") else BASE + link
        name = url.rsplit("/", 1)[-1]
        kind = None
        match = re.match(r"LCA_Disclosure_Data_FY(\d{4})(?:_Q(\d))?\.xlsx$", name)
        if match:
            kind = "LCA"
        else:
            match = re.match(r"PERM_Disclosure_Data(?:_New_Form)?_FY(\d{4})(?:_Q(\d))?\.xlsx$", name)
            if match:
                kind = "PERM_NEW" if "New_Form" in name else "PERM"
        if not kind or name in seen:
            continue
        year = int(match.group(1))
        quarter = int(match.group(2)) if match.group(2) else 4
        if year < FIRST_FISCAL_YEAR:
            continue
        if kind.startswith("PERM") and "PERM" not in kinds:
            continue
        if kind == "LCA" and "LCA" not in kinds:
            continue
        seen.add(name)
        wanted.append({"kind": kind, "year": year, "quarter": quarter, "url": url, "name": name})
    wanted.sort(key=lambda f: (f["kind"], f["year"], f["quarter"]))
    return wanted


def extract(entry, keep_archive=False):
    directory = paths.source_dir("dol_oflc")
    out_dir = os.path.join(directory, "extract")
    os.makedirs(out_dir, exist_ok=True)
    stem = entry["name"][:-5]
    out_path = os.path.join(out_dir, stem + ".tsv.gz")
    info_path = os.path.join(out_dir, stem + ".json")
    if os.path.exists(out_path) and os.path.exists(info_path):
        return info_path
    archive = os.path.join(directory, entry["name"])
    net.fetch(entry["url"], archive)
    meta = net.read_meta(archive) or {}
    columns = LCA_COLUMNS if entry["kind"] == "LCA" else PERM_COLUMNS
    started = time.time()
    count = 0
    missing = []
    header = None
    picks = []
    tmp = out_path + ".tmp"
    with gzip.open(tmp, "wt", encoding="utf-8", newline="", compresslevel=6) as handle:
        writer = csv.writer(handle, delimiter="\t", quoting=csv.QUOTE_NONE, escapechar="\\", lineterminator="\n")
        writer.writerow([name for name, _ in columns])
        for row in xlsx.rows(archive):
            if header is None:
                header = [clean(c).upper() for c in row]
                lookup = {name: index for index, name in enumerate(header)}
                for name, candidates in columns:
                    index = next((lookup[c] for c in candidates if c in lookup), None)
                    if index is None:
                        missing.append(name)
                    picks.append(index)
                continue
            width = len(row)
            writer.writerow([clean(row[i]) if i is not None and i < width else "" for i in picks])
            count += 1
    os.replace(tmp, out_path)
    info = {
        "file": entry["name"],
        "kind": entry["kind"],
        "fiscal_year": entry["year"],
        "quarter": entry["quarter"],
        "url": entry["url"],
        "rows": count,
        "missing_columns": missing,
        "source_header": header,
        "archive_bytes": meta.get("bytes"),
        "archive_sha256": meta.get("sha256"),
        "last_modified": meta.get("last_modified"),
        "fetched_at": meta.get("fetched_at"),
        "extract_seconds": round(time.time() - started, 1),
    }
    with open(info_path, "w", encoding="utf-8") as handle:
        json.dump(info, handle, indent=1)
    if not keep_archive:
        os.remove(archive)
        meta_file = net.meta_path(archive)
        if os.path.exists(meta_file):
            os.remove(meta_file)
    sys.stderr.write(f"extracted {count:>9,d} rows  {entry['name']}  missing={missing}  {info['extract_seconds']}s\n")
    return info_path


def main():
    kinds = tuple(a for a in sys.argv[1:] if a in ("LCA", "PERM")) or ("LCA", "PERM")
    only = [a for a in sys.argv[1:] if a.endswith(".xlsx")]
    for entry in list_files(kinds):
        if only and entry["name"] not in only:
            continue
        try:
            extract(entry)
        except net.FetchError as error:
            sys.stderr.write(f"failed {entry['name']}: {error}\n")


if __name__ == "__main__":
    main()
