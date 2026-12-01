import fs from "node:fs";
import path from "node:path";
import reasonsJson from "../../content/reasons.json";
import verdictsJson from "../../content/verdicts.json";
import { rng } from "../lib/template";
import type { Family, Level } from "../lib/types";
import { Live, dayNumber, type Capability } from "./live";
import { blank, makeParams, type Params } from "./model";
import { choose, drafts, publish, type Chosen, type Draft, type PublicReason, type ReasonContext } from "./reasons";
import { Ref } from "./ref";
import { Resolver, type CompanyMatch, type DegreeMatch, type PlaceMatch, type RoleMatch, type SchoolMatch } from "./resolve";
import { FAMILIES, FILL_NAMES, KIND_DETAILED, LEVELS, SECTORS, SPAN_NAMES, STATES } from "./schema";
import { Scorer, type Scored } from "./score";
import { Key, currentId, flushJournals, watchRef } from "./store";
import { GPA_BIT, compileTemplate, render, type Template } from "./template";
import { norm } from "./text";

export type EngineRequest = {
  company: { id?: number; name: string };
  role: { id?: number; name: string; family?: Family };
  school: { id?: number; name: string };
  degree: { name: string; level?: Level };
  gpa: number | null;
  past: string[];
  location?: string;
  years?: number;
  mode?: "want" | "have";
};

export type Parts = { position: number; company: number; place: number; person: number };
export type ResolvedPosition = { soc: string; title: string; seniority: string; confidence: number; match: RoleMatch["method"]; level: "occupation" | "minor group" | "major group" | "all occupations"; span: string };
export type ResolvedPlace = { name: string; state: string; basis: PlaceMatch["basis"] } | null;
export type ResolvedCompany = { name: string; sector: string; basis: "index" | "list" | "kind" } | null;

export type EngineResponse = {
  score: number;
  verdict: { label: string; line: string };
  reasons: PublicReason[];
  locked: { label: string }[];
  parts: Parts;
  position: ResolvedPosition;
  place: ResolvedPlace;
  company: ResolvedCompany;
  runway?: { low: number; high: number };
  snapshot: string;
};

export type Detail = { response: EngineResponse; scored: Scored; role: RoleMatch; company: CompanyMatch; school: SchoolMatch; degree: DegreeMatch; place: PlaceMatch; drafts: Draft[]; chosen: Chosen[] };

type Tier = { min: number; max: number; label: string; lines: Template[]; plain: Template[] };

const MIN_LOCKED = 5;
const MAX_LOCKED = 8;
const MAX_GPA = 5;
const BLANK_ROLE = "this";
const MAX_YEARS = 60;
const DAY_CHECK_MS = 600_000;
const DEFAULT_FAMILY = FAMILIES.indexOf("ops");
const DEGRADED = ["occupation", "minor group", "major group", "all occupations"] as const;

function texts(x: unknown): string[] {
  return Array.isArray(x) ? x.filter((l): l is string => typeof l === "string" && l.trim() !== "") : [];
}

function tiersOf(raw: unknown): Tier[] {
  if (!Array.isArray(raw)) return [];
  const out: Tier[] = [];
  for (const t of raw as Record<string, unknown>[]) {
    if (!t || typeof t.min !== "number" || typeof t.max !== "number" || typeof t.label !== "string") continue;
    const lines = texts(t.lines).map(compileTemplate);
    out.push({ min: t.min, max: t.max, label: t.label, lines, plain: lines.filter((l) => !(l.needs & GPA_BIT)) });
  }
  return out.sort((a, b) => a.min - b.min);
}

function lockedOf(raw: unknown): { all: Template[]; plain: Template[] }[] {
  const families = raw && typeof raw === "object" ? ((raw as { families?: Record<string, { locked?: unknown }> }).families ?? {}) : {};
  return FAMILIES.map((f) => {
    const all = texts(families[f]?.locked).map(compileTemplate);
    return { all, plain: all.filter((l) => !(l.needs & GPA_BIT)) };
  });
}

const TIERS_CONTENT = tiersOf(verdictsJson as unknown);
const LOCKED = lockedOf(reasonsJson as unknown);
const TIER_OF = new Int8Array(101).fill(-1);
TIERS_CONTENT.forEach((t, i) => {
  for (let s = Math.max(0, Math.ceil(t.min)); s <= Math.min(100, Math.floor(t.max)); s++) TIER_OF[s] = i;
});

function tierFor(score: number): Tier | undefined {
  const i = TIER_OF[score];
  return i >= 0 ? TIERS_CONTENT[i] : TIERS_CONTENT[TIERS_CONTENT.length - 1];
}

