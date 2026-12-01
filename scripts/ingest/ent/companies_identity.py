#!/usr/bin/env python3
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import companies_edgar
import companies_lca
import companies_wikidata
from lib import company, geo, net, paths, site, stage
from lib.norm import normalize

SELF = "scripts/ingest/ent/companies_identity.py"
TICKER = re.compile(r"[A-Z]{1,5}(\.[A-Z])?")
GOVERNMENT = {"Q327333"}
EDUCATION = {"Q3918"}
NONPROFIT = {"Q163740"}
PUBLIC_CLASS = {"Q891723"}
GOVERNMENT_WORDS = re.compile(r"\b(government|federal|agency of|department of|ministry|military|armed forces|service branch|army|navy|air force|marine corps|coast guard|police|municipal|intelligence service|central bank|legislature|court|national laboratory|public transit|transit authority|postal service|city in|state of)\b", re.I)
EDUCATION_WORDS = re.compile(r"\b(university|college|school district|institute of technology|public school)\b", re.I)
NONPROFIT_WORDS = re.compile(r"\b(non-?profit|charity|charitable|foundation|think tank|non-governmental|humanitarian|intergovernmental|international organization|trade association|professional association)\b", re.I)
US = "Q30"


def note(message):
    sys.stderr.write(message + "\n")
    sys.stderr.flush()


def is_ticker(alias):
    text = alias.strip()
    return bool(TICKER.fullmatch(text)) and text == text.upper()


def name_keys(item):
    strong = {company.strict_key(item["name"])}
    weak = set()
    for alias in item["aliases"]:
        if is_ticker(alias):
            continue
        key = company.strict_key(alias)
        if not key:
            continue
        if len(key.split()) >= 2 or len(key) >= 10:
            strong.add(key)
        elif len(key) >= 6:
            weak.add(key)
    strong.discard("")
    return strong, weak - strong


SMALL_WORDS = {"of", "and", "the", "at", "for", "in", "on", "a", "an"}
BRACKETED = re.compile(r"[\(\[]([^\)\]]{2,80})[\)\]]")


def abbreviates(short_key, long_key):
    short = short_key.split()
    words = [w for w in long_key.split() if w not in SMALL_WORDS]
    if not short or len(words) < 2 or short_key == long_key:
        return False
    if len(short) == 1:
        name = short[0]
        if 3 <= len(name) <= 7:
            initials = "".join(w[0] for w in words)
            if name in (initials, initials + "co", initials + "c"):
                return True
            head = initials[:-1]
            if len(name) > len(head) and name.startswith(head) and words[-1].startswith(name[len(head):]):
                return True
        if len(name) >= 5:
            for cut in range(3, len(name) - 1):
                if words[0].startswith(name[:cut]) and any(w.startswith(name[cut:]) for w in words[1:]):
                    return True
        return False
    position = 0
    for token in short:
        if position >= len(words):
            return False
        if len(token) >= 3 and words[position].startswith(token):
            position += 1
        elif 2 <= len(token) <= 5 and "".join(w[0] for w in words[position:position + len(token)]) == token:
            position += len(token)
        else:
            return False
    return True


def bracket_keys(entity):
    cached = entity.get("_bracket_keys")
    if cached is None:
        cached = set()
        for name in entity.get("names", []):
            for match in BRACKETED.finditer(name):
                cached.add(company.strict_key(match.group(1)))
            if " / " in name:
                cached.update(company.strict_key(part) for part in name.split(" / ")[1:])
        cached.discard("")
        entity["_bracket_keys"] = cached
    return cached


def sic_rules():
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "config", "sic_naics.json"), "r", encoding="utf-8") as handle:
        rules = json.load(handle)["rules"]
    return sorted(((str(prefix), str(code)) for prefix, code in rules), key=lambda rule: -len(rule[0]))


SIC_RULES = []
NAICS_CODES = set()
SECTOR_NAICS = {}


def sector_prefixes(sector):
    if not SECTOR_NAICS:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "config", "sector_map.json"), "r", encoding="utf-8") as handle:
            for name, spec in json.load(handle)["sectors"].items():
                SECTOR_NAICS[name] = tuple(prefix for prefix, _ in spec["naics"])
    return SECTOR_NAICS.get(sector, ())


def known_naics(code):
    if not NAICS_CODES:
        path = os.path.join(paths.STAGE, "market", "naics_map.csv")
        if os.path.exists(path):
            NAICS_CODES.update(row["naics"] for row in stage.read_csv("market/naics_map.csv"))
        else:
            NAICS_CODES.add("")
    if NAICS_CODES == {""}:
        return code
    while code and code not in NAICS_CODES:
        code = code[:-1]
    return code


