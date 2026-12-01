import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { blank, position } from "../model";
import { FAMILIES, LEVELS, STATES } from "../schema";
import { Key } from "../store";
import { norm } from "../text";
import { ROOT, STAGE, csv, openEngine, request } from "./helpers";

const engine = openEngine();
const ref = engine.ref;
const resolver = (engine as unknown as { resolver: import("../resolve").Resolver }).resolver;
const key = new Key();

test("the title resolver reproduces every reference vector", () => {
  const lines = fs.readFileSync(path.join(STAGE, "ent/titles/resolver_vectors.ndjson"), "utf8").split("\n").filter(Boolean);
  assert.ok(lines.length >= 1500);
  let bad = 0;
  for (const line of lines) {
    const v = JSON.parse(line) as { input: string; family?: string; expect: Record<string, unknown> };
    const r = ref.titles.resolve(v.input, v.family);
    const e = v.expect;
    const soc = r.soc >= 0 ? ref.occSoc[r.soc] : "";
    const alt = r.alt >= 0 ? ref.occSoc[r.alt] : "";
    const same = r.norm === e.norm && r.core === e.core && r.level === e.seniority && r.explicit === e.seniority_explicit && r.rule === e.seniority_rule && r.method === e.method && soc === e.soc && Math.abs(r.p - Number(e.p)) <= 0.0002 && Math.abs(r.confidence - Number(e.confidence)) < 1e-9 && alt === e.alt_soc && r.matched === e.matched;
    if (!same) bad++;
  }
  assert.equal(bad, 0);
});

test("on held-out Census write-ins the port answers as the reference does and keeps its measured accuracy", () => {
  const rows = csv(path.join(STAGE, "ent/titles/heldout_writeins.csv"));
  const census = new Map(csv(path.join(STAGE, "ent/titles/soc_census.csv")).map((r) => [r.soc, r.census_code]));
  const manifest = JSON.parse(fs.readFileSync(path.join(STAGE, "ent/MANIFEST.json"), "utf8")) as { tables: Record<string, { coverage: { census_code_match_tune: number; tune_rows: number; resolved: number } }> };
  const staged = manifest.tables["titles/heldout_writeins"].coverage;
  assert.ok(rows.length > 10000);
  let differ = 0;
  let hit = 0;
  let resolved = 0;
  let major = 0;
  let tune = 0;
  for (const r of rows) {
    const got = ref.titles.resolve(r.title);
    const soc = got.soc >= 0 ? ref.occSoc[got.soc] : "";
    if (soc !== r.reference_soc || got.method !== r.reference_method) differ++;
    if (r.slice === "tune") tune++;
    if (!soc) continue;
    resolved++;
    if (r.slice !== "tune") continue;
    if (census.get(soc) === r.census_code) hit++;
    if (census.get(soc)?.slice(0, 1) === r.census_code.slice(0, 1)) major++;
  }
  assert.equal(differ, 0);
  assert.equal(resolved, staged.resolved);
  assert.equal(tune, staged.tune_rows);
  const accuracy = hit / tune;
  assert.ok(Math.abs(accuracy - staged.census_code_match_tune) < 0.0005, `accuracy ${accuracy} against staged ${staged.census_code_match_tune}`);
  assert.ok(accuracy > 0.48, `held-out accuracy ${accuracy}`);
  assert.ok(major > hit);
});

