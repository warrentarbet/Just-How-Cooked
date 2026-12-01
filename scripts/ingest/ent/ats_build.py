#!/usr/bin/env python3
import html
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import titles_lib
from lib import company, geo, net, paths, site, stage
from lib.norm import normalize

SELF = "scripts/ingest/ent/ats_build.py"
TOP_COMPANIES = 2500
MAX_AGE_DAYS = 2
AI_ACRONYMS = re.compile(r"\b(AI|ML|LLMs?|GPT|GenAI|AGI)\b|\bA\.I\.")
AI_PHRASES = re.compile(r"artificial intelligence|machine learning|large language model|generative ai|deep learning|neural network|copilot|agentic|prompt engineering", re.I)
GUESS_TOP = 700
TAG = re.compile(r"<[^>]+>")
PROVIDERS = ["greenhouse", "ashby", "lever", "smartrecruiters", "workable", "recruitee"]
GENERIC = {"inc", "llc", "corp", "corporation", "company", "co", "ltd", "careers", "jobs", "hq", "global", "group", "usa", "us", "international", "technologies", "technology", "labs", "the"}


def note(message):
    sys.stderr.write(message + "\n")
    sys.stderr.flush()


def squash(text):
    return re.sub(r"[^a-z0-9]", "", normalize(text))


def mentions_ai(text):
    return bool(text) and bool(AI_ACRONYMS.search(text) or AI_PHRASES.search(text))


def plain(text):
    if not text:
        return ""
    return re.sub(r"\s+", " ", TAG.sub(" ", html.unescape(html.unescape(text))))


def cache(provider, token, suffix="jobs"):
    directory = os.path.join(paths.source_dir("ats"), provider)
    os.makedirs(directory, exist_ok=True)
    return os.path.join(directory, re.sub(r"[^a-z0-9._-]", "_", token.lower()) + "." + suffix + ".json")


def get(url, dest, **kwargs):
    try:
        return net.fetch_json(url, dest, max_age_days=MAX_AGE_DAYS, quiet=True, tries=2, timeout=120, **kwargs)
    except net.FetchError as error:
        if error.status not in (404, 400, 403, 410):
            note(f"ats: {url}: {error}")
        return None
    except ValueError:
        return None


def names_match(board_name, keys):
    board = company.strict_key(board_name)
    if not board:
        return False
    if board in keys:
        return True
    board_tokens = [t for t in board.split() if t not in GENERIC]
    for key in keys:
        key_tokens = [t for t in key.split() if t not in GENERIC]
        if key_tokens and board_tokens and key_tokens == board_tokens:
            return True
    return squash(board_name) in {squash(k) for k in keys}