def naics_of_sic(sic):
    if not SIC_RULES:
        SIC_RULES.extend(sic_rules())
    for prefix, code in SIC_RULES:
        if sic.startswith(prefix):
            return code
    return ""


def kind_of(classes, description):
    if classes & GOVERNMENT or GOVERNMENT_WORDS.search(description):
        return "government"
    if classes & EDUCATION or EDUCATION_WORDS.search(description):
        return "education"
    if classes & NONPROFIT or NONPROFIT_WORDS.search(description):
        return "nonprofit"
    return ""


def sec_side(companies):
    directory = os.path.join(paths.SOURCES, "sec_edgar")
    tickers_path = os.path.join(directory, "company_tickers.json")
    if not os.path.exists(tickers_path):
        return {}
    with open(tickers_path, "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    exchange_payload = None
    exchange_path = os.path.join(directory, "company_tickers_exchange.json")
    if os.path.exists(exchange_path):
        with open(exchange_path, "r", encoding="utf-8") as handle:
            exchange_payload = json.load(handle)
    tickers = companies_edgar.parse_tickers(payload, exchange_payload)
    matches = companies_edgar.match_companies(companies, tickers)
    out = {}
    for norm, match in matches.items():
        cik = match["cik"]
        record = {"cik": cik, "confidence": match["confidence"], "method": match["method"], "name": match["entry"]["name"], "tickers": match["entry"]["tickers"], "exchange": match["entry"].get("exchange", ""),
                  "sic": "", "sic_description": "", "hq_state": "", "ein": "", "former_names": [], "employees": None, "employees_date": ""}
        submission = os.path.join(directory, "submissions", f"{cik}.json")
        if os.path.exists(submission):
            try:
                with open(submission, "r", encoding="utf-8") as handle:
                    parsed = companies_edgar.parse_submissions(json.load(handle))
            except ValueError:
                parsed = None
            if parsed:
                identity = parsed["identity"]
                record.update({"name": identity["name"] or record["name"], "sic": identity["sic"], "sic_description": identity["sic_description"], "hq_state": identity["hq_state"], "ein": identity["ein"],
                               "former_names": identity["former_names"], "exchange": "|".join(identity["exchanges"]) or record["exchange"], "tickers": identity["tickers"] or record["tickers"]})
        facts = os.path.join(directory, "facts", f"{cik}.json")
        if os.path.exists(facts):
            try:
                with open(facts, "r", encoding="utf-8") as handle:
                    parsed_facts = companies_edgar.parse_companyfacts(json.load(handle))
            except ValueError:
                parsed_facts = []
            counts = [f for f in parsed_facts if f["fact"] == "employees" and f["value"]]
            if counts:
                latest = max(counts, key=lambda f: (f["period_end"], f["filed"]))
                record["employees"] = int(latest["value"])
                record["employees_date"] = latest["period_end"]
        out[norm] = record
    return out


def wikidata_side(companies, sec):
    directory = os.path.join(paths.SOURCES, "wikidata")
    search_dir = os.path.join(directory, "search")
    wanted = {}
    for item in companies:
        hits = []
        for term in [item["name"]] + sorted((a for a in item["aliases"] if len(normalize(a).split()) >= 2), key=lambda a: -len(a)):
            path = os.path.join(search_dir, companies_wikidata.slug(term) + ".json")
            if not os.path.exists(path):
                continue
            try:
                with open(path, "r", encoding="utf-8") as handle:
                    found = (json.load(handle).get("search") or [])[:6]
            except ValueError:
                found = []
            term_key = company.strict_key(term)
            hits = [(h["id"], company.strict_key(((h.get("match") or {}).get("text")) or h.get("label") or "") == term_key) for h in found]
            if hits:
                break
        if hits:
            wanted[item["norm"]] = hits
    ids = sorted({q for values in wanted.values() for q, _ in values})
    entities = companies_wikidata.entities(ids)
    out = {}
    places = set()
    for item in companies:
        candidates = wanted.get(item["norm"])
        if not candidates:
            continue
        strong, weak = name_keys(item)
        site_tickers = {a.strip().upper() for a in item["aliases"] if is_ticker(a)}
        sec_cik = sec.get(item["norm"], {}).get("cik")
        best = None
        scored = []
        for rank, (qid, search_exact) in enumerate(candidates):
            entity = entities.get(qid)
            if not entity:
                continue
            description = entity.get("description", "")
            classes = {v["v"] for v in entity.get("instance", [])}
            org_like = bool(entity.get("cik") or entity.get("lei") or entity.get("exchange") or entity.get("employees") or entity.get("hq") or entity.get("industry") or companies_wikidata.ORG_WORDS.search(description) or classes & (GOVERNMENT | EDUCATION | NONPROFIT | PUBLIC_CLASS))
            if companies_wikidata.NOT_ORG.search(description) and not (entity.get("cik") or entity.get("exchange")):
                continue
            if not org_like:
                continue
            labels = {company.strict_key(entity.get("label", ""))} | {company.strict_key(a) for a in entity.get("aliases", [])} | {company.strict_key(v["v"]) for v in entity.get("official_name", [])}
            labels.discard("")
            name_exact = company.strict_key(item["name"]) in labels or search_exact
            alias_exact = bool((strong | weak) & labels)
            entity_tickers = {v["ticker"].upper() for v in entity.get("exchange", []) if v.get("ticker")}
            ciks = {int(v["v"]) for v in entity.get("cik", []) if str(v["v"]).isdigit()}
            cik_agrees = bool(sec_cik and sec_cik in ciks)
            ticker_agrees = bool(site_tickers & entity_tickers)
            if not (name_exact or alias_exact or cik_agrees or ticker_agrees):
                continue
            score = (3 if cik_agrees else 0) + (2 if ticker_agrees else 0) + (2 if name_exact else 0) + (1 if alias_exact else 0) + max(0.0, 1.0 - 0.2 * rank)
            score += 0.5 if any(v["v"] == US for v in entity.get("country", [])) else 0
            score += 0.5 if entity.get("employees") else 0
            score += 0.5 if entity.get("enwiki") else 0
            score -= 1 if entity.get("dissolved") else 0
            scored.append((score, -rank, qid, cik_agrees, ticker_agrees, name_exact))
        if not scored:
            continue
        scored.sort(reverse=True)
        score, _, qid, cik_agrees, ticker_agrees, name_exact = scored[0]
        runner = scored[1][0] if len(scored) > 1 else -9
        if cik_agrees or ticker_agrees:
            confidence, method = 0.97, "Wikidata item shares the SEC CIK or a ticker alias"
        elif name_exact and score - runner >= 1:
            confidence, method = 0.9, "Wikidata label or alias equals the company name; clear of the next candidate"
        elif name_exact:
            confidence, method = 0.75, "Wikidata label equals the company name; another organization is close"
        else:
            confidence, method = 0.7, "Wikidata alias equals a company alias"
        entity = entities[qid]
        employees = None
        employees_date = ""
        counts = [v for v in entity.get("employees", []) if re.fullmatch(r"\d+(\.\d+)?", v["v"])]
        if counts:
            latest = max(counts, key=lambda v: (v["at"], v["rank"] == "preferred"))
            employees = int(float(latest["v"]))
            employees_date = re.sub(r"(-00)+$", "", latest["at"])
        hq = [v["v"] for v in entity.get("hq", []) if not v.get("ended")]
        places.update(hq[:1])
        classes = {v["v"] for v in entity.get("instance", [])}
        listings = [(v["ticker"], v["v"]) for v in entity.get("exchange", []) if v.get("ticker") and not v.get("ended")]
        out[item["norm"]] = {
            "qid": qid, "confidence": confidence, "method": method, "label": entity.get("label", ""), "description": entity.get("description", ""),
            "official": [v["v"] for v in entity.get("official_name", [])][:3], "aliases": entity.get("aliases", [])[:25],
            "cik": next((int(v["v"]) for v in entity.get("cik", []) if str(v["v"]).isdigit()), None), "lei": next((v["v"] for v in entity.get("lei", [])), ""),
            "tickers": [t for t, _ in listings], "listed": bool(listings) or bool(classes & PUBLIC_CLASS), "employees": employees, "employees_date": employees_date,
            "hq_place": hq[0] if hq else "", "country": next((v["v"] for v in entity.get("country", [])), ""), "inception": next((v["v"][:4] for v in entity.get("inception", [])), ""),
            "website": next((v["v"] for v in entity.get("website", [])), ""), "parent": bool(entity.get("parent") or entity.get("owner")),
            "kind": kind_of(classes, entity.get("description", "")),
            "naics": next((v["v"] for v in entity.get("naics", [])), ""),
        }
    states = companies_wikidata.hq_states(sorted(places)) if places else {}
    for record in out.values():
        record["hq_state"] = states.get(record["hq_place"], "")
    return out


DISTINCTIVE_FIRST_WORD = 5
GENERIC_TAIL = {"com", "enterprise", "enterprises", "services", "service", "corporation", "technologies", "technology", "usa", "us", "america", "americas", "north", "holdings", "group", "brands", "stores", "digital", "labs", "international", "global", "worldwide", "associates", "operations", "management", "solutions", "systems", "development", "center", "web", "data", "retail", "payments", "financial", "bank", "securities", "consulting", "advisory", "tax", "and", "of", "llp", "lp", "inc", "motors", "energy", "health", "healthcare", "pharmaceuticals", "research", "studios", "media", "entertainment", "interactive", "games", "airlines", "air", "lines", "logistics", "supply", "chain", "manufacturing", "products", "industries", "platforms"}


def main_keys(entity):
    total = sum(entity["key_counts"].values()) or 1
    floor = max(3, 0.05 * total)
    return [key for key, count in entity["key_counts"].items() if count >= floor]


def lca_side(companies, sec, wikidata, employers):
    by_key = {}
    by_fein = {}
    first_token = {}
    for entity in employers:
        if "key_counts" not in entity:
            entity["key_counts"] = {key: 1 for key in entity["keys"]}
        keys = main_keys(entity)
        entity["main_keys"] = keys
        for key in keys:
            by_key.setdefault(key, []).append(entity)
        if entity["fein"]:
            by_fein[entity["fein"]] = entity
        if entity["lca"] + entity["perm"] >= 5 and keys:
            first_token.setdefault(keys[0].split()[0], []).append(entity)
    sec_cities = {}
    directory = os.path.join(paths.SOURCES, "sec_edgar", "submissions")
    for norm, record in sec.items():
        path = os.path.join(directory, f"{record['cik']}.json")
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as handle:
                    parsed = companies_edgar.parse_submissions(json.load(handle))
                if parsed and parsed["identity"]["hq_city"] and parsed["identity"]["hq_state"]:
                    sec_cities[norm] = normalize(parsed["identity"]["hq_city"]) + "|" + parsed["identity"]["hq_state"]
            except ValueError:
                pass
    out = {}
    for item in companies:
        norm = item["norm"]
        strong, weak = name_keys(item)
        site_key = company.strict_key(item["name"])
        legal = set()
        sec_record = sec.get(norm)
        wd_record = wikidata.get(norm)
        if sec_record:
            legal.add(company.strict_key(sec_record["name"]))
            legal.update(company.strict_key(n) for n in sec_record["former_names"][:3])
        if wd_record and wd_record["confidence"] >= 0.9:
            legal.add(company.strict_key(wd_record["label"]))
            legal.update(company.strict_key(n) for n in wd_record["official"])
        legal.discard("")
        hq_state = (sec_record or {}).get("hq_state") or (wd_record or {}).get("hq_state") or ""
        matched = {}

        def accept(entity, confidence, method):
            current = matched.get(entity["id"])
            if current is None or confidence > current[1]:
                matched[entity["id"]] = (entity, confidence, method)

        if sec_record and sec_record["ein"] and sec_record["ein"] in by_fein:
            candidate = by_fein[sec_record["ein"]]
            firsts = {k.split()[0] for k in ({site_key} | legal | strong) if k}
            if any(key.split()[0] in firsts for key in candidate["main_keys"]):
                accept(candidate, 0.99, "EIN on SEC filings equals the EIN on the labor filings and the names agree")
        short = len(site_key.split()) == 1 and len(site_key) <= 4
        for entity in by_key.get(site_key, []):
            volume = entity["lca"] + entity["perm"]
            if volume < 3:
                continue
            if short and not (entity["main_keys"][0] == site_key and (volume >= 50 or (hq_state and entity["state"] == hq_state))):
                continue
            accept(entity, 0.95, "employer name on the labor filings equals the company name")
        for key in legal - {site_key}:
            if len(key.split()) == 1 and len(key) <= 4:
                continue
            for entity in by_key.get(key, []):
                if entity["lca"] + entity["perm"] >= 3:
                    accept(entity, 0.95, "employer name equals the registrant or official name")
        own_firsts = {k.split()[0] for k in ({site_key} | legal) if k}
        own_names = {site_key} | legal
        for key in strong - {site_key} - legal:
            same_house = key.split()[0] in own_firsts
            short_form = abbreviates(site_key, key)
            for entity in by_key.get(key, []):
                if entity["lca"] + entity["perm"] >= 3:
                    if own_names & bracket_keys(entity):
                        accept(entity, 0.95, "the employer writes the company name in brackets after its own")
                    elif short_form:
                        accept(entity, 0.93, "employer name equals an alias that the company name abbreviates")
                    elif same_house:
                        accept(entity, 0.92, "employer name equals a multi-word or long alias of the company")
                    else:
                        accept(entity, 0.86, "employer name equals a brand or subsidiary alias of the company")
        anchors = [e for e, c, _ in matched.values() if c >= 0.92]
        anchor_states = {e["state"] for e in anchors if e["state"]} | ({hq_state} if hq_state else set())
        anchor_naics = {e["naics"][:2] for e in anchors if e["naics"]}
        anchor_cities = {normalize(e["city"].split(",")[0]) + "|" + e["state"] for e in anchors if e["city"]}
        if norm in sec_cities:
            anchor_cities.add(sec_cities[norm])
        for key in weak:
            for entity in by_key.get(key, []):
                if entity["lca"] + entity["perm"] >= 3 and entity["state"] in anchor_states and (not anchor_naics or entity["naics"][:2] in anchor_naics):
                    accept(entity, 0.88, "employer name equals a one-word alias; same state and industry as the company")
        prefixes = [k.split() for k in ({site_key} | legal | strong) if len(k.split()) >= 2 or len(k) >= 5]
        seen_ids = set(matched)
        for prefix in prefixes:
            for entity in first_token.get(prefix[0], []):
                if entity["id"] in seen_ids:
                    continue
                tokens = entity["main_keys"][0].split()
                if not company.is_prefix(prefix, tokens):
                    continue
                city = normalize(entity["city"].split(",")[0]) + "|" + entity["state"] if entity["city"] else ""
                tail_generic = all(t in GENERIC_TAIL for t in tokens[len(prefix):])
                if city and city in anchor_cities:
                    same_industry = bool(anchor_naics) and entity["naics"][:2] in anchor_naics
                    distinctive = len(prefix) >= 2 or len(first_token.get(prefix[0], [])) <= DISTINCTIVE_FIRST_WORD
                    accept(entity, 0.9 if tail_generic or same_industry or distinctive else 0.87, "employer name starts with the company name; same headquarters city")
                elif entity["state"] in anchor_states and anchor_naics and entity["naics"][:2] in anchor_naics:
                    accept(entity, 0.9 if tail_generic else 0.85, "employer name starts with the company name; same state and industry")
                elif len(prefix) >= 2 and tail_generic and hq_state and entity["state"] == hq_state:
                    accept(entity, 0.9, "employer name is the company name plus generic corporate words; same headquarters state")
        if matched:
            out[norm] = sorted(matched.values(), key=lambda m: (-m[1], -(m[0]["lca"] + m[0]["perm"])))
    return out


def main():
    companies = site.companies()
    sec = sec_side(companies)
    note(f"identity: SEC {len(sec)} of {len(companies)}")
    wikidata = wikidata_side(companies, sec)
    note(f"identity: Wikidata {len(wikidata)} ({sum(1 for w in wikidata.values() if w['confidence'] >= 0.9)} at 0.9 or better)")
    employers = companies_lca.load()
    lca = lca_side(companies, sec, wikidata, employers)
    note(f"identity: labor filings {len(lca)} companies")
    state_names = geo.state_names()
    rows = []
    entity_rows = []
    key_rows = {}
    for item in companies:
        norm = item["norm"]
        s, w, l = sec.get(norm), wikidata.get(norm), lca.get(norm)
        w_ok = w if w and w["confidence"] >= 0.9 else None
        l_ok = [m for m in (l or []) if m[1] >= 0.9]
        confidence = max([s["confidence"] if s else 0, w["confidence"] if w else 0, max((m[1] for m in (l or [])), default=0)])
        if s and w_ok and w_ok["cik"] == s["cik"]:
            confidence = max(confidence, 0.99)
        sources = "+".join(x for x, present in (("sec", s), ("wikidata", w), ("lca", l)) if present)
        primary = l_ok[0][0] if l_ok else None
        legal_name = s["name"] if s else (w_ok["official"][0] if w_ok and w_ok["official"] else w_ok["label"] if w_ok else primary["name"] if primary else "")
        tickers = (s["tickers"] if s else w_ok["tickers"] if w_ok else [])
        hq_state = (s["hq_state"] if s and s["hq_state"] else "") or (w_ok["hq_state"] if w_ok else "") or (primary["state"] if primary else "")
        hq_source = "sec" if s and s["hq_state"] else "wikidata" if w_ok and w_ok["hq_state"] else "lca employer address" if primary and primary["state"] else ""
        votes = {}
        for entity, _, _ in l_ok:
            if entity["naics"]:
                votes[entity["naics"]] = votes.get(entity["naics"], 0) + entity["lca"] + entity["perm"]
        lca_naics = known_naics(max(votes, key=lambda code: (votes[code], code))) if votes else ""
        sic_naics = naics_of_sic(s["sic"]) if s and s["sic"] else ""
        wd_naics = known_naics(w_ok["naics"]) if w_ok and w_ok["naics"] else ""
        expected = sector_prefixes(item["group"])
        if sic_naics and lca_naics and expected and lca_naics.startswith(expected) and not sic_naics.startswith(expected):
            naics, naics_source = lca_naics, "lca filings"
        else:
            naics = sic_naics or lca_naics or wd_naics
            naics_source = "sec sic code" if sic_naics else "lca filings" if lca_naics else "wikidata" if wd_naics else ""
        if l_ok:
            primary = max((m[0] for m in l_ok), key=lambda e: e["lca"] + e["perm"])
        employees, employees_date, employees_source = None, "", ""
        if s and s["employees"]:
            employees, employees_date, employees_source = s["employees"], s["employees_date"], "SEC XBRL dei:EntityNumberOfEmployees"
        elif w_ok and w_ok["employees"]:
            employees, employees_date, employees_source = w_ok["employees"], w_ok["employees_date"], "Wikidata P1128"
        listed = bool(s and s["tickers"]) or bool(w_ok and w_ok["listed"])
        if listed:
            ownership = "public"
        elif w_ok and w_ok["kind"]:
            ownership = w_ok["kind"]
        elif item["group"] == "public" and not s:
            ownership = "government or nonprofit"
        elif w_ok and w_ok["parent"]:
            ownership = "subsidiary or privately held"
        elif w_ok or l_ok:
            ownership = "private"
        else:
            ownership = ""
        filings = sum(m[0]["lca"] for m in l_ok)
        dependent = primary["h1b_dependent_share"] if primary else None
        rows.append([
            norm, item["name"], item["group"], item["weight"], legal_name, "|".join(tickers[:4]), (s["exchange"] if s else ""), (s["cik"] if s else w_ok["cik"] if w_ok else None),
            (w_ok["lei"] if w_ok else ""), (s["sic"] if s else ""), (s["sic_description"] if s else ""), naics, naics_source, lca_naics, hq_state if hq_state in state_names else "", hq_source if hq_state in state_names else "",
            ownership, employees, employees_date, employees_source, (w["qid"] if w else ""), (w_ok["inception"] if w_ok else ""), (w_ok["website"] if w_ok else ""),
            len(l_ok), filings, dependent, round(confidence, 2), sources,
            "; ".join(x for x in ((s["method"] if s else ""), (w["method"] if w else ""), (l[0][2] if l else "")) if x),
        ])
        for entity, entity_confidence, method in (l or []):
            entity_rows.append([norm, entity["id"], entity["fein"], entity["name"], "|".join(entity["keys"][:6]), known_naics(entity["naics"]) if entity["naics"] else "", entity["state"], entity["city"], entity["lca"], entity["perm"], entity_confidence, method])
        keys = {}

        def claim(key, key_confidence, origin):
            if key and (key not in keys or key_confidence > keys[key][0]):
                keys[key] = (key_confidence, origin)

        strong, weak = name_keys(item)
        site_key = company.strict_key(item["name"])
        claim(site_key, 0.95, "company name")
        if s:
            claim(company.strict_key(s["name"]), min(0.95, s["confidence"]), "SEC registrant name")
        if w_ok:
            claim(company.strict_key(w_ok["label"]), 0.9, "Wikidata label")
            for name in w_ok["official"]:
                claim(company.strict_key(name), 0.9, "Wikidata official name")
        for entity, entity_confidence, method in l_ok:
            for key in entity["main_keys"][:6]:
                claim(key, min(entity_confidence, 0.95), "employer name on labor filings")
        house = {k.split()[0] for k in keys}
        for key in strong:
            if key.split()[0] in house:
                claim(key, 0.92, "alias sharing the company's name")
            elif abbreviates(site_key, key):
                claim(key, 0.92, "alias that the company name abbreviates")
            else:
                claim(key, 0.86, "brand or subsidiary alias")
        for key, (key_confidence, origin) in keys.items():
            key_rows.setdefault(key, []).append((norm, key_confidence, origin, item["weight"], item["group"]))

    header = ["norm", "name", "sector", "weight", "legal_name", "tickers", "exchange", "cik", "lei", "sic", "sic_description", "naics", "naics_source", "naics_lca", "hq_state", "hq_state_source", "ownership",
              "employees", "employees_date", "employees_source", "wikidata_qid", "founded", "website", "lca_entities", "lca_filings", "h1b_dependent_share", "match_confidence", "match_sources", "match_methods"]
    count = stage.write_csv("companies/identity.csv", header, rows)
    at = {name: index for index, name in enumerate(header)}
    high = sum(1 for r in rows if r[at["match_confidence"]] >= 0.9)
    stage.register(
        "companies/identity", "companies/identity.csv", ["norm"],
        stage.columns(
            ("norm", "string", "", "normalized company name of the site index (CONTRACT section 4); the join key for every companies table"),
            ("name", "string", "", "display name in the index"), ("sector", "string", "", "site sector"), ("weight", "int", "1-100", "search weight in the index"),
            ("legal_name", "string", "", "SEC registrant name, else the Wikidata official name or label, else the largest matched employer on labor filings"),
            ("tickers", "string", "", "tickers joined with |"), ("exchange", "string", "", "exchange, from SEC"), ("cik", "int", "", "SEC Central Index Key"), ("lei", "string", "", "Legal Entity Identifier, from Wikidata"),
            ("sic", "string", "", "SIC code assigned by the SEC"), ("sic_description", "string", "", ""),
            ("naics", "string", "", "NAICS code of the company's industry, two to six digits: for an SEC registrant its SIC code mapped to NAICS (scripts/ingest/ent/config/sic_naics.json), unless only the code on its labor filings falls inside the site sector's industries (market/sector_map); else the code on most of its labor filings, else Wikidata; the key into market/industry_signals"),
            ("naics_source", "string", "", "sec sic code, lca filings or wikidata"), ("naics_lca", "string", "", "the NAICS code on most of the company's labor filings; it describes the filing subsidiary, which for a large group can be a technology or holding unit"),
            ("hq_state", "string", "", "USPS state of the headquarters"), ("hq_state_source", "string", "", "sec, wikidata or lca employer address"),
            ("ownership", "string", "", "public (listed), private, subsidiary or privately held, government, education, nonprofit, government or nonprofit, or empty when unknown"),
            ("employees", "int", "employees", "employee count where published"), ("employees_date", "date", "", "date the count refers to; empty when Wikidata gives none"), ("employees_source", "string", "", "SEC XBRL dei:EntityNumberOfEmployees, else Wikidata P1128"),
            ("wikidata_qid", "string", "", "Wikidata item, including low-confidence picks (see match_confidence)"), ("founded", "string", "YYYY", "inception year, from Wikidata"), ("website", "string", "", "official website, from Wikidata"),
            ("lca_entities", "int", "", "employer entities on DOL labor filings matched at 0.9 or better"), ("lca_filings", "int", "filings", "LCA filings FY2021-FY2026 by those entities"),
            ("h1b_dependent_share", "float", "share 0-1", "share of the largest entity's LCA filings that declare the employer H-1B dependent"),
            ("match_confidence", "float", "0-1", "confidence that the identity belongs to this company: 0.99 two independent identifiers agree (SEC name with ticker, SEC CIK with Wikidata, or SEC EIN with labor filings); 0.97 a ticker alias plus a name alias; 0.93-0.95 exact legal-name equality; 0.90 exact Wikidata label with no close rival; below 0.90 do not show named facts"),
            ("match_sources", "string", "", "sec, wikidata, lca joined with +"), ("match_methods", "string", "", "the rule that matched in each source"),
        ),
        "SEC EDGAR company tickers and submissions; Wikidata; DOL OFLC LCA and PERM disclosure data", "https://www.sec.gov/files/company_tickers.json ; https://www.wikidata.org ; https://www.dol.gov/agencies/eta/foreign-labor/performance",
        net.now_iso()[:10], count, license_name="SEC and DOL: public domain; Wikidata: CC0", built_by=SELF,
        coverage={"site_companies": len(companies), "with_any_identity": sum(1 for r in rows if r[at["match_sources"]]), "confidence_at_least_0.9": high, "with_cik": sum(1 for r in rows if r[at["cik"]]),
                  "with_ticker": sum(1 for r in rows if r[at["tickers"]]), "with_sic": sum(1 for r in rows if r[at["sic"]]), "with_naics": sum(1 for r in rows if r[at["naics"]]),
                  "naics_by_source": {source: sum(1 for r in rows if r[at["naics_source"]] == source) for source in ("sec sic code", "lca filings", "wikidata")},
                  "with_hq_state": sum(1 for r in rows if r[at["hq_state"]]), "with_employees": sum(1 for r in rows if r[at["employees"]]), "with_lca_entities": sum(1 for r in rows if r[at["lca_entities"]]),
                  "top_500_by_weight_at_0.9": sum(1 for r in rows[:500] if r[at["match_confidence"]] >= 0.9)},
        notes="One row per company of the index, matched or not. Matching is exact on normalized legal names (legal suffixes removed) plus identifier agreement; an employer name that only starts with the company name counts with the same headquarters city, or the same state and industry; an alias the company name abbreviates (UCSF, GEICO, Penn State) counts as the company's own name; a brand or subsidiary alias stays under 0.9. employees is patchy: the SEC tag is optional and Wikidata values can be years old, so read employees_date. Government bodies and most private firms have no SEC row; national labs, universities and agencies have few or no labor filings.",
    )
    entity_header = ["norm", "entity_id", "ein", "employer_name", "name_keys", "naics", "employer_state", "employer_city", "lca_filings", "perm_filings", "match_confidence", "match_method"]
    count = stage.write_csv("companies/lca_entities.csv", entity_header, entity_rows)
    stage.register(
        "companies/lca_entities", "companies/lca_entities.csv", ["norm", "entity_id"],
        stage.columns(
            ("norm", "string", "", "normalized company name"), ("entity_id", "string", "", "F: plus the employer EIN, or N: plus the name key for filings that carry no EIN"), ("ein", "string", "", "employer identification number"),
            ("employer_name", "string", "", "most common employer name on the entity's filings"), ("name_keys", "string", "", "normalized name variants filed under the entity, joined with |"),
            ("naics", "string", "", "most common NAICS code on its filings, cut back to the nearest code of market/naics_map when the filed code is not a NAICS 2017 or 2022 code"), ("employer_state", "string", "", "most common employer address state"), ("employer_city", "string", "", ""),
            ("lca_filings", "int", "filings", "FY2021-FY2026"), ("perm_filings", "int", "filings", "FY2021-FY2026"),
            ("match_confidence", "float", "0-1", "0.99 EIN equals the SEC EIN and the names agree; 0.95 employer name equals the company, registrant or official name, or the employer writes the company name in brackets after its own; 0.93 equals an alias that the company name abbreviates; 0.92 equals a multi-word or long alias that starts like the company name; 0.86 equals a brand or subsidiary alias; 0.90 name starts with the company name and shares the headquarters city, when the company name has two or more words, its first word is rare among employers, the industry agrees or only generic corporate words follow (also: same state and industry with only generic words after the name); 0.88 one-word alias with the same state and industry; 0.87 same city, a one-word common name, another industry and a specific name tail; 0.85 same state and industry with a specific name tail"),
            ("match_method", "string", "", ""),
        ),
        "DOL OFLC LCA and PERM disclosure data FY2021-FY2026", "https://www.dol.gov/agencies/eta/foreign-labor/performance", "FY2026 Q4", count, license_name="U.S. government work, public domain", built_by=SELF,
        coverage={"companies": len({r[0] for r in entity_rows}), "entities": count, "entities_at_0.9": sum(1 for r in entity_rows if r[10] >= 0.9)},
        notes="Which filing employers stand behind each company. companies/lca_pay and companies/lca_trend use only entities at 0.9 or better.",
    )
    alias_rows = []
    for item in companies:
        alias_rows.append([item["norm"], item["norm"], "name", item["weight"], False])
    alias_index = {}
    for item in companies:
        for alias in item["aliases"]:
            key = normalize(alias)
            if key and key != item["norm"]:
                alias_index.setdefault(key, []).append(item)
    names = {item["norm"] for item in companies}
    for key, owners in sorted(alias_index.items()):
        if key in names:
            continue
        owners = sorted(owners, key=lambda o: (-o["weight"], o["name"]))
        for owner in owners:
            alias_rows.append([key, owner["norm"], "alias", owner["weight"], len(owners) > 1])
    count = stage.write_csv("companies/aliases.csv", ["alias_norm", "norm", "kind", "weight", "ambiguous"], alias_rows)
    stage.register(
        "companies/aliases", "companies/aliases.csv", ["alias_norm", "norm"],
        stage.columns(
            ("alias_norm", "string", "", "normalized name or alias as a visitor might type it"), ("norm", "string", "", "normalized company name it belongs to"),
            ("kind", "string", "", "name or alias"), ("weight", "int", "1-100", "search weight of the company"), ("ambiguous", "bool", "", "1 when more than one company carries the alias; rows are ordered by weight"),
        ),
        "data/src/companies", "", net.now_iso()[:10], count, license_name="project file", built_by=SELF,
        coverage={"names": len(companies), "aliases": count - len(companies), "ambiguous_aliases": len({r[0] for r in alias_rows if r[4]})},
        notes="Resolves a free-typed company to an index company. An alias that equals another company's name is left to that company.",
    )
    keys_path = os.path.join(paths.SOURCES, "dol_oflc", "company_keys.json")
    with open(keys_path, "w", encoding="utf-8") as handle:
        json.dump(key_rows, handle)
    note(f"identity: {len(rows)} companies, {high} at 0.9 or better, {len(entity_rows)} employer entities, {len(key_rows)} name keys")


if __name__ == "__main__":
    main()