test("on typed held-out titles the level the resolver names is right more often than not, at no cost in score error", () => {
  const rows = csv(path.join(STAGE, "ent/titles/heldout_writeins.csv"));
  const truth = new Map<string, number[]>();
  for (const r of csv(path.join(STAGE, "ent/titles/soc_census.csv"))) {
    const row = ref.occBySoc.get(key.of(r.soc));
    if (row < 0 || row >= ref.detailed) continue;
    const list = truth.get(r.census_code) ?? [];
    list.push(row);
    truth.set(r.census_code, list);
  }
  const out = blank();
  const at = (occ: number, level: number): number => position(ref, occ, level, engine.params, out);
  const n = [0, 0, 0, 0];
  const right = [0, 0, 0, 0];
  let typed = 0;
  let error = 0;
  let errorAsOccupation = 0;
  for (const r of rows) {
    const coded = truth.get(r.census_code);
    if (!coded) continue;
    if (r.slice !== "tune") continue;
    const m = resolver.role(r.title);
    if (m.method === "index" || m.soc < 0) continue;
    typed++;
    let want = 0;
    for (const occ of coded) want += at(occ, m.level);
    want /= coded.length;
    error += Math.abs(at(m.occ, m.level) - want);
    errorAsOccupation += Math.abs(at(m.soc, m.level) - want);
    n[m.degraded]++;
    if (m.degraded === 0 ? coded.includes(m.occ) : m.degraded === 1 ? coded.some((occ) => ref.occMinor[occ] === m.occ) : m.degraded === 2 ? coded.some((occ) => ref.occMajor[occ] === m.occ) : true) right[m.degraded]++;
  }
  assert.ok(typed > 3500, `${typed} typed titles`);
  const named = (right[0] + right[1] + right[2]) / (n[0] + n[1] + n[2]);
  assert.ok(named > 0.5, `a named level is right ${named} of the time`);
  assert.ok(right[1] / n[1] > 0.75, `a named minor group is right ${right[1] / n[1]} of the time`);
  assert.ok(right[2] / n[2] > 0.45, `a named major group is right ${right[2] / n[2]} of the time`);
  assert.ok(n[3] / typed < 0.4, `${n[3]} of ${typed} left at all occupations`);
  assert.ok(error / typed < errorAsOccupation / typed + 0.1, `score error ${error / typed} against ${errorAsOccupation / typed} when the occupation is always used`);
  assert.ok(error / typed < 14, `score error ${error / typed}`);
});

test("every title and alias of the role index resolves exactly, with a known occupation and level", () => {
  const dir = path.join(ROOT, "data/src/roles");
  let titles = 0;
  let aliases = 0;
  let grouped = 0;
  for (const file of fs.readdirSync(dir).filter((f) => f.endsWith(".json"))) {
    const family = file.replace(/\.json$/, "");
    for (const entry of JSON.parse(fs.readFileSync(path.join(dir, file), "utf8")) as { title: string; aliases?: string[] }[]) {
      for (const [i, name] of [entry.title, ...(entry.aliases ?? [])].entries()) {
        if (!norm(name)) continue;
        const m = resolver.role(name, family);
        assert.equal(m.method, "index", name);
        assert.ok(m.soc >= 0 && m.soc < ref.detailed, name);
        assert.ok(m.level >= 0 && m.level < LEVELS.length, name);
        if (m.confidence >= 0.3) {
          assert.equal(m.degraded, 0, name);
          assert.equal(m.occ, m.soc, name);
        } else {
          grouped++;
          assert.ok(m.degraded === 1 || m.degraded === 2, name);
          assert.equal(m.occ, m.degraded === 1 ? ref.occMinor[m.soc] : ref.occMajor[m.soc], name);
          assert.ok(ref.occSoc[m.occ].startsWith(ref.occSoc[m.soc].slice(0, 2)), name);
        }
        if (i === 0) {
          titles++;
          assert.equal(FAMILIES[m.family], family, name);
        } else aliases++;
      }
    }
  }
  assert.ok(titles >= 3900 && aliases >= 11000, `${titles} titles, ${aliases} aliases`);
  assert.ok(grouped > 0 && grouped < (titles + aliases) * 0.25, `${grouped} names scored at a group`);
});