def fetch_greenhouse(token):
    board = get(f"https://boards-api.greenhouse.io/v1/boards/{token}", cache("greenhouse", token, "board"))
    if not board or not board.get("name"):
        return None
    payload = get(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true", cache("greenhouse", token))
    jobs = []
    for job in (payload or {}).get("jobs", []):
        departments = [d.get("name", "") for d in job.get("departments") or [] if d]
        jobs.append({"id": str(job.get("id")), "title": job.get("title") or "", "location": (job.get("location") or {}).get("name") or "", "department": "; ".join(d for d in departments if d),
                     "posted": (job.get("first_published") or job.get("updated_at") or "")[:10], "updated": (job.get("updated_at") or "")[:10], "text": plain(job.get("content")), "url": job.get("absolute_url") or ""})
    return {"name": board["name"], "jobs": jobs}


def fetch_ashby(token):
    payload = get(f"https://api.ashbyhq.com/posting-api/job-board/{token}?includeCompensation=true", cache("ashby", token))
    if not payload or "jobs" not in payload:
        return None
    jobs = []
    for job in payload["jobs"]:
        if job.get("isListed") is False:
            continue
        jobs.append({"id": str(job.get("id")), "title": job.get("title") or "", "location": job.get("location") or "", "department": job.get("department") or job.get("team") or "",
                     "posted": (job.get("publishedAt") or "")[:10], "updated": "", "text": job.get("descriptionPlain") or plain(job.get("descriptionHtml")), "url": job.get("jobUrl") or ""})
    return {"name": "", "jobs": jobs}


def fetch_lever(token):
    payload = get(f"https://api.lever.co/v0/postings/{token}?mode=json", cache("lever", token))
    if not isinstance(payload, list):
        return None
    jobs = []
    for job in payload:
        categories = job.get("categories") or {}
        created = job.get("createdAt")
        posted = ""
        if isinstance(created, (int, float)) and created > 0:
            import datetime
            posted = datetime.datetime.utcfromtimestamp(created / 1000).strftime("%Y-%m-%d")
        jobs.append({"id": str(job.get("id")), "title": job.get("text") or "", "location": categories.get("location") or "", "department": categories.get("department") or categories.get("team") or "",
                     "posted": posted, "updated": "", "text": (job.get("descriptionPlain") or "") + " " + (job.get("additionalPlain") or ""), "url": job.get("hostedUrl") or ""})
    return {"name": "", "jobs": jobs}


def fetch_smartrecruiters(token):
    jobs = []
    name = ""
    offset = 0
    while offset < 2000:
        payload = get(f"https://api.smartrecruiters.com/v1/companies/{token}/postings?limit=100&offset={offset}", cache("smartrecruiters", token, f"jobs{offset}"))
        if not payload or not payload.get("content"):
            break
        for job in payload["content"]:
            location = job.get("location") or {}
            name = name or (job.get("company") or {}).get("name") or ""
            jobs.append({"id": str(job.get("id")), "title": job.get("name") or "", "location": ", ".join(x for x in (location.get("city"), location.get("region"), location.get("country")) if x),
                         "department": (job.get("department") or {}).get("label") or (job.get("function") or {}).get("label") or "", "posted": (job.get("releasedDate") or "")[:10], "updated": "",
                         "text": "", "url": job.get("ref") or ""})
        offset += 100
        if offset >= int(payload.get("totalFound") or 0):
            break
    if not jobs:
        return None
    return {"name": name, "jobs": jobs}


def fetch_workable(token):
    payload = get(f"https://apply.workable.com/api/v1/widget/accounts/{token}?details=true", cache("workable", token))
    if not payload or "jobs" not in payload:
        return None
    jobs = []
    for job in payload["jobs"]:
        jobs.append({"id": str(job.get("shortcode") or job.get("id")), "title": job.get("title") or "", "location": ", ".join(x for x in (job.get("city"), job.get("state"), job.get("country")) if x),
                     "department": job.get("department") or "", "posted": (job.get("published_on") or job.get("created_at") or "")[:10], "updated": "", "text": plain(job.get("description")), "url": job.get("url") or ""})
    return {"name": payload.get("name") or "", "jobs": jobs}


def fetch_recruitee(token):
    payload = get(f"https://{token}.recruitee.com/api/offers/", cache("recruitee", token))
    if not payload or "offers" not in payload:
        return None
    jobs = []
    name = ""
    for job in payload["offers"]:
        name = name or job.get("company_name") or ""
        jobs.append({"id": str(job.get("id")), "title": job.get("title") or "", "location": job.get("location") or ", ".join(x for x in (job.get("city"), job.get("country")) if x),
                     "department": job.get("department") or "", "posted": (job.get("published_at") or job.get("created_at") or "")[:10], "updated": "", "text": plain(job.get("description")), "url": job.get("careers_url") or ""})
    return {"name": name, "jobs": jobs}


FETCHERS = {"greenhouse": fetch_greenhouse, "ashby": fetch_ashby, "lever": fetch_lever, "smartrecruiters": fetch_smartrecruiters, "workable": fetch_workable, "recruitee": fetch_recruitee}
NAMED = {"greenhouse", "smartrecruiters", "workable", "recruitee"}


def candidates(companies, tokens):
    by_provider = {provider: {} for provider in PROVIDERS}
    for provider in PROVIDERS:
        for token in tokens.get(provider, {}):
            by_provider[provider].setdefault(re.sub(r"[^a-z0-9]", "", token.lower()), []).append(token)
    plan = {provider: [] for provider in PROVIDERS}
    for position, item in enumerate(companies):
        name_key = squash(company.strict_key(item["name"]))
        alias_keys = set()
        for alias in item["aliases"]:
            text = alias.strip()
            if re.fullmatch(r"[A-Z]{1,5}(\.[A-Z])?", text):
                continue
            key = squash(company.strict_key(alias))
            if len(key) >= 5 and len(normalize(alias).split()) <= 4:
                alias_keys.add(key)
        keys = {company.strict_key(item["name"])} | {company.strict_key(a) for a in item["aliases"]}
        keys.discard("")
        for provider in PROVIDERS:
            found = set()
            if len(name_key) >= 3:
                for token in by_provider[provider].get(name_key, []):
                    found.add((token, "name"))
            if provider in NAMED:
                for key in alias_keys:
                    for token in by_provider[provider].get(key, []):
                        found.add((token, "alias"))
            if len(name_key) >= 4 and position < GUESS_TOP and provider in ("lever", "greenhouse", "ashby") and not found:
                found.add((name_key, "name"))
            elif provider == "lever" and len(name_key) >= 4 and not tokens.get("lever"):
                found.add((name_key, "name"))
            for token, basis in sorted(found):
                plan[provider].append((item, token, basis, keys))
    return plan


def slim_board(provider, token):
    directory = os.path.join(paths.source_dir("ats"), "boards")
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, provider + "__" + re.sub(r"[^a-z0-9._-]", "_", token.lower()) + ".json")
    if net.is_fresh(path, MAX_AGE_DAYS):
        try:
            with open(path, "r", encoding="utf-8") as handle:
                board = json.load(handle)
            return None if board.get("missing") else board
        except (OSError, ValueError):
            pass
    board = FETCHERS[provider](token)
    raw_dir = os.path.join(paths.source_dir("ats"), provider)
    prefix = re.sub(r"[^a-z0-9._-]", "_", token.lower()) + "."
    if os.path.isdir(raw_dir):
        for name in os.listdir(raw_dir):
            if name.startswith(prefix):
                os.remove(os.path.join(raw_dir, name))
    if not board:
        slim = {"missing": True, "fetched_at": net.now_iso()}
    else:
        jobs = []
        for job in board["jobs"]:
            text = job.pop("text", "")
            job["ai_text"] = mentions_ai(text) if text else None
            jobs.append(job)
        slim = {"name": board["name"], "jobs": jobs, "fetched_at": net.now_iso()}
    with open(path + ".tmp", "w", encoding="utf-8") as handle:
        json.dump(slim, handle)
    os.replace(path + ".tmp", path)
    return None if slim.get("missing") else slim


