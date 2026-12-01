#!/usr/bin/env python3
import csv
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import net, paths, soc, stage, xlsx

SELF = "scripts/ingest/ent/degrees_fit.py"
OCC = os.path.join(paths.ROOT, "data", "engine", "stage", "occ")
MIN_SHARE = 1.0
SHARE_FULL = 25.0
LIFT_FULL = 8.0
LINK_FLOOR = 0.6
ABSENT_FIT = 0.1


def read(name):
    path = os.path.join(OCC, name)
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def number(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def fit_of(linked, share_all, share_recent, lift, members):
    if share_all is None and share_recent is None:
        return (LINK_FLOOR, "crosswalk only") if linked else (None, "")
    share = max(share_all or 0.0, share_recent or 0.0)
    commonness = min(1.0, math.sqrt(share / SHARE_FULL))
    specificity = min(1.0, math.log2(1.0 + (lift or 0.0)) / math.log2(1.0 + LIFT_FULL))
    value = 0.5 * commonness + 0.5 * specificity
    if linked:
        return max(value, LINK_FLOOR), "flows and crosswalk"
    if members and members > 1:
        value /= math.sqrt(members)
    return value, "flows"


def onet_crosswalk():
    path = os.path.join(paths.SOURCES, "onet_titles", "Education_CIP_to_ONET_SOC.xlsx")
    onet = soc.onet_to_soc()
    out = {}
    for row in xlsx.rows(path):
        cells = [str(c).strip() if c is not None else "" for c in row] + ["", "", "", ""]
        code = onet.get(cells[2])
        if len(cells[0]) == 7 and cells[0][2] == "." and code:
            out.setdefault(cells[0], set()).add(code)
    return out


def main():
    detailed = soc.detailed()
    crosswalk = {}
    crosswalk_source = "O*NET Education crosswalk (CIP 2020 to O*NET-SOC 2019)"
    theirs = read("cip_soc.csv")
    if theirs:
        for row in theirs:
            if row["soc"] in detailed:
                crosswalk.setdefault(row["cip"], set()).add(row["soc"])
        crosswalk_source = "data/engine/stage/occ/cip_soc.csv (NCES CIP 2020 to SOC 2018 crosswalk)"
    else:
        crosswalk = onet_crosswalk()
    majors = {row["cip"]: row["major"] for row in (read("cip_nyfed.csv") or [])}
    census_of = {}
    members = {}
    for row in read("soc_census.csv") or []:
        census_of[row["soc"]] = row["census_code"]
        members.setdefault(row["census_code"], []).append(row["soc"])
    flows = {}
    for row in read("acs_major_occ.csv") or []:
        flows.setdefault(row["major"], {})[row["census_code"]] = row
    have_flows = bool(flows and majors and census_of)

    cips = sorted(cip for cip in set(crosswalk) | set(majors) if not cip.startswith("99"))
    rows = []
    stats = {"cips": 0, "with_flows": 0, "with_crosswalk": 0}
    for cip in cips:
        major = majors.get(cip, "")
        linked = crosswalk.get(cip, set())
        by_census = flows.get(major, {}) if have_flows else {}
        ranked = sorted(by_census.values(), key=lambda r: -(number(r["share_of_major_recent"]) or number(r["share_of_major_all"]) or 0.0))
        rank_of = {r["census_code"]: index + 1 for index, r in enumerate(ranked)}
        wanted = set(linked)
        for census, flow in by_census.items():
            share_all = number(flow["share_of_major_all"]) or 0.0
            share_recent = number(flow["share_of_major_recent"]) or 0.0
            if share_all >= MIN_SHARE or share_recent >= MIN_SHARE:
                wanted.update(members.get(census, []))
        if not wanted:
            continue
        stats["cips"] += 1
        stats["with_flows"] += 1 if by_census else 0
        stats["with_crosswalk"] += 1 if linked else 0
        for code in sorted(wanted):
            census = census_of.get(code, "")
            flow = by_census.get(census)
            fit, basis = fit_of(code in linked, number(flow["share_of_major_all"]) if flow else None, number(flow["share_of_major_recent"]) if flow else None,
                                number(flow["lift"]) if flow else None, len(members.get(census, [])))
            rows.append([
                cip, code, major, round(fit, 3) if fit is not None else None, basis, code in linked,
                number(flow["share_of_major_all"]) if flow else None,
                number(flow["share_of_major_recent"]) if flow else None,
                number(flow["lift"]) if flow else None,
                rank_of.get(census) if flow else None,
                census, len(members.get(census, [])) or None,
                int(float(flow["n_all"])) if flow and flow.get("n_all") else None,
                int(float(flow["n_recent"])) if flow and flow.get("n_recent") else None,
            ])
    header = ["cip", "soc", "acs_major", "fit", "fit_basis", "in_crosswalk", "share_all_pct", "share_recent_pct", "lift", "destination_rank", "census_code", "socs_in_census_code", "n_all", "n_recent"]
    count = stage.write_csv("degrees/cip_soc_fit.csv", header, rows)
    stage.register(
        "degrees/cip_soc_fit", "degrees/cip_soc_fit.csv", ["cip", "soc"],
        stage.columns(
            ("cip", "string", "", "CIP 2020 six-digit code of the degree"),
            ("soc", "string", "", "SOC 2018 detailed occupation"),
            ("acs_major", "string", "", "the major the CIP code falls in for the ACS flows (the 73 majors of data/engine/stage/occ/acs_major); empty for fields with no bachelor's-level major"),
            ("fit", "float", "index 0-1", "degree-to-position fit: the mean of commonness = min(1, sqrt(share / 25)), share being the larger of share_all_pct and share_recent_pct, and specificity = min(1, log2(1 + lift) / log2(9)); raised to at least 0.6 when the crosswalk links the pair; 0.6 when only the crosswalk speaks; divided by sqrt(socs_in_census_code) for an occupation that shares its Census code with others and is not linked by the crosswalk. A pair not in this table counts 0.1"),
            ("fit_basis", "string", "", "flows and crosswalk, flows, or crosswalk only"),
            ("in_crosswalk", "bool", "", "1 when the federal CIP-SOC crosswalk says the program prepares for this occupation"),
            ("share_all_pct", "float", "percent 0-100", "of employed holders of a bachelor's or higher in this major, the share working in the Census occupation that contains this SOC, all ages"),
            ("share_recent_pct", "float", "percent 0-100", "the same share among recent graduates (aged 22-27); empty when the cell is too small"),
            ("lift", "float", "ratio", "share of the major in the occupation divided by the occupation's share of all degree holders: above 1 means the degree is over-represented there"),
            ("destination_rank", "int", "", "rank of this occupation among the major's destinations, 1 = most common"),
            ("census_code", "string", "", "2018 Census occupation code the shares are measured on"),
            ("socs_in_census_code", "int", "", "how many SOC occupations share that Census code; the share belongs to the group when above 1"),
            ("n_all", "int", "persons", "unweighted sample behind share_all_pct"),
            ("n_recent", "int", "persons", "unweighted sample behind share_recent_pct"),
        ),
        "joined from data/engine/stage/occ: acs_major_occ (ACS PUMS 2024 1-year), cip_nyfed, soc_census; crosswalk from " + crosswalk_source,
        "https://www2.census.gov/programs-surveys/acs/data/pums/2024/1-Year/ ; https://nces.ed.gov/ipeds/cipcode/", "2024", count,
        license_name="U.S. government work, public domain", fetched_at=net.now_iso(), built_by=SELF,
        coverage={"cip_codes": stats["cips"], "cip_with_measured_flows": stats["with_flows"], "cip_with_crosswalk": stats["with_crosswalk"], "soc_reached": len({r[1] for r in rows}), "rows": count, "min_share_pct": MIN_SHARE,
                  "fit": {"share_for_full_commonness_pct": SHARE_FULL, "lift_for_full_specificity": LIFT_FULL, "crosswalk_floor": LINK_FLOOR, "absent_pair": ABSENT_FIT,
                          "rows_at_0.8_or_more": sum(1 for r in rows if r[3] is not None and r[3] >= 0.8), "rows_0.5_to_0.8": sum(1 for r in rows if r[3] is not None and 0.5 <= r[3] < 0.8), "rows_under_0.5": sum(1 for r in rows if r[3] is not None and r[3] < 0.5)}},
        notes="Degree-to-position fit. A pair is listed when the crosswalk links it or when at least 1 percent of the major's degree holders work in the occupation; a pair that is absent is a rare destination. share_recent_pct is the direct answer to how commonly that degree leads to that occupation; use share_all_pct when it is empty. Flows are measured per major, so CIP codes of one major share them and differ only by in_crosswalk. Fields below the bachelor's level (most trades certificates) have crosswalk rows only. fit folds the measured columns into one index; its three constants (a 25 percent share and a lift of 8 count as full, a crosswalk link is worth at least 0.6) are choices, not measurements, and the columns it is built from are all here to weight differently.",
    )
    sys.stderr.write(f"degrees fit: {count} rows, {stats}\n")


if __name__ == "__main__":
    main()
