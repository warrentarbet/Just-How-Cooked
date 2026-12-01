#!/usr/bin/env python3
import csv
import json
import os
import re
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import place_build
from lib import geo, net, paths, site, stage
from lib.norm import normalize

HERE = os.path.dirname(os.path.abspath(__file__))
SELF = "scripts/ingest/ent/employers_build.py"
MIN_CITY_POPULATION = 20000
KINDS = {
    "college": ("public", "611310", "Colleges, universities and professional schools"),
    "community_college": ("public", "611210", "Junior colleges"),
    "trade_school": ("public", "611519", "Technical and trade schools"),
    "school_district": ("public", "611110", "Elementary and secondary schools"),
    "school": ("public", "611110", "Elementary and secondary schools"),
    "federal": ("public", "921", "Federal government"),
    "state_government": ("public", "921", "State government"),
    "local_government": ("public", "921", "Local government"),
    "nonprofit": ("public", "813", "Religious, grantmaking, civic and similar organizations"),
    "hospital": ("healthcare", "622", "Hospitals"),
    "health": ("healthcare", "621", "Ambulatory health care services"),
}
SMALL = {"of", "and", "the", "at", "for", "in", "on", "de", "la", "del", "a", "an", "to", "by"}
UPPER = {"uc", "ucla", "ucsf", "ucsd", "uci", "usc", "nyu", "upmc", "hca", "va", "uf", "usa", "ut", "uva", "unc", "musc", "osu", "lsu", "uab", "uk", "uh", "umc", "ssm", "bjc", "ohsu", "uw", "iu", "ii", "iii", "iv", "nch", "usf", "ummc", "utmb", "uams", "ku", "unm", "wvu", "vcu", "mcv", "llc", "dba", "ihs", "phs", "dhhs", "us", "ne", "nw", "se", "sw", "mgh", "cha", "ssh", "uva", "cmc", "rmc", "mc"}
SCHOOL_WORDS = re.compile(r"\b(university|college|institute|school|academy|seminary|conservatory|polytechnic|univ|tech|state|u)\b", re.I)
ACRONYM = re.compile(r"^[A-Z][A-Za-z&-]*$")
FEDERAL_FORM = re.compile(r"^(.+) (Department|Administration|Agency|Bureau|Office|Service|Commission)$")


def note(message):
    sys.stderr.write(message + "\n")
    sys.stderr.flush()


def smart_title(text):
    words = re.sub(r"\s+", " ", text.strip()).split(" ")
    out = []
    for index, word in enumerate(words):
        lower = word.lower()
        bare = re.sub(r"[^a-z]", "", lower)
        if bare in UPPER or (bare and len(bare) <= 4 and not re.search(r"[aeiouy]", bare)):
            out.append(word.upper())
        elif index > 0 and lower in SMALL:
            out.append(lower)
        elif lower in ("st", "st.", "mt", "mt.", "ft", "ft."):
            out.append(lower[:2].capitalize() + ".")
        else:
            out.append("-".join(part[:1].upper() + part[1:] for part in lower.split("-")))
    text = " ".join(out)
    return re.sub(r"\b(Mc)([a-z])", lambda m: m.group(1) + m.group(2).upper(), text).replace("'S", "'s")


def school_alias(alias):
    text = alias.strip()
    if len(text) < 3:
        return False
    if SCHOOL_WORDS.search(text):
        return True
    return bool(ACRONYM.match(text)) and sum(1 for c in text if c.isupper()) >= 3


class Book:
    def __init__(self, taken):
        self.taken = set(taken)
        self.rows = {}
        self.order = []
        self.aliases = {}

    def add(self, name, kind, state="", weight=1, source="", aliases=()):
        display = re.sub(r"\s+", " ", str(name or "")).strip()
        key = normalize(display)
        if not key or len(key) < 3:
            return None
        if key in self.taken:
            return None
        row = self.rows.get(key)
        if row is None:
            sector, naics, _ = KINDS[kind]
            row = {"norm": key, "name": display, "kind": kind, "sector": sector, "naics": naics, "hq_state": state, "weight": weight, "source": source, "states": {state} if state else set()}
            self.rows[key] = row
            self.order.append(key)
        else:
            if state:
                row["states"].add(state)
            if weight > row["weight"] and row["kind"] == kind:
                row["weight"] = weight
        for alias in aliases:
            self.alias(alias, key, weight)
        return key

    def alias(self, alias, target, weight=1):
        key = normalize(alias)
        if not key or len(key) < 2 or key == target or key in self.taken or key in self.rows:
            return
        current = self.aliases.get(key)
        if current is None or weight > current[1]:
            self.aliases[key] = (target, weight, re.sub(r"\s+", " ", alias).strip())


