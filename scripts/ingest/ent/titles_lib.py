import csv
import json
import math
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import paths
from lib.norm import normalize

HERE = os.path.dirname(os.path.abspath(__file__))
BRACKETS = re.compile(r"[\(\[\{]([^\)\]\}]*)[\)\]\}]")
SPLIT = re.compile(r"\s+[-–—|/@]\s+|\s+[-–—|]|[-–—|]\s+|[:;,]\s+")
LEVELS = ["intern", "entry", "mid", "senior", "lead", "executive"]
DEFAULT_PARAMS = {
    "gram_length_weight": {"1": 1.0, "2": 2.5, "3": 4.0},
    "head_multiplier": 1.5,
    "gram_reliability_k": 2.0,
    "purity_power": 2.0,
    "prior_mix": 0.02,
    "sharpness": 3.0,
    "exact_reliability_k": 8.0,
    "exact_purity_power": 0.5,
    "qualifier_min_n": 20.0,
    "qualifier_min_p": 0.6,
    "suffix_min_n": 10.0,
    "suffix_reliability": 0.8,
    "suffix_single_token_min_p": 0.8,
    "management_boost": 1.5,
    "management_penalty": 0.7,
    "field_min_ratio": 2.0,
    "family_boost": 0.0,
    "compound_reliability": 0.8,
    "spell_min_length": 5.0,
    "spell_max_length": 16.0,
    "spell_min_n": 25.0,
    "spell_rare_n": 8.0,
    "spell_ratio": 40.0,
    "spell_fixed_weight": 1000.0,
    "spell_budget": 2.0,
}
LETTERS = "abcdefghijklmnopqrstuvwxyz"
LEVEL_ONLY_RULES = {"intern"}
MANAGEMENT_RULES = {"manager", "chief", "vice_president", "top", "avp"}
SUPERVISOR_RULES = {"supervisor", "staff_above_senior", "principal_school", "chief_working", "partner_alone", "mts"}


def load_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


