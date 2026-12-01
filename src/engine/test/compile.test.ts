import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { compile } from "../compiler/main";
import { Stage, dateNumber, num, parseCsv } from "../compiler/stage";
import { percentileRanks, wmean } from "../compiler/util";
import { sayDate } from "../compiler/build-model";
import { Ref } from "../ref";
import { currentId, listRefs, openRef } from "../store";
import { Engine } from "../engine";
import { loadSanity } from "../tools/calibrate";
import { GATE, gate, judge } from "../tools/gate";
import { ROOT, STORE, forkRef, tempStore } from "./helpers";

function rows(text: string): string[][] {
  const out: string[][] = [];
  parseCsv(text, (r) => out.push(r));
  return out;
}

test("the CSV reader handles quotes, escaped quotes, empty fields, a byte order mark and both line endings", () => {
  assert.deepEqual(rows('a,b,c\n1,,3\n"x, y","he said ""no""",\n'), [["a", "b", "c"], ["1", "", "3"], ["x, y", 'he said "no"', ""]]);
  assert.deepEqual(rows("﻿a,b\r\n1,2\r\n"), [["a", "b"], ["1", "2"]]);
  assert.deepEqual(rows("a\n\n"), [["a"], [""]]);
  assert.deepEqual(rows("last,row"), [["last", "row"]]);
  assert.deepEqual(rows('"multi\nline",2\n'), [["multi\nline", "2"]]);
  assert.ok(Number.isNaN(num("")) && Number.isNaN(num("abc")) && num("3.5") === 3.5 && num("-0") === 0);
  assert.deepEqual([dateNumber("2026-11-30"), dateNumber("2026-11"), dateNumber("2026"), dateNumber("")], [20261130, 20261100, 20260000, 0]);
  assert.deepEqual([sayDate("2025-05"), sayDate("2026-07-01"), sayDate("2026Q1"), sayDate("2023-03 ratings; repository updated"), sayDate("2024")], ["May 2025", "1 July 2026", "Q1 2026", "2023-03 ratings", "2024"]);
  assert.deepEqual([...percentileRanks([3, 1, NaN, 2, 2])].map((v) => (v === v ? Math.round(v * 1000) / 1000 : null)), [1, 0, null, 0.5, 0.5]);
  assert.equal(wmean([1, 3, NaN], [1, 3, 5], [0, 1, 2]), 2.5);
});

test("the stage reader checks every table against its manifest", () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "jhc-stage-"));
  for (const s of ["occ", "ent"]) fs.mkdirSync(path.join(root, s));
  const table = (rowsDeclared: number, columns: string[]) => ({ file: "t.csv", format: "csv", columns: columns.map((name) => ({ name, type: "string" })), rows: rowsDeclared, source_date: "2026-11" });
  fs.writeFileSync(path.join(root, "ent", "MANIFEST.json"), JSON.stringify({ stage: "ent", tables: {} }));
  const write = (rowsDeclared: number, columns: string[], body: string): Stage => {
    fs.writeFileSync(path.join(root, "occ", "MANIFEST.json"), JSON.stringify({ stage: "occ", tables: { t: table(rowsDeclared, columns) } }));
    fs.writeFileSync(path.join(root, "occ", "t.csv"), body);
    return new Stage(root);
  };
  let s = write(2, ["a", "b"], "a,b\n1,2\n3,4\n");
  const seen: string[] = [];
  assert.equal(s.scan("occ", "t", (r, at) => seen.push(r[at("b")])), 2);
  assert.deepEqual(seen, ["2", "4"]);
  assert.deepEqual(s.problems, []);
  assert.equal(s.date("occ", "t"), "2026-11");
  s = write(2, ["a", "b"], "a,c\n1,2\n3,4\n");
  s.scan("occ", "t", () => {});
  assert.ok(s.problems.some((p) => p.level === "error" && /header does not match/.test(p.message)));
  s = write(2, ["a", "b"], "a,b\n1,2\n3\n");
  s.scan("occ", "t", () => {});
  assert.ok(s.problems.some((p) => p.level === "error" && /wrong number of fields/.test(p.message)));
  s = write(5, ["a", "b"], "a,b\n1,2\n");
  s.scan("occ", "t", () => {});
  assert.ok(s.problems.some((p) => p.level === "warn" && /1 rows read, manifest says 5/.test(p.message)));
  s = write(1, ["a", "b"], "a,b\n1,2\n");
  assert.throws(() => s.scan("occ", "t", (r, at) => r[at("missing")]), /no column missing/);
  assert.throws(() => s.entry("occ", "absent"), /no table absent/);
  fs.rmSync(root, { recursive: true });
});

