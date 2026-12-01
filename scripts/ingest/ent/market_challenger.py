#!/usr/bin/env python3
import glob
import html
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import geo, net, paths, stage

SOURCE = "Challenger, Gray & Christmas, Inc., monthly Job Cut Announcement Report"
URL = "https://www.challengergray.com/blog/category/job-cuts-report/"
LICENSE = "published report, cited with attribution"
SELF = "scripts/ingest/ent/market_challenger.py"
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
SHORT = {m[:3]: i + 1 for i, m in enumerate(MONTHS)}
NUMBER = re.compile(r"(?<![\w.-])\d{1,3}(?:,\d{3})+(?![\w%])|(?<![\w.,-])\d+(?![\w%,.-])")
STATE_ALIASES = {"dist of columbia": "DC", "district of columbia": "DC", "washington dc": "DC", "washington d c": "DC"}


def to_int(text):
    return int(text.replace(",", ""))


def post_text(raw):
    match = re.search(r"<article.*?</article>", raw, re.S)
    body = match.group(0) if match else raw
    body = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", body, flags=re.S)
    body = re.sub(r"<br\s*/?>|</p>|</h\d>|</li>|</tr>|</div>", "\n", body)
    body = re.sub(r"<[^>]+>", " ", body)
    body = html.unescape(body).replace("’", "'").replace("‘", "'")
    return re.sub(r"[ \t\xa0]+", " ", body)


def label_months(line):
    out = []
    for match in re.finditer(r"\b(\d{2})-([A-Za-z]{3})\b", line):
        if match.group(2).lower() in SHORT:
            out.append(f"20{match.group(1)}-{SHORT[match.group(2).lower()]:02d}")
    for match in re.finditer(r"\b([A-Za-z]{3})-(\d{2})\b", line):
        if match.group(1).lower() in SHORT:
            out.append(f"20{match.group(2)}-{SHORT[match.group(1).lower()]:02d}")
    return out


TITLE = r"TABLE\s+\d+:\s*"
SEGMENT = re.compile(r"([A-Z][A-Za-z0-9./&()'-]*(?: (?=[^ ]*[A-Za-z])[A-Za-z0-9./&()'-]+)*)\s+((?:\d[\d,]*\s+){0,4}\d[\d,]*)(?=\s{2,}|\s*$)")
SKIP_LABELS = {"YTD", "TOTAL", "EAST", "WEST", "MIDWEST", "SOUTH", "REASON", "INDUSTRY", "TABLE", "FULL YEAR", "SOURCE"}


def table_lines(lines, title):
    begin = None
    for index, line in enumerate(lines):
        if re.search(TITLE + title, line, re.I):
            begin = index
            break
    if begin is None:
        return []
    out = []
    for line in lines[begin + 1:begin + 170]:
        if re.search(TITLE, line, re.I):
            if re.search(TITLE + title, line, re.I):
                continue
            break
        if "JOB CUT ANNOUNCEMENT REPORT" in line or "CHALLENGER, GRAY" in line or re.search(r"\|\s*Page \d+", line) or "Source:" in line:
            continue
        out.append(line)
    return out


def detect_month(lines):
    for title in (r"JOB CUTS BY INDUSTRY", r"JOB CUTS BY REASON", r"JOB CUTS BY REGION"):
        for line in table_lines(lines, title)[:10]:
            months = label_months(line)
            if months:
                return max(months)
    return None


def segments(body):
    out = []
    for line in body:
        for match in SEGMENT.finditer(line):
            label = match.group(1).strip()
            if re.fullmatch(r"[A-Za-z]{3}-\d{2}", label) or re.match(r"(YTD|Full Year)\b", label):
                continue
            numbers = []
            base = match.start(2)
            for number in re.finditer(r"\d[\d,]*", match.group(2)):
                text = number.group(0)
                if not re.fullmatch(r"\d{1,3}(?:,\d{3})*|\d+", text):
                    continue
                numbers.append((base + number.start(), base + number.end(), (2 * base + number.start() + number.end()) / 2.0, to_int(text)))
            if numbers:
                out.append({"label": label, "at": match.start(1), "numbers": numbers})
    return out


def clusters(positions, gap):
    ordered = sorted(set(positions))
    groups = []
    for position in ordered:
        if groups and position - groups[-1][-1] <= gap:
            groups[-1].append(position)
        else:
            groups.append([position])
    return groups