class TitleSpec:
    def __init__(self, spec=None, rules=None, plurals=None):
        self.spec = spec or load_json(os.path.join(HERE, "config", "title_spec.json"))
        self.rules_doc = rules or load_json(os.path.join(HERE, "config", "seniority_rules.json"))
        self.plurals = plurals if plurals is not None else self.spec.get("plurals", {})
        self.abbreviations = {k: list(v) for k, v in self.spec["abbreviations"].items()}
        self.sequences = {}
        for source, target in self.spec["sequences"]:
            self.sequences.setdefault(source[0], []).append((tuple(source), list(target)))
        for options in self.sequences.values():
            options.sort(key=lambda option: -len(option[0]))
        self.admin = self.spec["admin_rule"]
        self.as_last = {k: list(v) for k, v in self.spec.get("as_last", {}).items()}
        self.of_head_last = set(self.spec.get("of_head_last", []))
        self.generic_heads = {tuple(h.split()) for h in self.spec["generic_heads"]}
        self.of_heads = sorted((tuple(h.split()) for h in self.spec["of_heads"]), key=lambda h: -len(h))
        self.noise = sorted((tuple(p.split()) for p in self.rules_doc["noise"]["phrases"]), key=lambda p: -len(p))
        self.rules = []
        self.first = {}
        for index, rule in enumerate(self.rules_doc["rules"]):
            compiled = {
                "id": rule["id"], "level": rule["level"], "where": rule.get("where", "any"), "strip": bool(rule.get("strip")),
                "strip_tokens": set(rule["strip_tokens"]) if rule.get("strip_tokens") else None,
            }
            self.rules.append(compiled)
            for phrase in rule["phrases"]:
                tokens = tuple(phrase.split())
                self.first.setdefault(tokens[0], []).append((tokens, index, False))
            for phrase in rule.get("unless", []):
                tokens = tuple(phrase.split())
                self.first.setdefault(tokens[0], []).append((tokens, index, True))
        self.default_level = self.rules_doc["default_level"]
        self.field_heads = dict(self.spec.get("field_heads", {}))
        patterns = self.spec.get("patterns", {})
        self.brackets = re.compile(patterns["brackets"]) if patterns.get("brackets") else BRACKETS
        self.split = re.compile(patterns["split"]) if patterns.get("split") else SPLIT
        self._cache = {}

    def vocabulary(self):
        words = set()
        for key, value in self.abbreviations.items():
            words.add(key)
            words.update(value)
        for key, value in self.as_last.items():
            words.add(key)
            words.update(value)
        for source, options in self.sequences.items():
            for option, target in options:
                words.update(option)
                words.update(target)
        words.add(self.admin["token"])
        words.update(self.admin["as_last"])
        words.update(self.admin["otherwise"])
        for phrase in self.noise:
            words.update(phrase)
        for rule in self.rules_doc["rules"]:
            for phrase in rule["phrases"] + rule.get("unless", []):
                words.update(phrase.split())
        for head in self.generic_heads:
            words.update(head)
        for head in self.of_heads:
            words.update(head)
        words.update(self.of_head_last)
        for key, value in self.field_heads.items():
            words.add(key)
            words.add(value)
        for key, value in self.plurals.items():
            words.add(key)
            words.add(value)
        return words

    def tokens(self, text, speller=None):
        raw = normalize(text).split()
        staged = []
        position = 0
        while position < len(raw):
            token = raw[position]
            replaced = False
            for source, target in self.sequences.get(token, ()):
                if tuple(raw[position:position + len(source)]) == source:
                    staged.extend(target)
                    position += len(source)
                    replaced = True
                    break
            if not replaced:
                staged.append(token)
                position += 1
        out = []
        last = len(staged) - 1
        for index, token in enumerate(staged):
            if token in self.abbreviations:
                out.extend(self.abbreviations[token])
            elif token == self.admin["token"]:
                out.extend(self.admin["as_last"] if index == last else self.admin["otherwise"])
            elif index == last and token in self.as_last:
                out.extend(self.as_last[token])
            elif token.isdigit() and len(token) >= 3:
                continue
            else:
                if speller is not None:
                    token = speller(token)
                out.append(self.plurals.get(token, token))
        return out

    def remove_noise(self, tokens, keep_one=True):
        if not tokens:
            return tokens
        keep = [True] * len(tokens)
        for phrase in self.noise:
            width = len(phrase)
            for start in range(0, len(tokens) - width + 1):
                if tuple(tokens[start:start + width]) == phrase and all(keep[start:start + width]):
                    for offset in range(width):
                        keep[start + offset] = False
        out = [t for t, k in zip(tokens, keep) if k]
        return out if out or not keep_one else tokens

    def seniority(self, tokens):
        count = len(tokens)
        hits = {}
        blocked = set()
        for start, token in enumerate(tokens):
            for phrase, index, is_unless in self.first.get(token, ()):
                width = len(phrase)
                if start + width > count or tuple(tokens[start:start + width]) != phrase:
                    continue
                if is_unless:
                    blocked.add(index)
                    continue
                where = self.rules[index]["where"]
                if where == "start" and start != 0:
                    continue
                if where == "end" and start + width != count:
                    continue
                if where == "whole" and not (start == 0 and width == count):
                    continue
                hits.setdefault(index, []).append((start, start + width))
        level = None
        rule_id = ""
        strip = [False] * count
        for index in sorted(hits):
            if index in blocked:
                continue
            rule = self.rules[index]
            if level is None:
                level = rule["level"]
                rule_id = rule["id"]
            if rule["strip"]:
                for start, end in hits[index]:
                    for position in range(start, end):
                        if rule["strip_tokens"] is None or tokens[position] in rule["strip_tokens"]:
                            strip[position] = True
        core = [t for t, s in zip(tokens, strip) if not s]
        emptied = not core
        if emptied:
            core = list(tokens)
        return (level or self.default_level), level is not None, rule_id, core, emptied

    def parse(self, raw, speller=None):
        cache_key = raw if speller is None else ("spelled", raw)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached
        text = str(raw or "").lower()
        qualifiers = [m.group(1) for m in self.brackets.finditer(text)]
        text = self.brackets.sub(" ", text)
        parts = [p for p in self.split.split(text) if p and p.strip()]
        main = parts[0] if parts else text
        qualifiers = parts[1:] + qualifiers
        tokens = self.remove_noise(self.tokens(main, speller))
        level, explicit, rule_id, core, emptied = self.seniority(tokens)
        joined = core
        if "/" in main:
            joined = self.seniority(self.remove_noise(self.tokens(main.replace("/", " & "), speller)))[3]
        segments = []
        if "and" in joined:
            current = []
            for token in joined:
                if token == "and":
                    if current:
                        segments.append(current)
                    current = []
                else:
                    current.append(token)
            if current:
                segments.append(current)
            if len(segments) < 2:
                segments = []
        qualifier_tokens = []
        for part in qualifiers:
            part_tokens = self.remove_noise(self.tokens(part, speller), keep_one=False)
            if not part_tokens:
                continue
            part_level, part_explicit, part_rule, part_core, part_emptied = self.seniority(part_tokens)
            if part_explicit and not explicit:
                level, explicit, rule_id = part_level, True, part_rule
            if not part_emptied and part_core:
                qualifier_tokens.append(part_core)
        cores = []
        if tuple(core) in self.generic_heads and qualifier_tokens:
            cores.append(qualifier_tokens[0] + core)
        cores.append(core)
        for candidate in list(cores):
            if "of" in candidate:
                moved = False
                for head in self.of_heads:
                    width = len(head)
                    if tuple(candidate[:width]) == head and len(candidate) > width + 1 and candidate[width] == "of":
                        rest = [t for t in candidate[width + 1:] if t != "the"]
                        if rest:
                            cores.insert(0, rest + list(head))
                        moved = True
                        break
                if not moved:
                    width = candidate.index("of")
                    if 1 <= width <= 4 and len(candidate) > width + 1 and candidate[width - 1] in self.of_head_last:
                        rest = [t for t in candidate[width + 1:] if t != "the"]
                        if rest:
                            cores.insert(0, rest + candidate[:width])
        seen = set()
        unique = []
        for candidate in cores:
            key = " ".join(candidate)
            if key and key not in seen:
                seen.add(key)
                unique.append(candidate)
        result = {
            "norm": normalize(raw),
            "tokens": tokens,
            "level": level,
            "explicit": explicit,
            "rule": rule_id,
            "cores": unique,
            "core": " ".join(unique[0]) if unique else "",
            "qualifiers": [t for part in qualifier_tokens for t in part],
            "qualifier_cores": [part for part in qualifier_tokens if " ".join(part) not in seen],
            "emptied": emptied,
            "segments": segments,
        }
        if len(self._cache) > 150000:
            self._cache.clear()
        self._cache[cache_key] = result
        return result


