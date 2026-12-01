import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";

const here = import.meta.dirname;
const argv = process.argv.slice(2);
const value = (flag) => {
  const i = argv.indexOf(flag);
  return i >= 0 ? argv[i + 1] : undefined;
};
const root = path.resolve(value("--root") ?? path.join(here, "../../../.."));
const code = path.resolve(value("--code") ?? root);
const store = path.resolve(value("--store") ?? path.join(root, "data/engine/store"));
const stage = path.resolve(value("--stage") ?? path.join(root, "data/engine/stage"));
const showBlind = argv.includes("--blind");
const dump = value("--dump");
const dumpAll = value("--all");
const only = value("--only");
const verbose = argv.includes("--verbose");

await import(path.join(code, "scripts/engine/ts.mjs"));
const { Engine } = await import(path.join(code, "src/engine/engine.ts"));
const { norm } = await import(path.join(code, "src/engine/text.ts"));
const { Key } = await import(path.join(code, "src/engine/store/index.ts"));
const { LEVELS, STATES, SECTORS } = await import(path.join(code, "src/engine/schema.ts"));
const model = await import(path.join(code, "src/engine/model.ts"));

const engine = Engine.open(store, { live: false, watch: false, id: value("--id") });
if (!engine) throw new Error(`no reference set under ${store}`);
const ref = engine.ref;
const resolver = engine.resolver;
const key = new Key();
const pct = (a, b) => (b ? `${((100 * a) / b).toFixed(1)}%` : "n/a");
const out = { snapshot: ref.id };

function csv(file) {
  const text = fs.readFileSync(file, "utf8");
  const rows = [];
  let row = [];
  let field = "";
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c === '"') {
        if (text[i + 1] === '"') {
          field += '"';
          i++;
        } else quoted = false;
      } else field += c;
    } else if (c === '"') quoted = true;
    else if (c === ",") {
      row.push(field);
      field = "";
    } else if (c === "\n") {
      row.push(field);
      rows.push(row);
      row = [];
      field = "";
    } else if (c !== "\r") field += c;
  }
  if (field || row.length) {
    row.push(field);
    rows.push(row);
  }
  const header = rows.shift() ?? [];
  return rows.map((r) => Object.fromEntries(header.map((h, i) => [h, r[i] ?? ""])));
}

export function blindSlice(title) {
  return parseInt(createHash("md5").update(norm(title)).digest("hex").slice(0, 8), 16) % 5 === 0;
}

