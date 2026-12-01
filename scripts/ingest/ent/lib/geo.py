import csv
import os
import re

from . import paths, xlsx
from .norm import normalize

_cache = {}
STATE_ALIASES = {"DC": ["district of columbia", "washington dc", "washington d c", "d c"]}


def _file(name):
    return os.path.join(paths.SOURCES, "census_geo", name)


def _states():
    if "states" in _cache:
        return _cache["states"]
    rows = []
    with open(_file("state.txt"), "r", encoding="utf-8") as handle:
        for row in csv.DictReader(handle, delimiter="|"):
            rows.append((row["STATE"], row["STUSAB"], row["STATE_NAME"]))
    _cache["states"] = rows
    return rows


def state_fips(include_territories=False):
    return {fips: usps for fips, usps, _ in _states() if include_territories or int(fips) <= 56}


def state_names(include_territories=False):
    return {usps: name for fips, usps, name in _states() if include_territories or int(fips) <= 56}


def usps_to_fips():
    return {usps: fips for fips, usps in state_fips(True).items()}


def county_key(name):
    text = normalize(name)
    text = re.sub(r"\b(county|parish|borough|census area|municipality|city and borough|planning region|municipio)$", "", text).strip()
    text = re.sub(r"^(saint|sainte) ", "st ", text)
    return text


def counties():
    if "counties" in _cache:
        return _cache["counties"]
    by_name = {}
    names = {}
    with open(_file("national_county2020.txt"), "r", encoding="utf-8") as handle:
        for row in csv.DictReader(handle, delimiter="|"):
            fips = row["STATEFP"] + row["COUNTYFP"]
            names[fips] = (row["STATE"], row["COUNTYNAME"])
            key = (row["STATE"], county_key(row["COUNTYNAME"]))
            by_name.setdefault(key, fips)
            full = (row["STATE"], normalize(row["COUNTYNAME"]))
            by_name.setdefault(full, fips)
    _cache["counties"] = (by_name, names)
    return _cache["counties"]


def county_fips(state, county_name):
    by_name, _ = counties()
    if not state or not county_name:
        return None
    hit = by_name.get((state, normalize(county_name)))
    if hit:
        return hit
    return by_name.get((state, county_key(county_name)))


def cbsa_table():
    if "cbsa" in _cache:
        return _cache["cbsa"]
    by_county = {}
    areas = {}
    started = False
    for row in xlsx.rows(_file("list1_2023.xlsx")):
        cells = [str(c).strip() if c is not None else "" for c in row] + [""] * 12
        if not started:
            started = cells[0] == "CBSA Code"
            continue
        if not re.fullmatch(r"\d{5}", cells[0]):
            continue
        code = cells[0]
        kind = "metro" if cells[4].startswith("Metropolitan") else "micro"
        area = areas.setdefault(code, {"cbsa": code, "title": cells[3], "kind": kind, "csa": cells[2], "csa_title": cells[6], "counties": [], "states": []})
        fips = cells[9] + cells[10]
        area["counties"].append(fips)
        by_county[fips] = code
    usps = state_fips(True)
    for area in areas.values():
        seen = []
        for fips in area["counties"]:
            state = usps.get(fips[:2])
            if state and state not in seen:
                seen.append(state)
        title_states = re.findall(r"[A-Z]{2}", area["title"].split(",")[-1]) if "," in area["title"] else []
        ordered = [s for s in title_states if s in seen] + [s for s in seen if s not in title_states]
        area["states"] = ordered
    _cache["cbsa"] = (by_county, areas)
    return _cache["cbsa"]


def principal_cities():
    if "principal" in _cache:
        return _cache["principal"]
    out = []
    started = False
    usps = state_fips(True)
    for row in xlsx.rows(_file("list2_2023.xlsx")):
        cells = [str(c).strip() if c is not None else "" for c in row] + [""] * 6
        if not started:
            started = cells[0] == "CBSA Code"
            continue
        if re.fullmatch(r"\d{5}", cells[0]) and cells[3]:
            out.append({"cbsa": cells[0], "city": cells[3], "state": usps.get(cells[4], ""), "place_fips": cells[4] + cells[5]})
    _cache["principal"] = out
    return out


PLACE_SUFFIX = re.compile(r"\s+(city|town|village|borough|CDP|municipality|township|city and borough|consolidated government|metropolitan government|unified government|urban county|metro government|charter township|\(balance\)|corporation)(\s+\(balance\))?$", re.I)


def place_name(raw):
    text = raw
    match = PLACE_SUFFIX.search(text)
    if match:
        text = text[:match.start()].strip()
        if match.group(1).lower() == "(balance)":
            text = PLACE_SUFFIX.sub("", text).strip()
    return text


def places():
    if "places" in _cache:
        return _cache["places"]
    out = {}
    with open(_file("national_place_by_county2020.txt"), "r", encoding="utf-8") as handle:
        for row in csv.DictReader(handle, delimiter="|"):
            if row["FUNCSTAT"] not in ("A", "S", "B", "G", "C"):
                continue
            key = (row["STATE"], row["STATEFP"] + row["PLACEFP"])
            entry = out.setdefault(key, {"state": row["STATE"], "place_fips": row["STATEFP"] + row["PLACEFP"], "raw": row["PLACENAME"], "name": place_name(row["PLACENAME"]), "type": row["TYPE"], "counties": []})
            entry["counties"].append(row["STATEFP"] + row["COUNTYFP"])
    _cache["places"] = out
    return out