def grams_of(tokens):
    out = []
    count = len(tokens)
    for width in (1, 2, 3):
        for start in range(0, count - width + 1):
            gram = " ".join(tokens[start:start + width])
            out.append((gram, width, False))
            if start + width == count:
                out.append(("$ " + gram, width, True))
    return out


class Resolver:
    def __init__(self, spec, exact, grams, params=None, soc_titles=None, calibration=None, family_socs=None, prior=None, caps=None):
        self.spec = spec
        self.exact = exact
        self.grams = grams
        self.params = dict(DEFAULT_PARAMS)
        if params:
            self.params.update(params)
        self.soc_titles = soc_titles or {}
        self.calibration = calibration or {}
        self.family_socs = family_socs or {}
        self.prior = prior or {}
        self.caps = {cap["method"]: (float(cap["n_eff_below"]), float(cap["cap"])) for cap in caps or []}
        self.fixed_words = spec.vocabulary()
        self.spell_left = 0
        self.spelling = True

    def word_weight(self, word):
        if word in self.fixed_words:
            return self.params["spell_fixed_weight"]
        entry = self.grams.get(word)
        return struct.unpack("f", struct.pack("f", entry[0]))[0] if entry else 0.0

    def respell(self, token):
        params = self.params
        size = len(token)
        if size < params["spell_min_length"] or size > params["spell_max_length"] or self.spell_left <= 0:
            return token
        if not token.isascii() or not token.isalpha() or token in self.fixed_words:
            return token
        own = self.word_weight(token)
        if own >= params["spell_rare_n"]:
            return token
        self.spell_left -= 1
        floor = max(params["spell_min_n"], params["spell_ratio"] * own)
        best = None
        best_weight = 0.0
        for position in range(size + 1):
            head, tail = token[:position], token[position:]
            options = [head + letter + tail for letter in LETTERS]
            if tail:
                options.append(head + tail[1:])
                options.extend(head + letter + tail[1:] for letter in LETTERS if letter != tail[0])
            if len(tail) > 1 and tail[0] != tail[1]:
                options.append(head + tail[1] + tail[0] + tail[2:])
            for option in options:
                weight = self.word_weight(option)
                if weight >= floor and (weight > best_weight or (weight == best_weight and option < best)):
                    best, best_weight = option, weight
        return best if best is not None else token

    def gram_distribution(self, tokens):
        params = self.params
        found = []
        strength = 0.0
        for gram, width, head in grams_of(tokens):
            entry = self.grams.get(gram)
            if not entry:
                continue
            total, distribution = entry
            weight = params["gram_length_weight"][str(width)] * (params["head_multiplier"] if head else 1.0)
            weight *= total / (total + params["gram_reliability_k"]) * (distribution[0][1] ** params["purity_power"])
            strength += weight
            found.append((weight, dict(distribution)))
        if not found or strength <= 0:
            return {}, 0.0
        candidates = set()
        for _, distribution in found:
            candidates.update(distribution)
        mix = params["prior_mix"]
        logs = {}
        for code in candidates:
            base = mix * self.prior.get(code, 1e-6) + 1e-9
            total = 0.0
            for weight, distribution in found:
                total += weight * math.log(distribution.get(code, 0.0) * (1 - mix) + base)
            logs[code] = total
        top = max(logs.values())
        scale = params["sharpness"] / strength
        scores = {code: math.exp((value - top) * scale) for code, value in logs.items()}
        total = sum(scores.values())
        return {code: value / total for code, value in scores.items()}, strength

    def lookup_form(self, core):
        heads = self.spec.field_heads
        if not core or core[-1] not in heads:
            return core
        variant = core[:-1] + [heads[core[-1]]]
        bare = self.exact.get(" ".join(core))
        if bare is None:
            return variant
        other = self.exact.get(" ".join(variant))
        if other and other[0] >= self.params["field_min_ratio"] * bare[0]:
            return variant
        return core

    def resolve(self, raw, family=None):
        self.spell_left = int(self.params["spell_budget"]) if self.spelling else 0
        parsed = dict(self.spec.parse(raw, self.respell if self.spelling else None))
        if parsed["emptied"] and (parsed["qualifier_cores"] or parsed["rule"] in LEVEL_ONLY_RULES):
            parsed["cores"] = [list(core) for core in parsed["qualifier_cores"]]
            parsed["qualifier_cores"] = []
        parsed["cores"] = [self.lookup_form(list(core)) for core in parsed["cores"]]
        parsed["core"] = " ".join(parsed["cores"][0]) if parsed["cores"] else ""
        params = self.params
        result = {
            "input": raw, "norm": parsed["norm"], "core": parsed["core"], "level": parsed["level"], "level_explicit": parsed["explicit"], "level_rule": parsed["rule"],
            "soc": "", "soc_title": "", "p": 0.0, "confidence": 0.0, "method": "none", "alt_soc": "", "alt_p": 0.0, "n_eff": 0.0, "candidates": [], "matched": "",
        }
        if not parsed["cores"]:
            return result
        exact_hit = None
        for core in parsed["cores"]:
            entry = self.exact.get(" ".join(core))
            if entry and (exact_hit is None or entry[0] > exact_hit[1][0]):
                exact_hit = (" ".join(core), entry)
        if exact_hit is None and parsed["qualifier_cores"]:
            for core in parsed["qualifier_cores"]:
                entry = self.exact.get(" ".join(core))
                if entry and entry[0] >= params["qualifier_min_n"] and entry[1][0][1] >= params["qualifier_min_p"] and (exact_hit is None or entry[0] > exact_hit[1][0]):
                    exact_hit = (" ".join(core), entry)
        gram_dist, strength = self.gram_distribution(parsed["cores"][0])
        scale = 1.0
        if exact_hit is None and len(parsed["segments"]) > 1:
            first, final = parsed["segments"][0], parsed["segments"][-1]
            options = []
            if len(first) <= 2 and len(final) >= 2:
                options.append(first + [final[-1]])
            options.append(first)
            for option in options:
                option = self.lookup_form(list(option))
                entry = self.exact.get(" ".join(option))
                if not entry or entry[0] < params["suffix_min_n"]:
                    continue
                if len(option) == 1 and entry[1][0][1] < params["suffix_single_token_min_p"]:
                    continue
                exact_hit = (" ".join(option), entry)
                scale = params["compound_reliability"]
                result["method"] = "suffix"
                break
        if exact_hit is None:
            tokens = parsed["cores"][0]
            for start in range(1, len(tokens)):
                entry = self.exact.get(" ".join(tokens[start:]))
                if not entry or entry[0] < params["suffix_min_n"]:
                    continue
                if len(tokens) - start == 1 and entry[1][0][1] < params["suffix_single_token_min_p"]:
                    continue
                exact_hit = (" ".join(tokens[start:]), entry)
                scale = params["suffix_reliability"]
                result["method"] = "suffix"
                break
        if exact_hit:
            core, (n_eff, distribution) = exact_hit
            reliability = n_eff / (n_eff + params["exact_reliability_k"]) * (distribution[0][1] ** params["exact_purity_power"]) * scale
            if not gram_dist:
                reliability = 1.0
            final = {code: reliability * probability for code, probability in distribution}
            for code, probability in gram_dist.items():
                final[code] = final.get(code, 0.0) + (1 - reliability) * probability
            if result["method"] != "suffix":
                result["method"] = "exact"
                result["core"] = core
            result["n_eff"] = n_eff
            result["matched"] = core
        elif gram_dist:
            final = gram_dist
            result["method"] = "grams"
            result["n_eff"] = strength
        else:
            return result
        factor = params["management_boost"] if parsed["rule"] in MANAGEMENT_RULES else 1.0 if parsed["rule"] in SUPERVISOR_RULES else params["management_penalty"]
        if factor != 1.0:
            final = {code: value * factor if code.startswith("11-") else value for code, value in final.items()}
        if family and params["family_boost"] > 0 and family in self.family_socs:
            prefixes = self.family_socs[family]
            final = {code: value * (1 + params["family_boost"]) if code.startswith(prefixes) else value for code, value in final.items()}
        ranked = sorted(final.items(), key=lambda item: (-item[1], item[0]))
        mass = sum(v for _, v in ranked) or 1.0
        ranked = [(code, value / mass) for code, value in ranked]
        result["soc"] = ranked[0][0]
        result["p"] = ranked[0][1]
        result["soc_title"] = self.soc_titles.get(ranked[0][0], "")
        if len(ranked) > 1:
            result["alt_soc"] = ranked[1][0]
            result["alt_p"] = ranked[1][1]
        result["candidates"] = ranked[:5]
        result["confidence"] = self.calibrated(result["method"], result["p"], result["n_eff"])
        return result

    def calibrated(self, method, probability, n_eff=None):
        table = self.calibration.get(method)
        if not table:
            return round(probability, 4)
        value = table[-1][1]
        for upper, level in table:
            if probability <= upper:
                value = level
                break
        cap = self.caps.get(method)
        if cap and n_eff is not None and n_eff < cap[0]:
            value = min(value, cap[1])
        return value