test("compiling the same stage twice gives the same reference set, byte for byte", () => {
  const out = fs.mkdtempSync(path.join(os.tmpdir(), "jhc-compile-"));
  const published = currentId(STORE) as string;
  const asOf = openRef(STORE, published).manifest.asOf;
  const a = compile({ root: ROOT, out, asOf, publish: false });
  assert.deepEqual(a.problems.filter((p) => p.level === "error"), []);
  assert.equal(a.published, false);
  assert.equal(currentId(out), null);
  assert.ok(a.tables.length >= 20 && a.bytes > 20_000_000 && a.bytes < 80_000_000);
  const first = new Map(a.tables.map((t) => [t.file, fs.readFileSync(path.join(a.dir, t.file))]));
  fs.rmSync(a.dir, { recursive: true });
  const b = compile({ root: ROOT, out, asOf, publish: false });
  assert.equal(b.id, a.id);
  for (const t of b.tables) assert.ok(first.get(t.file)?.equals(fs.readFileSync(path.join(b.dir, t.file))), `${t.file} differs between two compiles`);
  const c = compile({ root: ROOT, out, asOf, publish: true });
  assert.equal(c.unchanged, true);
  assert.equal(c.published, true);
  assert.equal(currentId(out), a.id);
  assert.deepEqual(listRefs(out), [a.id]);
  assert.equal(a.id, published, "the published set is what this stage compiles to");
  const ref = Ref.open(out, a.id, true);
  assert.equal(ref.asOf, asOf);
  assert.equal(ref.detailed, 867);
  const later = compile({ root: ROOT, out, asOf: "2027-01-15", publish: false });
  assert.notEqual(later.id, a.id);
  assert.throws(() => compile({ root: ROOT, out, asOf: "yesterday", publish: false }), /not YYYY-MM-DD/);
  fs.rmSync(out, { recursive: true });
});

test("the gate publishes a sound set and holds back one that breaks the sanity cases or moves too far", () => {
  const out = fs.mkdtempSync(path.join(os.tmpdir(), "jhc-gate-"));
  const asOf = openRef(STORE, currentId(STORE) as string).manifest.asOf;
  const first = gate(ROOT, { out, asOf, quiet: true });
  assert.deepEqual(first.failures, []);
  assert.equal(first.published, true);
  assert.equal(currentId(out), first.id);
  const again = gate(ROOT, { out, asOf, quiet: true });
  assert.equal(again.id, first.id);
  assert.ok(again.text.includes("already the published set"));
  fs.rmSync(out, { recursive: true });

  const root = tempStore();
  const live = currentId(root) as string;
  const sanity = loadSanity(ROOT);
  const open = (id: string): Engine => {
    const e = Engine.open(root, { id, live: false, watch: false });
    assert.ok(e);
    return e;
  };
  const base = open(live);
  assert.deepEqual(judge(base, null, sanity).failures, []);
  const nudged = open(forkRef(root, live, "nudge", (m) => {
    m.tiers[0].blended = m.tiers[0].blended * 0.9;
    m.tiers[0].costPerHour = m.tiers[0].costPerHour * 0.9;
  }));
  const small = judge(nudged, base, sanity);
  assert.deepEqual(small.failures, []);
  assert.ok(small.notes.some((n) => n.startsWith(`against ${live}`)));
  const jumped = open(forkRef(root, live, "jump", (m) => {
    m.horizon.hours = m.horizon.hours * 40;
  }));
  const big = judge(jumped, base, sanity);
  assert.ok(big.failures.some((f) => f.includes("moved")), big.failures.join("; "));
  assert.ok(big.failures.some((f) => f.includes("sanity cases")), big.failures.join("; "));
  const dead = open(forkRef(root, live, "dead", (m) => {
    m.horizon.hours = 1e-6;
  }));
  const none = judge(dead, base, sanity);
  assert.ok(none.failures.length >= 2, none.failures.join("; "));
  assert.ok(GATE.casesOutside < sanity.cases.length / 10);
  for (const e of [base, nudged, jumped, dead]) e.close();
  assert.equal(currentId(root), live);
  fs.rmSync(root, { recursive: true });
});