function titles() {
  const rows = csv(path.join(stage, "ent/titles/heldout_writeins.csv"));
  const truth = new Map();
  const censusOf = new Map();
  for (const r of csv(path.join(stage, "ent/titles/soc_census.csv"))) {
    censusOf.set(r.soc, r.census_code);
    const row = ref.occBySoc.get(key.of(r.soc));
    if (row < 0 || row >= ref.detailed) continue;
    const list = truth.get(r.census_code) ?? [];
    list.push(row);
    truth.set(r.census_code, list);
  }
  const scratch = model.blank();
  let scoring = true;
  const at = (occ, level) => {
    if (!scoring) return NaN;
    try {
      return model.position(ref, occ, level, engine.params, scratch);
    } catch {
      scoring = false;
      return NaN;
    }
  };
  const fresh = () => ({ rows: 0, typed: 0, index: 0, top1: 0, top1Typed: 0, levelRight: 0, levelRightTyped: 0, named: [0, 0, 0, 0], right: [0, 0, 0, 0], unresolved: 0, error: 0, errorTyped: 0, indexRight: 0, indexOccupation: 0 });
  const slices = { tune: fresh(), blind: fresh() };
  const misses = [];
  const every = [];
  for (const r of rows) {
    const coded = truth.get(r.census_code);
    if (!coded) continue;
    const blind = blindSlice(r.title);
    const s = blind ? slices.blind : slices.tune;
    const m = resolver.role(r.title);
    const typed = ref.roleByNorm.get(key.of(norm(r.title))) < 0;
    s.rows++;
    const soc = m.soc >= 0 ? ref.occSoc[m.soc] : "";
    const top = soc !== "" && censusOf.get(soc) === r.census_code;
    const level = m.degraded === 0 ? coded.includes(m.occ) : m.degraded === 1 ? coded.some((occ) => ref.occMinor[occ] === m.occ) : m.degraded === 2 ? coded.some((occ) => ref.occMajor[occ] === m.occ) : false;
    let want = 0;
    for (const occ of coded) want += at(occ, m.level);
    want /= coded.length;
    const error = Math.abs(at(m.occ, m.level) - want);
    s.error += error;
    if (top) s.top1++;
    if (level) s.levelRight++;
    if (dumpAll && !blind) every.push({ title: r.title, census: r.census_code, typed, method: m.method, soc, occ: ref.occSoc[m.occ], degraded: m.degraded, top, level, confidence: Math.round(m.confidence * 1000) / 1000, seniority: LEVELS[m.level], error: Math.round(error * 100) / 100 });
    if (!typed) {
      s.index++;
      if (m.degraded === 0) s.indexOccupation++;
      if (level) s.indexRight++;
      continue;
    }
    s.typed++;
    s.errorTyped += error;
    if (m.soc < 0) s.unresolved++;
    if (top) s.top1Typed++;
    if (level) s.levelRightTyped++;
    s.named[m.degraded]++;
    if (level) s.right[m.degraded]++;
    if (!blind && dump && !(m.degraded === 0 && level)) misses.push({ title: r.title, census: r.census_code, want: coded.slice(0, 3).map((o) => `${ref.occSoc[o]} ${ref.occTitle[o]}`), got: soc ? `${soc} ${ref.occTitle[m.soc]}` : "", method: m.method, confidence: Math.round(m.confidence * 1000) / 1000, level: ["occupation", "minor", "major", "all"][m.degraded], seniority: LEVELS[m.level] });
  }
  const report = (s) => ({
    rows: s.rows,
    typed: s.typed,
    typedTopOccupationRight: pct(s.top1Typed, s.typed),
    typedNamedOccupationRight: pct(s.right[0], s.typed),
    typedOccupationNamed: `${s.named[0]} (${pct(s.named[0], s.typed)}), right ${pct(s.right[0], s.named[0])}`,
    typedMinorNamed: `${s.named[1]}, right ${pct(s.right[1], s.named[1])}`,
    typedMajorNamed: `${s.named[2]}, right ${pct(s.right[2], s.named[2])}`,
    typedAllOccupations: `${s.named[3]} (${pct(s.named[3], s.typed)})`,
    typedNamedLevelRight: pct(s.right[0] + s.right[1] + s.right[2], s.typed),
    typedNamedLevelRightWhenNamed: pct(s.right[0] + s.right[1] + s.right[2], s.named[0] + s.named[1] + s.named[2]),
    typedMeanScoreError: scoring ? (s.errorTyped / Math.max(1, s.typed)).toFixed(2) : "n/a",
    indexRows: s.index,
    indexNamedLevelRight: pct(s.indexRight, s.index),
    allTopOccupationRight: pct(s.top1, s.rows),
    allNamedLevelRight: pct(s.levelRight, s.rows),
    allMeanScoreError: scoring ? (s.error / Math.max(1, s.rows)).toFixed(2) : "n/a",
  });
  out.titles = { tune: report(slices.tune) };
  if (showBlind) out.titles.blind = report(slices.blind);
  if (dump) fs.writeFileSync(dump, `${JSON.stringify(misses, null, 0)}\n`);
  if (dumpAll) fs.writeFileSync(dumpAll, `${JSON.stringify(every, null, 0)}\n`);
}

function index() {
  let titlesAll = 0;
  let titlesOccupation = 0;
  let namesAll = 0;
  let namesOccupation = 0;
  const grouped = [];
  for (let r = 0; r < ref.roleRows; r++) {
    const name = ref.roleTitle.get(r);
    const m = resolver.role(name);
    if (m.method !== "index") continue;
    namesAll++;
    if (m.degraded === 0) namesOccupation++;
    if (!ref.roleIsTitle[r]) continue;
    titlesAll++;
    if (m.degraded === 0) titlesOccupation++;
    else grouped.push(`${name} -> ${ref.occSoc[m.occ]} ${ref.occTitle[m.occ]}`);
  }
  out.index = { titles: titlesAll, titlesAtOccupation: titlesOccupation, titlesAtGroup: titlesAll - titlesOccupation, names: namesAll, namesAtOccupation: namesOccupation, namesAtGroup: namesAll - namesOccupation };
  if (verbose) out.index.grouped = grouped;
}