function mix(h: number, s: string): number {
  let a = h;
  for (let i = 0; i < s.length; i++) a = Math.imul(a ^ s.charCodeAt(i), 0x01000193);
  return Math.imul(a ^ 0x1f, 0x01000193);
}

export function seedOf(req: EngineRequest): number {
  let h = 0x811c9dc5;
  h = mix(h, req.company.name);
  h = mix(h, req.role.name);
  h = mix(h, req.role.family ?? "");
  h = mix(h, req.school.name);
  h = mix(h, req.school.id === undefined ? "" : String(req.school.id));
  h = mix(h, req.degree.name);
  h = mix(h, req.degree.level ?? "");
  h = mix(h, req.gpa === null ? "" : String(req.gpa));
  for (const p of req.past) h = mix(h, p);
  h = mix(h, req.location ?? "");
  h = mix(h, req.years === undefined ? "" : String(req.years));
  if (req.mode === "have") h = mix(h, "have");
  return h >>> 0;
}

export class Engine {
  readonly root: string;
  ref: Ref;
  params: Params;
  private resolver: Resolver;
  private scorer: Scorer;
  readonly live: Live | null;
  private stopWatch: (() => void) | null = null;
  private dayTimer: ReturnType<typeof setInterval> | null = null;
  private indexScores: { soc: string; level: number; score: number }[] = [];
  private bootMs: number;
  private readonly key = new Key();
  served = 0;

  private constructor(root: string, ref: Ref, live: Live | null, bootMs: number) {
    this.root = root;
    this.ref = ref;
    this.params = makeParams(ref.model);
    this.resolver = new Resolver(ref);
    this.scorer = new Scorer(ref);
    this.live = live;
    this.bootMs = bootMs;
  }

  static open(root: string, opts: { live?: boolean; watch?: boolean; verify?: boolean; id?: string } = {}): Engine | null {
    const t0 = performance.now();
    const id = opts.id ?? currentId(root);
    if (!id) return null;
    let ref: Ref;
    try {
      ref = Ref.open(root, id, opts.verify === true);
    } catch {
      return null;
    }
    let live: Live | null = null;
    if (opts.live !== false) {
      try {
        const dir = path.join(root, "live");
        fs.mkdirSync(dir, { recursive: true });
        live = new Live(dir);
      } catch {
        live = null;
      }
    }
    const engine = new Engine(root, ref, live, 0);
    engine.adopt(ref);
    engine.bootMs = performance.now() - t0;
    if (live) live.start();
    if (opts.watch !== false) {
      engine.stopWatch = watchRef(root, (next) => engine.swap(next));
      engine.dayTimer = setInterval(() => engine.recordDay(), DAY_CHECK_MS);
      engine.dayTimer.unref?.();
    }
    return engine;
  }

  private adopt(ref: Ref): void {
    this.ref = ref;
    this.params = makeParams(ref.model);
    this.resolver = new Resolver(ref);
    this.scorer = new Scorer(ref);
    const out = blank();
    const list: { soc: string; level: number; score: number }[] = [];
    for (let occ = 0; occ < ref.detailed; occ++) {
      for (let level = 0; level < LEVELS.length; level++) list.push({ soc: ref.occSoc[occ], level, score: this.scorer.national(occ, level, this.params, out) });
    }
    this.indexScores = list;
    if (this.live) {
      this.live.capability.record(ref.model, ref.id, Date.now());
      this.recordDay();
    }
  }

  swap(id: string): boolean {
    if (id === this.ref.id) return false;
    try {
      this.adopt(Ref.open(this.root, id, true, this.ref));
      return true;
    } catch {
      return false;
    }
  }

  recordDay(now = Date.now()): boolean {
    if (!this.live) return false;
    return this.live.daily.record(dayNumber(now), this.ref.id, this.indexScores);
  }

  private pastCounts(past: readonly string[]): { known: number; other: number } {
    let known = 0;
    let other = 0;
    for (const p of past) {
      if (this.resolver.company(p).row >= 0) known++;
      else other++;
    }
    return { known, other };
  }

