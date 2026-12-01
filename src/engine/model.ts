import type { ModelMeta, Ref } from "./ref";
import { BASE_JOB_ZONE, EXPOSURE_FLOOR, OUTLOOK_CAP, SPAN_HOURS, WINDOW_DAYS } from "./schema";

export type Params = {
  asOfDay: number;
  hours: number[];
  cost: number[];
  exponent: number;
  growth: number;
  window: number;
  spread: number;
  mix: number[][];
};

export type Position = {
  occ: number;
  level: number;
  score: number;
  open: number;
  keep: number;
  seat: number;
  book: number;
  own: number;
  machine: number;
  raw: number;
  exposure: number;
  capability: number;
  consensus: number;
  reliability: number;
  costWin: number;
  outlook: number;
  tier: number;
  span: number;
  spanHours: number;
  wage: number;
  agentCost: number;
};

export const PREMIUM = {
  care: 0.2,
  licence: 0.2,
  advisory: 0.25,
  grade: [0, 0.2, 0.4, 0.6],
  floor: 1 / 3,
  own: [0, 0.25, 1, 1, 1, 1],
  licensed: [0, 1, 1, 1, 1, 1],
  held: 0.5,
  years: 5,
  importanceFrom: 3.5,
  importanceTo: 4.5,
  discretionSpan: 2,
} as const;
export const RUNWAY = { markHours: 8, floor: 60, monthDays: 365.25 / 12 } as const;
export const GRADE_NONE = -1;
export const GRADE_COMMODITY = 0;
export const SEAT_GROUNDS: readonly string[] = ["health", "children", "liberty"];
export const BOOK_GROUNDS: readonly string[] = ["money", "relationship"];

const DAY_MS = 86_400_000;
const MIN_WAGE = 7.25;

export function clamp(v: number, lo: number, hi: number): number {
  return v < lo ? lo : v > hi ? hi : v;
}

const days = new Map<string, number>();

export function dayOf(date: string): number {
  let d = days.get(date);
  if (d === undefined) {
    d = Math.floor(Date.parse(`${date}T00:00:00Z`) / DAY_MS);
    if (days.size > 4096) days.clear();
    days.set(date, d);
  }
  return d;
}

