#!/usr/bin/env python3
import csv
import glob
import gzip
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import geo, paths, soc
from lib.norm import normalize

csv.field_size_limit(1 << 24)
UNIT_FACTOR = {"year": 1.0, "hour": 2080.0, "week": 52.0, "bi-weekly": 26.0, "biweekly": 26.0, "month": 12.0}
LEVELS = {"I": 1, "II": 2, "III": 3, "IV": 4, "LEVEL I": 1, "LEVEL II": 2, "LEVEL III": 3, "LEVEL IV": 4}
VINTAGE_SWITCH = "2022-07-01"
OUT_COLUMNS = [
    "kind", "case_number", "fiscal_year", "received_date", "decision_date", "status", "visa_class", "title", "title_norm", "soc", "soc_vintage", "soc_candidates", "onet_soc",
    "employer", "employer_norm", "fein", "naics", "employer_state", "employer_city", "worksite_state", "worksite_city", "county_fips", "cbsa",
    "wage_annual", "pw_annual", "pw_level", "positions", "full_time", "h1b_dependent", "secondary_entity", "new_employment",
    "employees", "min_education", "experience_months",
]


def number(text):
    if not text:
        return None
    try:
        return float(str(text).replace(",", "").replace("$", ""))
    except ValueError:
        return None


def annual(amount, unit):
    value = number(amount)
    if value is None or value <= 0:
        return None
    factor = UNIT_FACTOR.get((unit or "").strip().lower())
    if factor is None:
        return None
    yearly = value * factor
    if yearly < 8000 or yearly > 5000000:
        return None
    return yearly


def fiscal_year(day):
    if not day or len(day) < 7:
        return ""
    year, month = int(day[:4]), int(day[5:7])
    return str(year + 1 if month >= 10 else year)


class SocMapper:
    def __init__(self):
        self.detailed = soc.detailed()
        self.crosswalk = soc.soc2010_to_2018()
        self.onet = soc.onet_to_soc()
        self.onet_old = soc.onet2010_to_2019()
        self.title_counts = {}
        self.totals = {}

    def learn(self, title_norm, code):
        slot = self.title_counts.get(title_norm)
        if slot is None:
            slot = {}
            self.title_counts[title_norm] = slot
        slot[code] = slot.get(code, 0) + 1
        self.totals[code] = self.totals.get(code, 0) + 1

    def split(self, title_norm, targets):
        slot = self.title_counts.get(title_norm)
        if slot:
            best = max(targets, key=lambda code: (slot.get(code, 0), self.totals.get(code, 0)))
            if slot.get(best, 0) > 0:
                return best, "2010s"
        return max(targets, key=lambda code: (self.totals.get(code, 0), code)), "2010p"

    def resolve(self, raw, old, title_norm):
        text = (raw or "").strip().upper().replace(" ", "")
        if not text:
            return "", "", "", ""
        match = re.match(r"^(\d{2})-?(\d{4})(?:\.(\d{2}))?", text)
        if not match:
            return "", "", "", ""
        base = f"{match.group(1)}-{match.group(2)}"
        detail = f"{base}.{match.group(3)}" if match.group(3) else ""
        if not old:
            if base in self.detailed:
                self.learn(title_norm, base)
                return base, "2018", "", detail if detail in self.onet else ""
            old = True
        targets = None
        if detail and detail in self.onet_old:
            targets = sorted({self.onet.get(code, "") for code in self.onet_old[detail]} - {""}) or None
        if not targets:
            targets = self.crosswalk.get(base)
        if not targets:
            if base in self.detailed:
                return base, "2010", "", ""
            return "", "", "", ""
        if len(targets) == 1:
            return targets[0], "2010", "", ""
        chosen, vintage = self.split(title_norm, targets)
        return chosen, vintage, "|".join(targets), ""


def read_extract(path):
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle, delimiter="\t", quoting=csv.QUOTE_NONE, escapechar="\\")
        header = next(reader)
        index = {name: position for position, name in enumerate(header)}
        for row in reader:
            if not row or not row[0]:
                continue
            yield index, row