  detail(raw: EngineRequest): Detail {
    const ref = this.ref;
    const gpa = typeof raw.gpa === "number" && Number.isFinite(raw.gpa) ? Math.min(Math.max(raw.gpa, 0), MAX_GPA) : null;
    const years = typeof raw.years === "number" && Number.isFinite(raw.years) && raw.years >= 0 ? Math.min(raw.years, MAX_YEARS) : undefined;
    const have = raw.mode === "have";
    const whole = raw.school && raw.degree && Array.isArray(raw.past) && typeof raw.school.name === "string" && typeof raw.degree.name === "string";
    const req: EngineRequest = whole && gpa === raw.gpa && years === raw.years ? raw : { ...raw, school: raw.school && typeof raw.school.name === "string" ? raw.school : { name: "" }, degree: raw.degree && typeof raw.degree.name === "string" ? raw.degree : { name: "" }, past: Array.isArray(raw.past) ? raw.past : [], gpa, years };
    const role = this.resolver.role(req.role.name, req.role.family);
    const company = this.resolver.company(req.company.name);
    const school = this.resolver.school(req.school.name, req.school.id);
    const degree = this.resolver.degree(req.degree.name, req.degree.level, school);
    const place = this.resolver.place(req.location, school);
    const past = this.pastCounts(req.past);
    const scored = this.scorer.score(role, company, school, degree, place, { gpa: req.gpa, years: req.years, pastKnown: past.known, pastOther: past.other, have }, this.params);

    const seed = seedOf(req);
    const context: ReasonContext = { ref, params: this.params, scored, role, company, school, degree, place, names: { role: req.role.name.trim() || BLANK_ROLE, company: company.display || req.company.name.trim(), school: req.school.name.trim(), degree: req.degree.name.trim() }, gpa: req.gpa, years: req.years, past: req.past.length, have, rand: rng(Math.imul(seed ^ 0x9e3779b9, 0x85ebca6b) >>> 0) };
    const all = drafts(context);
    const chosen = choose(context, all);

    const hasGpa = req.gpa !== null && !have;
    const vars = [company.display || req.company.name.trim(), req.role.name.trim() || BLANK_ROLE, req.school.name.trim(), req.degree.name.trim(), hasGpa ? (req.gpa as number).toFixed(2) : ""];
    const pickRand = rng(Math.imul(seed ^ 0x7f4a7c15, 0xc2b2ae35) >>> 0);
    const fillRand = rng(Math.imul(seed ^ 0x165667b1, 0x27d4eb2f) >>> 0);
    const tier = tierFor(scored.score);
    const lines = tier ? (hasGpa ? tier.lines : tier.plain) : [];
    const line = lines.length ? render(lines[Math.floor(pickRand() * lines.length)], vars, fillRand) : "";
    const requested = req.role.family ? FAMILIES.indexOf(req.role.family) : -1;
    const family = requested >= 0 ? requested : role.family >= 0 ? role.family : DEFAULT_FAMILY;
    const pool = (hasGpa ? LOCKED[family].all : LOCKED[family].plain).slice();
    for (let i = pool.length - 1; i > 0; i--) {
      const j = Math.floor(pickRand() * (i + 1));
      const t = pool[i];
      pool[i] = pool[j];
      pool[j] = t;
    }
    const lockedCount = Math.min(pool.length, MIN_LOCKED + Math.floor(pickRand() * (MAX_LOCKED - MIN_LOCKED + 1)));
    const locked = new Array<{ label: string }>(lockedCount);
    for (let i = 0; i < lockedCount; i++) locked[i] = { label: render(pool[i], vars, fillRand) };

    const occ = scored.position.occ;
    const response: EngineResponse = {
      score: scored.score,
      verdict: { label: tier?.label ?? "", line },
      reasons: chosen.map(publish),
      locked,
      parts: scored.parts,
      position: { soc: ref.occSoc[occ], title: ref.occTitle[occ], seniority: LEVELS[scored.position.level], confidence: Math.round(role.confidence * 1000) / 1000, match: role.method, level: DEGRADED[role.degraded], span: SPAN_NAMES[scored.position.span] },
      place: place.state >= 0 ? { name: place.display, state: STATES[place.state], basis: place.basis } : null,
      company: company.row >= 0 ? { name: company.display || req.company.name.trim(), sector: SECTORS[ref.c.sector[company.row]], basis: company.basis ?? "index" } : null,
      ...(scored.runway ? { runway: scored.runway } : {}),
      snapshot: ref.id,
    };
    return { response, scored, role, company, school, degree, place, drafts: all, chosen };
  }

