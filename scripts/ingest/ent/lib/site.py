import json
import os
import re

from . import paths
from .norm import normalize

FAMILIES = ["swe", "data", "product", "it", "finance", "accounting", "consulting", "marketing", "sales", "ops", "hr", "legal", "healthcare", "science", "engineering", "creative", "education", "government", "trades", "service"]
SECTORS = ["tech", "ai", "finance", "consulting", "healthcare", "consumer", "industrial", "media", "transport", "public"]


def _squash(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _group(filename, valid):
    base = os.path.basename(filename)[:-5].lower()
    if base in valid:
        return base
    head = re.split(r"[-_.\s]", base)[0]
    return head if head in valid else None


def _weight(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:
        return None
    return int(min(100, max(1, round(number))))


def _load(kind, valid):
    directory = os.path.join(paths.ROOT, "data", "src", kind)
    merged = {}
    try:
        names = sorted(n for n in os.listdir(directory) if n.endswith(".json") and not n.startswith("."))
    except OSError:
        names = []
    for name in names:
        group = _group(name, valid)
        if not group:
            continue
        try:
            with open(os.path.join(directory, name), "r", encoding="utf-8-sig") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            continue
        if not isinstance(data, list):
            continue
        for entry in data:
            if not isinstance(entry, dict):
                continue
            raw = entry.get("name") if isinstance(entry.get("name"), str) else entry.get("title") if isinstance(entry.get("title"), str) else ""
            display = _squash(raw)
            key = normalize(display)
            if not key:
                continue
            weight = _weight(entry.get("weight"))
            if weight is None:
                weight = 1
            aliases = [a for a in (entry.get("aliases") or []) if isinstance(a, str)]
            previous = merged.get(key)
            if previous is None:
                merged[key] = {"norm": key, "name": display, "group": group, "weight": weight, "aliases": list(aliases)}
            elif weight > previous["weight"]:
                previous.update({"name": display, "group": group, "weight": weight, "aliases": aliases + previous["aliases"]})
            else:
                previous["aliases"].extend(aliases)
    rows = sorted(merged.values(), key=lambda r: (-r["weight"], r["name"].lower(), r["name"]))
    for row in rows:
        seen = {row["norm"]}
        cleaned = []
        for alias in row["aliases"]:
            text = _squash(alias)
            key = normalize(text)
            if key and key not in seen:
                seen.add(key)
                cleaned.append(text)
        row["aliases"] = cleaned
    return rows


def companies():
    return _load("companies", SECTORS)


def roles():
    return _load("roles", FAMILIES)
