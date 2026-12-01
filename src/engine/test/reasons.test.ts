import assert from "node:assert/strict";
import { test } from "node:test";
import type { Detail, EngineRequest } from "../engine";
import { RUNWAY, fitDay } from "../model";
import { runwayValue, type Chosen, type Fact } from "../reasons";
import type { Ref } from "../ref";
import { LEVELS } from "../schema";
import { workload } from "../tools/workload";
import { ROOT, openEngine, request } from "./helpers";

const engine = openEngine();
const ref = engine.ref;
const NAMED = new Set(["notices", "filings", "exits", "pay", "trend", "listings", "openings"]);
const GROUPS: Record<string, string[]> = {
  position: ["exposure", "task", "physical", "rank", "observed", "shield", "outlook", "premium", "machines"],
  cost: ["ratio", "odds", "clock", "price"],
  company: ["adoption", "notices", "filings", "exits", "pay", "trend", "listings", "openings"],
  place: ["wage", "local", "jobless", "postings"],
  person: ["fit", "major", "earnings", "gpa", "experience", "standing"],
};
const FIXED = new Set(["12", "8", "2.05", "1", "5", String(ref.detailed)]);

function cellOf(r: Ref, table: string, column: string, row: number): number {
  const tables: Record<string, Record<string, ArrayLike<number>>> = {
    occ: r.occ as unknown as Record<string, ArrayLike<number>>,
    industry: r.industry as unknown as Record<string, ArrayLike<number>>,
    state: r.state as unknown as Record<string, ArrayLike<number>>,
    metro: { aiUse: r.metroAiUse },
    company: r.c as unknown as Record<string, ArrayLike<number>>,
    companypay: r.pay as unknown as Record<string, ArrayLike<number>>,
    fit: r.fit as unknown as Record<string, ArrayLike<number>>,
    fos: r.fos as unknown as Record<string, ArrayLike<number>>,
    major: r.major as unknown as Record<string, ArrayLike<number>>,
    school: r.school as unknown as Record<string, ArrayLike<number>>,
  };
  const col = tables[table]?.[column];
  assert.ok(col, `no column ${table}.${column}`);
  return col[row];
}

function scoredOf(d: Detail, path: string): number {
  const s = d.scored;
  switch (path) {
    case "local.ratio":
      return s.local.wage / s.local.agentCost;
    case "local.wage":
      return s.local.wage;
    case "local.agentCost":
      return s.local.agentCost;
    case "local.reliability":
      return s.local.reliability;
    case "local.fitDay":
      return fitDay(s.local.spanHours, ref.model);
    case "position.wage":
      return s.position.wage;
    case "company.trendChange":
      return (s.company.trendLast / s.company.trendBase - 1) * 100;
    case "company.trendLast":
      return s.company.trendLast;
    case "company.trendBase":
      return s.company.trendBase;
    case "company.entryOpen":
      return s.company.entryOpen;
    case "company.openTotal": {
      let total = 0;
      for (let k = 0; k < LEVELS.length; k++) total += ref.openPostings[s.company.openRow * LEVELS.length + k];
      return total;
    }
    case "person.fitValue":
      return s.person.fitValue;
    case "person.standing":
      return s.person.standing;
    case "position.premium":
      return s.position.open - s.position.score;
    case "position.own":
      return s.position.own;
    case "runway.low":
      return (s.runway as { low: number }).low;
    case "runway.high":
      return (s.runway as { high: number }).high;
    case "runway.doublings":
      return Math.log2(s.position.spanHours / RUNWAY.markHours);
    default:
      throw new Error(`unknown scored path ${path}`);
  }
}

function modelOf(path: string): number {
  if (path === "priceDrop") return (ref.model.priceThen as { blended: number }).blended / ref.model.tiers[ref.model.tiers.length - 1].blended;
  let at: unknown = ref.model;
  for (const key of path.split(".")) at = (at as Record<string, unknown>)[key];
  return at as number;
}

function inputOf(req: EngineRequest, d: Detail, path: string): number {
  if (path === "gpa") return req.gpa as number;
  if (path === "years") return req.years as number;
  if (path === "past") return req.past.length;
  if (path === "known") return d.scored.person.known;
  throw new Error(`unknown input ${path}`);
}

