import path from "node:path";
import reasonsJson from "../../content/reasons.json";
import verdictsJson from "../../content/verdicts.json";
import { Engine } from "../engine/engine";
import { canFill, fill, hash, rng, seedOf, shuffle } from "../lib/template";
import type { Family, Level, Reason, ScoreRequest, ScoreResponse, Sector, Vars } from "../lib/types";
import { DEFAULT_FAMILY, fieldFamily, guessSector, roleFamily } from "./classify";
import { findCompany, findRole, findSchool } from "./data";

const RETRY_MS = 15_000;
const REPORT_MS = 60_000;

let store = "";
let engine: Engine | null = null;
let retry: ReturnType<typeof setInterval> | null = null;
let failures = 0;
let reported = 0;

function report(e: unknown): void {
  failures++;
  const now = Date.now();
  if (now - reported < REPORT_MS) return;
  reported = now;
  console.error(`engine: ${e instanceof Error ? (e.stack ?? e.message) : String(e)}`);
}

function tryOpen(): void {
  if (engine || !store) return;
  try {
    engine = Engine.open(store);
  } catch (e) {
    engine = null;
    report(e);
  }
  if (engine && retry) {
    clearInterval(retry);
    retry = null;
  }
}

export function openEngine(dataRoot: string): boolean {
  store = path.join(dataRoot, "engine", "store");
  tryOpen();
  if (!engine && !retry) {
    retry = setInterval(tryOpen, RETRY_MS);
    retry.unref();
  }
  return engine !== null;
}

export function closeEngine(): void {
  if (retry) clearInterval(retry);
  retry = null;
  const e = engine;
  engine = null;
  if (!e) return;
  try {
    e.close();
  } catch (err) {
    report(err);
  }
}

export function engineHealth(): Record<string, unknown> | null {
  return engine ? { ...engine.health(), failures } : null;
}

export function topPositions(limit: number): ReturnType<Engine["top"]> | null {
  if (!engine) return null;
  try {
    return engine.top(limit);
  } catch (e) {
    report(e);
    return null;
  }
}

export function positionInfo(query: { role?: string; family?: string; soc?: string; seniority?: string }): ReturnType<Engine["position"]> | undefined {
  if (!engine) return undefined;
  try {
    return engine.position(query);
  } catch (e) {
    report(e);
    return undefined;
  }
}

export function score(req: ScoreRequest): ScoreResponse {
  if (engine) {
    try {
      return engine.score(req);
    } catch (e) {
      report(e);
    }
  }
  return stubScore(req);
}

type Kind = "gpa" | "school" | "company" | "past";
type FamilyContent = { base: number; stats: Reason[]; locked: string[] };
type Tier = { min: number; max: number; label: string; lines: string[] };

const FAMILIES: readonly Family[] = ["swe", "data", "product", "it", "finance", "accounting", "consulting", "marketing", "sales", "ops", "hr", "legal", "healthcare", "science", "engineering", "creative", "education", "government", "trades", "service"];

const DEFAULT_BASE = 64;
const MIN_REASONS = 4;
const MAX_REASONS = 6;
const MIN_FAMILY_STATS = 3;
const MIN_LOCKED = 5;
const MAX_LOCKED = 8;
const JITTER = 4;

const SECTOR_NUDGE: Record<Sector, number> = {
  ai: 6,
  tech: 3,
  media: 3,
  consulting: 2,
  finance: 2,
  consumer: 0,
  transport: 0,
  industrial: -2,
  healthcare: -3,
  public: -4,
};

const LEVEL_NUDGE: Record<Level, number> = { A: 3, B: 0, M: -2, D: -4 };

const RISKY_PAST = /\b(dropship\w*|crypto\w*|nft\w*|forex|day trad\w*|mlm|meme coin\w*)\b/i;
const SOLID_PAST = /\b(intern\w*|research\w*|teaching assistant|ta|co ?op|apprentice\w*|fellow\w*)\b/i;

