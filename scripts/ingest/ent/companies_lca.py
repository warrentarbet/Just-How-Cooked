#!/usr/bin/env python3
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import oflc_build
from lib import company, paths


def note(message):
    sys.stderr.write(message + "\n")
    sys.stderr.flush()


def bump(table, key, amount=1):
    table[key] = table.get(key, 0) + amount


def build():
    by_fein = {}
    by_name = {}
    name_feins = {}
    key_cache = {}
    rows = 0
    for position, row in oflc_build.filings():
        rows += 1
        raw = row[position["employer"]]
        key = key_cache.get(raw)
        if key is None:
            key = company.strict_key(raw)
            key_cache[raw] = key
        if not key:
            continue
        fein = row[position["fein"]]
        if len(fein) != 9 or not fein.isdigit() or fein in ("000000000", "999999999"):
            fein = ""
        bucket = by_fein if fein else by_name
        entity = bucket.get(fein or key)
        if entity is None:
            entity = {"names": {}, "keys": {}, "naics": {}, "states": {}, "cities": {}, "years": {}, "lca": 0, "perm": 0, "employees": {}, "dependent": 0, "trade": {}}
            bucket[fein or key] = entity
        bump(entity["names"], raw)
        bump(entity["keys"], key)
        if fein:
            bump(name_feins.setdefault(key, {}), fein)
        naics = row[position["naics"]]
        if naics:
            bump(entity["naics"], naics)
        state = row[position["employer_state"]]
        if state:
            bump(entity["states"], state)
            city = row[position["employer_city"]].strip().title()
            if city:
                bump(entity["cities"], city + ", " + state)
        year = row[position["fiscal_year"]]
        if year:
            bump(entity["years"], year)
        if row[position["kind"]] == "LCA":
            entity["lca"] += 1
            if row[position["h1b_dependent"]] == "Y":
                entity["dependent"] += 1
        else:
            entity["perm"] += 1
            employees = row[position["employees"]]
            if employees and employees.replace(",", "").isdigit() and year:
                value = int(employees.replace(",", ""))
                if 0 < value < 5000000:
                    entity["employees"].setdefault(year, []).append(value)
    attached = 0
    name_index = {}
    for key, entity in list(by_name.items()):
        feins = name_feins.get(key)
        if not feins:
            name_index[key] = "N:" + key
            continue
        target = max(feins, key=lambda f: (feins[f], f))
        name_index[key] = "F:" + target
        merged = by_fein[target]
        for field in ("names", "keys", "naics", "states", "cities", "years"):
            for item, count in entity[field].items():
                bump(merged[field], item, count)
        merged["lca"] += entity["lca"]
        merged["perm"] += entity["perm"]
        merged["dependent"] += entity["dependent"]
        for year, values in entity["employees"].items():
            merged["employees"].setdefault(year, []).extend(values)
        merged.setdefault("name_feins", {})[key] = len(feins)
        del by_name[key]
        attached += 1
    out = []
    for identifier, entity in list(by_fein.items()) + [("N:" + key, value) for key, value in by_name.items()]:
        top = lambda table, n=1: [k for k, _ in sorted(table.items(), key=lambda item: (-item[1], item[0]))[:n]]
        employees = None
        employees_year = ""
        if entity["employees"]:
            employees_year = max(entity["employees"])
            values = sorted(entity["employees"][employees_year])
            employees = values[len(values) // 2]
        naics_total = sum(entity["naics"].values())
        out.append({
            "id": identifier if identifier.startswith("N:") else "F:" + identifier,
            "fein": "" if identifier.startswith("N:") else identifier,
            "name": top(entity["names"])[0],
            "names": top(entity["names"], 6),
            "keys": sorted(entity["keys"], key=lambda k: (-entity["keys"][k], k))[:12],
            "key_counts": {k: entity["keys"][k] for k in sorted(entity["keys"], key=lambda k: (-entity["keys"][k], k))[:12]},
            "naics": top(entity["naics"])[0] if entity["naics"] else "",
            "naics_share": round(max(entity["naics"].values()) / naics_total, 3) if naics_total else None,
            "state": top(entity["states"])[0] if entity["states"] else "",
            "city": top(entity["cities"])[0] if entity["cities"] else "",
            "lca": entity["lca"], "perm": entity["perm"], "years": dict(sorted(entity["years"].items())),
            "employees": employees, "employees_year": employees_year,
            "h1b_dependent_share": round(entity["dependent"] / entity["lca"], 3) if entity["lca"] else None,
        })
    out.sort(key=lambda e: -(e["lca"] + e["perm"]))
    path = os.path.join(paths.SOURCES, "dol_oflc", "employers.json")
    with open(path + ".tmp", "w", encoding="utf-8") as handle:
        json.dump({"rows": rows, "entities": out, "name_index": name_index}, handle)
    os.replace(path + ".tmp", path)
    note(f"employers: {len(out):,d} entities from {rows:,d} filings ({attached:,d} name-only groups attached to an EIN)")
    return out


def load():
    path = os.path.join(paths.SOURCES, "dol_oflc", "employers.json")
    if not os.path.exists(path):
        return build()
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)["entities"]


def name_index():
    path = os.path.join(paths.SOURCES, "dol_oflc", "employers.json")
    if not os.path.exists(path):
        build()
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle).get("name_index", {})


def entity_id(fein, employer_key, index):
    if len(fein) == 9 and fein.isdigit() and fein not in ("000000000", "999999999"):
        return "F:" + fein
    return index.get(employer_key, "N:" + employer_key)


if __name__ == "__main__":
    build()
