import csv
import os
import re

from . import paths, xlsx

SOC_RE = re.compile(r"^\d\d-\d{4}$")
_cache = {}


def _bls(name):
    return os.path.join(paths.SOURCES, "bls_soc", name)


def _onet(name):
    return os.path.join(paths.SOURCES, "onet_titles", name)


def structure():
    if "structure" in _cache:
        return _cache["structure"]
    out = {}
    levels = ["major", "minor", "broad", "detailed"]
    current = {}
    for row in xlsx.rows(_bls("soc_structure_2018.xlsx")):
        cells = list(row) + [None] * 5
        for index, level in enumerate(levels):
            code = cells[index]
            if code and SOC_RE.match(str(code).strip()) and cells[4]:
                code = str(code).strip()
                current[level] = code
                out[code] = {
                    "title": str(cells[4]).strip(),
                    "level": level,
                    "major": current.get("major", ""),
                    "minor": current.get("minor", "") if index >= 1 else "",
                    "broad": current.get("broad", "") if index >= 2 else "",
                }
    _cache["structure"] = out
    return out


def detailed():
    return {code: info["title"] for code, info in structure().items() if info["level"] == "detailed"}


def title(code):
    info = structure().get(code)
    return info["title"] if info else ""


def major(code):
    return code[:2] + "-0000"


def minor(code):
    info = structure().get(code)
    return info["minor"] if info else ""


def broad(code):
    return code[:6] + "0"


def direct_match_titles():
    out = []
    started = False
    for row in xlsx.rows(_bls("soc_2018_direct_match_title_file.xlsx")):
        cells = [str(c).strip() if c is not None else "" for c in row] + ["", "", "", ""]
        if not started:
            started = cells[0] == "2018 SOC Code"
            continue
        if SOC_RE.match(cells[0]) and cells[2]:
            out.append((cells[0], cells[2], cells[3].lower() == "x"))
    return out


def soc2010_to_2018():
    if "x1018" in _cache:
        return _cache["x1018"]
    out = {}
    started = False
    for row in xlsx.rows(_bls("soc_2010_to_2018_crosswalk.xlsx")):
        cells = [str(c).strip() if c is not None else "" for c in row] + ["", "", "", ""]
        if not started:
            started = cells[0] == "2010 SOC Code"
            continue
        if SOC_RE.match(cells[0]) and SOC_RE.match(cells[2]):
            out.setdefault(cells[0], [])
            if cells[2] not in out[cells[0]]:
                out[cells[0]].append(cells[2])
    _cache["x1018"] = out
    return out


def onet_to_soc():
    if "onet" in _cache:
        return _cache["onet"]
    out = {}
    with open(_onet("2019_to_SOC_Crosswalk.csv"), "r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            out[row["O*NET-SOC 2019 Code"].strip()] = row["2018 SOC Code"].strip()
    _cache["onet"] = out
    return out


def onet2010_to_2019():
    if "onet10" in _cache:
        return _cache["onet10"]
    out = {}
    with open(_onet("2010_to_2019_Crosswalk.csv"), "r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            out.setdefault(row["O*NET-SOC 2010 Code"].strip(), [])
            target = row["O*NET-SOC 2019 Code"].strip()
            if target not in out[row["O*NET-SOC 2010 Code"].strip()]:
                out[row["O*NET-SOC 2010 Code"].strip()].append(target)
    _cache["onet10"] = out
    return out


def onet_titles():
    if "onet_titles" in _cache:
        return _cache["onet_titles"]
    out = {}
    with open(_onet("Occupation Data.txt"), "r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            out[row["O*NET-SOC Code"].strip()] = row["Title"].strip()
    _cache["onet_titles"] = out
    return out


def longest_prefix(rules):
    ordered = sorted(rules, key=lambda rule: -len(rule[0]))

    def lookup(code):
        for rule in ordered:
            if code.startswith(rule[0]):
                return rule
        return None

    return lookup