const isObj = (x: unknown): x is Record<string, unknown> => !!x && typeof x === "object" && !Array.isArray(x);
const isText = (x: unknown): x is string => typeof x === "string" && x.trim() !== "" && x.trim() !== "...";

function reasons(x: unknown): Reason[] {
  if (!Array.isArray(x)) return [];
  return x.filter((r): r is Reason => isObj(r) && isText(r.value) && isText(r.label) && isText(r.detail));
}

function texts(x: unknown): string[] {
  return Array.isArray(x) ? x.filter(isText) : [];
}

function readFamilies(raw: unknown): Map<Family, FamilyContent> {
  const out = new Map<Family, FamilyContent>();
  const fams = isObj(raw) && isObj(raw.families) ? raw.families : {};
  for (const f of FAMILIES) {
    const v = fams[f];
    if (!isObj(v)) continue;
    const base = typeof v.base === "number" && Number.isFinite(v.base) ? Math.min(100, Math.max(0, v.base)) : DEFAULT_BASE;
    out.set(f, { base, stats: reasons(v.stats), locked: texts(v.locked) });
  }
  return out;
}

function readGeneral(raw: unknown) {
  const g = isObj(raw) && isObj(raw.general) ? raw.general : {};
  const gpa = isObj(g.gpa) ? g.gpa : {};
  return {
    gpa: { none: reasons(gpa.none), low: reasons(gpa.low), mid: reasons(gpa.mid), high: reasons(gpa.high) },
    school: reasons(g.school),
    company: reasons(g.company),
    past: reasons(g.past),
  };
}

function readTiers(raw: unknown): Tier[] {
  if (!Array.isArray(raw)) return [];
  const out: Tier[] = [];
  for (const t of raw) {
    if (!isObj(t) || typeof t.min !== "number" || typeof t.max !== "number" || !isText(t.label)) continue;
    out.push({ min: t.min, max: t.max, label: t.label, lines: texts(t.lines) });
  }
  return out.sort((a, b) => a.min - b.min);
}

const FAMILY_CONTENT = readFamilies(reasonsJson as unknown);
const GENERAL = readGeneral(reasonsJson as unknown);
const TIERS = readTiers(verdictsJson as unknown);

function clamp(n: number, lo: number, hi: number): number {
  return Math.min(hi, Math.max(lo, n));
}

function familyOf(req: ScoreRequest, sector: Sector | null): Family {
  if (req.role.family) return req.role.family;
  const known = findRole(req.role);
  if (known) return known.family;
  return roleFamily(req.role.name, sector) ?? fieldFamily(req.degree.name) ?? DEFAULT_FAMILY;
}

function gpaNudge(gpa: number | null): number {
  if (gpa === null) return 2;
  return clamp((3.3 - Math.min(gpa, 4.3)) * 7, -6, 10);
}

function pastNudge(past: readonly string[]): number {
  if (!past.length) return 4;
  let n = 0;
  for (const p of past) {
    const known = findCompany({ name: p });
    if (known) n -= 1 + known.weight / 40 + (known.sector === "ai" || known.sector === "tech" ? 0.5 : 0);
    else if (RISKY_PAST.test(p)) n += 1.5;
    else if (SOLID_PAST.test(p)) n -= 1.5;
    else n -= 0.6;
  }
  return clamp(n, -9, 4);
}

function tierOf(score: number): Tier | undefined {
  return TIERS.find((t) => score >= t.min && score <= t.max) ?? TIERS.reduce<Tier | undefined>((best, t) => (!best || Math.abs(t.min - score) < Math.abs(best.min - score) ? t : best), undefined);
}

function filled(r: Reason, vars: Vars, rand: () => number): Reason {
  return { value: fill(r.value, vars, rand), label: fill(r.label, vars, rand), detail: fill(r.detail, vars, rand) };
}

function fits(r: Reason, vars: Vars): boolean {
  return canFill(r.value, vars) && canFill(r.label, vars) && canFill(r.detail, vars);
}