function checkFact(req: EngineRequest, d: Detail, reason: Chosen, f: Fact): void {
  const where = `${reason.kind}: ${JSON.stringify(f)}`;
  if (f.from === "cell") {
    const v = cellOf(ref, f.table as string, f.column as string, f.row as number);
    assert.ok(Object.is(v, f.value) || v === f.value, `cell differs for ${where}: ${v}`);
  } else if (f.from === "scored") assert.ok(Math.abs(scoredOf(d, f.path as string) - f.value) < 1e-9, where);
  else if (f.from === "model") assert.ok(Math.abs(modelOf(f.path as string) - f.value) < 1e-12, where);
  else assert.equal(inputOf(req, d, f.path as string), f.value, where);
  const text = `${reason.value} ${reason.label} ${reason.detail}`;
  assert.ok(text.includes(f.shown), `"${f.shown}" is not shown in ${reason.kind}: ${text}`);
}

function numbersIn(reason: Chosen, strip: string[]): string[] {
  let text = `${reason.value} ${reason.label} ${reason.detail}`.replace(/“[^”]*”/g, " ");
  for (const s of strip.filter(Boolean).sort((a, b) => b.length - a.length)) text = text.split(s).join(" ");
  return (text.match(/\d[\d,]*(?:\.\d+)?/g) ?? []).map((t) => t.replace(/[.,]$/, ""));
}

const requests = workload(ROOT, 4000, 23);

