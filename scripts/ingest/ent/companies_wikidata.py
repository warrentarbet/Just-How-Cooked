#!/usr/bin/env python3
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import company, net, paths, site
from lib.norm import normalize

API = "https://www.wikidata.org/w/api.php"
SPARQL = "https://query.wikidata.org/sparql"
ORG_WORDS = re.compile(r"\b(compan|corporat|conglomerate|retailer|bank|airline|firm|agency|manufacturer|restaurant|chain|organi[sz]ation|universit|college|department|start-?up|studio|publisher|network|league|platform|developer|laborator|foundation|institut|business|brand|subsidiary|division|enterprise|provider|maker|group|insurer|carrier|broadcaster|newspaper|magazine|hospital|health system|nonprofit|non-profit|charity|association|bureau|administration|commission|military|army|navy|air force|service branch|think tank|exchange|fund|lender|utility|railroad|railway|operator|label|team|franchise|school district|government|authority|council|consultancy|law firm|accounting|software|technology|pharmaceutical|biotech|automaker|aerospace|semiconductor|e-commerce|marketplace|website|app|video game|streaming|holding|cooperative|credit union|museum|library|program|unit of|arm of|office of)", re.I)
NOT_ORG = re.compile(r"\b(disambiguation|family name|given name|film|album|song|single by|novel|book by|painting|village|commune|river|mountain|species|genus|protein|gene|asteroid|television series|tv series|episode|ship|human settlement|unincorporated community|census-designated|municipality|district of|street|building in|skyscraper|stadium|award|fictional|character|rapper|singer|actor|actress|politician|footballer|player|band)\b", re.I)
PROPS = {"P31": "instance", "P17": "country", "P159": "hq", "P5531": "cik", "P1278": "lei", "P414": "exchange", "P1128": "employees", "P856": "website", "P452": "industry", "P571": "inception", "P1448": "official_name", "P749": "parent", "P127": "owner", "P355": "subsidiary", "P576": "dissolved", "P3224": "naics", "P1320": "opencorporates"}


def note(message):
    sys.stderr.write(message + "\n")
    sys.stderr.flush()


def cache_dir():
    path = os.path.join(paths.source_dir("wikidata"), "search")
    os.makedirs(path, exist_ok=True)
    return path


def slug(text):
    return re.sub(r"[^a-z0-9]+", "_", normalize(text))[:80] or "x"


def search(term):
    dest = os.path.join(cache_dir(), slug(term) + ".json")
    try:
        return net.fetch_json(API, dest, max_age_days=120, quiet=True, params={"action": "wbsearchentities", "search": term, "language": "en", "uselang": "en", "type": "item", "limit": "8", "format": "json"})
    except (net.FetchError, ValueError) as error:
        note(f"wikidata search {term!r}: {error}")
        return {}


def entities(ids):
    directory = os.path.join(paths.source_dir("wikidata"), "entity")
    os.makedirs(directory, exist_ok=True)
    out = {}
    missing = []
    for qid in ids:
        path = os.path.join(directory, qid + ".json")
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as handle:
                out[qid] = json.load(handle)
        else:
            missing.append(qid)
    for start in range(0, len(missing), 45):
        batch = missing[start:start + 45]
        try:
            response = net.request(API, params={"action": "wbgetentities", "ids": "|".join(batch), "props": "labels|aliases|descriptions|claims|sitelinks", "languages": "en|mul", "sitefilter": "enwiki", "format": "json"}, timeout=120)
            payload = response.json()
        except (net.FetchError, ValueError) as error:
            note(f"wikidata entities: {error}")
            continue
        for qid, entity in (payload.get("entities") or {}).items():
            slim = slim_entity(entity)
            with open(os.path.join(directory, qid + ".json"), "w", encoding="utf-8") as handle:
                json.dump(slim, handle, ensure_ascii=False)
            out[qid] = slim
    return out


