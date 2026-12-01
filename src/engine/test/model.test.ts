import assert from "node:assert/strict";
import { test } from "node:test";
import { Engine } from "../engine";
import { PREMIUM, RUNWAY, blank, bookPremium, clamp, core, costWin, earnedShare, heldPremium, keepShare, makeParams, midpointScale, normalCdf, position, reliability, seatPremium, spanIndex, successAt, type Params } from "../model";
import { LEVELS, SPAN_HOURS, WINDOW_DAYS } from "../schema";
import { CAPS } from "../score";
import { calibrate, loadSanity, scoreRole } from "../tools/calibrate";
import { workload } from "../tools/workload";
import { ROOT, STORE, openEngine, request } from "./helpers";

const engine = openEngine();
const ref = engine.ref;
const params = engine.params;

function withParams(change: (p: Params) => void): Params {
  const p: Params = { ...params, hours: params.hours.slice(), cost: params.cost.slice(), mix: params.mix.map((m) => m.slice()) };
  change(p);
  return p;
}

test("the normal curve and the closed form of the reliability window are numerically right", () => {
  for (const [z, want] of [[0, 0.5], [1, 0.8413447], [-1, 0.1586553], [2, 0.9772499], [-3, 0.0013499], [0.5, 0.6914625]] as const) assert.ok(Math.abs(normalCdf(z) - want) < 2e-7, `cdf(${z})`);
  for (const hours of [0.1, 1, 8, 40, 173, 520, 2080, 4160]) {
    for (const horizon of params.hours) {
      let sum = 0;
      const steps = 20000;
      for (let i = 0; i < steps; i++) sum += successAt(hours, horizon * Math.pow(2, (((i + 0.5) / steps) * WINDOW_DAYS * params.growth) / (params.exponent * Math.LN2)), params.exponent);
      assert.ok(Math.abs(sum / steps - reliability(hours, horizon, params)) < 1e-6, `window at ${hours} h`);
    }
  }
  assert.ok(Math.abs(reliability(40, 62, withParams((p) => (p.window = 0))) - successAt(40, 62, params.exponent)) < 1e-12);
});

test("the same request gives the same response, on one engine and on two", () => {
  const other = Engine.open(STORE, { live: false, watch: false });
  assert.ok(other);
  const requests = workload(ROOT, 400, 7);
  for (const r of requests) {
    const a = JSON.stringify(engine.detail(r).response);
    assert.equal(JSON.stringify(engine.detail(r).response), a);
    assert.equal(JSON.stringify(other.detail(r).response), a);
  }
  other.close();
});

test("every position in every occupation scores inside 0 to 100 and falls with seniority", () => {
  const out = blank();
  let strict = 0;
  for (let occ = 0; occ < ref.occRows; occ++) {
    let before = Infinity;
    for (let level = 0; level < LEVELS.length; level++) {
      const s = position(ref, occ, level, params, out);
      assert.ok(s >= 0 && s <= 100 && Number.isFinite(s), `${ref.occSoc[occ]} ${LEVELS[level]} = ${s}`);
      assert.ok(out.reliability > 0 && out.reliability <= 1 && out.costWin >= 0 && out.costWin <= 1);
      assert.ok(s <= before + 0.75, `${ref.occSoc[occ]} rises from ${before} to ${s} at ${LEVELS[level]}`);
      if (s < before - 1e-9) strict++;
      before = s;
    }
  }
  assert.ok(strict > ref.occRows * 3);
});

test("with the wage held fixed, a longer unit of work never raises the score", () => {
  const out = blank();
  for (let occ = 0; occ < ref.detailed; occ += 3) {
    const o = ref.occ;
    let before = Infinity;
    for (const hours of [0.25, 1, 8, 40, 173, 520, 2080, 4160]) {
      const s = core(o.x[occ], o.consC[occ], hours, 40, o.chg[occ], params, out);
      assert.ok(s <= before + 1e-9, `${ref.occSoc[occ]} at ${hours} h`);
      before = s;
    }
  }
  assert.equal(spanIndex(2, 4), 2);
  assert.equal(spanIndex(2, 2), 0);
  assert.equal(spanIndex(5, 5), SPAN_HOURS.length - 1);
  assert.ok(spanIndex(0, 1) === 0 && spanIndex(3, 5) === 4);
});

