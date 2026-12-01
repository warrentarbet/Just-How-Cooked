import path from "node:path";
import { compile, report } from "../compiler/main";
import { Engine } from "../engine";
import { blank, position } from "../model";
import { LEVELS } from "../schema";
import { currentId, pruneRefs, publishRef } from "../store";
import { loadSanity, scoreRole, type SanityFile } from "./calibrate";

export const GATE = {
  casesOutside: 5,
  meanMove: 4,
  bigMove: 10,
  bigMoveShare: 0.05,
  tierShare: 0.45,
  endShare: 0.05,
  keep: 3,
};

const NAMED = ["Plumber", "Registered Nurse", "Staff Software Engineer", "Paralegal", "Junior Copywriter"];
const TIER_EDGES = [0, 15, 30, 45, 60, 75, 90, 101];

export type Judged = { failures: string[]; notes: string[] };

export function judge(next: Engine, prev: Engine | null, sanity: SanityFile): Judged {
  const failures: string[] = [];
  const notes: string[] = [];
  const ref = next.ref;
  const out = blank();
  let broken = 0;
  for (let occ = 0; occ < ref.occRows; occ++) {
    for (let level = 0; level < LEVELS.length; level++) {
      const s = position(ref, occ, level, next.params, out);
      if (!(s >= 0 && s <= 100)) broken++;
    }
  }
  if (broken) failures.push(`${broken} positions score outside 0 to 100`);

  const outside: string[] = [];
  const scores = new Map<string, number>();
  for (const c of sanity.cases) {
    const s = scoreRole(next, c.role).score;
    scores.set(c.role, s);
    const lo = c.revised?.lo ?? c.lo;
    const hi = c.revised?.hi ?? c.hi;
    if (s < lo || s > hi) outside.push(`${c.role} ${s.toFixed(1)} outside ${lo} to ${hi}`);
  }
  notes.push(`sanity cases: ${sanity.cases.length - outside.length} of ${sanity.cases.length} inside their range`);
  for (const line of outside) notes.push(`  ${line}`);
  if (outside.length > GATE.casesOutside) failures.push(`${outside.length} sanity cases left their range (more than ${GATE.casesOutside})`);

  const named = NAMED.map((role) => scores.get(role) ?? scoreRole(next, role).score);
  notes.push(`named positions: ${NAMED.map((role, i) => `${role} ${named[i].toFixed(1)}`).join(", ")}`);
  for (let i = 1; i < named.length; i++) if (!(named[i] > named[i - 1])) failures.push(`${NAMED[i]} no longer scores above ${NAMED[i - 1]}`);

  const tiers = new Array<number>(TIER_EDGES.length - 1).fill(0);
  let titles = 0;
  for (let r = 0; r < ref.roleRows; r++) {
    if (!ref.roleIsTitle[r]) continue;
    const s = Math.round(scoreRole(next, ref.roleTitle.get(r)).score);
    titles++;
    for (let t = 0; t < tiers.length; t++) if (s >= TIER_EDGES[t] && s < TIER_EDGES[t + 1]) tiers[t]++;
  }
  const shares = tiers.map((n) => n / Math.max(1, titles));
  notes.push(`index titles by tier: ${shares.map((v) => `${(v * 100).toFixed(1)}%`).join(" ")}`);
  if (Math.max(...shares) > GATE.tierShare) failures.push(`one tier holds ${(Math.max(...shares) * 100).toFixed(0)}% of the index titles`);
  if (shares[0] < GATE.endShare) failures.push(`only ${(shares[0] * 100).toFixed(1)}% of index titles score under 15`);
  if (shares[4] + shares[5] + shares[6] < GATE.endShare) failures.push(`only ${((shares[4] + shares[5] + shares[6]) * 100).toFixed(1)}% of index titles score 60 or more`);

  if (prev && prev.ref.id !== ref.id) {
    const was = blank();
    let sum = 0;
    let cells = 0;
    let big = 0;
    const moves: { text: string; by: number }[] = [];
    for (let occ = 0; occ < ref.detailed; occ++) {
      const old = prev.ref.occBySoc.get(prev.keyOf(ref.occSoc[occ]));
      if (old < 0 || old >= prev.ref.detailed) continue;
      for (let level = 0; level < LEVELS.length; level++) {
        const by = position(ref, occ, level, next.params, out) - position(prev.ref, old, level, prev.params, was);
        sum += Math.abs(by);
        cells++;
        if (Math.abs(by) > GATE.bigMove) big++;
        if (level === 2) moves.push({ text: `${ref.occTitle[occ]} ${by >= 0 ? "+" : ""}${by.toFixed(1)}`, by });
      }
    }
    const mean = sum / Math.max(1, cells);
    notes.push(`against ${prev.ref.id}: mean move ${mean.toFixed(2)} points over ${cells} positions, ${big} moved more than ${GATE.bigMove}`);
    moves.sort((a, b) => Math.abs(b.by) - Math.abs(a.by));
    for (const m of moves.slice(0, 6)) if (Math.abs(m.by) >= 0.05) notes.push(`  ${m.text}`);
    if (mean > GATE.meanMove) failures.push(`positions moved ${mean.toFixed(1)} points on average (more than ${GATE.meanMove})`);
    if (big / Math.max(1, cells) > GATE.bigMoveShare) failures.push(`${big} of ${cells} positions moved more than ${GATE.bigMove} points`);
  }
  return { failures, notes };
}

export type GateResult = { id: string; passed: boolean; published: boolean; failures: string[]; text: string };

export function gate(root: string, opts: { force?: boolean; asOf?: string; stage?: string; out?: string; quiet?: boolean } = {}): GateResult {
  const store = opts.out ?? path.join(root, "data/engine/store");
  const lines: string[] = [];
  const built = compile({ root, stage: opts.stage, out: opts.out, asOf: opts.asOf, publish: false });
  if (!opts.quiet) lines.push(report(built));
  else lines.push(`${built.id}: ${built.tables.length} tables, ${(built.bytes / 1048576).toFixed(2)} MB`);
  if (built.problems.some((p) => p.level === "error")) {
    for (const p of built.problems) if (p.level === "error") lines.push(`error: ${p.table}: ${p.message}`);
    return { id: built.id, passed: false, published: false, failures: ["the staged tables have errors"], text: lines.join("\n") };
  }
  const before = currentId(store);
  const next = Engine.open(store, { id: built.id, live: false, watch: false, verify: true });
  if (!next) return { id: built.id, passed: false, published: false, failures: ["the compiled set does not open"], text: lines.join("\n") };
  const prev = before && before !== built.id ? Engine.open(store, { id: before, live: false, watch: false }) : null;
  const judged = judge(next, prev, loadSanity(root));
  lines.push(...judged.notes);
  const passed = judged.failures.length === 0;
  for (const f of judged.failures) lines.push(`gate: ${f}`);
  let published = false;
  if (passed || opts.force) {
    if (before !== built.id) publishRef(store, built.id);
    pruneRefs(store, GATE.keep);
    published = true;
    lines.push(before === built.id ? `${built.id} is already the published set` : `published ${built.id}${passed ? "" : " despite the gate (forced)"}`);
  } else lines.push(`not published; ${before ?? "nothing"} stays live. Look at the moves above, then rerun with --force if they are real`);
  next.close();
  prev?.close();
  return { id: built.id, passed, published, failures: judged.failures, text: lines.join("\n") };
}