test("each response carries four to six reasons of distinct kinds, covering the position, the cost test and the largest modifier", () => {
  const seenKinds = new Set<string>();
  const counts = [0, 0, 0, 0, 0, 0, 0];
  for (const req of requests) {
    const d = engine.detail(req);
    const chosen = d.chosen;
    counts[chosen.length]++;
    assert.ok(chosen.length >= 4 && chosen.length <= 6, `${chosen.length} reasons`);
    assert.equal(new Set(chosen.map((c) => c.kind)).size, chosen.length);
    assert.ok(chosen.some((c) => c.group === "position"));
    assert.ok(chosen.some((c) => c.group === "cost"));
    const moved: [string, number][] = [["company", Math.abs(d.scored.company.points)], ["place", Math.abs(d.scored.place.points)], ["person", Math.abs(d.scored.person.points)]];
    moved.sort((a, b) => b[1] - a[1]);
    const top = moved[0][0];
    if (d.drafts.some((x) => x.group === top)) assert.ok(chosen.some((c) => c.group === top), `no reason from ${top}, which moved the score most`);
    assert.deepEqual(chosen.map((c) => c.group), chosen.map((c) => c.group).slice().sort((a, b) => Object.keys(GROUPS).indexOf(a) - Object.keys(GROUPS).indexOf(b)));
    assert.equal(d.response.reasons.length, chosen.length);
    const names = [req.role.name, req.company.name, d.company.row >= 0 ? ref.companyName.get(d.company.row) : "", req.school.name, req.degree.name, d.place.display].filter(Boolean).sort((a, b) => b.length - a.length);
    for (const [i, c] of chosen.entries()) {
      seenKinds.add(c.kind);
      assert.ok(GROUPS[c.group].includes(c.kind), `${c.kind} in ${c.group}`);
      const pub = d.response.reasons[i];
      assert.deepEqual(Object.keys(pub), ["value", "label", "detail", "source"]);
      for (const text of [pub.value, pub.label, pub.detail, pub.source]) {
        assert.ok(text && text.trim() === text, `empty or padded text in ${c.kind}`);
        let fixed = text.replace(/\u201c[^\u201d]*\u201d/g, " ");
        for (const name of names) fixed = fixed.split(name).join(" ");
        assert.ok(!/undefined|NaN|\bnull\b|\[object|Infinity|\$\{/.test(fixed), `${c.kind}: ${text}`);
        assert.ok(!/[!—–…]|\.\.\./.test(text), `${c.kind}: ${text}`);
      }
      assert.ok(pub.value.length <= 9, `${c.kind} value ${pub.value}`);
      assert.ok(!pub.label.endsWith("."), pub.label);
      assert.ok(/[.”]$/.test(pub.detail), pub.detail);
    }
  }
  assert.ok(counts[4] > 0 && counts[5] > 0 && counts[6] > 0, counts.join(","));
  for (let row = 0; row < ref.company.rows; row++) {
    const sparse = ref.c.atsPostings[row] > 0 || ref.c.entryInternOpen[row] > 0 || ref.c.secExits12[row] > 0;
    if (!sparse || ref.c.conf[row] < 0.9) continue;
    for (const [i, role] of ["Software Engineer", "Software Engineer Intern", "Financial Analyst"].entries()) {
      for (const c of engine.detail(request({ role: { name: role }, company: { name: ref.companyName.get(row) }, gpa: 3 + i / 10 })).chosen) seenKinds.add(c.kind);
    }
  }
  for (const kinds of Object.values(GROUPS)) for (const k of kinds) assert.ok(seenKinds.has(k), `kind ${k} never chosen in ${requests.length} requests`);
});

test("every figure in a reason traces to a table cell, a model parameter, the score or the visitor's own entry", () => {
  let facts = 0;
  let numbers = 0;
  for (const req of requests.slice(0, 2500)) {
    const d = engine.detail(req);
    const company = d.company.row >= 0 ? ref.companyName.get(d.company.row) : "";
    const strip = [req.role.name, req.company.name, company, req.school.name, req.degree.name, d.place.display, d.place.metro >= 0 ? ref.metroTitle.get(d.place.metro) : "", d.scored.person.majorRow >= 0 ? ref.majorName[d.scored.person.majorRow] : "", ref.occLower[d.scored.position.occ], d.scored.company.industry >= 0 ? ref.industryTitle.get(d.scored.company.industry) : "", d.scored.company.industry >= 0 ? ref.industryBtos.get(d.scored.company.industry) : ""];
    for (const reason of d.chosen) {
      assert.ok(reason.facts.length > 0, `${reason.kind} has no facts`);
      for (const f of reason.facts) {
        checkFact(req, d, reason, f);
        facts++;
      }
      const shown = reason.facts.map((f) => f.shown);
      for (const n of numbersIn(reason, strip)) {
        numbers++;
        const year = /^(19|20)\d\d$/.test(n);
        assert.ok(year || FIXED.has(n) || shown.some((s) => s.includes(n)), `${reason.kind}: number ${n} has no fact behind it: ${reason.value} | ${reason.label} | ${reason.detail}`);
      }
      assert.ok(reason.source === "Your entry" || /\d{4}/.test(reason.source), `source without a date: ${reason.source}`);
    }
  }
  assert.ok(facts > 15000 && numbers > 15000, `${facts} facts, ${numbers} numbers`);
});

test("facts about a named company appear only on a confident identity match", () => {
  let lowConfidence = 0;
  let named = 0;
  for (let row = 0; row < ref.company.rows; row += 3) {
    const d = engine.detail(request({ role: { name: "New Grad Software Engineer" }, company: { name: ref.companyName.get(row) } }));
    if (d.company.row < 0) continue;
    const kinds = d.drafts.filter((x) => x.group === "company").map((x) => x.kind);
    if (d.company.confidence < 0.9) {
      lowConfidence++;
      assert.ok(!kinds.some((k) => NAMED.has(k)), `${ref.companyName.get(row)} at ${d.company.confidence}: ${kinds.join(",")}`);
      assert.equal(d.scored.company.cuts, 0);
      assert.equal(d.scored.company.hiring, 0);
      assert.equal(d.scored.company.pay, 0);
    } else if (kinds.some((k) => NAMED.has(k))) named++;
  }
  assert.ok(lowConfidence > 300 && named > 300, `${lowConfidence} low, ${named} named`);
  const free = engine.detail(request({ role: { name: "Software Engineer" }, company: { name: "my uncle's firm" } }));
  assert.equal(free.drafts.filter((x) => x.group === "company").length, 0);
});

test("two visitors asking about the same position do not read the same sentences", () => {
  const texts = new Map<string, Set<string>>();
  for (let i = 0; i < 60; i++) {
    const d = engine.detail(request({ role: { name: "Software Engineer" }, company: { name: "Google" }, school: { id: 110635, name: "University of California-Berkeley" }, degree: { name: "Computer Science", level: "B" }, gpa: 2.5 + i * 0.02, past: i % 2 ? ["Amazon"] : [] }));
    for (const c of d.chosen) {
      const set = texts.get(c.kind) ?? new Set<string>();
      set.add(c.detail);
      texts.set(c.kind, set);
    }
  }
  const varied = [...texts.entries()].filter(([, set]) => set.size >= 2).map(([k]) => k);
  assert.ok(varied.length >= 6, `kinds with more than one wording: ${varied.join(", ")}`);
  assert.ok(texts.size >= 9, `${texts.size} kinds across 60 visitors`);
});

test("the visitor's own role, company, school, degree and place appear in the reasons", () => {
  const d = engine.detail(request({ role: { name: "Paralegal" }, company: { name: "Salesforce" }, school: { id: 104151, name: "Arizona State University Campus Immersion" }, degree: { name: "Political Science", level: "B" }, gpa: 3.1, past: [], location: "Phoenix" }));
  const pool = d.drafts.map((x) => x.make()).map((m) => `${m.label} ${m.detail}`).join(" ");
  for (const word of ["Paralegal", "Salesforce", "Arizona", "Political Science", "Phoenix"]) assert.ok(pool.includes(word), `${word} is in no reason`);
  assert.equal(d.response.locked.length >= 5 && d.response.locked.length <= 8, true);
  assert.ok(d.response.verdict.label && d.response.verdict.line);
  assert.equal(d.response.snapshot, ref.id);
});

test("a visitor who holds the job reads reasons written for someone employed, with every figure still traceable", () => {
  const applicant = new Set(["fit", "major", "earnings", "gpa"]);
  let quoted = 0;
  let spent = 0;
  let silent = 0;
  let facts = 0;
  for (const [i, base] of requests.slice(0, 1500).entries()) {
    const req: EngineRequest = { ...base, mode: "have", years: i % 4 === 0 ? undefined : i % 9 };
    const d = engine.detail(req);
    assert.ok(d.chosen.length >= 4 && d.chosen.length <= 6, `${d.chosen.length} reasons`);
    assert.equal(new Set(d.chosen.map((c) => c.kind)).size, d.chosen.length);
    assert.ok(d.chosen.some((c) => c.group === "position") && d.chosen.some((c) => c.group === "cost"));
    const want = engine.detail({ ...req, mode: "want" });
    assert.equal(d.response.parts.position, want.response.parts.position);
    assert.equal(want.response.runway, undefined);
    const company = d.company.row >= 0 ? ref.companyName.get(d.company.row) : "";
    const strip = [req.role.name, req.company.name, company, d.place.display, d.place.metro >= 0 ? ref.metroTitle.get(d.place.metro) : "", ref.occLower[d.scored.position.occ], d.scored.company.industry >= 0 ? ref.industryTitle.get(d.scored.company.industry) : "", d.scored.company.industry >= 0 ? ref.industryBtos.get(d.scored.company.industry) : ""];
    for (const reason of d.chosen) {
      assert.ok(!applicant.has(reason.kind), `${reason.kind} offered to someone who holds the job`);
      let text = `${reason.label} ${reason.detail}`;
      for (const name of strip.filter(Boolean).sort((a, b) => b.length - a.length)) text = text.split(name).join(" ");
      assert.ok(!/applicant|applying|resume|brochure|diploma|\bGPA\b|degree in/i.test(text.replace(/\u201c[^\u201d]*\u201d/g, " ")), `${reason.kind}: ${text}`);
      assert.ok(!/[!\u2014\u2013\u2026]/.test(`${reason.value} ${text}`) && reason.value.length <= 9, `${reason.kind}: ${reason.value}`);
      for (const f of reason.facts) {
        checkFact(req, d, reason, f);
        facts++;
      }
      const shown = reason.facts.map((f) => f.shown);
      for (const n of numbersIn(reason, strip)) assert.ok(/^(19|20)\d\d$/.test(n) || FIXED.has(n) || shown.some((s) => s.includes(n)), `${reason.kind}: number ${n} has no fact behind it: ${reason.value} | ${reason.label} | ${reason.detail}`);
    }
    const r = d.response.runway;
    if (!r) silent++;
    else {
      assert.ok(Number.isInteger(r.low) && Number.isInteger(r.high) && r.low >= 0 && r.high >= r.low);
      if (r.high === 0) spent++;
      else {
        quoted++;
        assert.ok(d.chosen.some((c) => c.kind === "clock" && c.value === runwayValue(r.low, r.high) && c.value.length <= 7), "the runway is one of the reasons");
      }
    }
  }
  assert.ok(quoted > 150 && spent > 20 && silent > 300, `${quoted} quoted, ${spent} spent, ${silent} silent`);
  assert.ok(facts > 5000);
});