test("a higher wage never lowers the score and raises it wherever the cost test is not already won", () => {
  const out = blank();
  let rose = 0;
  let cells = 0;
  for (let occ = 0; occ < ref.detailed; occ++) {
    for (let level = 0; level < LEVELS.length; level++) {
      let before = -1;
      let first = 0;
      for (const wage of [8, 12, 18, 27, 40, 60, 90, 135, 200]) {
        const s = position(ref, occ, level, params, out, wage);
        assert.ok(s >= before - 1e-9, `${ref.occSoc[occ]} ${LEVELS[level]} at ${wage}`);
        if (before < 0) first = s;
        before = s;
      }
      cells++;
      if (before > first + 1e-6) rose++;
    }
  }
  assert.ok(rose > cells * 0.9, `${rose} of ${cells} positions respond to the wage`);
  assert.ok(costWin(60, 0.9, 3, 0.6) > costWin(20, 0.9, 3, 0.6));
  assert.equal(costWin(20, 0.9, 0, 0.6), 1);
});

test("more exposure, a longer horizon, a faster doubling time and cheaper tokens never lower a score", () => {
  const out = blank();
  const longer = withParams((p) => (p.hours = p.hours.map((h) => h * 2)));
  const faster = withParams((p) => (p.growth = p.growth * 1.5));
  const cheaper = withParams((p) => (p.cost = p.cost.map((c) => c / 4)));
  const dearer = withParams((p) => (p.cost = p.cost.map((c) => c * 20)));
  let horizonUp = 0;
  let priceUp = 0;
  let priceDown = 0;
  let cells = 0;
  for (let occ = 0; occ < ref.detailed; occ++) {
    for (let level = 0; level < LEVELS.length; level++) {
      const base = position(ref, occ, level, params, out);
      const a = position(ref, occ, level, longer, out);
      const b = position(ref, occ, level, faster, out);
      const c = position(ref, occ, level, cheaper, out);
      const d = position(ref, occ, level, dearer, out);
      assert.ok(a >= base - 1e-9 && b >= base - 1e-9 && c >= base - 1e-9 && d <= base + 1e-9, `${ref.occSoc[occ]} ${LEVELS[level]}`);
      cells++;
      if (a > base + 1e-6) horizonUp++;
      if (c > base + 1e-6) priceUp++;
      if (d < base - 1e-6) priceDown++;
    }
  }
  assert.ok(horizonUp > cells * 0.9 && priceUp > cells * 0.5 && priceDown > cells * 0.9, `${horizonUp} ${priceUp} ${priceDown} of ${cells}`);
  let before = -1;
  for (const x of [0, 0.1, 0.3, 0.5, 0.7, 0.9, 1]) {
    const s = core(x, 0.6, 40, 40, 0, params, out);
    assert.ok(s > before || (x === 0 && s === 0));
    before = s;
  }
  before = -1;
  for (const cons of [0, 0.2, 0.4, 0.6, 0.8, 1]) {
    const s = core(0.8, cons, 40, 40, 0, params, out);
    assert.ok(s > before);
    before = s;
  }
  assert.ok(core(0.8, 0.6, 40, 40, -20, params, out) > core(0.8, 0.6, 40, 40, 0, params, out));
  assert.ok(core(0.8, 0.6, 40, 40, 20, params, out) < core(0.8, 0.6, 40, 40, 0, params, out));
  assert.equal(core(0.8, 0.6, 40, 40, 80, params, out), core(0.8, 0.6, 40, 40, 15, params, out));
});

