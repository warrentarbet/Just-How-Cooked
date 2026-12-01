#!/usr/bin/env python3
import csv
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import net, paths, site

csv.field_size_limit(1 << 24)
FORMATS = {
    "csv": "RFC 4180, UTF-8, LF line ends, header row, comma separated, fields quoted only when needed, no field contains a line break, an empty field is null",
    "ndjson": "one JSON object per line, UTF-8, LF line ends, absent or null key is null",
    "json": "one JSON document, UTF-8",
}
TYPES = {
    "string": "UTF-8 text",
    "int": "base-10 integer",
    "float": "base-10 decimal, at most 6 fractional digits",
    "bool": "1 or 0",
    "date": "YYYY-MM-DD, or YYYY-MM or YYYY where the source is coarser",
    "json": "a JSON value in one CSV field",
}


def scan(path, columns):
    rows = 0
    empty = [False] * len(columns)
    values = {}
    watch = [i for i, name in enumerate(columns) if name in ("norm", "match_confidence", "confidence", "kind")]
    with open(path, "r", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, [])
        for row in reader:
            rows += 1
            for index in range(len(columns)):
                if index >= len(row) or row[index] == "":
                    empty[index] = True
            if watch:
                values.setdefault("rows", []).append([row[i] if i < len(row) else "" for i in watch])
    return header, rows, empty, [columns[i] for i in watch], values.get("rows", [])


def main():
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "config", "table_descriptions.json"), "r", encoding="utf-8") as handle:
        descriptions = json.load(handle)
    companies = {c["norm"] for c in site.companies()}
    roles = site.roles()
    role_norms = {r["norm"] for r in roles}
    tables = {}
    problems = []
    for fragment in sorted(glob.glob(os.path.join(paths.FRAGMENTS, "*.json"))):
        with open(fragment, "r", encoding="utf-8") as handle:
            entry = json.load(handle)
        path = os.path.join(paths.STAGE, *entry["file"].split("/"))
        if not os.path.exists(path):
            problems.append(f"{entry['table']}: file {entry['file']} is missing")
            continue
        names = [c["name"] for c in entry["columns"]]
        coverage = dict(entry.get("coverage") or {})
        rows = entry.get("rows")
        nullable = [False] * len(names)
        if entry["format"] == "csv":
            header, rows, nullable, watched, sample = scan(path, names)
            if header != names:
                problems.append(f"{entry['table']}: header {header} differs from the declared columns")
            if "norm" in watched:
                at = watched.index("norm")
                seen = {r[at] for r in sample if r[at]}
                if entry["table"].startswith("companies/"):
                    reach = {"site_companies": len(companies), "reached": len(seen & companies)}
                    confidence_column = "match_confidence" if "match_confidence" in watched else None
                    if confidence_column:
                        position = watched.index(confidence_column)
                        strong = {r[at] for r in sample if r[at] and r[position] and float(r[position]) >= 0.9}
                        reach["reached_at_confidence_0.9"] = len(strong & companies)
                    coverage["site_index"] = reach
                elif entry["table"] == "titles/role_map":
                    kind_at = watched.index("kind")
                    confidence_at = watched.index("confidence")
                    title_rows = [r for r in sample if r[kind_at] == "title"]
                    coverage["site_index"] = {
                        "site_roles": len(role_norms), "reached": len({r[at] for r in title_rows} & role_norms),
                        "reached_at_confidence_0.9": sum(1 for r in title_rows if r[confidence_at] and float(r[confidence_at]) >= 0.9),
                        "reached_at_confidence_0.7": sum(1 for r in title_rows if r[confidence_at] and float(r[confidence_at]) >= 0.7),
                        "reached_at_confidence_0.5": sum(1 for r in title_rows if r[confidence_at] and float(r[confidence_at]) >= 0.5),
                    }
        columns = []
        for index, column in enumerate(entry["columns"]):
            item = {"name": column["name"], "type": column["type"]}
            if column.get("unit"):
                item["unit"] = column["unit"]
            if column.get("description"):
                item["desc"] = column["description"]
            item["nullable"] = bool(nullable[index])
            columns.append(item)
        if entry["table"] not in descriptions:
            problems.append(f"{entry['table']}: no description in config/table_descriptions.json")
        table = {
            "file": entry["file"], "format": entry["format"], "desc": descriptions.get(entry["table"], ""), "key": entry["key"], "columns": columns,
            "source": entry["source"], "source_url": entry.get("source_url") or "", "source_date": entry.get("source_date") or "",
            "fetched_at": entry.get("fetched_at"), "license": entry.get("license") or "", "rows": rows, "bytes": os.path.getsize(path),
            "coverage": coverage, "notes": entry.get("notes") or "", "built_by": entry.get("built_by") or "", "built_at": entry.get("built_at"),
        }
        for extra in ("question_text", "latest", "measured_accuracy"):
            if extra in entry:
                table[extra] = entry[extra]
        tables[entry["table"]] = table
    manifest = {
        "stage": "ent",
        "owner": "entities agent",
        "formats": FORMATS,
        "types": TYPES,
        "universe": {
            "site_roles": len(role_norms), "site_role_aliases": sum(len(r["aliases"]) for r in roles), "site_companies": len(companies),
            "note": "Coverage blocks named site_index count distinct normalized names of data/src/roles or data/src/companies that a table reaches, and how many at a confidence of 0.9 or better where the table carries a confidence. Company and role tables are keyed by the normalized name (CONTRACT section 4), never by the ids of data/dist.",
        },
        "confidence": {
            "titles": "For exact, suffix and grams, confidence is the calibrated value of titles/resolver_spec.json: at each level of evidence share p, the lower of two measured shares right (held-out labor filings; Census-coded write-ins of the 2024 ACS), lowered further for thin evidence. Hand entries carry 0.97, 0.85, 0.75, 0.6 or 0.5 by how sure the judgement is; an entry reached through the head of a title at most 0.70; a family rule 0.70; a family guard 0.50. The calibration describes free-typed titles; index titles are also steered by their role family and were hand-reviewed (titles/spotcheck), and do better than it says.",
            "companies": "match_confidence is rule-based, not measured: 0.99 two independent identifiers agree; 0.93 to 0.97 the name equals the company's name, its registrant or official name, or a name it abbreviates; 0.90 to 0.92 an alias that shares the company's name, or a name that starts with the company's and shares its headquarters city; under 0.90 brand and subsidiary aliases and weaker prefixes. Show a fact about a named company only at 0.9 or better.",
        },
        "tables": tables,
        "generated_at": net.now_iso(),
    }
    path = os.path.join(paths.STAGE, "MANIFEST.json")
    with open(path + ".tmp", "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    os.replace(path + ".tmp", path)
    sys.stderr.write(f"manifest: {len(tables)} tables, {sum(t['rows'] or 0 for t in tables.values()):,d} rows, {sum(t['bytes'] for t in tables.values()) / 1e6:.1f} MB\n")
    for problem in problems:
        sys.stderr.write("manifest problem: " + problem + "\n")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
