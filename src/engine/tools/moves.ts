import { Engine } from "../engine";
import { BOOK_GROUNDS, PREMIUM, SEAT_GROUNDS, seatPremium } from "../model";
import { FAMILIES, LEVELS } from "../schema";
import { workload } from "./workload";

const TIERS: [number, number, string][] = [
  [0, 14, "Raw"],
  [15, 29, "Rare"],
  [30, 44, "Medium Rare"],
  [45, 59, "Medium"],
  [60, 74, "Medium Well"],
  [75, 89, "Well Done"],
  [90, 100, "Charred"],
];

type Row = { title: string; family: string; weight: number; soc: string; occ: number; level: number; before: number; after: number };

function quantile(sorted: number[], q: number): number {
  if (!sorted.length) return NaN;
  const i = (sorted.length - 1) * q;
  const a = Math.floor(i);
  const b = Math.min(sorted.length - 1, a + 1);
  return sorted[a] + (sorted[b] - sorted[a]) * (i - a);
}

export function why(engine: Engine, occ: number, level: number): string {
  const ref = engine.ref;
  const o = ref.occ;
  const parts: string[] = [];
  const grade = ref.occGrade[occ];
  if (o.machQ[occ] >= 0.005) parts.push(o.mach[occ] === o.mach[occ] ? `machines: ${(o.mach[occ] * 100).toFixed(0)}% of the week rated machine work, substitution cited for ${(o.deploy[occ] * 100).toFixed(0)}% of jobs` : "machines (group mean)");
  if (grade === 0) parts.push("commodity contact: no premium");
  else {
    const seat: string[] = [];
    if (o.seatCare[occ] > 0 && o.careImp[occ] === o.careImp[occ]) seat.push(`care ${o.careImp[occ].toFixed(1)} of 5`);
    if (o.licShare[occ] > 0 && PREMIUM.licensed[level]) seat.push(`licence ${o.licShare[occ].toFixed(0)}%`);
    const held = seatPremium(o.seatCare[occ], o.seatHeld[occ], level);
    const ground = ref.occPremiumGround.get(occ);
    if (grade > 0 && SEAT_GROUNDS.includes(ground) && PREMIUM.licensed[level]) seat.push(`grade ${grade} ${ground}`);
    if (held >= 0.005) parts.push(`seat ${(held * 100).toFixed(0)}%${seat.length ? ` (${seat.join(", ")})` : " (group mean)"}`);
    const book: string[] = [];
    if (o.advIdx[occ] > 0) book.push(`advisory index ${o.advIdx[occ].toFixed(2)}`);
    if (grade > 0 && BOOK_GROUNDS.includes(ground)) book.push(`grade ${grade} ${ground}`);
    if (o.book[occ] >= 0.005) parts.push(`book ${(o.book[occ] * 100).toFixed(0)}% at ${(PREMIUM.own[level] * 100).toFixed(0)}% ownership${book.length ? ` (${book.join(", ")})` : " (group mean)"}`);
  }
  return parts.join("; ") || "no term applies";
}

export function withoutNewTerms(engine: Engine): Engine {
  const o = engine.ref.occ;
  for (const col of [o.seatCare, o.seatHeld, o.book, o.machQ]) col.fill(0);
  return engine;
}