test("the sanity cases hold, with the count that held as first written", () => {
  const result = calibrate(ROOT);
  assert.equal(result.passedRevised, result.cases, result.text.split("\n").filter((l) => l.includes("FAIL")).join("\n"));
  assert.ok(result.cases >= 60);
  assert.ok(result.passedOriginal >= 59, `${result.passedOriginal} cases inside the range first written`);
  const sanity = loadSanity(ROOT);
  const scores = new Map(sanity.cases.map((c) => [c.role, scoreRole(engine, c.role).score]));
  let excused = 0;
  for (const o of sanity.orders) {
    const holds = (scores.get(o.above) as number) > (scores.get(o.below) as number);
    if (!holds) {
      assert.ok(o.finding, `${o.above} should score above ${o.below}`);
      excused++;
    }
  }
  assert.ok(excused <= 4);
  const five = ["Plumber", "Registered Nurse", "Staff Software Engineer", "Paralegal", "Junior Copywriter"].map((r) => scores.get(r) as number);
  for (let i = 1; i < five.length; i++) assert.ok(five[i] > five[i - 1] + 5, `the five named positions are in order: ${five.join(", ")}`);
});

test("the parts are whole points, bounded, and sum to the score", () => {
  const requests = workload(ROOT, 6000, 11);
  let moved = { company: 0, place: 0, person: 0 };
  for (const r of requests) {
    const d = engine.detail(r);
    const p = d.response.parts;
    assert.equal(p.position + p.company + p.place + p.person, d.response.score);
    for (const v of Object.values(p)) assert.ok(Number.isInteger(v));
    assert.ok(d.response.score >= 0 && d.response.score <= 100);
    assert.equal(p.position, Math.round(d.scored.position.score));
    const scale = midpointScale(d.scored.position.score);
    assert.ok(Math.abs(d.scored.company.raw) <= CAPS.company && Math.abs(d.scored.place.raw) <= CAPS.place && Math.abs(d.scored.person.raw) <= CAPS.person);
    assert.ok(Math.abs(d.scored.company.points) <= CAPS.company * scale + CAPS.companyPay + 1e-9);
    assert.ok(Math.abs(d.scored.place.points) <= CAPS.place * scale + CAPS.placeWage + 1e-9);
    const pos = d.scored.position;
    const standing = d.scored.person.standing;
    assert.ok(Math.abs(d.scored.person.points - standing) <= CAPS.person * scale + 1e-9);
    assert.ok(standing >= 0 && standing <= pos.open * (1 - pos.seat) * pos.book * pos.own * (1 - PREMIUM.held) + 1e-9, `standing ${standing}`);
    assert.ok(pos.score + standing <= pos.open * (1 - pos.seat) + 1e-9);
    if (d.scored.total > 0 && d.scored.total < 100) assert.ok(Math.abs(d.scored.total - (pos.score + d.scored.company.points + d.scored.place.points + d.scored.person.points)) < 1e-9);
    if (p.company) moved.company++;
    if (p.place) moved.place++;
    if (p.person) moved.person++;
    if (d.company.row < 0) assert.equal(p.company, 0);
    if (d.place.state < 0) assert.equal(p.place, 0);
  }
  assert.ok(moved.company > 1500 && moved.place > 300 && moved.person > 2500, JSON.stringify(moved));
  assert.equal(clamp(5, 0, 3), 3);
});

test("a position scores the same at every company, school and place; only the modifiers differ", () => {
  const base = engine.detail(request({ role: { name: "Financial Analyst" } }));
  const seen = new Set<number>();
  for (const company of ["Goldman Sachs", "Walmart", "Mayo Clinic", "my uncle's firm"]) {
    for (const location of [undefined, "New York", "Jackson, MS"]) {
      const d = engine.detail(request({ role: { name: "Financial Analyst" }, company: { name: company }, school: { name: "Ohio State University-Main Campus" }, degree: { name: "Finance", level: "B" }, gpa: 3.2, past: ["Target"], location }));
      assert.equal(d.response.parts.position, base.response.parts.position);
      assert.equal(d.scored.position.score, base.scored.position.score);
      assert.equal(d.response.position.soc, "13-2051");
      seen.add(d.response.score);
    }
  }
  assert.ok(seen.size >= 4);
  assert.equal(base.response.parts.company, 0);
  assert.equal(base.response.parts.place, 0);
});