def column_candidates(rows, widths):
    seen = set()
    for edge in (1, 0, 2):
        for gap in (3, 2, 4, 5, 6):
            groups = clusters([number[edge] for row in rows for number in row["numbers"]], gap)
            if len(groups) not in widths:
                continue
            lookup = {}
            for index, group in enumerate(groups):
                for position in group:
                    lookup[position] = index
            out = []
            for row in rows:
                values = [None] * len(groups)
                for number in row["numbers"]:
                    values[lookup[number[edge]]] = number[3]
                out.append((row["label"], values))
            signature = repr(out)
            if signature not in seen:
                seen.add(signature)
                yield out


def split_halves(rows):
    starts = sorted({row["at"] for row in rows})
    if len(starts) < 2:
        return [rows]
    widest, cut = 0, None
    for left, right in zip(starts, starts[1:]):
        if right - left > widest:
            widest, cut = right - left, right
    if widest < 18:
        return [rows]
    return [[row for row in rows if row["at"] < cut], [row for row in rows if row["at"] >= cut]]


def parse_pdf(path):
    done = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True)
    if done.returncode != 0:
        return None
    text = done.stdout.decode("utf-8", "replace").replace("’", "'")
    lines = text.split("\n")
    month = detect_month(lines)
    if not month:
        return None
    january = month.endswith("-01")
    out = {"month": month, "industry": {}, "industry_ytd": {}, "reason": {}, "reason_ytd": {}, "state": {}, "state_ytd": {}, "monthly_totals": {}, "checks": {}, "industry_ytd_prior": {}}

    summary = table_lines(lines, r"EXECUTIVE SUMMARY")
    years = None
    active = False
    for line in summary:
        if "MONTH BY MONTH" in line.upper():
            active = True
            continue
        if not active:
            continue
        name = line.strip().split(" ")[0].lower() if line.strip() else ""
        if years is None:
            found = [(m.end(), m.group(0)) for m in re.finditer(r"\b20\d{2}\b", line)]
            if len(found) >= 2:
                years = found
            continue
        if name in MONTHS:
            for match in NUMBER.finditer(line):
                nearest = min(years, key=lambda column: abs(column[0] - match.end()))
                out["monthly_totals"][f"{nearest[1]}-{MONTHS.index(name) + 1:02d}"] = to_int(match.group(0))
        elif name == "total":
            break
    month_total = out["monthly_totals"].get(month)

    def resolve(rows, widths, month_index, name, use_printed_total=True):
        if not rows:
            out["checks"][name] = "table not found"
            return None
        problem = "columns not resolved"
        for candidate in column_candidates(rows, widths):
            index = month_index(len(candidate[0][1]))
            data = [(label, values) for label, values in candidate if label.upper() not in SKIP_LABELS]
            totals = [values for label, values in candidate if label.upper() == "TOTAL"]
            added = sum(values[index] or 0 for _, values in data)
            printed = totals[-1][index] if totals and use_printed_total else month_total
            if printed is not None and added == printed and (month_total is None or not use_printed_total or printed == month_total):
                out["checks"][name] = "ok"
                return data
            problem = f"sum {added} does not match printed total {printed}"
        out["checks"][name] = problem
        return None

    industry = resolve(segments(table_lines(lines, r"JOB CUTS BY INDUSTRY")), (3, 5), lambda width: 2, "industry")
    for label, values in industry or []:
        out["industry"][label] = values[2] or 0
        out["industry_ytd"][label] = (values[2] or 0) if len(values) == 3 else values[4]
        out["industry_ytd_prior"][label] = (values[0] or 0) if len(values) == 3 else values[3]
    reason = resolve(segments(table_lines(lines, r"JOB CUTS BY REASON")), (2, 3), lambda width: 0, "reason")
    for label, values in reason or []:
        out["reason"][label] = values[0] or 0
        out["reason_ytd"][label] = (values[0] or 0) if january else values[1]
    names = {name.lower(): usps for usps, name in geo.state_names().items()}
    state_segments = [row for row in segments(table_lines(lines, r"JOB CUTS BY REGION, STATE")) if row["label"].upper() not in SKIP_LABELS]
    halves = split_halves(state_segments)
    state_rows = None
    if len(halves) == 1:
        state_rows = resolve(halves[0], (2, 3), lambda width: 0, "state", use_printed_total=False)
    else:
        for left in column_candidates(halves[0], (2, 3)):
            for right in column_candidates(halves[1], (2, 3)):
                merged = left + right
                if month_total is not None and sum(values[0] or 0 for _, values in merged) == month_total:
                    state_rows = merged
                    break
            if state_rows:
                break
        out["checks"]["state"] = "ok" if state_rows else "columns not resolved"
    for label, values in state_rows or []:
        key = re.sub(r"[^a-z ]", "", label.lower()).strip()
        usps = names.get(key) or STATE_ALIASES.get(key)
        if usps:
            out["state"][usps] = values[0] or 0
            out["state_ytd"][usps] = (values[0] or 0) if january else values[1]
    return out