export function moves(before: { store: string; id?: string; strip?: boolean }, after: { store: string; id?: string }, top = 20, opts: { root?: string; mixed?: number } = {}): string {
  const opened = Engine.open(before.store, { live: false, watch: false, id: before.id });
  const b = Engine.open(after.store, { live: false, watch: false, id: after.id });
  if (!opened || !b) throw new Error("both snapshots must open");
  const a = before.strip ? withoutNewTerms(opened) : opened;
  const lines: string[] = [];
  const say = (s = ""): void => void lines.push(s);
  say(`before ${a.ref.id}${before.strip ? " with the human premium and the machine term switched off" : ""}, after ${b.ref.id}`);
  const rows: Row[] = [];
  const ref = b.ref;
  for (let r = 0; r < ref.roleRows; r++) {
    if (!ref.roleIsTitle[r]) continue;
    const title = ref.roleTitle.get(r);
    const family = FAMILIES[ref.roleFamily[r]];
    const request = { company: { name: "" }, role: { name: title, family }, school: { name: "" }, degree: { name: "" }, gpa: null, past: [] };
    const was = a.detail(request);
    const now = b.detail(request);
    rows.push({ title, family, weight: ref.roleWeight[r], soc: now.response.position.soc, occ: now.scored.position.occ, level: now.scored.position.level, before: was.scored.position.score, after: now.scored.position.score });
  }
  const stats = (pick: (r: Row) => number): string => {
    const s = rows.map(pick).sort((x, y) => x - y);
    return `median ${quantile(s, 0.5).toFixed(1)}  p10 ${quantile(s, 0.1).toFixed(1)}  p25 ${quantile(s, 0.25).toFixed(1)}  p75 ${quantile(s, 0.75).toFixed(1)}  p90 ${quantile(s, 0.9).toFixed(1)}  max ${s[s.length - 1].toFixed(1)}`;
  };
  say(`\n${rows.length} index titles, position score`);
  say(`  before  ${stats((r) => r.before)}`);
  say(`  after   ${stats((r) => r.after)}`);
  say(`\ntier        before          after`);
  for (const [lo, hi, label] of TIERS) {
    const count = (pick: (r: Row) => number): number => rows.filter((r) => Math.round(pick(r)) >= lo && Math.round(pick(r)) <= hi).length;
    const x = count((r) => r.before);
    const y = count((r) => r.after);
    say(`  ${label.padEnd(12)} ${String(x).padStart(5)} ${((100 * x) / rows.length).toFixed(1).padStart(5)}%   ${String(y).padStart(5)} ${((100 * y) / rows.length).toFixed(1).padStart(5)}%`);
  }
  let moved = 0;
  let sum = 0;
  let big = 0;
  for (const r of rows) {
    const by = Math.abs(r.after - r.before);
    sum += by;
    if (by >= 0.5) moved++;
    if (by > 10) big++;
  }
  say(`\n${moved} titles moved half a point or more; mean move ${(sum / rows.length).toFixed(2)}; ${big} moved more than 10`);
  say(`\nby seniority (median before, after)`);
  LEVELS.forEach((lv, i) => {
    const list = rows.filter((r) => r.level === i);
    const x = list.map((r) => r.before).sort((p, q) => p - q);
    const y = list.map((r) => r.after).sort((p, q) => p - q);
    say(`  ${lv.padEnd(10)} ${String(list.length).padStart(5)}  ${quantile(x, 0.5).toFixed(1).padStart(5)} ${quantile(y, 0.5).toFixed(1).padStart(5)}`);
  });
  say(`\nby family (weighted mean before, after)`);
  for (const f of FAMILIES) {
    const list = rows.filter((r) => r.family === f);
    const w = list.reduce((n, r) => n + r.weight, 0) || 1;
    say(`  ${f.padEnd(12)} ${(list.reduce((n, r) => n + r.before * r.weight, 0) / w).toFixed(1).padStart(5)} ${(list.reduce((n, r) => n + r.after * r.weight, 0) / w).toFixed(1).padStart(5)}`);
  }
  const positions = new Map<string, Row & { titles: number }>();
  for (const r of rows) {
    const key = `${r.soc}:${r.level}`;
    const held = positions.get(key);
    if (!held) positions.set(key, { ...r, titles: 1 });
    else {
      held.titles++;
      if (r.weight > held.weight) {
        held.title = r.title;
        held.weight = r.weight;
      }
    }
  }
  const ranked = [...positions.values()].sort((x, y) => x.after - x.before - (y.after - y.before));
  const show = (r: Row & { titles: number }): string => `  ${(r.after - r.before >= 0 ? "+" : "") + (r.after - r.before).toFixed(1)}`.padEnd(9) + `${r.before.toFixed(1).padStart(5)} -> ${r.after.toFixed(1).padStart(5)}  ${r.title} (${r.soc}, ${LEVELS[r.level]}${r.titles > 1 ? `, ${r.titles} titles` : ""}): ${why(b, r.occ, r.level)}`;
  say(`\nlargest falls, one line per position`);
  for (const r of ranked.slice(0, top)) say(show(r));
  say(`\nlargest rises, one line per position`);
  for (const r of ranked.slice(-top).reverse()) say(show(r));
  if (opts.root && opts.mixed) {
    const requests = workload(opts.root, opts.mixed);
    const tally = (engine: Engine): { scores: number[]; parts: number[][] } => {
      const scores: number[] = [];
      const parts: number[][] = [[], [], []];
      for (const r of requests) {
        const d = engine.detail(r);
        scores.push(d.response.score);
        parts[0].push(d.response.parts.company);
        parts[1].push(d.response.parts.place);
        parts[2].push(d.response.parts.person);
      }
      return { scores, parts };
    };
    const x = tally(a);
    const y = tally(b);
    say(`\n${requests.length} mixed requests, final score with modifiers`);
    const line = (t: { scores: number[]; parts: number[][] }): string => {
      const s = t.scores.slice().sort((p, q) => p - q);
      const shares = TIERS.map(([lo, hi]) => `${((100 * s.filter((v) => v >= lo && v <= hi).length) / s.length).toFixed(1)}%`).join(" ");
      const span = (list: number[]): string => {
        let lo = Infinity;
        let hi = -Infinity;
        let sum = 0;
        for (const v of list) {
          if (v < lo) lo = v;
          if (v > hi) hi = v;
          sum += Math.abs(v);
        }
        return `${lo} to ${hi >= 0 ? "+" : ""}${hi} (${(sum / list.length).toFixed(1)})`;
      };
      return `median ${quantile(s, 0.5).toFixed(0)}  tiers ${shares}  company ${span(t.parts[0])}  place ${span(t.parts[1])}  person ${span(t.parts[2])}`;
    };
    say(`  before  ${line(x)}`);
    say(`  after   ${line(y)}`);
  }
  a.close();
  b.close();
  return lines.join("\n");
}
