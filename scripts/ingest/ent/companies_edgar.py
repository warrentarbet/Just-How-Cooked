#!/usr/bin/env python3
import json
import os
import re
import sys
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import company, net, paths, site, stage
from lib.norm import normalize

SELF = "scripts/ingest/ent/companies_edgar.py"
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
TICKERS_EXCHANGE_URL = "https://www.sec.gov/files/company_tickers_exchange.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
SEARCH_URL = "https://efts.sec.gov/LATEST/search-index"
LICENSE = "U.S. government work, public domain"
FACT_TAGS = {
    ("dei", "EntityNumberOfEmployees"): "employees",
    ("us-gaap", "RestructuringCharges"): "restructuring_charges",
    ("us-gaap", "SeveranceCosts1"): "severance_costs",
    ("us-gaap", "RestructuringAndRelatedCostNumberOfPositionsEliminated"): "positions_eliminated",
    ("us-gaap", "RestructuringAndRelatedCostExpectedNumberOfPositionsEliminated"): "positions_to_eliminate",
    ("us-gaap", "RestructuringAndRelatedCostNumberOfPositionsEliminatedPeriodPercent"): "positions_eliminated_pct",
    ("us-gaap", "Revenues"): "revenue",
    ("us-gaap", "RevenueFromContractWithCustomerExcludingAssessedTax"): "revenue",
    ("us-gaap", "ResearchAndDevelopmentExpense"): "research_and_development",
}
QUERIES = {
    "workforce_reduction": ['"workforce reduction"', '"reduction in force"', '"reduction in workforce"'],
    "workforce_reduction_ai": ['"workforce reduction" "artificial intelligence"', '"reduction in force" "artificial intelligence"', '"reduction in workforce" "artificial intelligence"'],
    "ai_and_headcount": ['"artificial intelligence" "headcount"', '"artificial intelligence" "hiring freeze"'],
}
SEARCH_FORMS = "8-K,10-K,10-Q"
ANNUAL_FORMS = ("10-K", "10-K/A", "20-F", "40-F")


def note(message):
    sys.stderr.write(message + "\n")


def parse_tickers(payload, exchange_payload=None):
    out = {}
    rows = payload.values() if isinstance(payload, dict) else payload
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            cik = int(row.get("cik_str"))
        except (TypeError, ValueError):
            continue
        entry = out.setdefault(cik, {"cik": cik, "name": str(row.get("title") or "").strip(), "tickers": [], "exchange": ""})
        ticker = str(row.get("ticker") or "").strip().upper()
        if ticker and ticker not in entry["tickers"]:
            entry["tickers"].append(ticker)
    if isinstance(exchange_payload, dict) and isinstance(exchange_payload.get("data"), list):
        fields = [str(f) for f in exchange_payload.get("fields", [])]
        for row in exchange_payload["data"]:
            record = dict(zip(fields, row))
            try:
                cik = int(record.get("cik"))
            except (TypeError, ValueError):
                continue
            entry = out.setdefault(cik, {"cik": cik, "name": str(record.get("name") or "").strip(), "tickers": [], "exchange": ""})
            ticker = str(record.get("ticker") or "").strip().upper()
            if ticker and ticker not in entry["tickers"]:
                entry["tickers"].append(ticker)
            if record.get("exchange") and not entry["exchange"]:
                entry["exchange"] = str(record["exchange"])
    return out


def parse_submissions(payload):
    if not isinstance(payload, dict):
        return None
    try:
        cik = int(payload.get("cik"))
    except (TypeError, ValueError):
        return None
    addresses = payload.get("addresses") or {}
    business = addresses.get("business") or {}
    state = str(business.get("stateOrCountry") or "").strip().upper()
    identity = {
        "cik": cik,
        "name": str(payload.get("name") or "").strip(),
        "entity_type": str(payload.get("entityType") or ""),
        "sic": str(payload.get("sic") or "").strip(),
        "sic_description": str(payload.get("sicDescription") or "").strip(),
        "tickers": [str(t).upper() for t in payload.get("tickers") or []],
        "exchanges": [str(e) for e in payload.get("exchanges") or [] if e],
        "ein": re.sub(r"\D", "", str(payload.get("ein") or "")),
        "state_of_incorporation": str(payload.get("stateOfIncorporation") or "").strip().upper(),
        "hq_state": state if re.fullmatch(r"[A-Z]{2}", state) else "",
        "hq_city": str(business.get("city") or "").strip().title(),
        "fiscal_year_end": str(payload.get("fiscalYearEnd") or ""),
        "category": str(payload.get("category") or ""),
        "former_names": [str(f.get("name") or "").strip() for f in payload.get("formerNames") or [] if isinstance(f, dict) and f.get("name")],
    }
    recent = (payload.get("filings") or {}).get("recent") or {}
    forms = recent.get("form") or []
    filings = []
    for index, form in enumerate(forms):
        pick = lambda key: (recent.get(key) or [None] * len(forms))[index] if index < len(recent.get(key) or []) else None
        items = [i.strip() for i in str(pick("items") or "").split(",") if i.strip()]
        filings.append({
            "form": str(form), "filing_date": str(pick("filingDate") or ""), "report_date": str(pick("reportDate") or ""),
            "accession": str(pick("accessionNumber") or ""), "items": items, "primary_document": str(pick("primaryDocument") or ""),
        })
    return {"identity": identity, "filings": filings}