def prose_figures(text, month_name=None):
    found = {}
    match = re.search(r"employers announced (?:plans to cut )?([\d,]+) job cuts in (\w+)", text)
    if match and match.group(2).lower() in MONTHS:
        found["total"] = to_int(match.group(1))
        found["month_name"] = match.group(2).lower()
    name = (month_name or found.get("month_name") or "").capitalize()
    if not name:
        return found
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        if not re.search(r"Artificial Intelligence|\bAI\b", sentence):
            continue
        patterns = [
            r"(?:AI|Artificial Intelligence(?: \(AI\))?) was cited (?:for|in) ([\d,]+) (?:job )?cuts? (?:announcements? )?in " + name + r"\b",
            r"In " + name + r", Artificial Intelligence(?: \(AI\))?[^.]*?\bwith ([\d,]+) announced",
            r"Artificial Intelligence[^.]*?\bwith ([\d,]+) cuts in " + name + r"\b",
            r"cited Artificial Intelligence for [\d,]+ cuts in \d{4}, ([\d,]+) of which occurred in " + name + r"\b",
        ]
        for pattern in patterns:
            match = re.search(pattern, sentence)
            if match:
                found["ai"] = to_int(match.group(1))
                found["ai_sentence"] = re.sub(r"\s+", " ", sentence).strip()
                return found
    return found


def fetch_pdfs():
    directory = os.path.join(paths.SOURCES, "challenger")
    pdf_dir = os.path.join(directory, "pdf")
    os.makedirs(pdf_dir, exist_ok=True)
    posts = []
    for path in sorted(glob.glob(os.path.join(directory, "posts", "*.html"))):
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            raw = handle.read()
        published = re.search(r'article:published_time" content="([^"]+)"', raw)
        links = sorted(set(re.findall(r'href="(https://www\.challengergray\.com/wp-content/uploads/[^"]+\.pdf)"', raw)))
        meta = net.read_meta(path) or {}
        entry = {"path": path, "url": meta.get("url", ""), "published": published.group(1)[:10] if published else "", "raw": raw, "pdf": None, "pdf_url": ""}
        for link in links:
            dest = os.path.join(pdf_dir, link.rsplit("/", 1)[-1])
            try:
                net.fetch(link, dest, quiet=True, tries=2)
                entry["pdf"] = dest
                entry["pdf_url"] = link
                break
            except net.FetchError as error:
                sys.stderr.write(f"challenger pdf: {error}\n")
        posts.append(entry)
    return posts