def colleges(book):
    index = {}
    try:
        with open(os.path.join(paths.ROOT, "data", "dist", "schools.json"), "r", encoding="utf-8") as handle:
            for row in json.load(handle)["rows"]:
                index[int(row[0])] = row
    except (OSError, ValueError, KeyError):
        note("employers: data/dist/schools.json not readable; colleges come from IPEDS names alone")
    path = os.path.join(paths.ROOT, "data", "vendor", "ipeds", "HD2024.csv")
    seen = 0
    listed = set()
    with open(path, "r", encoding="latin-1", newline="") as handle:
        reader = csv.DictReader(handle)
        unit_column = next(name for name in reader.fieldnames if name.endswith("UNITID"))
        records = list(reader)
    for record in records:
        unit = int(record[unit_column])
        level = record.get("ICLEVEL", "")
        kind = "college" if level == "1" else "community_college" if level == "2" else "trade_school"
        state = record.get("STABBR", "")
        size = int(record["INSTSIZE"]) if record.get("INSTSIZE", "").lstrip("-").isdigit() else 0
        curated = index.get(unit)
        name = curated[1] if curated else record["INSTNM"]
        weight = int(curated[5]) + 100 if curated else max(1, size) * 10
        key = book.add(name, kind, state, weight, "IPEDS HD2024" + (", site school index" if curated else ""))
        if key is None:
            continue
        seen += 1
        listed.add(unit)
        book.alias(record["INSTNM"], key, weight)
        base = record["INSTNM"].split("-")[0].strip()
        if base != record["INSTNM"] and len(base.split()) >= 2:
            book.alias(base, key, weight)
        for alias in re.split(r"[|;]", record.get("IALIAS", "") or ""):
            if school_alias(alias):
                book.alias(alias, key, weight)
        if curated:
            for alias in curated[4]:
                if school_alias(alias):
                    book.alias(alias, key, weight)
    for unit, curated in index.items():
        if unit in listed:
            continue
        key = book.add(curated[1], "college", curated[3], int(curated[5]) + 100, "site school index")
        if key is None:
            continue
        seen += 1
        for alias in curated[4]:
            if school_alias(alias):
                book.alias(alias, key, int(curated[5]) + 100)
    return seen


def hospitals(book):
    path = os.path.join(paths.SOURCES, "employers", "cms_hospitals.csv")
    if not os.path.exists(path):
        return 0
    seen = 0
    with open(path, "r", encoding="utf-8-sig", newline="") as handle:
        for record in csv.DictReader(handle):
            name = record.get("Facility Name", "")
            if not name:
                continue
            if book.add(smart_title(name), "hospital", record.get("State", ""), 5, "CMS Hospital General Information"):
                seen += 1
    return seen


def federal(book):
    path = os.path.join(paths.SOURCES, "employers", "federal_agencies.json")
    if not os.path.exists(path):
        return 0
    with open(path, "r", encoding="utf-8") as handle:
        agencies = json.load(handle)
    seen = 0
    for agency in agencies:
        name = re.sub(r"\s+", " ", str(agency.get("name") or "")).strip()
        if not name or len(name) > 90:
            continue
        display = name
        match = re.match(r"^(.+) Department$", name)
        if match and agency.get("parent_id") is None:
            display = "Department of " + match.group(1)
        key = book.add(display, "federal", "DC", 20 if agency.get("parent_id") is None else 10, "Federal Register agency list")
        if key is None:
            continue
        seen += 1
        book.alias(name, key, 10)
        for prefix in ("U.S. ", "US ", "United States "):
            book.alias(prefix + display, key, 10)
        short = str(agency.get("short_name") or "").strip()
        if 3 <= len(short) <= 8 and short.isupper():
            book.alias(short, key, 10)
    return seen