def slim_companyfacts(payload):
    if not isinstance(payload, dict):
        return {}
    facts = payload.get("facts") or {}
    kept = {}
    for taxonomy, tag in FACT_TAGS:
        concept = (facts.get(taxonomy) or {}).get(tag)
        if isinstance(concept, dict):
            kept.setdefault(taxonomy, {})[tag] = {"units": concept.get("units") or {}}
    return {"cik": payload.get("cik"), "entityName": payload.get("entityName"), "facts": kept, "slim": True}


def slim_file(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError):
        return False
    if isinstance(payload, dict) and payload.get("slim"):
        return False
    with open(path + ".tmp", "w", encoding="utf-8") as handle:
        json.dump(slim_companyfacts(payload), handle)
    os.replace(path + ".tmp", path)
    return True


def slim_submissions(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError):
        return False
    if not isinstance(payload, dict) or payload.get("slim"):
        return False
    recent = (payload.get("filings") or {}).get("recent") or {}
    forms = recent.get("form") or []
    keep = [i for i, form in enumerate(forms) if str(form).startswith(("8-K", "10-K", "10-Q"))][:400]
    slim_recent = {key: [values[i] for i in keep if i < len(values)] for key, values in recent.items() if key in ("accessionNumber", "filingDate", "reportDate", "form", "items", "primaryDocument") and isinstance(values, list)}
    payload["filings"] = {"recent": slim_recent}
    payload["slim"] = True
    with open(path + ".tmp", "w", encoding="utf-8") as handle:
        json.dump(payload, handle)
    os.replace(path + ".tmp", path)
    return True


def restructuring_events(filings):
    return [f for f in filings if f["form"].startswith("8-K") and "2.05" in f["items"]]


def parse_companyfacts(payload):
    out = []
    if not isinstance(payload, dict):
        return out
    facts = payload.get("facts") or {}
    for (taxonomy, tag), name in FACT_TAGS.items():
        concept = (facts.get(taxonomy) or {}).get(tag)
        if not isinstance(concept, dict):
            continue
        for unit, points in (concept.get("units") or {}).items():
            best = {}
            for point in points or []:
                if not isinstance(point, dict) or point.get("val") is None:
                    continue
                form = str(point.get("form") or "")
                if name != "employees" and form not in ANNUAL_FORMS:
                    continue
                if name not in ("employees", "positions_eliminated", "positions_to_eliminate", "positions_eliminated_pct") and point.get("fp") not in ("FY", None):
                    continue
                end = str(point.get("end") or "")
                start = str(point.get("start") or "")
                if start and end and name in ("revenue", "restructuring_charges", "severance_costs", "research_and_development"):
                    days = (int(end[:4]) - int(start[:4])) * 365 + (int(end[5:7]) - int(start[5:7])) * 30 + (int(end[8:10]) - int(start[8:10]))
                    if not 330 <= days <= 400:
                        continue
                key = end
                filed = str(point.get("filed") or "")
                if key not in best or filed > best[key]["filed"]:
                    best[key] = {"fact": name, "tag": f"{taxonomy}:{tag}", "unit": unit, "period_end": end, "value": point["val"], "fiscal_year": point.get("fy"), "form": form, "filed": filed, "accession": str(point.get("accn") or "")}
            out.extend(best.values())
    out.sort(key=lambda r: (r["fact"], r["period_end"], r["tag"]))
    return out