function seniority() {
  const cases = JSON.parse(fs.readFileSync(path.join(here, "seniority_cases.json"), "utf8"));
  const wrong = [];
  for (const [title, want] of cases) {
    const m = resolver.role(title);
    if (LEVELS[m.level] !== want) wrong.push(`${title}: ${LEVELS[m.level]}, expected ${want}`);
  }
  out.seniority = { cases: cases.length, right: cases.length - wrong.length, wrong };
}

function employers() {
  const cases = JSON.parse(fs.readFileSync(path.join(here, "employer_cases.json"), "utf8"));
  const wrong = [];
  let recognised = 0;
  let expected = 0;
  for (const [typed, display, sector] of cases) {
    const m = resolver.company(typed);
    const gotSector = m.row >= 0 ? SECTORS[ref.c.sector[m.row]] : null;
    const gotDisplay = m.row >= 0 ? m.display || ref.companyName.get(m.row) : null;
    if (sector) expected++;
    if (sector && m.row >= 0) recognised++;
    const ok = sector === null ? m.row < 0 : gotSector === sector && (display === null || gotDisplay === display);
    if (!ok) wrong.push(`${typed}: ${gotSector ? `${gotDisplay} (${gotSector})` : "free text"}, expected ${sector ? `${display ?? "any name"} (${sector})` : "free text"}`);
  }
  out.employers = { cases: cases.length, right: cases.length - wrong.length, employersExpected: expected, employersRecognised: recognised, wrong };
}

function places() {
  const cases = JSON.parse(fs.readFileSync(path.join(here, "place_cases.json"), "utf8"));
  const none = resolver.school("");
  const wrong = [];
  let metros = 0;
  let wageAreas = 0;
  for (const [typed, state, metro] of cases) {
    const m = resolver.place(typed, none);
    const gotState = m.state >= 0 ? STATES[m.state] : null;
    const gotMetro = m.metro >= 0 ? ref.metroTitle.get(m.metro) : "";
    const ok = gotState === state && (metro === null || metro === "" || gotMetro.startsWith(metro));
    if (metro) metros++;
    if (metro && ok && m.area >= 0) wageAreas++;
    if (!ok) wrong.push(`${typed}: ${gotState ?? "nowhere"}${gotMetro ? `, ${gotMetro}` : ""}, expected ${state ?? "nowhere"}${metro ? `, ${metro}` : ""}`);
  }
  out.places = { cases: cases.length, right: cases.length - wrong.length, metroExpected: metros, metroRightWithLocalWage: wageAreas, wrong };
}

function typed() {
  const cases = JSON.parse(fs.readFileSync(path.join(here, "typed_cases.json"), "utf8"));
  const wrong = [];
  const grouped = [];
  let occupation = 0;
  let group = 0;
  for (const [title, accept] of cases) {
    const m = resolver.role(title);
    const code = ref.occSoc[m.occ];
    const hit = (width) => accept.some((a) => (width ? a.slice(0, width) === code.slice(0, width) : code.startsWith(a)));
    if (m.degraded === 0 && hit(0)) occupation++;
    else if (m.degraded === 1 && hit(4)) {
      group++;
      grouped.push(`${title}: ${code} ${ref.occTitle[m.occ]}`);
    } else if (m.degraded === 2 && hit(2)) {
      group++;
      grouped.push(`${title}: ${code} ${ref.occTitle[m.occ]}`);
    } else wrong.push(`${title}: ${code} ${ref.occTitle[m.occ]} (${m.method}, ${["occupation", "minor group", "major group", "all occupations"][m.degraded]}), expected ${accept.join(" or ")}`);
  }
  out.typed = { cases: cases.length, occupationRight: occupation, groupRight: group, wrongOrUnplaced: wrong.length, wrong, grouped };
}

const parts = { titles, index, seniority, employers, places, typed };
for (const [name, run] of Object.entries(parts)) if (!only || only.split(",").includes(name)) run();
engine.close();
console.log(JSON.stringify(out, null, 1));