def consolidate():
    directory = os.path.join(paths.SOURCES, "dol_oflc")
    out_path = os.path.join(directory, "filings.tsv.gz")
    infos = []
    for info_path in glob.glob(os.path.join(directory, "extract", "*.json")):
        with open(info_path, "r", encoding="utf-8") as handle:
            info = json.load(handle)
        info["path"] = info_path[:-5] + ".tsv.gz"
        infos.append(info)
    infos.sort(key=lambda i: (i["kind"], -i["fiscal_year"], -i["quarter"]))
    mapper = SocMapper()
    by_county, areas = geo.cbsa_table()
    seen = set()
    counts = {}
    tmp = out_path + ".tmp"
    with gzip.open(tmp, "wt", encoding="utf-8", newline="", compresslevel=5) as sink:
        writer = csv.writer(sink, delimiter="\t", quoting=csv.QUOTE_NONE, escapechar="\\", lineterminator="\n")
        writer.writerow(OUT_COLUMNS)
        for info in infos:
            kind = "LCA" if info["kind"] == "LCA" else "PERM"
            kept = 0
            for index, row in read_extract(info["path"]):
                get = lambda name: row[index[name]] if name in index and index[name] < len(row) else ""
                case = get("case_number")
                key = (kind, case)
                if key in seen:
                    continue
                seen.add(key)
                decision = get("decision_date")[:10]
                title = get("job_title")
                title_norm = normalize(title)
                if not title_norm:
                    continue
                received = get("received_date")[:10]
                raw_code = get("soc_code")
                if kind == "LCA":
                    is_old = bool(received) and received < VINTAGE_SWITCH
                else:
                    is_old = raw_code.strip()[:7] not in mapper.detailed or (bool(decision) and decision < "2023-07-01" and raw_code.strip()[:7] in mapper.crosswalk and mapper.crosswalk[raw_code.strip()[:7]] != [raw_code.strip()[:7]])
                code, vintage, candidates, onet_code = mapper.resolve(raw_code, is_old, title_norm)
                state = get("worksite_state").upper()[:2]
                county = geo.county_fips(state, get("worksite_county")) if get("worksite_county") else None
                wage = annual(get("wage_from"), get("wage_unit"))
                prevailing = annual(get("pw"), get("pw_unit"))
                level = LEVELS.get(get("pw_level").strip().upper(), "")
                employer = get("employer_name")
                experience = get("experience_months") if kind == "PERM" else ""
                writer.writerow([
                    kind, case, fiscal_year(decision), received, decision, get("case_status"), get("visa_class") if kind == "LCA" else "PERM",
                    title, title_norm, code, vintage, candidates, onet_code,
                    employer, normalize(employer), get("employer_fein").replace("-", ""), re.sub(r"\D", "", get("naics"))[:6],
                    get("employer_state").upper()[:2], get("employer_city"), state, get("worksite_city"), county or "", by_county.get(county, "") if county else "",
                    f"{wage:.0f}" if wage else "", f"{prevailing:.0f}" if prevailing else "", level,
                    get("positions") if kind == "LCA" else "1", get("full_time"), get("h1b_dependent")[:1].upper(), get("secondary_entity_name"), get("new_employment"),
                    get("employees"), get("min_education"), experience,
                ])
                kept += 1
            counts[info["file"]] = kept
            sys.stderr.write(f"consolidated {kept:>9,d} new cases from {info['file']}\n")
    os.replace(tmp, out_path)
    with open(os.path.join(directory, "filings.json"), "w", encoding="utf-8") as handle:
        json.dump({"files": infos, "kept": counts, "total": sum(counts.values())}, handle, indent=1, default=str)
    sys.stderr.write(f"total {sum(counts.values()):,d} unique cases\n")


def filings(kinds=("LCA", "PERM")):
    path = os.path.join(paths.SOURCES, "dol_oflc", "filings.tsv.gz")
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle, delimiter="\t", quoting=csv.QUOTE_NONE, escapechar="\\")
        header = next(reader)
        position = {name: i for i, name in enumerate(header)}
        kind_at = position["kind"]
        for row in reader:
            if row[kind_at] in kinds:
                yield position, row


if __name__ == "__main__":
    consolidate()