test("typed titles resolve through the general table with a level and a confidence, and degrade when unsure", () => {
  const copy = resolver.role("Junior Copywriter");
  assert.equal(ref.occSoc[copy.occ], "27-3043");
  assert.equal(LEVELS[copy.level], "entry");
  assert.ok(copy.method === "exact" || copy.method === "index", copy.method);
  assert.equal(copy.degraded, 0);
  const senior = resolver.role("Sr. Software Engineer (Remote)");
  assert.equal(ref.occSoc[senior.occ], "15-1252");
  assert.equal(LEVELS[senior.level], "senior");
  const staff = resolver.role("Staff Software Engineer - Payments Platform");
  assert.equal(ref.occSoc[staff.occ], "15-1252");
  assert.equal(LEVELS[staff.level], "lead");
  const vibes = resolver.role("Chief Vibes Officer");
  assert.equal(LEVELS[vibes.level], "executive");
  assert.ok(vibes.degraded >= 1, "an invented title must not claim a detailed occupation");
  assert.ok(vibes.approximate);
  assert.ok(vibes.occ >= ref.detailed);
  for (const vague of ["n/a", "the", "x"]) assert.equal(ref.occSoc[resolver.role(vague).occ], "00-0000", vague);
  for (const vague of ["manager", "VP"]) assert.ok(["00-0000", "11-0000"].includes(ref.occSoc[resolver.role(vague).occ]), vague);
  assert.ok(resolver.role("student").degraded >= 2);
  assert.equal(LEVELS[resolver.role("manager").level], "lead");
  assert.equal(ref.occSoc[resolver.role("zzqx vbnmk", "legal").occ], "23-0000");
  assert.equal(resolver.role("zzqx vbnmk", "legal").degraded, 2);
  assert.equal(resolver.role("zzqx vbnmk").degraded, 3);
  const nothing = resolver.role("zzqx vbnmk");
  assert.equal(nothing.method === "none" || nothing.degraded > 0, true);
  assert.equal(ref.occSoc[resolver.role("Intern").occ], "00-0000");
  assert.equal(ref.occSoc[resolver.role("Intern", "legal").occ], "23-0000");
  assert.equal(LEVELS[resolver.role("Intern").level], "intern");
  for (const odd of ["", "   ", "!!!", "a", "123456", "x".repeat(120), "Senior", "(remote)", "🙂 manager"]) {
    const m = resolver.role(odd);
    assert.ok(m.occ >= 0 && m.occ < ref.occRows, JSON.stringify(odd));
  }
});

test("companies resolve by name and alias, and facts are named only on a confident match", () => {
  const amazon = resolver.company("Amazon");
  assert.ok(amazon.row >= 0 && amazon.named);
  assert.equal(resolver.company("AMZN").row, amazon.row);
  assert.equal(resolver.company("  amazon  ").row, amazon.row);
  assert.equal(resolver.company("my uncle's firm").row, -1);
  assert.equal(resolver.company("").row, -1);
  let low = 0;
  for (let r = 0; r < ref.company.rows; r++) {
    const m = resolver.company(ref.companyName.get(r));
    if (m.row < 0) continue;
    assert.equal(m.named, ref.c.conf[m.row] >= 0.9);
    if (!m.named) low++;
  }
  assert.ok(low > 1000);
});

test("a typed name that is only a prefix of an indexed company gives at most its sector, never its facts", () => {
  const facts = new Set(["notices", "filings", "exits", "pay", "trend", "listings", "openings"]);
  for (const name of ["Acme", "Southwest", "Enterprise", "Viking", "Fidelity", "Guardian", "Berkshire", "Huntington", "Acme Corp", "the acme company"]) {
    const m = resolver.company(name);
    assert.equal(m.named, false, name);
    assert.ok(m.row < 0 || m.confidence < 0.9, name);
    for (const role of ["Cashier", "Software Engineer", "Account Executive"]) {
      const d = engine.detail(request({ role: { name: role }, company: { name } }));
      assert.equal(d.company.named, false, name);
      assert.deepEqual(d.drafts.filter((x) => facts.has(x.kind)).map((x) => x.kind), [], `${name} ${role}`);
      assert.equal(d.scored.company.cuts, 0, name);
      assert.equal(d.scored.company.hiring, 0, name);
      assert.equal(d.scored.company.pay, 0, name);
    }
  }
  const exact = resolver.company("Acme Markets");
  assert.ok(exact.row >= 0);
  assert.equal(exact.named, ref.c.conf[exact.row] >= 0.9);
  assert.equal(resolver.company("Acme").row < 0 || resolver.company("Acme").row === exact.row, true);
  const amazon = resolver.company("Amazon");
  assert.ok(amazon.named);
  assert.ok(resolver.company("AMZN").named);
  const school = resolver.company("Florida Gulf Coast University");
  assert.equal(school.named, false);
  assert.equal(school.display, "Florida Gulf Coast University");
  assert.equal(resolver.company("Saint Louis University").row, resolver.company("St. Louis University").row);
});

