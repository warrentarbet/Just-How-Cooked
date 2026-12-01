#!/usr/bin/env python3
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import net, paths

CMS_DATASET = "https://data.cms.gov/provider-data/api/1/metastore/schemas/dataset/items/xubh-q36u"
FEDERAL_AGENCIES = "https://www.federalregister.gov/api/v1/agencies"
SCHOOL_DISTRICTS = "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/2024_Gaz_unsd_national.zip"
ZIP_COUNTIES = "https://www2.census.gov/geo/docs/maps-data/data/rel2020/zcta520/tab20_zcta520_county20_natl.txt"


def note(message):
    sys.stderr.write(message + "\n")


def attempt(label, action):
    try:
        action()
        return True
    except (net.FetchError, net.Gated, OSError, ValueError, KeyError) as error:
        note(f"employers_fetch: {label} not fetched: {error}")
        return False


def hospitals(directory):
    meta = net.fetch_json(CMS_DATASET, os.path.join(directory, "cms_hospitals_dataset.json"), max_age_days=30)
    url = ""
    for item in meta.get("distribution", []):
        candidate = item.get("downloadURL") or (item.get("data") or {}).get("downloadURL") or ""
        if candidate.endswith(".csv"):
            url = candidate
            break
    if not url.startswith("https://data.cms.gov/"):
        raise ValueError("no CSV distribution in the CMS dataset record")
    net.fetch(url, os.path.join(directory, "cms_hospitals.csv"), max_age_days=30)


def main():
    directory = paths.source_dir("employers")
    geo = paths.source_dir("census_geo")
    done = {
        "cms_hospitals": attempt("CMS hospital list", lambda: hospitals(directory)),
        "federal_agencies": attempt("Federal Register agency list", lambda: net.fetch(FEDERAL_AGENCIES, os.path.join(directory, "federal_agencies.json"), max_age_days=30)),
        "school_districts": attempt("Census school district gazetteer", lambda: net.fetch(SCHOOL_DISTRICTS, os.path.join(directory, "gaz_unsd.zip"), max_age_days=200)),
        "zip_counties": attempt("Census ZCTA to county file", lambda: net.fetch(ZIP_COUNTIES, os.path.join(geo, "tab20_zcta520_county20_natl.txt"), max_age_days=400)),
    }
    with open(os.path.join(directory, "_fetch.json"), "w", encoding="utf-8") as handle:
        json.dump({"fetched_at": net.now_iso(), "sources": done}, handle, indent=1)
    note(f"employers_fetch: {done}")


if __name__ == "__main__":
    main()
