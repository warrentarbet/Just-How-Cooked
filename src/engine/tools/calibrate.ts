import fs from "node:fs";
import path from "node:path";
import { Engine } from "../engine";
import { blank } from "../model";
import { FAMILIES, LEVELS, SPAN_NAMES } from "../schema";

export type SanityCase = { role: string; lo: number; hi: number; why: string; revised?: { lo: number; hi: number; finding: string } };
export type SanityOrder = { above: string; below: string; why: string; finding?: string };
export type SanityFile = { cases: SanityCase[]; orders: SanityOrder[] };

const TIERS: [number, number, string][] = [
  [0, 14, "Raw"],
  [15, 29, "Rare"],
  [30, 44, "Medium Rare"],
  [45, 59, "Medium"],
  [60, 74, "Medium Well"],
  [75, 89, "Well Done"],
  [90, 100, "Charred"],
];

export function loadSanity(root: string): SanityFile {
  return JSON.parse(fs.readFileSync(path.join(root, "src/engine/test/sanity.json"), "utf8")) as SanityFile;
}

export function scoreRole(engine: Engine, role: string): { score: number; soc: string; level: number; detail: ReturnType<typeof blank> } {
  const d = engine.detail({ company: { name: "" }, role: { name: role }, school: { name: "" }, degree: { name: "" }, gpa: null, past: [] });
  return { score: d.scored.position.score, soc: d.response.position.soc, level: d.scored.position.level, detail: d.scored.position };
}

function quantile(sorted: number[], q: number): number {
  if (!sorted.length) return NaN;
  const i = (sorted.length - 1) * q;
  const a = Math.floor(i);
  const b = Math.min(sorted.length - 1, a + 1);
  return sorted[a] + (sorted[b] - sorted[a]) * (i - a);
}