export function normalCdf(z: number): number {
  const x = Math.abs(z) / Math.SQRT2;
  const t = 1 / (1 + 0.3275911 * x);
  const erf = 1 - ((((1.061405429 * t - 1.453152027) * t + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x);
  return z >= 0 ? 0.5 * (1 + erf) : 0.5 * (1 - erf);
}

export function importanceIndex(v: number): number {
  return v === v ? clamp((v - PREMIUM.importanceFrom) / (PREMIUM.importanceTo - PREMIUM.importanceFrom), 0, 1) : 0;
}

export function advisoryIndex(relationships: number, advice: number, freedom: number, priorities: number, repeat: number): number {
  const discretion = freedom === freedom && priorities === priorities && repeat === repeat ? clamp(((freedom + priorities) / 2 - repeat) / PREMIUM.discretionSpan, 0, 1) : 0;
  return Math.sqrt(importanceIndex(relationships) * importanceIndex(advice)) * discretion;
}

export function carePremium(careIndex: number, grade: number): number {
  return grade === GRADE_COMMODITY || !(careIndex > 0) ? 0 : PREMIUM.care * clamp(careIndex, 0, 1);
}

function stated(grade: number, applies: boolean): number {
  return applies && grade > 0 ? PREMIUM.grade[Math.min(grade, PREMIUM.grade.length - 1)] : 0;
}

export function heldPremium(licenceShare: number, grade: number, ground: string): number {
  if (grade === GRADE_COMMODITY) return 0;
  const licence = licenceShare > 0 ? PREMIUM.licence * clamp(licenceShare, 0, 1) : 0;
  return 1 - (1 - licence) * (1 - stated(grade, SEAT_GROUNDS.includes(ground)));
}

export function seatPremium(care: number, held: number, level: number): number {
  return 1 - (1 - care) * (1 - held * PREMIUM.licensed[level]);
}

export function bookPremium(advisory: number, grade: number, ground: string): number {
  if (grade === GRADE_COMMODITY) return 0;
  const read = advisory > 0 ? PREMIUM.advisory * clamp(advisory, 0, 1) : 0;
  return 1 - (1 - read) * (1 - stated(grade, BOOK_GROUNDS.includes(ground)));
}

export function keepShare(seat: number, book: number, own: number): number {
  const keep = (1 - seat) * (1 - book * own);
  return keep > PREMIUM.floor ? keep : PREMIUM.floor;
}

export function earnedShare(years: number): number {
  return PREMIUM.held + (1 - PREMIUM.held) * clamp(years / PREMIUM.years, 0, 1);
}

export function makeParams(model: ModelMeta, asOf: string = model.asOf): Params {
  const asOfDay = dayOf(asOf);
  const lag = asOfDay - dayOf(model.horizon.measured);
  const exponent = model.horizon.exponent;
  return {
    asOfDay,
    hours: model.tiers.map((t) => model.horizon.hours * Math.pow(2, (lag - t.lagDays) / model.horizon.doublingDays)),
    cost: model.tiers.map((t) => t.costPerHour),
    exponent,
    growth: (exponent * Math.LN2) / model.horizon.doublingDays,
    window: WINDOW_DAYS,
    spread: model.tokens.spreadLog10,
    mix: model.levelMix,
  };
}

export function successAt(hours: number, horizon: number, exponent: number): number {
  return 1 / (1 + Math.pow(hours / horizon, exponent));
}

export function reliability(hours: number, horizon: number, p: Params): number {
  const u = Math.pow(hours / horizon, p.exponent);
  const kw = p.growth * p.window;
  if (!(kw > 1e-9)) return 1 / (1 + u);
  return Math.log((Math.exp(kw) + u) / (1 + u)) / kw;
}

export function costWin(wage: number, share: number, cost: number, spread: number): number {
  if (!(cost > 0)) return 1;
  const ratio = (wage * share) / cost;
  if (!(ratio > 0)) return 0;
  return normalCdf(Math.log10(ratio) / spread);
}

export function fitDay(hours: number, model: ModelMeta): number {
  return dayOf(model.horizon.measured) + model.horizon.doublingDays * Math.log2(hours / model.horizon.hours);
}

export function spanIndex(level: number, jobZone: number): number {
  return clamp(level + Math.round(jobZone) - BASE_JOB_ZONE, 0, SPAN_HOURS.length - 1);
}

export function levelWage(mix: number[], l1: number, l2: number, l3: number, l4: number): number {
  return mix[0] * l1 + mix[1] * l2 + mix[2] * l3 + mix[3] * l4;
}

export function core(capability: number, consensus: number, hours: number, wage: number, change: number, p: Params, out: Position, machine = 0): number {
  const exposure = capability * (EXPOSURE_FLOOR + (1 - EXPOSURE_FLOOR) * consensus);
  let best = -1;
  let bestA = 0;
  let bestK = 0;
  let tier = 0;
  for (let t = 0; t < p.hours.length; t++) {
    const a = reliability(hours, p.hours[t], p);
    const k = costWin(wage, a, p.cost[t], p.spread);
    if (a * k > best) {
      best = a * k;
      bestA = a;
      bestK = k;
      tier = t;
    }
  }
  const outlook = 1 + clamp(-change / 100, -OUTLOOK_CAP, OUTLOOK_CAP);
  const raw = clamp((exposure * best + machine) * outlook, 0, 1);
  out.machine = machine;
  out.exposure = exposure;
  out.capability = capability;
  out.consensus = consensus;
  out.reliability = bestA;
  out.costWin = bestK;
  out.outlook = outlook;
  out.tier = tier;
  out.spanHours = hours;
  out.wage = wage;
  out.agentCost = bestA > 0 ? p.cost[tier] / bestA : p.cost[tier];
  out.raw = raw;
  out.open = raw * 100;
  out.score = out.open * out.keep;
  return out.score;
}

export function blank(): Position {
  return { occ: -1, level: 0, score: 0, open: 0, keep: 1, seat: 0, book: 0, own: 1, machine: 0, raw: 0, exposure: 0, capability: 0, consensus: 0, reliability: 0, costWin: 0, outlook: 1, tier: 0, span: 0, spanHours: 0, wage: 0, agentCost: 0 };
}

export function nationalWage(ref: Ref, occ: number, level: number, p: Params): number {
  const o = ref.occ;
  const w = levelWage(p.mix[level], o.lv1[occ], o.lv2[occ], o.lv3[occ], o.lv4[occ]);
  return w > MIN_WAGE ? w : MIN_WAGE;
}

export function stateWage(ref: Ref, occ: number, level: number, state: number, p: Params): number {
  if (occ >= ref.detailed || state < 0) return NaN;
  const at = (state * ref.detailed + occ) * 4;
  const lv = ref.stateLv;
  const w = levelWage(p.mix[level], lv[at], lv[at + 1], lv[at + 2], lv[at + 3]);
  return w > MIN_WAGE ? w : NaN;
}

export function areaWage(ref: Ref, occ: number, level: number, area: number, p: Params): number {
  if (occ >= ref.detailed || area < 0) return NaN;
  const at = (area * ref.detailed + occ) * 4;
  const lv = ref.areaLv;
  if (!lv[at]) return NaN;
  const w = levelWage(p.mix[level], lv[at], lv[at + 1], lv[at + 2], lv[at + 3]) / 100;
  return w > MIN_WAGE ? w : NaN;
}

export function position(ref: Ref, occ: number, level: number, p: Params, out: Position, wage = NaN): number {
  const o = ref.occ;
  const span = spanIndex(level, o.jz[occ]);
  const task = o.ltask[occ] > 0 ? o.ltask[occ] : 1;
  const hours = span === 0 ? task : Math.max(SPAN_HOURS[span], task);
  const w = wage === wage ? wage : nationalWage(ref, occ, level, p);
  out.occ = occ;
  out.level = level;
  out.span = span;
  out.seat = seatPremium(o.seatCare[occ], o.seatHeld[occ], level);
  out.book = o.book[occ];
  out.own = PREMIUM.own[level];
  out.keep = keepShare(out.seat, out.book, out.own);
  return core(o.x[occ], o.consC[occ], hours, w, o.chg[occ], p, out, o.machQ[occ]);
}

export function rescore(ref: Ref, base: Position, wage: number, p: Params, out: Position): number {
  const o = ref.occ;
  const occ = base.occ;
  out.occ = occ;
  out.level = base.level;
  out.span = base.span;
  out.seat = base.seat;
  out.book = base.book;
  out.own = base.own;
  out.keep = base.keep;
  return core(o.x[occ], o.consC[occ], base.spanHours, wage, o.chg[occ], p, out, o.machQ[occ]);
}

export type Runway = { low: number; high: number };

export function runway(ref: Ref, base: Position, p: Params, scratch: Position): Runway | null {
  const h = ref.model.horizon;
  const lo = h.doublingLow;
  const hi = h.doublingHigh;
  if (lo === undefined || hi === undefined || !(lo > 0) || !(hi >= lo)) return null;
  if (!(base.spanHours > RUNWAY.markHours)) return base.score >= RUNWAY.floor ? { low: 0, high: 0 } : null;
  const o = ref.occ;
  const occ = base.occ;
  scratch.keep = base.keep;
  const marked = core(o.x[occ], o.consC[occ], RUNWAY.markHours, base.wage, o.chg[occ], p, scratch, o.machQ[occ]);
  if (!(marked >= RUNWAY.floor)) return null;
  const doublings = Math.log2(base.spanHours / RUNWAY.markHours);
  return { low: Math.round((doublings * lo) / RUNWAY.monthDays), high: Math.round((doublings * hi) / RUNWAY.monthDays) };
}

export function midpointScale(score: number): number {
  return (score * (100 - score)) / 2500;
}