def work(provider, jobs_to_do):
    out = []
    for item, token, basis, keys in jobs_to_do:
        board = slim_board(provider, token)
        if not board:
            continue
        if provider in NAMED:
            if not names_match(board["name"], keys):
                continue
            confidence = 0.95 if basis == "name" else 0.9
            method = "board name equals the company name" if basis == "name" else "board name equals a company alias"
        else:
            if basis != "name":
                continue
            distinctive = len(token) >= 6
            confidence = 0.88 if distinctive else 0.8
            method = "board address equals the company name; the provider publishes no board name"
        out.append({"norm": item["norm"], "company": item["name"], "provider": provider, "token": token, "board_name": board["name"], "confidence": confidence, "method": method, "jobs": board["jobs"], "fetched_at": board["fetched_at"]})
    return out


BIG_CITY = 400000
US_HINT = re.compile(r"\b(united states|usa|u\.s\.|us)\b", re.I)
STATE_CODE = re.compile(r",\s*([A-Z]{2})\b")


def big_cities():
    out = {}
    path = os.path.join(paths.STAGE, "place", "place_names.csv")
    if not os.path.exists(path):
        return out
    for row in stage.read_csv("place/place_names.csv"):
        if row["rank"] != "1" or row["kind"] not in ("city", "nickname"):
            continue
        if row["kind"] == "nickname" or (row["weight"] and float(row["weight"]) >= BIG_CITY):
            out[row["name_norm"]] = row["state"]
    return out


def location_state(text, states, names, cities=None):
    if not text:
        return "", False
    for match in STATE_CODE.finditer(text):
        if match.group(1) in states:
            return match.group(1), True
    lowered = text.lower()
    for name, code in names.items():
        if name in lowered:
            return code, True
    if cities:
        for part in re.split(r"[;|/]|\bor\b|\band\b", lowered):
            head = normalize(part.split(",")[0].replace("remote", " ").replace("hybrid", " ").replace("-", " "))
            if head in cities:
                return cities[head], True
    return "", bool(US_HINT.search(text))