def parse_search(payload):
    hits = (payload or {}).get("hits") or {}
    total = hits.get("total")
    count = total.get("value") if isinstance(total, dict) else total
    rows = []
    for hit in hits.get("hits") or []:
        source = hit.get("_source") or {}
        rows.append({
            "accession": str(source.get("adsh") or str(hit.get("_id") or "").split(":")[0]),
            "form": str(source.get("form") or source.get("file_type") or ""),
            "filed": str(source.get("file_date") or ""),
            "ciks": [int(c) for c in source.get("ciks") or [] if str(c).isdigit()],
            "names": [re.sub(r"\s+\(CIK \d+\)\s*$", "", str(n)).strip() for n in source.get("display_names") or []],
            "items": [str(i) for i in source.get("items") or []],
        })
    return {"total": int(count or 0), "hits": rows}


def match_companies(companies, tickers):
    by_ticker = {}
    by_name = {}
    for entry in tickers.values():
        for ticker in entry["tickers"]:
            by_ticker.setdefault(ticker, []).append(entry)
        by_name.setdefault(company.strict_key(entry["name"]), []).append(entry)
    matches = {}
    for item in companies:
        names = [item["name"]] + [a for a in item["aliases"] if len(normalize(a).split()) >= 2]
        name_hits = {}
        for name in names:
            for entry in by_name.get(company.strict_key(name), []):
                name_hits[entry["cik"]] = entry
        ticker_hits = {}
        for alias in item["aliases"]:
            token = alias.strip().upper()
            if re.fullmatch(r"[A-Z]{1,5}(\.[A-Z])?", token) and alias.strip() == token:
                for entry in by_ticker.get(token, []):
                    ticker_hits[entry["cik"]] = entry
        alias_keys = {company.strict_key(a) for a in item["aliases"]} | {company.strict_key(item["name"])}
        both = set(name_hits) & set(ticker_hits)
        ticker_and_alias = [cik for cik, entry in ticker_hits.items() if company.strict_key(entry["name"]) in alias_keys]
        if len(both) == 1:
            cik = next(iter(both))
            matches[item["norm"]] = {"cik": cik, "confidence": 0.99, "method": "SEC name and ticker alias agree", "entry": name_hits[cik]}
        elif len(ticker_and_alias) == 1 and not name_hits:
            cik = ticker_and_alias[0]
            matches[item["norm"]] = {"cik": cik, "confidence": 0.97, "method": "ticker alias and a name alias both name the registrant", "entry": ticker_hits[cik]}
        elif len(name_hits) == 1 and not ticker_hits:
            cik, entry = next(iter(name_hits.items()))
            matches[item["norm"]] = {"cik": cik, "confidence": 0.93, "method": "SEC registrant name equals the company name", "entry": entry}
        elif len(ticker_hits) == 1 and not name_hits:
            cik, entry = next(iter(ticker_hits.items()))
            first = company.strict_tokens(item["name"])[:1]
            if first and first == company.strict_tokens(entry["name"])[:1]:
                matches[item["norm"]] = {"cik": cik, "confidence": 0.9, "method": "ticker alias, registrant name starts with the company name", "entry": entry}
    return matches


def gated():
    try:
        net.declared_agent("www.sec.gov")
        return ""
    except net.Gated as error:
        return str(error)


def empty_tables(reason):
    specs = table_specs()
    for table, (file, key, columns, header) in specs.items():
        stage.write_csv(file, header, [])
        stage.register(table, file, key, columns, "SEC EDGAR", "https://www.sec.gov/search-filings/edgar-application-programming-interfaces", "", 0, license_name=LICENSE, built_by=SELF,
                       coverage={"status": "not run", "reason": reason}, notes="Ingester built and unit-tested (scripts/ingest/ent/companies_edgar_test.py) against the documented response shapes; it makes no request until /var/www/justhowcooked/.sec-user-agent exists. Run: python3 -I scripts/ingest/ent/companies_edgar.py")