  score(req: EngineRequest, now = Date.now()): EngineResponse {
    const d = this.detail(req);
    this.served++;
    if (this.live) {
      const ref = this.ref;
      const occ = d.scored.position.occ;
      const company = d.company.row >= 0 ? norm(ref.companyName.get(d.company.row)) : "";
      this.live.served.add({ ts: now, soc: ref.occSoc[occ], level: d.scored.position.level, company, state: d.place.state >= 0 ? STATES[d.place.state] : "", score: Math.round(d.scored.total * 10) / 10, parts: [d.scored.parts.position, d.scored.parts.company, d.scored.parts.place, d.scored.parts.person] });
    }
    return d.response;
  }

  keyOf(soc: string): Key {
    return this.key.of(soc);
  }

  private rowOf(soc: string): number {
    return this.ref.occBySoc.get(this.key.of(soc));
  }

  private titleOf(soc: string): string {
    const row = this.rowOf(soc);
    return row >= 0 ? this.ref.occTitle[row] : soc;
  }

  top(limit = 10, now = Date.now()): { date: string; basis: "served" | "index"; snapshot: string; positions: { soc: string; title: string; seniority: string; score: number; served: number; change7d: number | null }[] } {
    const today = dayNumber(now);
    const date = new Date(today * 86_400_000).toISOString().slice(0, 10);
    const n = Math.max(1, Math.min(50, Math.floor(limit)));
    const weekAgo = (soc: string, level: number, score: number): number | null => {
      const then = this.live ? this.live.daily.at(soc, level, today - 7) : NaN;
      return then === then ? Math.round((score - then) * 10) / 10 : null;
    };
    const served = this.live ? this.live.served.day(today) : [];
    if (served.length) {
      served.sort((a, b) => b.mean - a.mean || b.served - a.served || (a.soc < b.soc ? -1 : 1));
      return { date, basis: "served", snapshot: this.ref.id, positions: served.slice(0, n).map((s) => ({ soc: s.soc, title: this.titleOf(s.soc), seniority: LEVELS[s.level], score: Math.round(s.mean * 10) / 10, served: s.served, change7d: weekAgo(s.soc, s.level, s.mean) })) };
    }
    const ranked = this.indexScores.slice().sort((a, b) => b.score - a.score || (a.soc < b.soc ? -1 : 1) || a.level - b.level);
    return { date, basis: "index", snapshot: this.ref.id, positions: ranked.slice(0, n).map((s) => ({ soc: s.soc, title: this.titleOf(s.soc), seniority: LEVELS[s.level], score: Math.round(s.score * 10) / 10, served: 0, change7d: weekAgo(s.soc, s.level, s.score) })) };
  }

  position(query: { role?: string; family?: string; soc?: string; seniority?: string }, now = Date.now()): null | {
    position: ResolvedPosition;
    score: number;
    snapshot: string;
    asOf: string;
    change7d: number | null;
    change30d: number | null;
    history: { date: string; score: number; snapshot: string }[];
    served: { today: number; week: number; meanWeek: number | null };
    moves: { date: string; what: string; from: string; to: string; points: number }[];
    notes: string[];
  } {
    const ref = this.ref;
    let role: RoleMatch;
    if (query.soc) {
      const occ = this.rowOf(query.soc);
      if (occ < 0) return null;
      const level = query.seniority ? (LEVELS as readonly string[]).indexOf(query.seniority) : 2;
      if (level < 0) return null;
      role = { occ, soc: occ < ref.detailed ? occ : -1, level, explicit: !!query.seniority, confidence: 1, method: "index", family: this.resolver.familyOf(occ), degraded: 0, approximate: false, indexRow: -1 };
    } else if (query.role) {
      role = this.resolver.role(query.role, query.family);
      if (query.seniority) {
        const level = (LEVELS as readonly string[]).indexOf(query.seniority);
        if (level < 0) return null;
        role.level = level;
      }
    } else return null;
    const out = blank();
    const score = this.scorer.national(role.occ, role.level, this.params, out);
    const today = dayNumber(now);
    const soc = ref.occSoc[role.occ];
    const live = this.live;
    const at = (days: number): number | null => {
      const then = live ? live.daily.at(soc, role.level, today - days) : NaN;
      return then === then ? Math.round((score - then) * 10) / 10 : null;
    };
    const history = live ? live.daily.history(soc, role.level, today, 90).map((h) => ({ date: new Date(h.day * 86_400_000).toISOString().slice(0, 10), score: h.score, snapshot: h.ref })) : [];
    const week = live ? live.served.count(soc, role.level, today - 6, today) : { served: 0, mean: NaN };
    const day = live ? live.served.count(soc, role.level, today, today) : { served: 0, mean: NaN };
    const notes: string[] = [];
    if (role.degraded === 3) notes.push("Scored on the figures for all occupations: the title did not resolve to an occupation.");
    else if (role.degraded) notes.push(`Scored as its ${DEGRADED[role.degraded]}: the title did not resolve to one occupation with enough confidence.`);
    if (ref.occKind[role.occ] !== KIND_DETAILED) notes.push("Daily history is kept for detailed occupations only.");
    if (ref.occKind[role.occ] === KIND_DETAILED && ref.occFill.x[role.occ]) notes.push(`Task ratings are missing for this occupation; exposure comes from ${FILL_NAMES[ref.occFill.x[role.occ]]}.`);
    return {
      position: { soc, title: ref.occTitle[role.occ], seniority: LEVELS[role.level], confidence: Math.round(role.confidence * 1000) / 1000, match: role.method, level: DEGRADED[role.degraded], span: SPAN_NAMES[out.span] },
      score: Math.round(score * 10) / 10,
      snapshot: ref.id,
      asOf: ref.asOf,
      change7d: at(7),
      change30d: at(30),
      history,
      served: { today: day.served, week: week.served, meanWeek: week.mean === week.mean ? Math.round(week.mean * 10) / 10 : null },
      moves: this.moves(role.occ, role.level),
      notes,
    };
  }

