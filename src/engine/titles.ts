import { LEVELS, type Seniority } from "./schema";
import { Key, type Index } from "./store";
import { norm } from "./text";

type Rule = { id: string; level: Seniority; where: string; strip: boolean; stripTokens: Set<string> | null };
type Phrase = { tokens: string[]; rule: number; unless: boolean };

type SpecDoc = {
  params: Record<string, number | Record<string, number>>;
  title_spec: {
    generic_heads: string[];
    of_heads: string[];
    abbreviations: Record<string, string[]>;
    sequences: [string[], string[]][];
    admin_rule: { token: string; as_last: string[]; otherwise: string[] };
    as_last?: Record<string, string[]>;
    of_head_last?: string[];
    field_heads?: Record<string, string>;
    patterns?: { brackets?: string; split?: string };
    plurals?: Record<string, string>;
  };
  calibration: Record<string, [number, number][]>;
  confidence_caps?: { method: string; n_eff_below: number; cap: number }[];
  family_socs?: Record<string, string[]>;
  management_rules?: string[];
  supervisor_rules?: string[];
  level_only_rules?: string[];
};

type RulesDoc = {
  default_level: Seniority;
  rules: { id: string; level: Seniority; where?: string; strip?: boolean; strip_tokens?: string[]; phrases: string[]; unless?: string[] }[];
  noise: { phrases: string[] };
};

export type Parsed = {
  norm: string;
  tokens: string[];
  level: Seniority;
  explicit: boolean;
  rule: string;
  cores: string[][];
  core: string;
  qualifierCores: string[][];
  emptied: boolean;
  segments: string[][];
};

export type Resolved = {
  norm: string;
  core: string;
  level: Seniority;
  levelIndex: number;
  explicit: boolean;
  rule: string;
  method: "none" | "exact" | "suffix" | "grams";
  soc: number;
  p: number;
  confidence: number;
  alt: number;
  altP: number;
  nEff: number;
  matched: string;
  minorP: number;
  majorP: number;
};

export type Distributions = { index: Index; nEff: Float32Array; soc: Uint16Array; p: Float32Array };

const TOP = 5;
const NONE = 0xffff;
const EMPTY: string[] = [];
const NO_SEGMENTS: string[][] = [];
const LETTERS = "abcdefghijklmnopqrstuvwxyz";
const WORD = /^[a-z]+$/;

function same(tokens: string[], start: number, phrase: string[]): boolean {
  if (start + phrase.length > tokens.length) return false;
  for (let i = 0; i < phrase.length; i++) if (tokens[start + i] !== phrase[i]) return false;
  return true;
}

export class TitleSpec {
  private readonly plurals: Map<string, string>;
  private readonly abbreviations: Map<string, string[]>;
  private readonly sequences = new Map<string, { source: string[]; target: string[] }[]>();
  private readonly admin: { token: string; as_last: string[]; otherwise: string[] };
  private readonly asLast: Map<string, string[]>;
  private readonly ofHeadLast: Set<string>;
  private readonly source: { spec: SpecDoc["title_spec"]; rules: RulesDoc };
  speller: ((token: string) => string) | null = null;
  private readonly genericHeads: Set<string>;
  private readonly ofHeads: string[][];
  private readonly noise: string[][];
  private readonly rules: Rule[] = [];
  private readonly first = new Map<string, Phrase[]>();
  private readonly defaultLevel: Seniority;
  readonly fieldHeads: Map<string, string>;
  private readonly brackets: RegExp;
  private readonly split: RegExp;