def districts(book):
    path = os.path.join(paths.SOURCES, "employers", "gaz_unsd.zip")
    if not os.path.exists(path):
        return 0
    seen = 0
    with zipfile.ZipFile(path) as bundle:
        member = next(name for name in bundle.namelist() if name.endswith(".txt"))
        lines = bundle.read(member).decode("utf-8", "replace").split("\n")
    header = [cell.strip() for cell in lines[0].split("\t")]
    name_at, state_at = header.index("NAME"), header.index("USPS")
    for line in lines[1:]:
        cells = [cell.strip() for cell in line.split("\t")]
        if len(cells) <= name_at or not cells[name_at]:
            continue
        name = cells[name_at]
        if "not defined" in name.lower():
            continue
        key = book.add(name, "school_district", cells[state_at], 3, "Census Gazetteer 2024, unified school districts")
        if key is None:
            continue
        seen += 1
        match = re.match(r"^(.+ County) School District$", name)
        if match:
            for form in ("{} Schools", "{} Public Schools", "School District of {}"):
                book.alias(form.format(match.group(1)), key, 3)
        match = re.match(r"^(.+) Independent School District$", name)
        if match:
            book.alias(match.group(1) + " ISD", key, 3)
    return seen


def governments(book):
    names = geo.state_names()
    seen = 0
    commonwealths = {"MA", "VA", "PA", "KY"}
    for code, name in names.items():
        if code == "DC":
            key = book.add("District of Columbia Government", "local_government", code, 30, "Census state list")
            if key:
                book.alias("DC Government", key, 30)
                book.alias("Government of the District of Columbia", key, 30)
            continue
        display = ("Commonwealth of " if code in commonwealths else "State of ") + name
        key = book.add(display, "state_government", code, 30, "Census state list")
        if key is None:
            continue
        seen += 1
        book.alias("State of " + name, key, 30)
        book.alias(name + " State Government", key, 30)
    place_population, county_population, _ = place_build.populations()
    _, county_names = geo.counties()
    for fips, (state, name) in sorted(county_names.items(), key=lambda item: -county_population.get(item[0], 0)):
        if state not in names or not re.search(r"(County|Parish|Borough)$", name):
            continue
        people = county_population.get(fips, 0)
        key = book.add(name, "local_government", state, 2 + min(20, people // 100000), "Census county list")
        if key is None:
            continue
        seen += 1
        book.alias(f"{name} {state}", key, people)
        book.alias(f"{name} {names[state]}", key, people)
        book.alias(f"{name} Government", key, people)
    for (state, place_fips), place in sorted(geo.places().items(), key=lambda item: -place_population.get(item[0][1], 0)):
        people = place_population.get(place_fips, 0)
        if state not in names or people < MIN_CITY_POPULATION:
            continue
        key = book.add("City of " + place["name"], "local_government", state, 2 + min(20, people // 100000), "Census place list and population estimates")
        if key is None:
            continue
        seen += 1
        book.alias(f"City of {place['name']} {state}", key, people)
    return seen


def curated(book, index_names):
    path = os.path.join(HERE, "config", "employers.json")
    with open(path, "r", encoding="utf-8") as handle:
        document = json.load(handle)
    seen = 0
    pointers = []
    for entry in document["employers"]:
        target = normalize(entry["name"])
        if target in index_names:
            for alias in entry.get("aliases", []):
                key = normalize(alias)
                if key and key not in index_names:
                    pointers.append((key, target, alias))
            continue
        book.taken.discard(target)
        existing = book.rows.get(target)
        if existing:
            existing.update({"name": entry["name"], "kind": entry["kind"], "sector": KINDS[entry["kind"]][0], "naics": KINDS[entry["kind"]][1], "weight": 50, "source": "curated list"})
            if entry.get("state"):
                existing["hq_state"] = entry["state"]
                existing["states"] = {entry["state"]}
            key = target
        else:
            key = book.add(entry["name"], entry["kind"], entry.get("state", ""), 50, "curated list")
        if key is None:
            continue
        seen += 1
        for alias in entry.get("aliases", []):
            alias_key = normalize(alias)
            if alias_key in book.rows and alias_key != key:
                continue
            book.aliases[alias_key] = (key, 10 ** 9, alias)
    return seen, pointers


def main():
    companies = site.companies()
    index_names = {row["norm"] for row in companies}
    taken = set(index_names)
    for row in companies:
        for alias in row["aliases"]:
            taken.add(normalize(alias))
    book = Book(taken)
    counts = {}
    counts["curated"], pointers = curated(book, index_names)
    counts["colleges"] = colleges(book)
    counts["federal"] = federal(book)
    counts["hospitals"] = hospitals(book)
    counts["school_districts"] = districts(book)
    counts["governments"] = governments(book)
    rows = []
    for key in book.order:
        row = book.rows[key]
        state = row["hq_state"] if len(row["states"]) <= 1 else ""
        rows.append([row["norm"], row["name"], row["kind"], row["sector"], row["naics"], state, row["weight"], row["source"]])
    header = ["norm", "name", "kind", "sector", "naics", "hq_state", "weight", "source"]
    count = stage.write_csv("companies/employers.csv", header, rows)
    alias_rows = [[alias, target, "employer", display] for alias, (target, _, display) in sorted(book.aliases.items()) if target in book.rows]
    alias_rows += [[alias, target, "company", display] for alias, target, display in pointers]
    alias_count = stage.write_csv("companies/employer_aliases.csv", ["alias_norm", "norm", "target", "alias"], alias_rows)
    kind_rows = [[kind, sector, naics, label] for kind, (sector, naics, label) in KINDS.items()]
    kind_count = stage.write_csv("companies/employer_kinds.csv", ["kind", "sector", "naics", "label"], kind_rows)
    by_kind = {}
    for row in rows:
        by_kind[row[2]] = by_kind.get(row[2], 0) + 1
    source = "IPEDS HD2024 institution directory; the site school index; CMS Hospital General Information; Federal Register agency list; Census Gazetteer 2024 unified school districts; Census state, county and place lists with 2025 population estimates; scripts/ingest/ent/config/employers.json"
    urls = "https://nces.ed.gov/ipeds/datacenter/data/HD2024.zip ; https://data.cms.gov/provider-data/dataset/xubh-q36u ; https://www.federalregister.gov/api/v1/agencies ; https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/"
    stage.register(
        "companies/employers", "companies/employers.csv", ["norm"],
        stage.columns(
            ("norm", "string", "", "normalized name (CONTRACT section 4); never a name or alias of the site company index"), ("name", "string", "", "display name"),
            ("kind", "string", "", "college, community_college, trade_school, school_district, school, federal, state_government, local_government, nonprofit, hospital or health"),
            ("sector", "string", "", "site company sector the kind belongs to"), ("naics", "string", "", "NAICS code of the kind"),
            ("hq_state", "string", "", "USPS state when the name belongs to one state; empty when several states share it"),
            ("weight", "int", "", "order of preference when an alias is shared"), ("source", "string", "", "list the row came from"),
        ),
        source, urls, net.now_iso()[:10], count, license_name="U.S. government works, public domain; project files", built_by=SELF,
        coverage={"employers": count, "aliases": alias_count, "by_kind": by_kind, "from": counts},
        notes="Employers the site company index does not carry, recognised by the engine so that a typed university, hospital, school district or agency gets its sector and a proper display name. No fact about a named employer comes from this table: a row carries a kind, and the kind carries the sector and industry. Hospital names are title-cased from the upper-case CMS list.",
    )
    stage.register(
        "companies/employer_aliases", "companies/employer_aliases.csv", ["alias_norm"],
        stage.columns(("alias_norm", "string", "", "normalized alias"), ("norm", "string", "", "the employer, or the site index company when target is company"), ("target", "string", "", "employer or company"), ("alias", "string", "", "alias as written")),
        source, urls, net.now_iso()[:10], alias_count, license_name="U.S. government works, public domain; project files", built_by=SELF,
        coverage={"aliases": alias_count, "to_index_companies": len(pointers)},
        notes="School aliases are kept only when they read as a school (contain university, college, institute, school, state, tech) or are an acronym of three or more capitals; a bare place or mascot name is not an employer.",
    )
    stage.register(
        "companies/employer_kinds", "companies/employer_kinds.csv", ["kind"],
        stage.columns(("kind", "string", "", ""), ("sector", "string", "", "site company sector"), ("naics", "string", "", "NAICS code used for the kind's industry signals"), ("label", "string", "", "")),
        "project file", "", net.now_iso()[:10], kind_count, license_name="project file", built_by=SELF,
        coverage={"kinds": kind_count},
        notes="One generic company row is compiled per kind; a recognised employer points at it.",
    )
    note(f"employers: {count} employers, {alias_count} aliases; {by_kind}")


if __name__ == "__main__":
    main()