  private paramsOf(c: Capability): Params {
    const model = { ...this.ref.model, asOf: c.asOf, horizon: { ...this.ref.model.horizon, hours: c.horizonHours, measured: c.horizonMeasured, doublingDays: c.doublingDays, exponent: c.exponent }, tokens: { ...this.ref.model.tokens, perHour: c.tokensPerHour, spreadLog10: c.spread }, tiers: this.ref.model.tiers.map((t, i) => ({ ...t, blended: c.tiers[i]?.blended ?? t.blended, lagDays: c.tiers[i]?.lagDays ?? t.lagDays, costPerHour: (c.tokensPerHour * (c.tiers[i]?.blended ?? t.blended)) / 1e6 })) };
    return makeParams(model);
  }

  moves(occ: number, level: number): { date: string; what: string; from: string; to: string; points: number }[] {
    const rows = this.live?.capability.rows ?? [];
    const out: { date: string; what: string; from: string; to: string; points: number }[] = [];
    const scratch = blank();
    const round = (v: number): number => Math.round(v * 100) / 100;
    for (let i = 1; i < rows.length; i++) {
      const a = rows[i - 1];
      const b = rows[i];
      let step: Capability = { ...a };
      let before = this.scorer.national(occ, level, this.paramsOf(step), scratch);
      const move = (what: string, from: string, to: string, next: Capability): void => {
        const after = this.scorer.national(occ, level, this.paramsOf(next), scratch);
        if (from !== to) out.push({ date: b.asOf, what, from, to, points: round(after - before) });
        step = next;
        before = after;
      };
      move("date on the trend line", a.asOf, b.asOf, { ...step, asOf: b.asOf });
      move("measured horizon, hours", a.horizonHours.toFixed(1), b.horizonHours.toFixed(1), { ...step, horizonHours: b.horizonHours, horizonMeasured: b.horizonMeasured, horizonModel: b.horizonModel, doublingDays: b.doublingDays, exponent: b.exponent });
      b.tiers.forEach((t, k) => {
        const prior = step.tiers[k];
        if (!prior) return;
        const tiers = step.tiers.map((x, j) => (j === k ? t : x));
        move(`${k === 0 ? "frontier" : k === 1 ? "mid" : "cheap"} tier price, dollars per million tokens`, `${prior.blended.toFixed(4)} (${prior.name})`, `${t.blended.toFixed(4)} (${t.name})`, { ...step, tiers });
      });
      move("tokens per human hour", String(Math.round(a.tokensPerHour)), String(Math.round(b.tokensPerHour)), { ...step, tokensPerHour: b.tokensPerHour, spread: b.spread });
    }
    return out.slice(-40);
  }

  health(): Record<string, unknown> {
    return { snapshot: this.ref.id, asOf: this.ref.asOf, bytes: this.ref.bytes, tables: this.ref.set.tables.size, tablesKept: this.ref.set.reused, loadMs: Math.round(this.ref.loadMs * 10) / 10, bootMs: Math.round(this.bootMs * 10) / 10, served: this.served, live: !!this.live, siteIndex: this.ref.siteIndex };
  }

  close(): void {
    this.stopWatch?.();
    this.stopWatch = null;
    if (this.dayTimer) clearInterval(this.dayTimer);
    this.dayTimer = null;
    if (this.live) this.live.close();
    flushJournals();
  }
}