export function calibrate(root: string, opts: { verbose?: boolean; id?: string; store?: string } = {}): { text: string; passedOriginal: number; passedRevised: number; cases: number; ordersHeld: number; orders: number } {
  const engine = Engine.open(opts.store ?? process.env.JHC_STORE ?? path.join(root, "data/engine/store"), { live: false, watch: false, id: opts.id });
  if (!engine) throw new Error("no reference snapshot; run scripts/engine/compile.mjs first");
  const ref = engine.ref;
  const lines: string[] = [];
  const say = (s = ""): void => void lines.push(s);
  say(`snapshot ${ref.id}, as of ${ref.asOf}`);

  const rows: { title: string; family: string; weight: number; score: number; soc: string; level: number }[] = [];
  let grouped = 0;
  for (let r = 0; r < ref.roleRows; r++) {
    if (!ref.roleIsTitle[r]) continue;
    const title = ref.roleTitle.get(r);
    const family = FAMILIES[ref.roleFamily[r]];
    const d = engine.detail({ company: { name: "" }, role: { name: title, family }, school: { name: "" }, degree: { name: "" }, gpa: null, past: [] });
    if (d.role.degraded) grouped++;
    rows.push({ title, family, weight: ref.roleWeight[r], score: d.scored.position.score, soc: d.response.position.soc, level: d.scored.position.level });
  }
  const scores = rows.map((r) => r.score).sort((a, b) => a - b);
  say(`\nrole index: ${rows.length} titles scored nationally, ${grouped} of them at their occupation group because the title maps with confidence under 0.3`);
  say(`  min ${scores[0].toFixed(1)}  p10 ${quantile(scores, 0.1).toFixed(1)}  p25 ${quantile(scores, 0.25).toFixed(1)}  median ${quantile(scores, 0.5).toFixed(1)}  p75 ${quantile(scores, 0.75).toFixed(1)}  p90 ${quantile(scores, 0.9).toFixed(1)}  max ${scores[scores.length - 1].toFixed(1)}`);
  const totalWeight = rows.reduce((n, r) => n + r.weight, 0);
  for (const [lo, hi, label] of TIERS) {
    const inTier = rows.filter((r) => Math.round(r.score) >= lo && Math.round(r.score) <= hi);
    say(`  ${label.padEnd(12)} ${String(inTier.length).padStart(5)} titles ${((100 * inTier.length) / rows.length).toFixed(1).padStart(5)}%   ${((100 * inTier.reduce((n, r) => n + r.weight, 0)) / totalWeight).toFixed(1).padStart(5)}% of search weight`);
  }
  say(`\nby family (weighted mean, p10, median, p90, least and most cooked title)`);
  const families = FAMILIES.map((f) => {
    const list = rows.filter((r) => r.family === f).sort((a, b) => a.score - b.score);
    const w = list.reduce((n, r) => n + r.weight, 0);
    return { f, list, mean: list.reduce((n, r) => n + r.score * r.weight, 0) / (w || 1) };
  }).sort((a, b) => b.mean - a.mean);
  for (const { f, list, mean } of families) {
    const s = list.map((r) => r.score);
    say(`  ${f.padEnd(12)} ${String(list.length).padStart(4)}  ${mean.toFixed(1).padStart(5)}  ${quantile(s, 0.1).toFixed(1).padStart(5)} ${quantile(s, 0.5).toFixed(1).padStart(5)} ${quantile(s, 0.9).toFixed(1).padStart(5)}   ${list[0].title} ${list[0].score.toFixed(0)} | ${list[list.length - 1].title} ${list[list.length - 1].score.toFixed(0)}`);
  }
  say(`\nby seniority (titles, median)`);
  LEVELS.forEach((lv, i) => {
    const s = rows.filter((r) => r.level === i).map((r) => r.score).sort((a, b) => a - b);
    say(`  ${lv.padEnd(10)} ${String(s.length).padStart(5)}  ${quantile(s, 0.5).toFixed(1).padStart(5)}`);
  });
  const ranked = rows.slice().sort((a, b) => b.score - a.score);
  say(`\nmost cooked`);
  for (const r of ranked.slice(0, 15)) say(`  ${r.score.toFixed(1).padStart(5)}  ${r.title} (${r.soc}, ${LEVELS[r.level]})`);
  say(`least cooked`);
  for (const r of ranked.slice(-10)) say(`  ${r.score.toFixed(1).padStart(5)}  ${r.title} (${r.soc}, ${LEVELS[r.level]})`);

  const sanity = loadSanity(root);
  const got = new Map<string, number>();
  let passedOriginal = 0;
  let passedRevised = 0;
  say(`\nsanity cases (expected range as first written; R marks a revised expectation)`);
  for (const c of sanity.cases) {
    const r = scoreRole(engine, c.role);
    got.set(c.role, r.score);
    const original = r.score >= c.lo && r.score <= c.hi;
    const range = c.revised ?? c;
    const now = r.score >= range.lo && r.score <= range.hi;
    if (original) passedOriginal++;
    if (now) passedRevised++;
    if (opts.verbose || !original) say(`  ${original ? "ok  " : now ? "R   " : "FAIL"} ${c.role.padEnd(34)} ${r.score.toFixed(1).padStart(5)}  [${c.lo}-${c.hi}]${c.revised ? ` -> [${c.revised.lo}-${c.revised.hi}]` : ""}  ${r.soc} ${LEVELS[r.level]} span ${SPAN_NAMES[r.detail.span]} x=${r.detail.capability.toFixed(2)} c=${r.detail.consensus.toFixed(2)} a=${r.detail.reliability.toFixed(2)} k=${r.detail.costWin.toFixed(2)} o=${r.detail.outlook.toFixed(2)} m=${r.detail.machine.toFixed(2)} keep=${r.detail.keep.toFixed(2)}`);
  }
  let ordersHeld = 0;
  for (const o of sanity.orders) {
    const a = got.get(o.above) ?? scoreRole(engine, o.above).score;
    const b = got.get(o.below) ?? scoreRole(engine, o.below).score;
    if (a > b) ordersHeld++;
    else say(`  ${o.finding ? "R   " : "FAIL"} order: ${o.above} ${a.toFixed(1)} should be above ${o.below} ${b.toFixed(1)}`);
  }
  say(`\n${passedOriginal} of ${sanity.cases.length} cases inside the range first written; ${passedRevised} inside the current range; ${ordersHeld} of ${sanity.orders.length} orderings hold`);
  engine.close();
  return { text: lines.join("\n"), passedOriginal, passedRevised, cases: sanity.cases.length, ordersHeld, orders: sanity.orders.length };
}