function gpaBucket(gpa: number | null): Reason[] {
  if (gpa === null) return GENERAL.gpa.none;
  if (gpa < 3) return GENERAL.gpa.low;
  if (gpa < 3.6) return GENERAL.gpa.mid;
  return GENERAL.gpa.high;
}

export function stubScore(req: ScoreRequest): ScoreResponse {
  const seed = seedOf(req);
  const company = findCompany(req.company);
  const sector = company?.sector ?? guessSector(req.company.name);
  const school = findSchool(req.school);
  const family = familyOf(req, sector);
  const content = FAMILY_CONTENT.get(family);

  const jitter = rng(hash(`${seed}:jitter`));
  let raw = content?.base ?? DEFAULT_BASE;
  raw += gpaNudge(req.gpa);
  raw += school ? (50 - school.weight) / 10 : 2;
  raw += sector ? SECTOR_NUDGE[sector] : 0;
  raw += company ? (company.weight - 50) / 25 : -1;
  raw += pastNudge(req.past);
  raw += req.degree.level ? LEVEL_NUDGE[req.degree.level] : 1;
  const field = fieldFamily(req.degree.name);
  raw += field === null ? 0 : field === family ? -2 : 1;
  raw += (jitter() * 2 - 1) * JITTER;
  const value = Math.round(clamp(raw, 1, 99));

  const vars: Vars = { company: req.company.name, role: req.role.name, school: req.school.name, degree: req.degree.name };
  if (req.gpa !== null) vars.gpa = req.gpa.toFixed(2);

  const pickRand = rng(hash(`${seed}:pick`));
  const fillRand = rng(hash(`${seed}:fill`));

  const pools: Record<Kind, Reason[]> = {
    gpa: gpaBucket(req.gpa),
    school: GENERAL.school,
    company: GENERAL.company,
    past: req.past.length ? GENERAL.past : [],
  };
  const personal: Reason[] = [];
  for (const kind of shuffle(["gpa", "school", "company", "past"] as const, pickRand)) {
    const pool = pools[kind].filter((r) => fits(r, vars));
    if (pool.length) personal.push(filled(pool[Math.floor(pickRand() * pool.length)], vars, fillRand));
  }
  const stats = shuffle((content?.stats ?? []).filter((r) => fits(r, vars)), pickRand);

  const total = MIN_REASONS + Math.floor(pickRand() * (MAX_REASONS - MIN_REASONS + 1));
  let ownCount = clamp(total - MIN_FAMILY_STATS - (pickRand() < 0.35 ? 1 : 0), 1, personal.length);
  let famCount = Math.min(stats.length, total - ownCount);
  if (famCount < MIN_FAMILY_STATS) ownCount = Math.min(personal.length, total - famCount);
  famCount = Math.min(stats.length, Math.max(famCount, total - ownCount));

  const fam = stats.slice(0, famCount).map((r) => filled(r, vars, fillRand));
  const own = personal.slice(0, ownCount);
  const list: Reason[] = [];
  fam.forEach((r, i) => {
    list.push(r);
    if ((i === 0 || i === 2 || i === 3) && own.length) list.push(own.shift() as Reason);
  });
  list.push(...own);

  const lockedPool = shuffle((content?.locked ?? []).filter((l) => canFill(l, vars)), pickRand);
  const lockedCount = MIN_LOCKED + Math.floor(pickRand() * (MAX_LOCKED - MIN_LOCKED + 1));
  const locked = lockedPool.slice(0, lockedCount).map((l) => ({ label: fill(l, vars, fillRand) }));

  const tier = tierOf(value);
  const lines = (tier?.lines ?? []).filter((l) => canFill(l, vars));
  const line = lines.length ? fill(lines[Math.floor(pickRand() * lines.length)], vars, fillRand) : "";

  return {
    score: value,
    verdict: { label: tier?.label ?? "", line },
    reasons: list.slice(0, MAX_REASONS),
    locked,
  };
}
