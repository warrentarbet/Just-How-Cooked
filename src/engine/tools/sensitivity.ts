import { Engine } from "../engine";
import { PREMIUM, bookPremium, heldPremium, makeParams, type Params } from "../model";
import { FAMILIES } from "../schema";

const NAMED = ["Plumber", "Registered Nurse", "Staff Software Engineer", "Paralegal", "Junior Copywriter", "Financial Advisor", "Financial Advisor Trainee", "Cashier"];

type Change = { name: string; apply: (e: Engine) => void; undo?: () => void };

function quantile(sorted: number[], q: number): number {
  const i = (sorted.length - 1) * q;
  const a = Math.floor(i);
  const b = Math.min(sorted.length - 1, a + 1);
  return sorted[a] + (sorted[b] - sorted[a]) * (i - a);
}

function params(e: Engine, change: (p: Params) => void): void {
  const p: Params = { ...e.params, hours: e.params.hours.slice(), cost: e.params.cost.slice() };
  change(p);
  e.params = p;
}

function scale(col: Float32Array, k: number): void {
  for (let i = 0; i < col.length; i++) col[i] *= k;
}

function discount(e: Engine, k: number): void {
  const o = e.ref.occ;
  for (let i = 0; i < e.ref.occRows; i++) {
    o.seatCare[i] = 1 - Math.pow(1 - o.seatCare[i], k);
    o.seatHeld[i] = 1 - Math.pow(1 - o.seatHeld[i], k);
    o.book[i] = 1 - Math.pow(1 - o.book[i], k);
  }
}

function regrade(e: Engine, step: number): void {
  const ref = e.ref;
  const o = ref.occ;
  for (let i = 0; i < ref.detailed; i++) {
    const g = ref.occGrade[i];
    if (g <= 0) continue;
    const next = Math.max(1, Math.min(3, g + step));
    const ground = ref.occPremiumGround.get(i);
    o.seatHeld[i] = heldPremium(o.licShare[i] / 100, next, ground);
    o.book[i] = bookPremium(o.advIdx[i], next, ground);
  }
}