test("empty school and degree names, as the have mode sends them, resolve to nothing and never throw", () => {
  assert.equal(resolver.school("").row, -1);
  assert.equal(resolver.school("   ").row, -1);
  const none = resolver.school("");
  assert.equal(resolver.degree("", undefined, none).cip, -1);
  assert.equal(resolver.company("").row, -1);
  assert.equal(resolver.place("", none).state, -1);
  const r = engine.score({ ...request({ role: { name: "Professor" }, company: { name: "Florida Gulf Coast University" } }), mode: "have" });
  assert.ok(r.score >= 0 && r.score <= 100);
  assert.equal(r.company?.name, "Florida Gulf Coast University");
});

test("a school and program resolve to a CIP code; a typed degree falls back to the name table", () => {
  const programs = csv(path.join(STAGE, "ent/degrees/school_programs.csv"));
  let checked = 0;
  for (let i = 0; i < programs.length; i += 97) {
    const p = programs[i];
    if (!p.cip) continue;
    const school = resolver.school("", Number(p.unitid));
    assert.ok(school.row >= 0, p.unitid);
    assert.equal(STATES[school.state], p.state);
    const d = resolver.degree(p.program_name, p.level, school);
    assert.equal(ref.cipCode.get(d.cip), p.cip, `${p.unitid} ${p.program_name}`);
    assert.equal(d.basis, "school");
    checked++;
  }
  assert.ok(checked > 1500);
  const none = resolver.school("None");
  assert.equal(none.row, -1);
  const typed = resolver.degree("Computer Science", "B", none);
  assert.equal(typed.basis, "name");
  assert.ok(ref.cipCode.get(typed.cip).startsWith("11."));
  assert.equal(resolver.degree("Underwater Basket Weaving", undefined, none).cip, -1);
  const berkeley = resolver.school("University of California-Berkeley");
  assert.equal(berkeley.unitid, 110635);
  assert.equal(STATES[berkeley.state], "CA");
  const noLevel = resolver.degree("Computer Science", undefined, berkeley);
  assert.equal(noLevel.basis, "school");
});

test("a place resolves to a state and metro; without one the school's state is used, then nothing", () => {
  const none = resolver.school("None");
  const austin = resolver.place("Austin, TX", none);
  assert.equal(STATES[austin.state], "TX");
  assert.ok(austin.metro >= 0 && austin.area >= 0);
  assert.equal(austin.basis, "location");
  assert.equal(ref.stateName[resolver.place("CA", none).state], "California");
  assert.equal(STATES[resolver.place("nyc", none).state], "NY");
  assert.equal(STATES[resolver.place("Portland", none).state], "OR");
  const maine = resolver.school("University of Maine");
  assert.equal(STATES[maine.state], "ME");
  assert.equal(STATES[resolver.place("Portland", maine).state], "ME");
  const fallback = resolver.place(undefined, maine);
  assert.deepEqual([STATES[fallback.state], fallback.basis, fallback.metro], ["ME", "school", -1]);
  assert.equal(STATES[resolver.place("Nowhere in particular", maine).state], "ME");
  assert.deepEqual([resolver.place(undefined, none).state, resolver.place("", none).basis], [-1, "none"]);
});
