#!/usr/bin/env python3
import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import paths

HERE = os.path.dirname(os.path.abspath(__file__))
DOC = os.path.join(paths.ROOT, "docs", "SOURCES.md")


def size(count):
    if not count:
        return ""
    if count >= 1 << 30:
        return f"{count / (1 << 30):.2f} GB"
    if count >= 1 << 20:
        return f"{count / (1 << 20):.1f} MB"
    return f"{count / 1024:.0f} KB"


def measure(source):
    directories = [source["dir"]] if source.get("dir") else []
    directories += source.get("more_dirs", [])
    downloaded = 0
    kept = 0
    fetched = ""
    for name in directories:
        base = os.path.join(paths.SOURCES, name)
        if not os.path.isdir(base):
            continue
        if source.get("oflc"):
            listing = os.path.join(base, "filings.json")
            if os.path.exists(listing):
                with open(listing, "r", encoding="utf-8") as handle:
                    files = [f for f in json.load(handle)["files"] if f["kind"] == source["oflc"]]
                downloaded += sum(f.get("archive_bytes") or 0 for f in files)
                fetched = max([fetched] + [(f.get("fetched_at") or "")[:10] for f in files])
                kept += sum(os.path.getsize(f["path"]) for f in files if os.path.exists(f.get("path", "")))
            continue
        wanted = source.get("files")
        entries = []
        for root, _, files in os.walk(base):
            for file in files:
                full = os.path.join(root, file)
                relative = os.path.relpath(full, base)
                if wanted and not any(relative == w or relative.startswith(w + os.sep) or relative == w + ".meta.json" for w in wanted):
                    continue
                entries.append(full)
        data = [e for e in entries if not e.endswith(".meta.json") and os.path.basename(e) != "_fetch.json"]
        kept += sum(os.path.getsize(e) for e in data)
        described = set()
        for sidecar in (e for e in entries if e.endswith(".meta.json")):
            try:
                with open(sidecar, "r", encoding="utf-8") as handle:
                    meta = json.load(handle)
            except (OSError, ValueError):
                continue
            described.add(sidecar[:-len(".meta.json")])
            downloaded += meta.get("bytes") or 0
            fetched = max(fetched, (meta.get("fetched_at") or "")[:10])
        for file in data:
            if file in described:
                continue
            downloaded += os.path.getsize(file)
            fetched = max(fetched, time.strftime("%Y-%m-%d", time.gmtime(os.path.getmtime(file))))
    return downloaded, kept, fetched


def main():
    with open(os.path.join(HERE, "config", "sources.json"), "r", encoding="utf-8") as handle:
        registry = json.load(handle)
    manifest_path = os.path.join(paths.STAGE, "MANIFEST.json")
    tables = {}
    if os.path.exists(manifest_path):
        with open(manifest_path, "r", encoding="utf-8") as handle:
            tables = json.load(handle)["tables"]
    title = registry["title"]
    lines = [title, ""]
    lines.append("Staged in `data/engine/stage/ent/` by `scripts/ingest/ent/`; every table is described in `MANIFEST.json` there. Refresh with `scripts/ingest/ent/refresh.sh`, validate with `scripts/ingest/ent/check.py`. Raw downloads live under `data/sources/<id>/`, each file with a `.meta.json` beside it holding the URL, time, size and SHA-256. "
                 "Size is what was downloaded; where less is kept on disk, the file was parsed once into an extract and deleted or cut down to the fields used, and can be fetched again. Every request goes out through curl with a generic User-Agent, one connection per host, at most two requests a second unless the host documents more.")
    lines.append("")
    lines.append("| Source | Status | Vintage of the data | Fetched | Size | Refresh | License |")
    lines.append("|---|---|---|---|---|---|---|")
    detail = []
    total_down = 0
    total_kept = 0
    counted = set()
    count = 0
    for group in registry["groups"]:
        detail += [f"### {group['name']}", ""]
        for source in group["sources"]:
            count += 1
            downloaded, kept, fetched = measure(source)
            key = (source.get("dir"), source.get("oflc"), tuple(source.get("files") or ()))
            if not source.get("shared") and key not in counted:
                total_down += downloaded
                total_kept += kept
                counted.add(key)
            status = source["status"].split(";")[0].split(":")[0]
            lines.append(f"| {source['name']} | {status} | {source['vintage']} | {fetched} | {size(downloaded)} | {source['cadence']} | {source['license']} |")
            block = [f"#### {source['name']}", "", f"- URL: {source['url']}", f"- Gives: {source['gives']}", f"- Status: {source['status']}"]
            staged = [t for t in source.get("tables", []) if t in tables]
            if staged:
                rows = sum(tables[t]["rows"] or 0 for t in staged)
                block.append(f"- Tables ({rows:,d} rows): " + ", ".join(f"`{t}`" for t in staged))
            if downloaded or kept:
                where = source.get("dir", "")
                block.append(f"- Raw files: `data/sources/{where}/` ({size(downloaded) or '0 KB'} downloaded, {size(kept) or '0 KB'} kept on disk)")
            if source.get("note"):
                block.append(f"- Note: {source['note']}")
            block.append("")
            detail += block
    lines.append("")
    lines.append(f"Downloaded in all: {size(total_down)}. Kept on disk: {size(total_kept)}.")
    lines.append("")
    lines += detail
    lines.append("### Dead, gated, or looked at and not used")
    lines.append("")
    lines.append("| Source | Status | What was tried |")
    lines.append("|---|---|---|")
    for name, status, tried in registry["not_used"]:
        lines.append(f"| {name} | {status} | {tried} |")
    block = "\n".join(lines).rstrip("\n") + "\n"
    text = ""
    if os.path.exists(DOC):
        with open(DOC, "r", encoding="utf-8") as handle:
            text = handle.read()
    document = text.split("\n")
    start = next((i for i, line in enumerate(document) if line.strip() == title), None)
    if start is not None:
        stop = next((i for i in range(start + 1, len(document)) if document[i].startswith("## ")), len(document))
        head = "\n".join(document[:start]).rstrip("\n")
        tail = "\n".join(document[stop:]).strip("\n")
        text = (head + "\n\n" if head else "") + block + ("\n" + tail + "\n" if tail else "")
    else:
        if not text.strip():
            text = "# Sources\n\nEvery source the backend reads: URL, what it gives, license, fetch date, size, refresh cadence and status. One section per stage owner.\n"
        text = text.rstrip("\n") + "\n\n" + block
    temporary = f"{DOC}.tmp.{os.getpid()}"
    with open(temporary, "w", encoding="utf-8") as handle:
        handle.write(text if text.endswith("\n") else text + "\n")
    os.replace(temporary, DOC)
    sys.stderr.write(f"sources: wrote the entities section of docs/SOURCES.md, {count} sources, {size(total_down)} downloaded, {size(total_kept)} kept\n")


if __name__ == "__main__":
    main()