def main():
    posts = fetch_pdfs()
    months = {}
    industry_rows = []
    reason_rows = []
    state_rows = []
    totals_from_tables = {}
    checks = {}
    for post in posts:
        text = post_text(post["raw"])
        parsed = parse_pdf(post["pdf"]) if post["pdf"] else None
        month = parsed["month"] if parsed else None
        prose = prose_figures(text, MONTHS[int(month[5:7]) - 1] if month else None)
        if not month and prose.get("month_name") and post["published"]:
            year = int(post["published"][:4])
            number = MONTHS.index(prose["month_name"]) + 1
            if number > int(post["published"][5:7]):
                year -= 1
            month = f"{year}-{number:02d}"
        if not month:
            continue
        record = months.setdefault(month, {"month": month, "total": None, "ai": None, "ai_ytd": None, "ai_source": "", "ai_sentence": "", "post_url": post["url"], "pdf_url": post["pdf_url"], "published": post["published"]})
        if prose.get("total") is not None and prose.get("month_name") == MONTHS[int(month[5:7]) - 1]:
            record["total"] = prose["total"]
        if parsed:
            for key, value in parsed["monthly_totals"].items():
                totals_from_tables[key] = value
            ai_keys = [k for k in parsed["reason"] if re.fullmatch(r"Artificial Intelligence(?: \(AI\))?", k.strip())]
            if parsed["checks"].get("reason") == "ok":
                record["ai"] = parsed["reason"][ai_keys[0]] if ai_keys else 0
                record["ai_ytd"] = parsed["reason_ytd"].get(ai_keys[0]) if ai_keys else None
                record["ai_source"] = "report table of job cuts by reason"
            checks[month] = parsed["checks"]
            for label in sorted(set(parsed["industry"]) | set(parsed["industry_ytd"])):
                industry_rows.append([month, label, parsed["industry"].get(label, 0), parsed["industry_ytd"].get(label), parsed["industry_ytd_prior"].get(label), post["pdf_url"]])
            for label in sorted(set(parsed["reason"]) | set(parsed["reason_ytd"])):
                reason_rows.append([month, label, parsed["reason"].get(label, 0), parsed["reason_ytd"].get(label), post["pdf_url"]])
            for usps in sorted(set(parsed["state"]) | set(parsed["state_ytd"])):
                state_rows.append([month, usps, parsed["state"].get(usps, 0), parsed["state_ytd"].get(usps), post["pdf_url"]])
        if record["ai"] is None and prose.get("ai") is not None:
            record["ai"] = prose["ai"]
            record["ai_source"] = "report text"
            record["ai_sentence"] = prose.get("ai_sentence", "")
        elif prose.get("ai_sentence") and not record["ai_sentence"]:
            record["ai_sentence"] = prose["ai_sentence"]
    for month, value in totals_from_tables.items():
        record = months.setdefault(month, {"month": month, "total": None, "ai": None, "ai_ytd": None, "ai_source": "", "ai_sentence": "", "post_url": "", "pdf_url": "", "published": ""})
        record["total"] = value
    rows = []
    for month in sorted(months):
        record = months[month]
        if record["total"] is None and record["ai"] is None:
            continue
        share = (record["ai"] / record["total"] * 100) if record["ai"] is not None and record["total"] else None
        rows.append([month, record["total"], record["ai"], share, record["ai_ytd"], record["ai_source"], record["ai_sentence"], record["published"], record["post_url"], record["pdf_url"]])
    header = ["month", "job_cuts", "ai_cited_cuts", "ai_cited_share_pct", "ai_cited_ytd", "ai_figure_from", "ai_sentence", "published", "post_url", "report_pdf_url"]
    count = stage.write_csv("market/challenger_monthly.csv", header, rows)
    latest = max(r[0] for r in rows)
    with_ai = [r for r in rows if r[2] is not None]
    fetched = stage.source_meta(*[p["path"] for p in posts])["fetched_at"]
    stage.register(
        "market/challenger_monthly", "market/challenger_monthly.csv", ["month"],
        stage.columns(
            ("month", "string", "YYYY-MM", "month the announcements were made"),
            ("job_cuts", "int", "announced job cuts", "US-based employers' announced job cuts in the month, as tracked by Challenger"),
            ("ai_cited_cuts", "int", "announced job cuts", "cuts whose announced reason was artificial intelligence; 0 when the report's reason table has no AI row that month; empty when the month's report was not parsed"),
            ("ai_cited_share_pct", "float", "percent", "ai_cited_cuts as a share of job_cuts"),
            ("ai_cited_ytd", "int", "announced job cuts", "year-to-date AI-cited cuts as printed in that month's report"),
            ("ai_figure_from", "string", "", "report table of job cuts by reason, or report text"),
            ("ai_sentence", "string", "", "the sentence of the report that states the AI figure, where one was found"),
            ("published", "date", "", "publication date of the report"),
            ("post_url", "string", "", "report page"), ("report_pdf_url", "string", "", "report PDF"),
        ),
        SOURCE, URL, latest, count, license_name=LICENSE, fetched_at=fetched, built_by=SELF,
        coverage={"months": len(rows), "first_month": rows[0][0], "latest_month": latest, "months_with_ai_figure": len(with_ai), "first_ai_month": with_ai[0][0] if with_ai else None},
        notes="Announced cuts, not realized separations, and the reason is the employer's own stated reason: an undercount of AI-driven cuts and an overcount of nothing. Monthly totals come from the month-by-month table of the latest reports and cover two calendar years; AI figures come from each month's reason table where the PDF is published (2025-04 onward) and from the report text before that.",
    )
    count = stage.write_csv("market/challenger_industry_monthly.csv", ["month", "challenger_industry", "job_cuts", "job_cuts_ytd", "job_cuts_ytd_prior_year", "report_pdf_url"], sorted(industry_rows, key=lambda r: (r[0], r[1])))
    stage.register(
        "market/challenger_industry_monthly", "market/challenger_industry_monthly.csv", ["month", "challenger_industry"],
        stage.columns(
            ("month", "string", "YYYY-MM", ""), ("challenger_industry", "string", "", "one of Challenger's 30 industries"),
            ("job_cuts", "int", "announced job cuts", "cuts announced in the month; 0 when the cell is blank in the report"),
            ("job_cuts_ytd", "int", "announced job cuts", "year to date through the month"),
            ("job_cuts_ytd_prior_year", "int", "announced job cuts", "the same months of the year before, as printed in the report; empty when the cell is blank"),
            ("report_pdf_url", "string", "", "report PDF"),
        ),
        SOURCE + ", table of job cuts by industry", URL, max((r[0] for r in industry_rows), default=""), count, license_name=LICENSE, fetched_at=fetched, built_by=SELF,
        coverage={"months": len({r[0] for r in industry_rows}), "industries": len({r[1] for r in industry_rows})},
        notes="Challenger assigns a company to one industry (Amazon is Technology). Joined to the site's sectors through market/sector_map.",
    )
    count = stage.write_csv("market/challenger_reason_monthly.csv", ["month", "reason", "job_cuts", "job_cuts_ytd", "report_pdf_url"], sorted(reason_rows, key=lambda r: (r[0], r[1])))
    stage.register(
        "market/challenger_reason_monthly", "market/challenger_reason_monthly.csv", ["month", "reason"],
        stage.columns(
            ("month", "string", "YYYY-MM", ""), ("reason", "string", "", "employer-stated reason as Challenger labels it"),
            ("job_cuts", "int", "announced job cuts", "cuts announced in the month for this reason; 0 when blank"),
            ("job_cuts_ytd", "int", "announced job cuts", "year to date"), ("report_pdf_url", "string", "", "report PDF"),
        ),
        SOURCE + ", table of job cuts by reason", URL, max((r[0] for r in reason_rows), default=""), count, license_name=LICENSE, fetched_at=fetched, built_by=SELF,
        coverage={"months": len({r[0] for r in reason_rows}), "reasons": len({r[1] for r in reason_rows})},
    )
    count = stage.write_csv("place/challenger_state_monthly.csv", ["month", "state", "job_cuts", "job_cuts_ytd", "report_pdf_url"], sorted(state_rows, key=lambda r: (r[0], r[1])))
    stage.register(
        "place/challenger_state_monthly", "place/challenger_state_monthly.csv", ["month", "state"],
        stage.columns(
            ("month", "string", "YYYY-MM", ""), ("state", "string", "", "USPS state code"),
            ("job_cuts", "int", "announced job cuts", "cuts announced in the month; 0 when blank"),
            ("job_cuts_ytd", "int", "announced job cuts", "year to date"), ("report_pdf_url", "string", "", "report PDF"),
        ),
        SOURCE + ", table of job cuts by region and state", URL, max((r[0] for r in state_rows), default=""), count, license_name=LICENSE, fetched_at=fetched, built_by=SELF,
        coverage={"months": len({r[0] for r in state_rows}), "states": len({r[1] for r in state_rows})},
        notes="Located by the layoff site or the corporate headquarters named in the announcement.",
    )
    for month in sorted(checks):
        bad = {k: v for k, v in checks[month].items() if v != "ok"}
        if bad:
            sys.stderr.write(f"challenger {month}: {bad}\n")
    sys.stderr.write(f"challenger: {len(rows)} months ({rows[0][0]} to {latest}), {len(with_ai)} with an AI figure, {len({r[0] for r in industry_rows})} months of industry tables\n")


if __name__ == "__main__":
    main()
