#!/usr/bin/env python3
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import titles_lib
from lib import net, paths, site, soc, stage
from lib.norm import normalize

HERE = os.path.dirname(os.path.abspath(__file__))
SELF = "scripts/ingest/ent/roles_map.py"
OVERRIDE_CONFIDENCE = 0.97
HEADS_CONFIDENCE = 0.7
HEADS_BELOW = 0.7
GUARD_BELOW = 0.6
GUARD_MIN_SHARE = 0.1
GUARD_CONFIDENCE = 0.5
HAND_METHODS = ("override", "override of core title", "override of head title", "family rule")


def note(message):
    sys.stderr.write(message + "\n")


def load_overrides():
    path = os.path.join(HERE, "config", "role_overrides.json")
    if not os.path.exists(path):
        return {}, []
    with open(path, "r", encoding="utf-8") as handle:
        document = json.load(handle)
    return {normalize(key): dict(value, title=key) for key, value in document.get("roles", {}).items()}, document.get("family_rules", [])


def family_rule(rules, family, code, confidence, tokens):
    for rule in rules:
        if rule.get("family") != family:
            continue
        if rule.get("when_soc_in") and code not in rule["when_soc_in"]:
            continue
        if rule.get("max_confidence") is not None and confidence >= rule["max_confidence"]:
            continue
        if rule.get("when_title_has") and not any(t in tokens for t in rule["when_title_has"]):
            continue
        if any(t in tokens for t in rule.get("unless_title_has", [])):
            continue
        return rule
    return None