export function sensitivity(store: string, id?: string): string {
  const own = PREMIUM.own as unknown as number[];
  const entry = own[1];
  const changes: Change[] = [
    { name: "as published", apply: () => undefined },
    { name: "reliability today only, no window", apply: (e) => params(e, (p) => (p.window = 0)) },
    { name: "window of one year", apply: (e) => params(e, (p) => (p.window = 365)) },
    { name: "window of three years", apply: (e) => params(e, (p) => (p.window = 1095)) },
    { name: "unit of work one step longer", apply: (e) => e.ref.occ.jz.forEach((v, i, a) => (a[i] = v + 1)) },
    { name: "unit of work one step shorter", apply: (e) => e.ref.occ.jz.forEach((v, i, a) => (a[i] = v - 1)) },
    { name: "no extrapolation past the last measurement", apply: (e) => (e.params = makeParams(e.ref.model, e.ref.model.horizon.measured)) },
    { name: "horizon halved", apply: (e) => params(e, (p) => (p.hours = p.hours.map((h) => h / 2))) },
    { name: "horizon doubled", apply: (e) => params(e, (p) => (p.hours = p.hours.map((h) => h * 2))) },
    { name: "doubling time of 200 days from here", apply: (e) => params(e, (p) => (p.growth = (p.exponent * Math.LN2) / 200)) },
    { name: "no complementarity discount", apply: (e) => e.ref.occ.consC.set(e.ref.occ.cons) },
    { name: "exposure floor 0.3", apply: (e) => e.ref.occ.consC.forEach((c, i, a) => (a[i] = (0.3 + 0.7 * c - 0.5) / 0.5)) },
    { name: "exposure floor 0.7", apply: (e) => e.ref.occ.consC.forEach((c, i, a) => (a[i] = (0.7 + 0.3 * c - 0.5) / 0.5)) },
    { name: "token use or prices times four", apply: (e) => params(e, (p) => (p.cost = p.cost.map((c) => c * 4))) },
    { name: "token use or prices divided by four", apply: (e) => params(e, (p) => (p.cost = p.cost.map((c) => c / 4))) },
    { name: "no cost test", apply: (e) => params(e, (p) => (p.cost = p.cost.map(() => 0))) },
    { name: "wages halved", apply: (e) => [e.ref.occ.lv1, e.ref.occ.lv2, e.ref.occ.lv3, e.ref.occ.lv4].forEach((c) => scale(c, 0.5)) },
    { name: "no outlook term", apply: (e) => e.ref.occ.chg.fill(0) },
    { name: "no human premium", apply: (e) => [e.ref.occ.seatCare, e.ref.occ.seatHeld, e.ref.occ.book].forEach((c) => c.fill(0)) },
    { name: "human premium at half strength", apply: (e) => discount(e, 0.5) },
    { name: "human premium at one and a half strength", apply: (e) => discount(e, 1.5) },
    { name: "no editorial grades, survey and licence only", apply: (e) => regradeNone(e) },
    { name: "every editorial grade one step lower", apply: (e) => regrade(e, -1) },
    { name: "every editorial grade one step higher", apply: (e) => regrade(e, 1) },
    { name: "an entry-level seat carries half the book", apply: () => (own[1] = 0.5), undo: () => (own[1] = entry) },
    { name: "no machine term", apply: (e) => e.ref.occ.machQ.fill(0) },
    { name: "machines counted wherever rated, cited or not", apply: (e) => e.ref.occ.machReady.forEach((v, i) => v === v && (e.ref.occ.machQ[i] = v)) },
    { name: "machines at full rating, no deployed-systems weight", apply: (e) => e.ref.occ.mach.forEach((v, i) => v === v && (e.ref.occ.machQ[i] = v * (e.ref.occ.deploy[i] || 0))) },
  ];
  const lines: string[] = [];
  let base: number[] = [];
  for (const change of changes) {
    const e = Engine.open(store, { live: false, watch: false, id });
    if (!e) throw new Error("no reference snapshot");
    if (!lines.length) lines.push(`snapshot ${e.ref.id}`, `change | median | mean move | largest move | ${NAMED.join(", ")}`);
    change.apply(e);
    const ref = e.ref;
    const scores: number[] = [];
    for (let r = 0; r < ref.roleRows; r++) {
      if (!ref.roleIsTitle[r]) continue;
      scores.push(e.detail({ company: { name: "" }, role: { name: ref.roleTitle.get(r), family: FAMILIES[ref.roleFamily[r]] }, school: { name: "" }, degree: { name: "" }, gpa: null, past: [] }).scored.position.score);
    }
    if (!base.length) base = scores;
    let sum = 0;
    let top = 0;
    for (let i = 0; i < scores.length; i++) {
      const by = scores[i] - base[i];
      sum += Math.abs(by);
      if (Math.abs(by) > Math.abs(top)) top = by;
    }
    const named = NAMED.map((role) => Math.round(e.detail({ company: { name: "" }, role: { name: role }, school: { name: "" }, degree: { name: "" }, gpa: null, past: [] }).scored.position.score));
    const sorted = scores.slice().sort((a, b) => a - b);
    lines.push(`${change.name} | ${quantile(sorted, 0.5).toFixed(1)} | ${(sum / scores.length).toFixed(1)} | ${top >= 0 ? "+" : ""}${top.toFixed(1)} | ${named.join(", ")}`);
    change.undo?.();
    e.close();
  }
  return lines.join("\n");
}

function regradeNone(e: Engine): void {
  const ref = e.ref;
  const o = ref.occ;
  for (let i = 0; i < ref.detailed; i++) {
    if (ref.occGrade[i] <= 0) continue;
    o.seatHeld[i] = heldPremium(o.licShare[i] / 100, -1, "");
    o.book[i] = bookPremium(o.advIdx[i], -1, "");
  }
}