test("location falls back to the school's state, then to national figures, and a higher local wage raises the place part", () => {
  const role = { name: "Software Engineer" };
  const none = engine.detail(request({ role }));
  assert.equal(none.response.place, null);
  const school = engine.detail(request({ role, school: { id: 110635, name: "University of California-Berkeley" } }));
  assert.deepEqual(school.response.place, { name: "California", state: "CA", basis: "school" });
  const moved = engine.detail(request({ role, school: { id: 110635, name: "University of California-Berkeley" }, location: "Jackson, MS" }));
  assert.equal(moved.response.place?.state, "MS");
  assert.equal(moved.response.place?.basis, "location");
  assert.ok(school.scored.local.wage > none.scored.position.wage && moved.scored.local.wage < none.scored.position.wage);
  assert.ok(school.scored.place.wageDelta > 0 && moved.scored.place.wageDelta < 0);
  const bay = engine.detail(request({ role, location: "San Francisco" }));
  assert.equal(bay.scored.place.wageBasis, "area");
  assert.ok(bay.scored.local.wage > school.scored.local.wage);
});

test("experience, grades and fit move the person part the way they should", () => {
  const base = { role: { name: "Accountant" }, school: { id: 204796, name: "Ohio State University-Main Campus" } };
  const person = (over: Record<string, unknown>): number => engine.detail(request({ ...base, degree: { name: "Accounting", level: "B" }, gpa: 3.3, past: ["Target"], ...over })).scored.person.raw;
  assert.ok(person({ gpa: 2.4 }) > person({ gpa: 3.3 }) && person({ gpa: 3.3 }) > person({ gpa: 3.9 }));
  assert.ok(person({ past: [] }) > person({ past: ["Target"] }) && person({ past: ["Target"] }) > person({ past: ["Target", "Deloitte", "KPMG"] }));
  assert.ok(person({ years: 0 }) > person({ years: 2 }) && person({ years: 2 }) > person({ years: 6 }));
  assert.ok(person({ degree: { name: "Philosophy", level: "B" } }) > person({ degree: { name: "Accounting", level: "B" } }));
  assert.ok(person({ degree: { name: "Accounting", level: "A" } }) > person({ degree: { name: "Accounting", level: "B" } }));
  const p = makeParams(ref.model);
  assert.deepEqual(p.hours.map((h) => Math.round(h * 10)), params.hours.map((h) => Math.round(h * 10)));
});

test("the human premium is held by the seat, never raises a score, and gives contact with the public nothing", () => {
  const out = blank();
  for (let occ = 0; occ < ref.occRows; occ++) {
    let before = Infinity;
    for (let level = 0; level < LEVELS.length; level++) {
      const s = position(ref, occ, level, params, out);
      assert.ok(out.keep >= PREMIUM.floor - 1e-12 && out.keep <= 1, `${ref.occSoc[occ]} keeps ${out.keep}`);
      assert.ok(out.keep <= before + 1e-12, `${ref.occSoc[occ]} keeps more at ${LEVELS[level]}`);
      assert.ok(Math.abs(s - out.open * out.keep) < 1e-9 && s <= out.open + 1e-9);
      if (level === 0) assert.ok(Math.abs(out.seat - ref.occ.seatCare[occ]) < 1e-9, "an intern holds no licence");
      before = out.keep;
    }
    if (ref.occGrade[occ] === 0) assert.equal(out.keep, 1, `${ref.occSoc[occ]} is commodity contact`);
  }
  assert.equal(keepShare(0, 0, 1), 1);
  assert.equal(keepShare(0.5, 0.9, 1), PREMIUM.floor);
  assert.ok(keepShare(0.2, 0.5, 0.25) > keepShare(0.2, 0.5, 1));
  assert.equal(bookPremium(1, 0, "commodity"), 0);
  assert.equal(heldPremium(1, 0, "commodity"), 0);
  assert.ok(bookPremium(0, 3, "money") > bookPremium(0, 2, "money") && bookPremium(0, 2, "money") > bookPremium(0, 1, "money"));
  assert.equal(bookPremium(0, 3, "liberty"), 0);
  assert.ok(heldPremium(0, 2, "liberty") > 0 && heldPremium(1, -1, "") > 0);
  assert.ok(Math.abs(seatPremium(0.1, 0.3, 0) - 0.1) < 1e-12 && seatPremium(0.1, 0.3, 1) > 0.36);
  const score = (role: string): number => scoreRole(engine, role).score;
  assert.ok(score("Financial Advisor") < 30);
  assert.ok(score("Financial Advisor Trainee") > score("Financial Advisor") + 25);
  assert.ok(score("Associate Attorney") > score("Attorney") + 5);
  assert.ok(score("Customer Service Representative") > 90 && score("Data Entry Clerk") > 85 && score("Junior Copywriter") > 78);
  for (const role of ["Registered Nurse", "Physician", "Therapist", "Elementary School Teacher", "High School Teacher", "Professor"]) {
    const d = scoreRole(engine, role).detail;
    assert.ok(d.score <= d.open && d.score > d.open * 0.3, `${role}: ${d.open} to ${d.score}`);
  }
});