def main():
    tokens_path = os.path.join(paths.SOURCES, "ats", "tokens.json")
    tokens = {}
    crawls = []
    if os.path.exists(tokens_path):
        with open(tokens_path, "r", encoding="utf-8") as handle:
            document = json.load(handle)
        tokens, crawls = document["tokens"], document.get("crawls", [])
    companies = site.companies()[:TOP_COMPANIES]
    plan = candidates(companies, tokens)
    note("ats: candidate boards " + ", ".join(f"{p} {len(v)}" for p, v in plan.items()))
    boards = []
    with ThreadPoolExecutor(max_workers=len(PROVIDERS)) as pool:
        for result in pool.map(lambda provider: work(provider, plan[provider]), PROVIDERS):
            boards.extend(result)
    resolver = titles_lib.load_staged()
    states = set(geo.state_names())
    state_names = {name.lower(): code for code, name in geo.state_names().items() if len(name) > 4}
    cities = big_cities()
    snapshot = max((b["fetched_at"][:10] for b in boards), default=net.now_iso()[:10])
    best = {}
    for board in boards:
        key = (board["norm"], board["provider"])
        if key not in best or len(board["jobs"]) > len(best[key]["jobs"]):
            best[key] = board
    board_rows, posting_rows, summary = [], [], {}
    positions = {}
    for (norm, provider), board in sorted(best.items()):
        board_rows.append([norm, board["company"], provider, board["token"], board["board_name"], len(board["jobs"]), board["confidence"], board["method"], snapshot])
        slot = summary.setdefault(norm, {"company": board["company"], "providers": set(), "postings": 0, "us": 0, "levels": {}, "soc": {}, "ai": 0, "with_text": 0, "confidence": 1.0, "explicit": 0})
        slot["providers"].add(provider)
        slot["confidence"] = min(slot["confidence"], board["confidence"])
        for job in board["jobs"]:
            if not job["title"]:
                continue
            resolved = resolver.resolve(job["title"])
            state, in_us = location_state(job["location"], states, state_names, cities)
            ai_title = mentions_ai(job["title"])
            ai_text = job.get("ai_text")
            posting_rows.append([snapshot, norm, provider, board["token"], job["id"], job["title"], resolved["soc"], resolved["level"], resolved["level_explicit"], round(resolved["confidence"], 3),
                                 job["location"][:120], state, in_us, job["department"][:80], job["posted"], ai_title, ai_text, job["url"][:300]])
            if resolved["soc"]:
                cell = positions.setdefault((norm, resolved["soc"], resolved["level"]), [0, 0, 0, 0.0, board["confidence"]])
                cell[0] += 1
                cell[1] += 1 if in_us else 0
                cell[2] += 1 if (ai_title or ai_text) else 0
                cell[3] += resolved["confidence"]
                cell[4] = min(cell[4], board["confidence"])
            slot["postings"] += 1
            slot["us"] += 1 if in_us else 0
            slot["levels"][resolved["level"]] = slot["levels"].get(resolved["level"], 0) + 1
            slot["explicit"] += 1 if resolved["level_explicit"] else 0
            if resolved["soc"]:
                slot["soc"][resolved["soc"]] = slot["soc"].get(resolved["soc"], 0) + 1
            if ai_text is not None:
                slot["with_text"] += 1
                slot["ai"] += 1 if (ai_text or ai_title) else 0
    board_count = stage.write_csv("companies/ats_boards.csv", ["norm", "company", "provider", "board", "board_name", "postings", "match_confidence", "match_method", "snapshot_date"], board_rows)
    stage.register(
        "companies/ats_boards", "companies/ats_boards.csv", ["norm", "provider"],
        stage.columns(
            ("norm", "string", "", "normalized company name"), ("company", "string", "", "display name"), ("provider", "string", "", "greenhouse, ashby, lever, smartrecruiters, workable or recruitee"),
            ("board", "string", "", "the company's board address on the provider"), ("board_name", "string", "", "company name the board itself states; empty where the provider publishes none"),
            ("postings", "int", "postings", "open postings on the snapshot date"),
            ("match_confidence", "float", "0-1", "0.95 the board's own name equals the company name; 0.90 it equals an alias; 0.88 or 0.80 the board address equals the company name on a provider that publishes no board name (0.80 when the name is under six letters)"),
            ("match_method", "string", "", ""), ("snapshot_date", "date", "", "day the board was read"),
        ),
        "public job board APIs of Greenhouse, Ashby, Lever, SmartRecruiters, Workable and Recruitee; board addresses discovered in the Common Crawl URL index", "https://boards-api.greenhouse.io ; https://api.ashbyhq.com/posting-api ; https://api.lever.co/v0/postings ; https://api.smartrecruiters.com ; https://apply.workable.com ; https://index.commoncrawl.org",
        snapshot, board_count, license_name="public postings; facts only", built_by=SELF,
        coverage={"companies_searched": len(companies), "companies_with_board": len({r[0] for r in board_rows}), "boards": board_count, "by_provider": {p: sum(1 for r in board_rows if r[2] == p) for p in PROVIDERS},
                  "confidence_at_least_0.9": len({r[0] for r in board_rows if r[6] >= 0.9}), "common_crawl": crawls, "addresses_seen": {p: len(tokens.get(p, {})) for p in PROVIDERS}},
        notes="Most large employers run Workday, Oracle or their own career site, which have no keyless board API, so coverage leans to technology, finance and newer companies. A company with no row has no board on these six providers that could be verified; it is not a company that is not hiring.",
    )
    posting_header = ["snapshot_date", "norm", "provider", "board", "posting_id", "title", "soc", "seniority", "seniority_explicit", "soc_confidence", "location", "state", "in_us", "department", "posted", "ai_in_title", "ai_in_text", "url"]
    posting_count = stage.write_csv("companies/ats_postings.csv", posting_header, posting_rows)
    stage.register(
        "companies/ats_postings", "companies/ats_postings.csv", ["snapshot_date", "provider", "board", "posting_id"],
        stage.columns(
            ("snapshot_date", "date", "", "day the board was read; later snapshots append with a new date and diff on provider, board and posting_id"),
            ("norm", "string", "", "normalized company name"), ("provider", "string", "", ""), ("board", "string", "", ""), ("posting_id", "string", "", "the provider's posting id"),
            ("title", "string", "", "posting title as published"), ("soc", "string", "", "SOC 2018 occupation from the title resolver"), ("seniority", "string", "", "level read from the title"),
            ("seniority_explicit", "bool", "", "1 when the title states the level"), ("soc_confidence", "float", "0-1", "resolver confidence"),
            ("location", "string", "", "location text as published, truncated"), ("state", "string", "", "USPS state when the location names one, or names one of the largest US cities (place/place_names, weight of 400,000 or more) or a listed nickname"), ("in_us", "bool", "", "1 when the location names a US state, a large US city or the United States; a bare Remote or a small city without a state stays 0"),
            ("department", "string", "", "department or team as published"), ("posted", "date", "", "first published date where the provider gives one"),
            ("ai_in_title", "bool", "", "1 when the title mentions AI, machine learning, LLM and similar terms"),
            ("ai_in_text", "bool", "", "1 when the description does; empty when the provider's list response has no description (SmartRecruiters)"),
            ("url", "string", "", "posting URL"),
        ),
        "public job board APIs (see companies/ats_boards)", "https://boards-api.greenhouse.io ; https://api.ashbyhq.com/posting-api ; https://api.lever.co/v0/postings", snapshot, posting_count, license_name="public postings; titles and facts only", built_by=SELF,
        coverage={"postings": posting_count, "companies": len({r[1] for r in posting_rows}), "in_us": sum(1 for r in posting_rows if r[12]), "with_soc": sum(1 for r in posting_rows if r[6])},
        notes="The first snapshot. A posting that disappears between snapshots was filled or pulled; a title that stops appearing is the signal the Uncooked alerts want. Descriptions are read to set ai_in_text and are not stored.",
    )
    position_rows = [[norm, code, level, snapshot, cell[0], cell[1], cell[2], round(cell[3] / cell[0], 3), cell[4]] for (norm, code, level), cell in sorted(positions.items())]
    position_count = stage.write_csv("companies/ats_positions.csv", ["norm", "soc", "seniority", "snapshot_date", "postings", "postings_us", "ai_mentions", "mean_soc_confidence", "match_confidence"], position_rows)
    stage.register(
        "companies/ats_positions", "companies/ats_positions.csv", ["norm", "soc", "seniority"],
        stage.columns(
            ("norm", "string", "", "normalized company name"), ("soc", "string", "", "SOC 2018 occupation the posting titles resolve to"), ("seniority", "string", "", "level read from the titles; mid includes titles that state no level"),
            ("snapshot_date", "date", "", ""), ("postings", "int", "postings", "open postings of the company at this occupation and level"), ("postings_us", "int", "postings", "of those, postings located in the US"),
            ("ai_mentions", "int", "postings", "of those, postings whose title or description mentions AI terms"),
            ("mean_soc_confidence", "float", "0-1", "mean resolver confidence of the titles counted"), ("match_confidence", "float", "0-1", "board match confidence"),
        ),
        "derived from companies/ats_postings", "", snapshot, position_count, license_name="public postings; facts only", built_by=SELF,
        coverage={"rows": position_count, "companies": len({r[0] for r in position_rows}), "occupations": len({r[1] for r in position_rows})},
        notes="Is this company hiring for this position, and at what level: the join for a score request is norm and soc. Posting titles are resolved without a role family, so trust rows by mean_soc_confidence.",
    )
    summary_rows = []
    for norm, slot in sorted(summary.items()):
        total = slot["postings"]
        if not total:
            continue
        levels = slot["levels"]
        junior = levels.get("intern", 0) + levels.get("entry", 0)
        senior = levels.get("senior", 0) + levels.get("lead", 0) + levels.get("executive", 0)
        top = sorted(slot["soc"].items(), key=lambda kv: (-kv[1], kv[0]))[:5]
        summary_rows.append([
            norm, slot["company"], "|".join(sorted(slot["providers"])), snapshot, total, slot["us"], levels.get("intern", 0), levels.get("entry", 0), levels.get("mid", 0), levels.get("senior", 0), levels.get("lead", 0), levels.get("executive", 0),
            round(junior / total, 4), round(senior / total, 4), round(slot["explicit"] / total, 4), slot["with_text"], round(slot["ai"] / slot["with_text"], 4) if slot["with_text"] else None,
            "|".join(f"{code}:{count}" for code, count in top), slot["confidence"],
        ])
    summary_header = ["norm", "company", "providers", "snapshot_date", "postings", "postings_us", "intern", "entry", "mid", "senior", "lead", "executive", "junior_share", "senior_share", "level_stated_share", "postings_with_text", "ai_mention_share", "top_soc", "match_confidence"]
    summary_count = stage.write_csv("companies/ats_summary.csv", summary_header, summary_rows)
    stage.register(
        "companies/ats_summary", "companies/ats_summary.csv", ["norm"],
        stage.columns(
            ("norm", "string", "", "normalized company name"), ("company", "string", "", ""), ("providers", "string", "", "providers joined with |"), ("snapshot_date", "date", "", ""),
            ("postings", "int", "postings", "open postings"), ("postings_us", "int", "postings", "postings whose location names the US or a US state"),
            ("intern", "int", "postings", "postings read as intern level"), ("entry", "int", "postings", "entry level"), ("mid", "int", "postings", "mid level, including titles that state no level"),
            ("senior", "int", "postings", "senior"), ("lead", "int", "postings", "lead, staff, principal or manager"), ("executive", "int", "postings", "executive"),
            ("junior_share", "float", "share 0-1", "intern plus entry postings over all postings: a floor, because most titles state no level"),
            ("senior_share", "float", "share 0-1", "senior, lead and executive postings over all postings"),
            ("level_stated_share", "float", "share 0-1", "share of titles that state a level at all"),
            ("postings_with_text", "int", "postings", "postings whose description was available"),
            ("ai_mention_share", "float", "share 0-1", "of those, the share whose title or description mentions AI terms"),
            ("top_soc", "string", "", "the five most posted occupations as soc:count joined with |"),
            ("match_confidence", "float", "0-1", "lowest board match confidence of the company"),
        ),
        "derived from companies/ats_postings", "", snapshot, summary_count, license_name="public postings; facts only", built_by=SELF,
        coverage={"companies": summary_count, "postings": sum(r[4] for r in summary_rows)},
        notes="Live hiring by company. junior_share against senior_share is the entry-level squeeze in one company; compare a later snapshot for the trend.",
    )
    note(f"ats: {board_count} boards for {len({r[0] for r in board_rows})} companies, {posting_count} postings")


if __name__ == "__main__":
    main()