  constructor(spec: SpecDoc["title_spec"], rules: RulesDoc) {
    this.plurals = new Map(Object.entries(spec.plurals ?? {}));
    this.abbreviations = new Map(Object.entries(spec.abbreviations));
    for (const [source, target] of spec.sequences) {
      const list = this.sequences.get(source[0]) ?? [];
      list.push({ source, target });
      this.sequences.set(source[0], list);
    }
    for (const list of this.sequences.values()) list.sort((a, b) => b.source.length - a.source.length);
    this.admin = spec.admin_rule;
    this.asLast = new Map(Object.entries(spec.as_last ?? {}));
    this.ofHeadLast = new Set(spec.of_head_last ?? []);
    this.source = { spec, rules };
    this.genericHeads = new Set(spec.generic_heads);
    this.ofHeads = spec.of_heads.map((h) => h.split(" ")).sort((a, b) => b.length - a.length);
    this.noise = rules.noise.phrases.map((p) => p.split(" ")).sort((a, b) => b.length - a.length);
    rules.rules.forEach((rule, index) => {
      this.rules.push({ id: rule.id, level: rule.level, where: rule.where ?? "any", strip: !!rule.strip, stripTokens: rule.strip_tokens?.length ? new Set(rule.strip_tokens) : null });
      const add = (phrase: string, unless: boolean): void => {
        const tokens = phrase.split(" ");
        const list = this.first.get(tokens[0]) ?? [];
        list.push({ tokens, rule: index, unless });
        this.first.set(tokens[0], list);
      };
      for (const p of rule.phrases) add(p, false);
      for (const p of rule.unless ?? []) add(p, true);
    });
    this.defaultLevel = rules.default_level;
    this.fieldHeads = new Map(Object.entries(spec.field_heads ?? {}));
    this.brackets = new RegExp(spec.patterns?.brackets ?? "[\\(\\[\\{]([^\\)\\]\\}]*)[\\)\\]\\}]", "g");
    this.split = new RegExp(spec.patterns?.split ?? "\\s+[-–—|/@]\\s+|\\s+[-–—|]|[-–—|]\\s+|[:;,]\\s+");
  }

  vocabulary(): Set<string> {
    const words = new Set<string>();
    const all = (list: readonly string[]): void => {
      for (const w of list) words.add(w);
    };
    const { spec, rules } = this.source;
    for (const [k, v] of Object.entries(spec.abbreviations)) {
      words.add(k);
      all(v);
    }
    for (const [k, v] of this.asLast) {
      words.add(k);
      all(v);
    }
    for (const [source, target] of spec.sequences) {
      all(source);
      all(target);
    }
    words.add(this.admin.token);
    all(this.admin.as_last);
    all(this.admin.otherwise);
    for (const phrase of rules.noise.phrases) all(phrase.split(" "));
    for (const rule of rules.rules) {
      for (const phrase of rule.phrases) all(phrase.split(" "));
      for (const phrase of rule.unless ?? []) all(phrase.split(" "));
    }
    for (const head of spec.generic_heads) all(head.split(" "));
    for (const head of spec.of_heads) all(head.split(" "));
    all(spec.of_head_last ?? []);
    for (const [k, v] of this.fieldHeads) {
      words.add(k);
      words.add(v);
    }
    for (const [k, v] of this.plurals) {
      words.add(k);
      words.add(v);
    }
    return words;
  }

  tokens(text: string, spell = false): string[] {
    const n = norm(text);
    if (!n) return [];
    const raw = n.split(" ");
    const staged: string[] = [];
    let position = 0;
    while (position < raw.length) {
      const token = raw[position];
      const options = this.sequences.get(token);
      let replaced = false;
      if (options) {
        for (const o of options) {
          if (same(raw, position, o.source)) {
            for (const t of o.target) staged.push(t);
            position += o.source.length;
            replaced = true;
            break;
          }
        }
      }
      if (!replaced) {
        staged.push(token);
        position++;
      }
    }
    const out: string[] = [];
    const last = staged.length - 1;
    for (let index = 0; index <= last; index++) {
      const token = staged[index];
      const expansion = this.abbreviations.get(token);
      if (expansion) for (const t of expansion) out.push(t);
      else if (token === this.admin.token) for (const t of index === last ? this.admin.as_last : this.admin.otherwise) out.push(t);
      else if (index === last && this.asLast.has(token)) for (const t of this.asLast.get(token) as string[]) out.push(t);
      else if (token.length >= 3 && /^\p{Nd}+$/u.test(token)) continue;
      else {
        const fixed = spell && this.speller ? this.speller(token) : token;
        out.push(this.plurals.get(fixed) ?? fixed);
      }
    }
    return out;
  }