test("a visitor without the years is scored as an applicant, and the years give the premium back to the position", () => {
  const ask = (role: string, over: Record<string, unknown>) => engine.detail(request({ role: { name: role }, ...over }));
  const none = ask("Financial Advisor", {});
  const some = ask("Financial Advisor", { years: 2 });
  const held = ask("Financial Advisor", { years: 5 });
  const long = ask("Financial Advisor", { years: 20 });
  assert.equal(none.response.parts.position, held.response.parts.position);
  assert.ok(none.scored.person.standing > some.scored.person.standing && some.scored.person.standing > 0);
  assert.equal(held.scored.person.standing, 0);
  assert.equal(long.scored.person.standing, 0);
  assert.ok(none.response.score >= held.response.score + 15, `${none.response.score} against ${held.response.score}`);
  assert.ok(held.response.score < 30 && none.response.score < 62);
  assert.ok(none.response.parts.person > 15);
  const listed = ask("Financial Advisor", { past: ["Morgan Stanley", "Goldman Sachs"] });
  assert.ok(listed.scored.person.standing < none.scored.person.standing && listed.scored.person.standing > 0);
  const trainee = ask("Financial Advisor Trainee", {});
  assert.ok(trainee.response.score > none.response.score);
  assert.ok(trainee.scored.person.standing < none.scored.person.standing);
  const support = ask("Customer Service Representative", {});
  assert.equal(support.scored.person.standing, 0);
  assert.equal(earnedShare(0), PREMIUM.held);
  assert.equal(earnedShare(PREMIUM.years), 1);
  assert.equal(earnedShare(40), 1);
  for (const d of [none, some, listed, trainee]) assert.ok(d.chosen.some((x) => x.kind === "standing" || x.kind === "premium"), "the premium is explained");
});

test("work a machine does is counted where the federal projection says machines are replacing the occupation", () => {
  const out = blank();
  const o = ref.occ;
  let counted = 0;
  for (let occ = 0; occ < ref.occRows; occ++) {
    assert.ok(o.machQ[occ] >= 0 && o.machQ[occ] + o.x[occ] <= 1.0001, `${ref.occSoc[occ]}: ${o.machQ[occ]} with ${o.x[occ]}`);
    if (occ < ref.detailed && o.machQ[occ] > 0 && o.mach[occ] === o.mach[occ]) {
      counted++;
      assert.ok(o.deploy[occ] > 0 && o.mach[occ] > 0 && o.machQ[occ] <= o.mach[occ] * o.deploy[occ] + 1e-6);
    }
    const a = position(ref, occ, 0, params, out);
    const machine = out.machine;
    position(ref, occ, 4, params, out);
    assert.equal(out.machine, machine);
    assert.ok(a >= 0);
  }
  assert.ok(counted >= 30 && counted <= 120, `${counted} occupations carry a machine term`);
  const score = (role: string): number => scoreRole(engine, role).score;
  assert.ok(score("Cashier") > score("Professor") + 5);
  assert.ok(score("Bank Teller") > score("Cashier") + 10);
  assert.ok(score("Truck Driver") < 15 && score("Plumber") < 6);
  assert.ok(score("Forklift Operator") > score("Plumber"));
  assert.ok(core(0.2, 0.5, 1, 15, 0, params, blank(), 0.2) > core(0.2, 0.5, 1, 15, 0, params, blank(), 0) + 15);
  assert.equal(core(0.9, 0.9, 1, 60, -15, params, blank(), 0.5), 100);
});