def claim_values(entity, prop):
    out = []
    for claim in (entity.get("claims") or {}).get(prop, []):
        if claim.get("rank") == "deprecated":
            continue
        snak = claim.get("mainsnak") or {}
        value = (snak.get("datavalue") or {}).get("value")
        if value is None:
            continue
        qualifiers = claim.get("qualifiers") or {}
        point = ""
        for q in qualifiers.get("P585", []):
            stamp = ((q.get("datavalue") or {}).get("value") or {}).get("time", "")
            point = stamp[1:11] if stamp else ""
        ticker = ""
        for q in qualifiers.get("P249", []):
            ticker = (q.get("datavalue") or {}).get("value") or ""
        ended = bool(qualifiers.get("P582"))
        if isinstance(value, dict):
            if "id" in value:
                rendered = value["id"]
            elif "amount" in value:
                rendered = value["amount"].lstrip("+")
            elif "time" in value:
                rendered = value["time"][1:11]
            elif "text" in value:
                rendered = value["text"]
            else:
                rendered = json.dumps(value)
        else:
            rendered = str(value)
        out.append({"v": rendered, "at": point, "ticker": ticker, "ended": ended, "rank": claim.get("rank", "normal")})
    return out


def slim_entity(entity):
    slim = {
        "id": entity.get("id"),
        "label": ((entity.get("labels") or {}).get("en") or (entity.get("labels") or {}).get("mul") or {}).get("value", ""),
        "description": ((entity.get("descriptions") or {}).get("en") or {}).get("value", ""),
        "aliases": [a.get("value", "") for language in ("en", "mul") for a in (entity.get("aliases") or {}).get(language, [])],
        "enwiki": ((entity.get("sitelinks") or {}).get("enwiki") or {}).get("title", ""),
    }
    for prop, name in PROPS.items():
        values = claim_values(entity, prop)
        if values:
            slim[name] = values
    return slim


def run(limit=None):
    companies = site.companies()
    if limit:
        companies = companies[:limit]
    started = time.time()
    budget = float(os.environ.get("JHC_WIKIDATA_MINUTES", "20")) * 60
    wanted = {}
    for index, entry in enumerate(companies):
        if time.time() - started > budget:
            note(f"wikidata: time budget reached after {index} of {len(companies)} companies; the next run continues from the cache")
            break
        terms = [entry["name"]]
        payload = search(entry["name"])
        hits = payload.get("search") or []
        if not hits:
            for alias in sorted(entry["aliases"], key=lambda a: -len(a)):
                if len(normalize(alias).split()) >= 2:
                    payload = search(alias)
                    hits = payload.get("search") or []
                    terms.append(alias)
                    if hits:
                        break
        wanted[entry["norm"]] = [h["id"] for h in hits[:6]]
        if (index + 1) % 250 == 0:
            note(f"wikidata search {index + 1}/{len(companies)} in {time.time() - started:.0f}s")
    ids = sorted({qid for values in wanted.values() for qid in values})
    note(f"wikidata: fetching {len(ids)} candidate entities")
    entities(ids)
    with open(os.path.join(paths.source_dir("wikidata"), "candidates.json"), "w", encoding="utf-8") as handle:
        json.dump({"fetched_at": net.now_iso(), "candidates": wanted}, handle)
    note(f"wikidata: done, {len(wanted)} companies, {len(ids)} entities, {time.time() - started:.0f}s")


def hq_states(ids):
    dest = os.path.join(paths.source_dir("wikidata"), "hq_states.json")
    known = {}
    if os.path.exists(dest):
        with open(dest, "r", encoding="utf-8") as handle:
            known = json.load(handle)
    todo = [q for q in ids if q not in known]
    for start in range(0, len(todo), 150):
        batch = todo[start:start + 150]
        query = "SELECT ?place ?iso WHERE { VALUES ?place { %s } ?place wdt:P131* ?state . ?state wdt:P300 ?iso . FILTER(STRSTARTS(?iso, \"US-\")) }" % " ".join("wd:" + q for q in batch)
        try:
            response = net.request(SPARQL, params={"query": query, "format": "json"}, headers={"Accept": "application/sparql-results+json"}, timeout=120, tries=2)
            rows = response.json()["results"]["bindings"]
        except (net.FetchError, ValueError, KeyError) as error:
            note(f"wikidata hq states: {error}")
            continue
        for qid in batch:
            known.setdefault(qid, "")
        for row in rows:
            qid = row["place"]["value"].rsplit("/", 1)[-1]
            iso = row["iso"]["value"]
            if len(iso) == 5:
                known[qid] = iso[3:]
        with open(dest, "w", encoding="utf-8") as handle:
            json.dump(known, handle)
    return known


if __name__ == "__main__":
    run(int(sys.argv[1]) if len(sys.argv) > 1 else None)