  private removeNoise(tokens: string[], keepOne: boolean): string[] {
    if (!tokens.length) return tokens;
    let keep: boolean[] | null = null;
    for (const phrase of this.noise) {
      const width = phrase.length;
      for (let start = 0; start + width <= tokens.length; start++) {
        if (tokens[start] !== phrase[0] || !same(tokens, start, phrase)) continue;
        if (!keep) keep = new Array<boolean>(tokens.length).fill(true);
        let free = true;
        for (let o = 0; o < width; o++) if (!keep[start + o]) free = false;
        if (free) for (let o = 0; o < width; o++) keep[start + o] = false;
      }
    }
    if (!keep) return tokens;
    const out = tokens.filter((_, i) => (keep as boolean[])[i]);
    return out.length || !keepOne ? out : tokens;
  }

  private seniority(tokens: string[]): { level: Seniority; explicit: boolean; rule: string; core: string[]; emptied: boolean } {
    const count = tokens.length;
    let hits: Map<number, [number, number][]> | null = null;
    let blocked: Set<number> | null = null;
    for (let start = 0; start < count; start++) {
      const options = this.first.get(tokens[start]);
      if (!options) continue;
      for (const o of options) {
        const width = o.tokens.length;
        if (!same(tokens, start, o.tokens)) continue;
        if (o.unless) {
          (blocked ??= new Set()).add(o.rule);
          continue;
        }
        const where = this.rules[o.rule].where;
        if (where === "start" && start !== 0) continue;
        if (where === "end" && start + width !== count) continue;
        if (where === "whole" && !(start === 0 && width === count)) continue;
        hits ??= new Map();
        const list = hits.get(o.rule);
        if (list) list.push([start, start + width]);
        else hits.set(o.rule, [[start, start + width]]);
      }
    }
    if (!hits) return { level: this.defaultLevel, explicit: false, rule: "", core: tokens, emptied: tokens.length === 0 };
    let level: Seniority | null = null;
    let ruleId = "";
    const strip = new Array<boolean>(count).fill(false);
    for (const index of [...hits.keys()].sort((a, b) => a - b)) {
      if (blocked?.has(index)) continue;
      const rule = this.rules[index];
      if (level === null) {
        level = rule.level;
        ruleId = rule.id;
      }
      if (!rule.strip) continue;
      for (const [start, end] of hits.get(index) as [number, number][]) {
        for (let position = start; position < end; position++) if (rule.stripTokens === null || rule.stripTokens.has(tokens[position])) strip[position] = true;
      }
    }
    let core = tokens.filter((_, i) => !strip[i]);
    const emptied = core.length === 0;
    if (emptied) core = tokens.slice();
    return { level: level ?? this.defaultLevel, explicit: level !== null, rule: ruleId, core, emptied };
  }

