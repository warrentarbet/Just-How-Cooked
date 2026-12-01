import csv
import gzip
import json
import os
import re

from . import net, paths

TYPES = {"string", "int", "float", "date", "bool", "json"}


def _open_write(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    if path.endswith(".gz"):
        return tmp, gzip.open(tmp, "wt", encoding="utf-8", newline="")
    return tmp, open(tmp, "w", encoding="utf-8", newline="")


def cell(value):
    if value is None:
        return ""
    if value is True:
        return "1"
    if value is False:
        return "0"
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return ""
        text = f"{value:.6f}".rstrip("0").rstrip(".")
        return "0" if text in ("-0", "") else text
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    text = str(value)
    if "\n" in text or "\r" in text:
        text = re.sub(r"\s*[\r\n]+\s*", " ", text)
    return text


def write_csv(relative, header, rows):
    path = paths.stage_path(*relative.split("/"))
    tmp, handle = _open_write(path)
    count = 0
    with handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        for row in rows:
            writer.writerow([cell(v) for v in row])
            count += 1
    os.replace(tmp, path)
    return count


def write_ndjson(relative, records):
    path = paths.stage_path(*relative.split("/"))
    tmp, handle = _open_write(path)
    count = 0
    with handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")))
            handle.write("\n")
            count += 1
    os.replace(tmp, path)
    return count


def write_json(relative, payload):
    path = paths.stage_path(*relative.split("/"))
    tmp, handle = _open_write(path)
    with handle:
        json.dump(payload, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    os.replace(tmp, path)
    return path


def read_csv(relative):
    path = os.path.join(paths.STAGE, *relative.split("/"))
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            yield row


def columns(*specs):
    out = []
    for spec in specs:
        name, kind = spec[0], spec[1]
        if kind not in TYPES:
            raise ValueError(f"unknown column type {kind} for {name}")
        out.append({"name": name, "type": kind, "unit": spec[2] if len(spec) > 2 else "", "description": spec[3] if len(spec) > 3 else ""})
    return out


def source_meta(*files):
    fetched = []
    modified = []
    for file in files:
        meta = net.read_meta(file)
        if not meta:
            continue
        if meta.get("fetched_at"):
            fetched.append(meta["fetched_at"])
        if meta.get("last_modified"):
            modified.append(meta["last_modified"])
    return {"fetched_at": max(fetched) if fetched else None, "last_modified": modified[-1] if modified else None}


def register(table, file, key, column_specs, source, source_url, source_date, rows, fmt=None, coverage=None, notes=None, fetched_at=None, license_name=None, built_by=None, extra=None):
    os.makedirs(paths.FRAGMENTS, exist_ok=True)
    names = [c["name"] for c in column_specs]
    for part in key:
        if part not in names:
            raise ValueError(f"{table}: key column {part} is not a declared column")
    full = os.path.join(paths.STAGE, *file.split("/"))
    entry = {
        "table": table,
        "file": file,
        "format": fmt or ("ndjson" if ".ndjson" in file else "json" if file.endswith(".json") else "csv"),
        "key": key,
        "columns": column_specs,
        "source": source,
        "source_url": source_url,
        "source_date": source_date,
        "fetched_at": fetched_at or net.now_iso(),
        "license": license_name,
        "rows": rows,
        "bytes": os.path.getsize(full) if os.path.exists(full) else None,
        "coverage": coverage or {},
        "notes": notes or "",
        "built_by": built_by or "",
        "built_at": net.now_iso(),
    }
    if extra:
        entry.update(extra)
    fragment = os.path.join(paths.FRAGMENTS, table.replace("/", "__") + ".json")
    tmp = fragment + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(entry, handle, ensure_ascii=False, indent=1)
    os.replace(tmp, fragment)
    return entry