def stage_file(*parts):
    return os.path.join(paths.STAGE, *parts)


def load_staged():
    spec_doc = load_json(stage_file("titles", "resolver_spec.json"))
    rules = load_json(stage_file("titles", "seniority_rules.json"))
    spec = TitleSpec(spec_doc["title_spec"], rules, spec_doc["title_spec"].get("plurals", {}))
    exact = {}
    with open(stage_file("titles", "resolver_exact.csv"), "r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            distribution = []
            for index in (1, 2, 3, 4, 5):
                if row.get(f"soc{index}"):
                    distribution.append((row[f"soc{index}"], float(row[f"p{index}"])))
            exact[row["core"]] = (float(row["n_eff"]), distribution)
    grams = {}
    with open(stage_file("titles", "resolver_grams.csv"), "r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            distribution = []
            for index in (1, 2, 3, 4, 5):
                if row.get(f"soc{index}"):
                    distribution.append((row[f"soc{index}"], float(row[f"p{index}"])))
            grams[row["gram"]] = (float(row["n_eff"]), distribution)
    return Resolver(spec, exact, grams, spec_doc.get("params"), spec_doc.get("soc_titles"), spec_doc.get("calibration"), {k: tuple(v) for k, v in spec_doc.get("family_socs", {}).items()}, spec_doc.get("prior"), spec_doc.get("confidence_caps"))
