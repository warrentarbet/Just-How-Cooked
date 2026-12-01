#!/usr/bin/env python3
import json
import os
import re
import sys
from urllib.parse import urlsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import net, paths

COLLECTIONS = "https://index.commoncrawl.org/collinfo.json"
PATTERNS = {
    "greenhouse": ["boards.greenhouse.io/*", "job-boards.greenhouse.io/*"],
    "lever": ["jobs.lever.co/*"],
    "ashby": ["jobs.ashbyhq.com/*"],
    "smartrecruiters": ["jobs.smartrecruiters.com/*", "careers.smartrecruiters.com/*"],
    "workable": ["apply.workable.com/*"],
    "recruitee": ["*.recruitee.com"],
}
SKIP = {"embed", "api", "static", "assets", "js", "css", "images", "img", "favicon.ico", "robots.txt", "sitemap.xml", "careers", "jobs", "job", "search", "login", "oauth", "www", "app", "help", "support", "docs", "blog", "about", "privacy", "terms", "j", "o", "c", "p", "company", "widget", "v1", "v2", "cdn-cgi"}
CRAWLS = 2
MAX_PAGES = 60


def note(message):
    sys.stderr.write(message + "\n")
    sys.stderr.flush()


def crawl_ids():
    directory = paths.source_dir("ats")
    info = net.fetch_json(COLLECTIONS, os.path.join(directory, "collinfo.json"), max_age_days=20)
    return [(entry["id"], entry["cdx-api"]) for entry in info[:CRAWLS]]


def token_of(provider, url):
    parts = urlsplit(url if "://" in url else "https://" + url)
    host = parts.netloc.lower()
    if provider == "recruitee":
        if not host.endswith(".recruitee.com"):
            return None
        token = host[:-len(".recruitee.com")]
        return token if token and "." not in token and token not in SKIP else None
    segments = [s for s in parts.path.split("/") if s]
    if not segments:
        return None
    token = segments[0].lower()
    if token in SKIP or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,80}", token):
        return None
    return token


def collect():
    directory = os.path.join(paths.source_dir("ats"), "cc")
    os.makedirs(directory, exist_ok=True)
    tokens = {provider: {} for provider in PATTERNS}
    for crawl, api in crawl_ids():
        for provider, patterns in PATTERNS.items():
            for pattern in patterns:
                base = {"url": pattern, "output": "json", "fl": "url"}
                if pattern.startswith("*."):
                    base = {"url": pattern[2:], "matchType": "domain", "output": "json", "fl": "url"}
                slug = re.sub(r"[^a-z0-9]+", "_", pattern)
                try:
                    pages_doc = net.fetch_json(api, os.path.join(directory, f"{crawl}_{slug}_pages.json"), max_age_days=40, quiet=True, params=dict(base, showNumPages="true"), tries=3)
                    pages = int(pages_doc.get("pages", 0))
                except (net.FetchError, ValueError) as error:
                    note(f"cc {crawl} {pattern}: {error}")
                    continue
                for page in range(min(pages, MAX_PAGES)):
                    dest = os.path.join(directory, f"{crawl}_{slug}_{page}.jsonl")
                    try:
                        net.fetch(api, dest, max_age_days=40, quiet=True, params=dict(base, page=str(page)), tries=3, timeout=300)
                    except net.FetchError as error:
                        note(f"cc {crawl} {pattern} page {page}: {error}")
                        continue
                    with open(dest, "r", encoding="utf-8", errors="replace") as handle:
                        for line in handle:
                            try:
                                url = json.loads(line).get("url", "")
                            except ValueError:
                                continue
                            token = token_of(provider, url)
                            if token:
                                tokens[provider][token] = tokens[provider].get(token, 0) + 1
                note(f"cc {crawl} {provider} {pattern}: {pages} pages, {len(tokens[provider])} tokens so far")
    out = os.path.join(paths.source_dir("ats"), "tokens.json")
    with open(out, "w", encoding="utf-8") as handle:
        json.dump({"fetched_at": net.now_iso(), "crawls": [c for c, _ in crawl_ids()], "tokens": tokens}, handle)
    note("tokens: " + ", ".join(f"{p} {len(t)}" for p, t in tokens.items()))
    return tokens


if __name__ == "__main__":
    collect()