def table_specs():
    identity_header = ["norm", "cik", "sec_name", "tickers", "exchange", "sic", "sic_description", "entity_type", "state_of_incorporation", "hq_state", "hq_city", "ein", "fiscal_year_end", "filer_category", "former_names", "match_confidence", "match_method"]
    facts_header = ["norm", "cik", "fact", "period_end", "value", "unit", "tag", "fiscal_year", "form", "filed", "accession"]
    events_header = ["norm", "cik", "filing_date", "form", "items", "is_restructuring", "accession", "primary_document"]
    search_header = ["norm", "cik", "query", "filings", "is_floor", "first_filed", "last_filed", "latest_accession", "latest_form"]
    return {
        "companies/edgar_identity": ("companies/edgar_identity.csv", ["norm"], stage.columns(
            ("norm", "string", "", "normalized company name of the site index"), ("cik", "int", "", "SEC Central Index Key"), ("sec_name", "string", "", "registrant name"),
            ("tickers", "string", "", "tickers joined with |"), ("exchange", "string", "", "listing exchange"), ("sic", "string", "", "SIC industry code assigned by the SEC"),
            ("sic_description", "string", "", ""), ("entity_type", "string", "", "operating, investment and so on"), ("state_of_incorporation", "string", "", "USPS code or country code"),
            ("hq_state", "string", "", "USPS state of the business address"), ("hq_city", "string", "", ""), ("ein", "string", "", "employer identification number, digits only"),
            ("fiscal_year_end", "string", "MMDD", ""), ("filer_category", "string", "", ""), ("former_names", "string", "", "earlier registrant names joined with |"),
            ("match_confidence", "float", "0-1", "0.99 registrant name and a ticker alias agree; 0.97 a ticker alias and a name alias agree; 0.93 registrant name equals the company name; 0.90 ticker alias and the same first word"), ("match_method", "string", "", ""),
        ), identity_header),
        "companies/edgar_facts": ("companies/edgar_facts.csv", ["norm", "fact", "period_end", "tag", "unit"], stage.columns(
            ("norm", "string", "", "normalized company name"), ("cik", "int", "", ""),
            ("fact", "string", "", "employees, restructuring_charges, severance_costs, positions_eliminated, positions_to_eliminate, positions_eliminated_pct, revenue or research_and_development"),
            ("period_end", "date", "", "end of the reporting period"), ("value", "float", "see unit", "reported value"), ("unit", "string", "", "USD, pure and so on, as tagged"),
            ("tag", "string", "", "XBRL taxonomy and tag"), ("fiscal_year", "int", "", "fiscal year of the filing that carries the value"), ("form", "string", "", ""), ("filed", "date", "", ""), ("accession", "string", "", ""),
        ), facts_header),
        "companies/edgar_events": ("companies/edgar_events.csv", ["norm", "accession"], stage.columns(
            ("norm", "string", "", "normalized company name"), ("cik", "int", "", ""), ("filing_date", "date", "", ""), ("form", "string", "", "8-K or 8-K/A"),
            ("items", "string", "", "8-K item numbers joined with |"), ("is_restructuring", "bool", "", "1 when the 8-K reports Item 2.05, costs associated with exit or disposal activities"),
            ("accession", "string", "", ""), ("primary_document", "string", "", ""),
        ), events_header),
        "companies/edgar_fulltext": ("companies/edgar_fulltext.csv", ["norm", "query"], stage.columns(
            ("norm", "string", "", "normalized company name"), ("cik", "int", "", ""),
            ("query", "string", "", "workforce_reduction: the filing says workforce reduction, reduction in force or reduction in workforce; workforce_reduction_ai: one of those phrases and artificial intelligence or generative AI in the same filing; ai_and_headcount: artificial intelligence with headcount or hiring freeze in the same filing"),
            ("filings", "int", "filings", "distinct 8-K, 10-K and 10-Q filings since 2023-01-01 that match"), ("is_floor", "bool", "", "1 when the search returned more hits than one page, so filings is a lower bound"),
            ("first_filed", "date", "", ""), ("last_filed", "date", "", ""),
            ("latest_accession", "string", "", ""), ("latest_form", "string", "", ""),
        ), search_header),
    }