def exact_details():
    out = {}
    with open(os.path.join(paths.STAGE, "titles", "resolver_exact.csv"), "r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            out[row["core"]] = (int(row["lca_filings"] or 0), int(row["perm_filings"] or 0), row["sources"])
    return out


def group_shares(candidates, code):
    minor = soc.minor(code)
    major = code[:2]
    return sum(p for c, p in candidates if soc.minor(c) == minor), sum(p for c, p in candidates if c[:2] == major)


def describe(result, details):
    parts = []
    if result["method"] == "exact":
        lca, perm, sources = details.get(result["core"], (0, 0, ""))
        parts.append(f"title '{result['core']}' on record")
        if lca or perm:
            parts.append(f"{lca:,d} LCA and {perm:,d} PERM filings")
        lists = [s for s in sources.split("+") if s not in ("lca", "perm")]
        if lists:
            names = {"onet": "O*NET job titles", "reported": "O*NET reported titles", "direct": "BLS direct match titles", "census": "Census occupation index", "soc_title": "SOC or O*NET occupation title", "curated": "the hand-checked typed title list"}
            parts.append("listed in " + ", ".join(names[s] for s in lists))
    elif result["method"] == "suffix":
        parts.append(f"no record of '{result['core']}'; its head '{result.get('matched', '')}' is on record")
    elif result["method"] == "grams":
        parts.append(f"no record of '{result['core']}'; resolved from its words")
    shares = ", ".join(f"{code} {share * 100:.0f}%" for code, share in result["candidates"][:3])
    if shares:
        parts.append("evidence split: " + shares)
    return "; ".join(parts)


def ends_with(tokens, tail):
    return len(tokens) > len(tail) and tokens[-len(tail):] == tail


def main():
    resolver = titles_lib.load_staged()
    spec_doc = titles_lib.load_json(os.path.join(paths.STAGE, "titles", "resolver_spec.json"))
    resolver.params["family_boost"] = spec_doc.get("family_boost", 1.0)
    favored = {family: tuple(codes) for family, codes in spec_doc.get("family_socs", {}).items()}
    accepted = {family: tuple(codes) for family, codes in spec_doc.get("family_accepted", {}).items()}
    overrides, family_rules = load_overrides()
    details = exact_details()
    titles = soc.detailed()
    roles = site.roles()
    by_role = {role["norm"]: role for role in roles}
    for key, entry in overrides.items():
        if entry.get("soc") and entry["soc"] not in titles:
            raise SystemExit(f"override for {entry['title']} names an unknown SOC code {entry['soc']}")
    for rule in family_rules:
        if rule["soc"] not in titles:
            raise SystemExit(f"family rule for {rule.get('family')} names an unknown SOC code {rule['soc']}")
    unused = sorted(entry["title"] for key, entry in overrides.items() if key not in by_role)
    parsed = {role["norm"]: resolver.spec.parse(role["name"]) for role in roles}
    by_core = {}
    heads = []
    for key, entry in overrides.items():
        if key not in by_role or not entry.get("soc"):
            continue
        family = by_role[key]["group"]
        core = parsed[key]["core"]
        if core:
            by_core.setdefault((family, core), (key, entry))
            if entry.get("heads"):
                heads.append((family, core.split(), key, entry))
    heads.sort(key=lambda h: -len(h[1]))

    rows = []
    by_norm = {}
    stats = {}
    for role in roles:
        family = role["group"]
        result = resolver.resolve(role["name"], family=family)
        method = result["method"]
        code, confidence, level, explicit = result["soc"], result["confidence"], result["level"], result["level_explicit"]
        own = parsed[role["norm"]]
        note_text = ""
        chosen = None
        how = ""
        if role["norm"] in overrides:
            chosen, how = overrides[role["norm"]], "override"
        elif own["core"] and (family, own["core"]) in by_core:
            source, chosen = by_core[(family, own["core"])]
            how = "override of core title"
        elif result["core"] and (family, result["core"]) in by_core:
            source, chosen = by_core[(family, result["core"])]
            how = "override of core title"
        elif confidence < HEADS_BELOW:
            tokens = own["core"].split() if own["core"] else []
            for head_family, tail, source, entry in heads:
                if head_family == family and ends_with(tokens, tail):
                    chosen, how = entry, "override of head title"
                    break
        if chosen and chosen.get("soc"):
            wanted = float(chosen.get("confidence", OVERRIDE_CONFIDENCE))
            if how == "override of head title":
                wanted = min(wanted, HEADS_CONFIDENCE)
            if chosen["soc"] != code:
                code, confidence = chosen["soc"], wanted
            else:
                confidence = max(confidence, wanted)
            method = how
            note_text = chosen.get("note", "")
            if how != "override":
                note_text = f"follows '{chosen['title']}'" + ("; " + note_text if note_text else "")
        if chosen and chosen.get("seniority"):
            if how == "override" or not explicit:
                level, explicit = chosen["seniority"], True
        if not chosen:
            if code and family in favored and confidence < GUARD_BELOW and not code.startswith(favored[family] + accepted.get(family, ())):
                inside = [(c, p) for c, p in result["candidates"] if c.startswith(favored[family])]
                if inside and inside[0][1] >= GUARD_MIN_SHARE:
                    note_text = f"the best supported occupation, {code} {titles.get(code, '')}, is unusual for the {family} family and weakly supported; the family's best supported occupation is used"
                    code, confidence, method = inside[0][0], GUARD_CONFIDENCE, "family guard"
            rule = family_rule(family_rules, family, code, confidence, set(normalize(role["name"]).split())) if code else None
            if rule:
                code, confidence, method = rule["soc"], float(rule["confidence"]), "family rule"
                note_text = rule.get("note", "")
        fit = bool(code) and (family not in favored or code.startswith(favored[family] + accepted.get(family, ())) or method in HAND_METHODS)
        stats[method] = stats.get(method, 0) + 1
        hand = method in HAND_METHODS or method == "family guard"
        minor_p, major_p = group_shares(result["candidates"], code) if code and not hand else (1.0 if code else 0.0, 1.0 if code else 0.0)
        alt = next(((c, p) for c, p in result["candidates"] if c != code), ("", 0.0))
        lca, perm, sources = details.get(result["core"], (0, 0, ""))
        row = {
            "norm": role["norm"], "kind": "title", "title": role["name"], "family": family, "weight": role["weight"], "parent_norm": role["norm"],
            "soc": code, "soc_title": titles.get(code, ""), "seniority": level, "seniority_explicit": explicit, "confidence": confidence, "method": method,
            "p": round(result["p"], 4) if not hand else None, "alt_soc": alt[0], "alt_soc_title": titles.get(alt[0], ""), "alt_p": round(alt[1], 4) if alt[0] else None,
            "minor_group": soc.minor(code) if code else "", "minor_p": round(minor_p, 4), "major_p": round(major_p, 4), "family_fit": fit,
            "core": result["core"], "n_eff": round(result["n_eff"], 1), "lca_filings": lca, "perm_filings": perm, "sources": sources,
            "evidence": (note_text + "; " if note_text else "") + describe(result, details), "ambiguous": False,
        }
        rows.append(row)
        by_norm[role["norm"]] = row
    alias_owners = {}
    for role in roles:
        for alias in role["aliases"]:
            key = normalize(alias)
            if key and key not in by_norm:
                alias_owners.setdefault(key, []).append((role, alias))
    for key, owners in sorted(alias_owners.items()):
        owners.sort(key=lambda o: (-o[0]["weight"], o[0]["name"]))
        for role, alias in owners:
            parent = by_norm[role["norm"]]
            alias_parsed = resolver.spec.parse(alias)
            own = resolver.resolve(alias, family=role["group"])
            level, explicit = (alias_parsed["level"], True) if alias_parsed["explicit"] else (parent["seniority"], parent["seniority_explicit"])
            differs = bool(own["soc"]) and own["soc"] != parent["soc"]
            rows.append({
                "norm": key, "kind": "alias", "title": alias, "family": role["group"], "weight": role["weight"], "parent_norm": role["norm"],
                "soc": parent["soc"], "soc_title": parent["soc_title"], "seniority": level, "seniority_explicit": explicit, "confidence": parent["confidence"], "method": "alias of " + parent["method"],
                "p": parent["p"], "alt_soc": own["soc"] if differs else "", "alt_soc_title": titles.get(own["soc"], "") if differs else "", "alt_p": round(own["p"], 4) if differs else None,
                "minor_group": parent["minor_group"], "minor_p": parent["minor_p"], "major_p": parent["major_p"], "family_fit": parent["family_fit"],
                "core": own["core"], "n_eff": round(own["n_eff"], 1), "lca_filings": None, "perm_filings": None, "sources": "",
                "evidence": f"alias of '{role['name']}' in the role index" + (f"; resolved on its own it reads {own['soc']} ({own['p'] * 100:.0f}%)" if differs else ""),
                "ambiguous": len(owners) > 1,
            })
    header = ["norm", "kind", "title", "family", "weight", "parent_norm", "soc", "soc_title", "seniority", "seniority_explicit", "confidence", "method", "p", "alt_soc", "alt_soc_title", "alt_p", "minor_group", "minor_p", "major_p", "family_fit",
              "core", "n_eff", "lca_filings", "perm_filings", "sources", "evidence", "ambiguous"]
    count = stage.write_csv("titles/role_map.csv", header, [[row[h] for h in header] for row in rows])
    title_rows = [r for r in rows if r["kind"] == "title"]
    bands = {"0.9+": 0, "0.7-0.9": 0, "0.5-0.7": 0, "under 0.5": 0}
    for row in title_rows:
        c = row["confidence"]
        bands["0.9+" if c >= 0.9 else "0.7-0.9" if c >= 0.7 else "0.5-0.7" if c >= 0.5 else "under 0.5"] += 1
    levels = {}
    for row in title_rows:
        levels[row["seniority"]] = levels.get(row["seniority"], 0) + 1
    stage.register(
        "titles/role_map", "titles/role_map.csv", ["norm", "parent_norm"],
        stage.columns(
            ("norm", "string", "", "normalized title or alias of the site's role index (CONTRACT section 4): equals normalize(role.name) of the score request"),
            ("kind", "string", "", "title or alias"), ("title", "string", "", "display text"), ("family", "string", "", "role family of the index entry"), ("weight", "int", "1-100", "search weight of the index entry"),
            ("parent_norm", "string", "", "normalized title of the index entry; equals norm for a title"),
            ("soc", "string", "", "SOC 2018 detailed occupation of the canonical position; an alias takes its entry's occupation"), ("soc_title", "string", "", ""),
            ("seniority", "string", "", "intern, entry, mid, senior, lead or executive, read from the title by titles/seniority_rules.json, or set by hand where the title cannot say (lead covers managers and directors)"),
            ("seniority_explicit", "bool", "", "1 when a rule matched or the level was set by hand; 0 when the title did not say and mid is the default"),
            ("confidence", "float", "0-1", "for exact, suffix and grams: the measured share right at this evidence level (calibration of titles/resolver_spec.json); for an override 0.97 when the title is the occupation's own name, 0.85 a clear best fit, 0.75 a judgement call, 0.6 or 0.5 where no occupation fits well; at most 0.70 for an override that reaches the title through its head; 0.70 for a family rule; 0.50 for a family guard"),
            ("method", "string", "", "override (hand-checked), override of core title (the same title at another level is hand-checked), override of head title (the title ends with a hand-checked title and its own evidence gave a confidence under 0.7), family rule, family guard (the resolver's answer was unusual for the family and weak, the family's best supported occupation is used), exact (title on record), suffix (the head of the title is on record), grams (resolved from its words), none, or 'alias of' one of those"),
            ("p", "float", "share 0-1", "share of the evidence behind soc, after the role family prior; empty when a hand rule replaced the evidence"),
            ("alt_soc", "string", "", "the next most supported occupation; for an alias, what the alias resolves to on its own when that differs"), ("alt_soc_title", "string", "", ""), ("alt_p", "float", "share 0-1", ""),
            ("minor_group", "string", "", "SOC minor group of soc, the level to degrade to"), ("minor_p", "float", "share 0-1", "share of the evidence inside that minor group"), ("major_p", "float", "share 0-1", "share inside the major group"),
            ("family_fit", "bool", "", "1 when soc is an occupation expected for the role family (titles/resolver_spec.json family_socs and family_accepted) or was set by hand; 0 marks a mapping to treat with more caution"),
            ("core", "string", "", "core title looked up in titles/resolver_exact"), ("n_eff", "float", "evidence units", "weight of evidence behind the lookup"),
            ("lca_filings", "int", "filings", "LCA filings with that core title, FY2021-FY2026"), ("perm_filings", "int", "filings", "PERM filings with that core title"),
            ("sources", "string", "", "sources carrying the core title"), ("evidence", "string", "", "the evidence in words"),
            ("ambiguous", "bool", "", "1 for an alias that several index entries share; rows are ordered by weight within the alias"),
        ),
        "data/src/roles resolved with titles/resolver_exact, titles/resolver_grams and scripts/ingest/ent/config/role_overrides.json", "", net.now_iso()[:10], count, license_name="project file", built_by=SELF,
        coverage={"role_titles": len(title_rows), "aliases": count - len(title_rows), "titles_resolved": sum(1 for r in title_rows if r["soc"]), "confidence_bands": bands, "methods": stats, "seniority": levels,
                  "distinct_soc": len({r["soc"] for r in title_rows if r["soc"]}), "ambiguous_aliases": len({r["norm"] for r in rows if r["ambiguous"]}),
                  "family_fit": sum(1 for r in title_rows if r["family_fit"]), "overrides_not_in_index": unused},
        notes="Re-run after any change to data/src/roles. The role family is a prior, not a rule: occupations inside the family's SOC prefixes (titles/resolver_spec.json, family_socs) count three times as much as the rest. Hand-checked titles are in scripts/ingest/ent/config/role_overrides.json; titles/spotcheck holds the hand review. confidence for exact, suffix and grams is the calibration for free-typed titles, which have no family to steer them; index titles do better than it says: in the hand review, none of the 53 judged titles under 0.5 was wrong (34 right, 19 debatable). A reasonable use: score at soc from 0.3 up, say the match is approximate under 0.5, fall back to minor_group under 0.3 or when family_fit is 0.",
    )
    note(f"roles: {len(title_rows)} titles, {count - len(title_rows)} aliases; methods {stats}; confidence {bands}; outside family {sum(1 for r in title_rows if r['soc'] and not r['family_fit'])}; overrides not in the index {unused}")


if __name__ == "__main__":
    main()