  parse(raw: string, spell = false): Parsed {
    let text = String(raw ?? "").toLowerCase();
    let bracketed: string[] = EMPTY;
    if (/[([{]/.test(text)) {
      bracketed = [];
      for (const m of text.matchAll(this.brackets)) bracketed.push(m[1]);
      text = text.replace(this.brackets, " ");
    }
    const parts = text.split(this.split).filter((p) => p && p.trim());
    const main = parts.length ? parts[0] : text;
    const qualifiers = parts.length > 1 || bracketed.length ? parts.slice(1).concat(bracketed) : EMPTY;
    const tokens = this.removeNoise(this.tokens(main, spell), true);
    const head = this.seniority(tokens);
    let { level, explicit, rule } = head;
    let joined = head.core;
    if (main.includes("/")) joined = this.seniority(this.removeNoise(this.tokens(main.replaceAll("/", " & "), spell), true)).core;
    let segments = NO_SEGMENTS;
    if (joined.includes("and")) {
      segments = [];
      let current: string[] = [];
      for (const token of joined) {
        if (token === "and") {
          if (current.length) segments.push(current);
          current = [];
        } else current.push(token);
      }
      if (current.length) segments.push(current);
      if (segments.length < 2) segments = NO_SEGMENTS;
    }
    const qualifierTokens: string[][] = [];
    for (const part of qualifiers) {
      const partTokens = this.removeNoise(this.tokens(part, spell), false);
      if (!partTokens.length) continue;
      const s = this.seniority(partTokens);
      if (s.explicit && !explicit) {
        level = s.level;
        explicit = true;
        rule = s.rule;
      }
      if (!s.emptied && s.core.length) qualifierTokens.push(s.core);
    }
    const cores: string[][] = [];
    if (qualifierTokens.length && this.genericHeads.has(head.core.join(" "))) cores.push(qualifierTokens[0].concat(head.core));
    cores.push(head.core);
    for (const candidate of cores.slice()) {
      if (!candidate.includes("of")) continue;
      let moved = false;
      for (const h of this.ofHeads) {
        const width = h.length;
        if (candidate.length > width + 1 && candidate[width] === "of" && same(candidate, 0, h)) {
          const rest = candidate.slice(width + 1).filter((t) => t !== "the");
          if (rest.length) cores.unshift(rest.concat(h));
          moved = true;
          break;
        }
      }
      if (moved) continue;
      const width = candidate.indexOf("of");
      if (width >= 1 && width <= 4 && candidate.length > width + 1 && this.ofHeadLast.has(candidate[width - 1])) {
        const rest = candidate.slice(width + 1).filter((t) => t !== "the");
        if (rest.length) cores.unshift(rest.concat(candidate.slice(0, width)));
      }
    }
    const seen = new Set<string>();
    const unique: string[][] = [];
    for (const candidate of cores) {
      const key = candidate.join(" ");
      if (key && !seen.has(key)) {
        seen.add(key);
        unique.push(candidate);
      }
    }
    return {
      norm: norm(raw),
      tokens,
      level,
      explicit,
      rule,
      cores: unique,
      core: unique.length ? unique[0].join(" ") : "",
      qualifierCores: qualifierTokens.filter((part) => !seen.has(part.join(" "))),
      emptied: head.emptied,
      segments,
    };
  }
}

export class TitleResolver {
  readonly spec: TitleSpec;
  private readonly exact: Distributions;
  private readonly grams: Distributions;
  private readonly prior: Float32Array;
  private readonly params: Record<string, number>;
  private readonly gramWeight: number[];
  private readonly calibration: Record<string, [number, number][]>;
  private readonly caps = new Map<string, [number, number]>();
  private readonly familyRows = new Map<string, Uint8Array>();
  private readonly management: Set<string>;
  private readonly supervisor: Set<string>;
  private readonly levelOnly: Set<string>;
  private readonly manager: Uint8Array;
  private readonly minorOf: Uint16Array;
  private readonly majorOf: Uint16Array;
  private readonly key = new Key();
  private readonly scores: Float64Array;
  private readonly logs: Float64Array;
  private readonly touched: Uint16Array;
  private readonly mark: Uint8Array;
  private readonly fixedWords: Set<string>;
  private spellLeft = 0;
  spelling = true;

  constructor(doc: SpecDoc, rules: RulesDoc, exact: Distributions, grams: Distributions, prior: Float32Array, socCodes: string[], minorOf: Uint16Array, majorOf: Uint16Array) {
    this.spec = new TitleSpec(doc.title_spec, rules);
    this.exact = exact;
    this.grams = grams;
    this.prior = prior;
    const p = doc.params;
    const weights = p.gram_length_weight as Record<string, number>;
    this.gramWeight = [0, weights["1"], weights["2"], weights["3"]];
    this.params = Object.fromEntries(Object.entries(p).filter(([, v]) => typeof v === "number")) as Record<string, number>;
    this.calibration = doc.calibration;
    for (const c of doc.confidence_caps ?? []) this.caps.set(c.method, [c.n_eff_below, c.cap]);
    const n = prior.length;
    for (const [family, prefixes] of Object.entries(doc.family_socs ?? {})) {
      const rows = new Uint8Array(n);
      for (let i = 0; i < n; i++) if (prefixes.some((x) => socCodes[i].startsWith(x))) rows[i] = 1;
      this.familyRows.set(family, rows);
    }
    this.management = new Set(doc.management_rules ?? []);
    this.supervisor = new Set(doc.supervisor_rules ?? []);
    this.levelOnly = new Set(doc.level_only_rules ?? []);
    this.manager = new Uint8Array(n);
    for (let i = 0; i < n; i++) if (socCodes[i].startsWith("11-")) this.manager[i] = 1;
    this.minorOf = minorOf;
    this.majorOf = majorOf;
    this.scores = new Float64Array(n);
    this.logs = new Float64Array(n);
    this.touched = new Uint16Array(n);
    this.mark = new Uint8Array(n);
    this.fixedWords = this.spec.vocabulary();
    this.spec.speller = (token) => this.respell(token);
  }

  private wordWeight(word: string): number {
    if (this.fixedWords.has(word)) return this.params.spell_fixed_weight;
    const r = this.row(this.grams, word);
    return r >= 0 ? this.grams.nEff[r] : 0;
  }

  private respell(token: string): string {
    const p = this.params;
    const size = token.length;
    if (size < p.spell_min_length || size > p.spell_max_length || this.spellLeft <= 0) return token;
    if (!WORD.test(token) || this.fixedWords.has(token)) return token;
    const own = this.wordWeight(token);
    if (own >= p.spell_rare_n) return token;
    this.spellLeft--;
    const floor = Math.max(p.spell_min_n, p.spell_ratio * own);
    let best = "";
    let bestWeight = 0;
    const offer = (option: string): void => {
      const weight = this.wordWeight(option);
      if (weight >= floor && (weight > bestWeight || (weight === bestWeight && option < best))) {
        best = option;
        bestWeight = weight;
      }
    };
    for (let position = 0; position <= size; position++) {
      const head = token.slice(0, position);
      const tail = token.slice(position);
      const rest = tail.slice(1);
      for (let l = 0; l < 26; l++) offer(head + LETTERS[l] + tail);
      if (tail) {
        offer(head + rest);
        for (let l = 0; l < 26; l++) if (LETTERS[l] !== tail[0]) offer(head + LETTERS[l] + rest);
      }
      if (tail.length > 1 && tail[0] !== tail[1]) offer(head + tail[1] + tail[0] + tail.slice(2));
    }
    return bestWeight > 0 ? best : token;
  }

  private row(table: Distributions, text: string): number {
    return table.index.get(this.key.of(text));
  }

  private lookupForm(core: string[]): string[] {
    if (!core.length) return core;
    const replacement = this.spec.fieldHeads.get(core[core.length - 1]);
    if (replacement === undefined) return core;
    const variant = core.slice(0, -1).concat(replacement);
    const bare = this.row(this.exact, core.join(" "));
    if (bare < 0) return variant;
    const other = this.row(this.exact, variant.join(" "));
    if (other >= 0 && this.exact.nEff[other] >= this.params.field_min_ratio * this.exact.nEff[bare]) return variant;
    return core;
  }

  private gramScores(tokens: string[]): { count: number; strength: number } {
    const g = this.grams;
    const rows: number[] = [];
    const weights: number[] = [];
    let strength = 0;
    const count = tokens.length;
    const push = (text: string, width: number, head: boolean): void => {
      const r = this.row(g, text);
      if (r < 0) return;
      const total = g.nEff[r];
      const w = this.gramWeight[width] * (head ? this.params.head_multiplier : 1) * (total / (total + this.params.gram_reliability_k)) * Math.pow(g.p[r * TOP], this.params.purity_power);
      strength += w;
      rows.push(r);
      weights.push(w);
    };
    for (let width = 1; width <= 3; width++) {
      for (let start = 0; start + width <= count; start++) {
        const text = width === 1 ? tokens[start] : width === 2 ? `${tokens[start]} ${tokens[start + 1]}` : `${tokens[start]} ${tokens[start + 1]} ${tokens[start + 2]}`;
        push(text, width, false);
        if (start + width === count) push(`$ ${text}`, width, true);
      }
    }
    if (!rows.length || !(strength > 0)) return { count: 0, strength: 0 };
    let n = 0;
    for (const r of rows) {
      for (let k = 0; k < TOP; k++) {
        const code = g.soc[r * TOP + k];
        if (code === NONE || this.mark[code]) continue;
        this.mark[code] = 1;
        this.touched[n++] = code;
      }
    }
    const mix = this.params.prior_mix;
    let top = -Infinity;
    for (let c = 0; c < n; c++) {
      const code = this.touched[c];
      const base = mix * (this.prior[code] > 0 ? this.prior[code] : 1e-6) + 1e-9;
      let total = 0;
      for (let j = 0; j < rows.length; j++) {
        const r = rows[j] * TOP;
        let p = 0;
        for (let k = 0; k < TOP; k++) {
          if (g.soc[r + k] === code) {
            p = g.p[r + k];
            break;
          }
        }
        total += weights[j] * Math.log(p * (1 - mix) + base);
      }
      this.logs[code] = total;
      if (total > top) top = total;
    }
    const scale = this.params.sharpness / strength;
    let sum = 0;
    for (let c = 0; c < n; c++) {
      const code = this.touched[c];
      const v = Math.exp((this.logs[code] - top) * scale);
      this.logs[code] = v;
      sum += v;
    }
    for (let c = 0; c < n; c++) this.logs[this.touched[c]] /= sum;
    return { count: n, strength };
  }

  private calibrated(method: string, p: number, nEff: number): number {
    const table = this.calibration[method];
    if (!table) return Math.round(p * 10000) / 10000;
    let value = table[table.length - 1][1];
    for (const [upper, level] of table) {
      if (p <= upper) {
        value = level;
        break;
      }
    }
    const cap = this.caps.get(method);
    if (cap && nEff < cap[0]) value = Math.min(value, cap[1]);
    return value;
  }

  resolve(raw: string, family?: string): Resolved {
    this.spellLeft = this.spelling && this.params.spell_budget > 0 ? this.params.spell_budget : 0;
    const parsed = this.spec.parse(raw, this.spellLeft > 0);
    let cores = parsed.cores;
    let qualifierCores = parsed.qualifierCores;
    if (parsed.emptied && (qualifierCores.length || this.levelOnly.has(parsed.rule))) {
      cores = qualifierCores;
      qualifierCores = [];
    }
    cores = cores.map((c) => this.lookupForm(c));
    const result: Resolved = { norm: parsed.norm, core: cores.length ? cores[0].join(" ") : "", level: parsed.level, levelIndex: LEVELS.indexOf(parsed.level), explicit: parsed.explicit, rule: parsed.rule, method: "none", soc: -1, p: 0, confidence: 0, alt: -1, altP: 0, nEff: 0, matched: "", minorP: 0, majorP: 0 };
    if (!cores.length) return result;
    const ex = this.exact;
    let hit = -1;
    let hitCore = "";
    for (const core of cores) {
      const text = core.join(" ");
      const r = this.row(ex, text);
      if (r >= 0 && (hit < 0 || ex.nEff[r] > ex.nEff[hit])) {
        hit = r;
        hitCore = text;
      }
    }
    if (hit < 0) {
      for (const core of qualifierCores) {
        const text = core.join(" ");
        const r = this.row(ex, text);
        if (r >= 0 && ex.nEff[r] >= this.params.qualifier_min_n && ex.p[r * TOP] >= this.params.qualifier_min_p && (hit < 0 || ex.nEff[r] > ex.nEff[hit])) {
          hit = r;
          hitCore = text;
        }
      }
    }
    const gram = this.gramScores(cores[0]);
    let scale = 1;
    let method: Resolved["method"] = "none";
    if (hit < 0 && parsed.segments.length > 1) {
      const first = parsed.segments[0];
      const final = parsed.segments[parsed.segments.length - 1];
      for (let attempt = first.length <= 2 && final.length >= 2 ? 0 : 1; attempt < 2; attempt++) {
        const option = this.lookupForm(attempt === 0 ? first.concat(final[final.length - 1]) : first);
        const text = option.join(" ");
        const r = this.row(ex, text);
        if (r < 0 || ex.nEff[r] < this.params.suffix_min_n) continue;
        if (option.length === 1 && ex.p[r * TOP] < this.params.suffix_single_token_min_p) continue;
        hit = r;
        hitCore = text;
        scale = this.params.compound_reliability;
        method = "suffix";
        break;
      }
    }
    if (hit < 0) {
      const tokens = cores[0];
      for (let start = 1; start < tokens.length; start++) {
        const text = tokens.slice(start).join(" ");
        const r = this.row(ex, text);
        if (r < 0 || ex.nEff[r] < this.params.suffix_min_n) continue;
        if (tokens.length - start === 1 && ex.p[r * TOP] < this.params.suffix_single_token_min_p) continue;
        hit = r;
        hitCore = text;
        scale = this.params.suffix_reliability;
        method = "suffix";
        break;
      }
    }
    let n = gram.count;
    const scores = this.scores;
    const touched = this.touched;
    if (hit >= 0) {
      const nEff = ex.nEff[hit];
      let reliability = (nEff / (nEff + this.params.exact_reliability_k)) * Math.pow(ex.p[hit * TOP], this.params.exact_purity_power) * scale;
      if (!gram.count) reliability = 1;
      for (let c = 0; c < n; c++) scores[touched[c]] = (1 - reliability) * this.logs[touched[c]];
      for (let k = 0; k < TOP; k++) {
        const code = ex.soc[hit * TOP + k];
        if (code === NONE) continue;
        if (!this.mark[code]) {
          this.mark[code] = 1;
          touched[n++] = code;
          scores[code] = 0;
        }
        scores[code] += reliability * ex.p[hit * TOP + k];
      }
      if (method !== "suffix") {
        method = "exact";
        result.core = hitCore;
      }
      result.nEff = nEff;
      result.matched = hitCore;
    } else if (gram.count) {
      for (let c = 0; c < n; c++) scores[touched[c]] = this.logs[touched[c]];
      method = "grams";
      result.nEff = gram.strength;
    } else {
      return result;
    }
    const factor = this.management.has(parsed.rule) ? this.params.management_boost : this.supervisor.has(parsed.rule) ? 1 : this.params.management_penalty;
    const boost = family && this.params.family_boost > 0 ? this.familyRows.get(family) : undefined;
    let mass = 0;
    for (let c = 0; c < n; c++) {
      const code = touched[c];
      let v = scores[code];
      if (factor !== 1 && this.manager[code]) v *= factor;
      if (boost && boost[code]) v *= 1 + this.params.family_boost;
      scores[code] = v;
      mass += v;
    }
    if (!(mass > 0)) mass = 1;
    let best = -1;
    let second = -1;
    for (let c = 0; c < n; c++) {
      const code = touched[c];
      const v = scores[code];
      if (best < 0 || v > scores[best] || (v === scores[best] && code < best)) {
        second = best;
        best = code;
      } else if (second < 0 || v > scores[second] || (v === scores[second] && code < second)) second = code;
    }
    let minor = 0;
    let major = 0;
    for (let c = 0; c < n; c++) {
      const code = touched[c];
      if (this.minorOf[code] === this.minorOf[best]) minor += scores[code];
      if (this.majorOf[code] === this.majorOf[best]) major += scores[code];
      this.mark[code] = 0;
    }
    result.method = method;
    result.soc = best;
    result.p = scores[best] / mass;
    result.alt = second;
    result.altP = second >= 0 ? scores[second] / mass : 0;
    result.minorP = minor / mass;
    result.majorP = major / mass;
    result.confidence = this.calibrated(method, result.p, result.nEff);
    return result;
  }
}