def run(limit=None):
    reason = gated()
    if reason:
        note("edgar: " + reason + "; nothing requested")
        empty_tables(reason)
        return 0
    directory = paths.source_dir("sec_edgar")
    for base, _, files in os.walk(directory):
        for file in files:
            if file.endswith(".agent"):
                os.remove(os.path.join(base, file))
    tickers = parse_tickers(net.fetch_json(TICKERS_URL, os.path.join(directory, "company_tickers.json"), max_age_days=7),
                            net.fetch_json(TICKERS_EXCHANGE_URL, os.path.join(directory, "company_tickers_exchange.json"), max_age_days=7))
    companies = site.companies()
    matches = match_companies(companies, tickers)
    ordered = [c for c in companies if c["norm"] in matches]
    if limit:
        ordered = ordered[:limit]
    identity_rows, fact_rows, event_rows, search_rows = [], [], [], []
    without_facts = 0
    for item in ordered:
        match = matches[item["norm"]]
        cik = match["cik"]
        try:
            submission_path = os.path.join(directory, "submissions", f"{cik}.json")
            parsed = parse_submissions(net.fetch_json(SUBMISSIONS_URL.format(cik=cik), submission_path, max_age_days=7, quiet=True))
            slim_submissions(submission_path)
        except (net.FetchError, ValueError) as error:
            note(f"edgar {item['name']}: {error}")
            continue
        facts_path = os.path.join(directory, "facts", f"{cik}.json")
        try:
            facts = parse_companyfacts(net.fetch_json(FACTS_URL.format(cik=cik), facts_path, max_age_days=30, quiet=True, ok=(200, 404)))
            slim_file(facts_path)
        except ValueError:
            facts = []
            without_facts += 1
        except net.FetchError as error:
            note(f"edgar facts {item['name']}: {error}")
            facts = []
        if not parsed:
            continue
        identity = parsed["identity"]
        identity_rows.append([item["norm"], cik, identity["name"], "|".join(identity["tickers"]), "|".join(identity["exchanges"]) or match["entry"].get("exchange", ""), identity["sic"], identity["sic_description"],
                              identity["entity_type"], identity["state_of_incorporation"], identity["hq_state"], identity["hq_city"], identity["ein"], identity["fiscal_year_end"], identity["category"],
                              "|".join(identity["former_names"]), match["confidence"], match["method"]])
        for fact in facts:
            if fact["period_end"] >= "2018-01-01":
                fact_rows.append([item["norm"], cik, fact["fact"], fact["period_end"], fact["value"], fact["unit"], fact["tag"], fact["fiscal_year"], fact["form"], fact["filed"], fact["accession"]])
        for filing in parsed["filings"]:
            if filing["form"].startswith("8-K") and filing["filing_date"] >= "2022-01-01":
                event_rows.append([item["norm"], cik, filing["filing_date"], filing["form"], "|".join(filing["items"]), "2.05" in filing["items"], filing["accession"], filing["primary_document"]])
        for name, parts in QUERIES.items():
            found = {}
            capped = False
            failed = False
            for index, query in enumerate(parts):
                url = f"{SEARCH_URL}?q={quote(query)}&forms={quote(SEARCH_FORMS)}&dateRange=custom&startdt=2023-01-01&enddt={net.now_iso()[:10]}&ciks={cik:010d}"
                try:
                    result = parse_search(net.fetch_json(url, os.path.join(directory, "search", f"{cik}_{name}_{index}.json"), max_age_days=7, quiet=True))
                except (net.FetchError, ValueError) as error:
                    note(f"edgar search {item['name']} {name}: {error}")
                    failed = True
                    break
                capped = capped or result["total"] > len(result["hits"])
                for hit in result["hits"]:
                    found[hit["accession"]] = hit
            if failed:
                continue
            dates = sorted(h["filed"] for h in found.values() if h["filed"])
            latest = max(found.values(), key=lambda h: h["filed"]) if found else None
            search_rows.append([item["norm"], cik, name, len(found), capped, dates[0] if dates else "", dates[-1] if dates else "", latest["accession"] if latest else "", latest["form"] if latest else ""])
    specs = table_specs()
    payloads = {"companies/edgar_identity": identity_rows, "companies/edgar_facts": fact_rows, "companies/edgar_events": event_rows, "companies/edgar_fulltext": search_rows}
    today = net.now_iso()[:10]
    for table, (file, key, columns, header) in specs.items():
        count = stage.write_csv(file, header, payloads[table])
        stage.register(table, file, key, columns, "SEC EDGAR: company tickers, submissions, XBRL company facts and full-text search", "https://www.sec.gov/search-filings/edgar-application-programming-interfaces", today, count,
                       license_name=LICENSE, built_by=SELF, coverage={"status": "run", "companies_matched": len(matches), "companies_fetched": len(identity_rows), "site_companies": len(companies), "registrants_without_xbrl_facts": without_facts},
                       notes="Requests carry the declared contact from .sec-user-agent and stay under ten a second. Company facts are as tagged by the registrant: the employee count tag is optional and many filers leave it out.")
    note(f"edgar: {len(identity_rows)} companies, {len(fact_rows)} facts, {len(event_rows)} 8-K filings, {len(search_rows)} search rows")
    return len(identity_rows)


if __name__ == "__main__":
    run(int(sys.argv[1]) if len(sys.argv) > 1 else None)