test("holding a job and wanting it are the same position, a different person part, and only the holder is quoted a runway", () => {
  const sanity = loadSanity(ROOT) as unknown as { modes: { role: string; mode: "want" | "have"; years?: number; lo: number; hi: number; runway: [number, number] | null; why: string }[] };
  assert.ok(sanity.modes.length >= 12);
  for (const c of sanity.modes) {
    const d = engine.detail(request({ role: { name: c.role }, mode: c.mode, years: c.years }));
    const tag = `${c.role} (${c.mode}${c.years === undefined ? "" : `, ${c.years} years`})`;
    assert.ok(d.response.score >= c.lo && d.response.score <= c.hi, `${tag} scores ${d.response.score}, expected ${c.lo} to ${c.hi}`);
    const r = d.response.runway;
    if (c.runway === null) assert.equal(r, undefined, `${tag} is quoted a runway`);
    else {
      assert.ok(r, `${tag} is quoted no runway`);
      assert.ok(r.low >= c.runway[0] && r.high <= c.runway[1] && r.low <= r.high, `${tag} runway ${r.low} to ${r.high}`);
    }
  }
  const school = { id: 204796, name: "Ohio State University-Main Campus" };
  const have = (over: Record<string, unknown>) => engine.detail(request({ role: { name: "Accountant" }, mode: "have", ...over }));
  const bare = have({ years: 3 });
  for (const over of [{ gpa: 2.1 }, { gpa: 3.9 }, { school, degree: { name: "Philosophy", level: "B" } }, { school, degree: { name: "Accounting", level: "A" }, gpa: 2.4 }]) {
    const d = have({ years: 3, ...over });
    assert.equal(d.scored.person.raw, bare.scored.person.raw, JSON.stringify(over));
    assert.equal(d.scored.person.gpa, 0);
  }
  assert.equal(have({}).scored.person.raw, 0);
  assert.ok(have({ years: 0 }).scored.person.raw > have({ years: 2 }).scored.person.raw && have({ years: 2 }).scored.person.raw > have({ years: 6 }).scored.person.raw);
  assert.ok(have({ past: ["Deloitte", "KPMG"] }).scored.person.raw < 0);
  const loose = engine.detail({ company: { name: "" }, role: { name: "Accountant" }, mode: "have", years: 3 } as never);
  assert.equal(loose.response.score, bare.response.score);
  const advisor = (over: Record<string, unknown>) => engine.detail(request({ role: { name: "Financial Advisor" }, ...over }));
  assert.equal(advisor({ mode: "have" }).scored.person.standing, 0);
  assert.ok(advisor({ mode: "have", years: 1 }).scored.person.standing > 0);
  assert.ok(advisor({ mode: "want" }).scored.person.standing > advisor({ mode: "have", years: 1 }).scored.person.standing);
  assert.equal(advisor({}).response.score, advisor({ mode: "want" }).response.score);
  assert.equal(JSON.stringify(advisor({}).response), JSON.stringify(advisor({ mode: "want" }).response));
  const h = ref.model.horizon;
  assert.ok(h.doublingLow !== undefined && h.doublingHigh !== undefined && h.doublingLow < h.doublingDays && h.doublingHigh > h.doublingDays);
  const out = blank();
  let within = 0;
  let top = 0;
  for (let occ = 0; occ < ref.detailed; occ++) {
    for (let level = 0; level < LEVELS.length; level++) {
      if (position(ref, occ, level, params, out) < 75) continue;
      top++;
      if (out.spanHours <= RUNWAY.markHours) within++;
    }
  }
  assert.ok(top > 20 && within >= top * 0.95, `${within} of ${top} positions in the top tiers run a day or less`);
  const week = engine.detail(request({ role: { name: "Software Engineer" }, mode: "have" })).response.runway as { low: number; high: number };
  const quarter = engine.detail(request({ role: { name: "Staff Software Engineer" }, mode: "have" })).response.runway as { low: number; high: number };
  assert.equal(week.low, Math.round((Math.log2(40 / 8) * (h.doublingLow as number)) / RUNWAY.monthDays));
  assert.equal(week.high, Math.round((Math.log2(40 / 8) * (h.doublingHigh as number)) / RUNWAY.monthDays));
  assert.ok(quarter.low > week.high);
});
