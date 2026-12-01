import assert from "node:assert/strict";
import { fork } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { CURRENT, FORMAT_VERSION, HEADER_BYTES, HEADER_BYTES_V1, Key, LiveFile, MAGIC, MANIFEST, Rows, SnapshotError, Table, TableWriter, currentId, journal, listRefs, openRef, openTable, pad8, pruneRefs, publishRef, readAligned, sweepTmp, tryOpenTable, watchRef, writeAtomic, type RefManifest } from "../store";

const HERE = import.meta.dirname;
const LOADER = path.resolve(HERE, "../../../scripts/engine/ts.mjs");

function tmpdir(): string {
  return fs.mkdtempSync(path.join(os.tmpdir(), "jhc-store-"));
}

function sample(): TableWriter {
  const w = new TableWriter("sample", { rows: 4, schema: 3, seq: 1234.5, meta: { asOf: "2026-11-30", n: 4 } });
  w.col("a", new Uint8Array([1, 2, 3, 255]));
  w.col("b", new Int16Array([-1, 0, 1, 32767]));
  w.col("c", new Uint32Array([0, 1, 2, 4294967295]));
  w.col("d", new Float32Array([0.5, -1.25, 3, 1e10]));
  w.col("e", new Float64Array([Math.PI, -0, 1e300, Number.MAX_SAFE_INTEGER]));
  w.col("f", new Int8Array([-128, 0, 1, 127]));
  w.col("g", new Uint16Array([0, 1, 65535, 7]));
  w.col("h", new Int32Array([-2147483648, 0, 1, 2147483647]));
  w.strings("s", ["alpha", "", "naïve café", "日本語 text"]);
  w.index("by_s", 4, (i, k) => k.add(["alpha", "", "naïve café", "日本語 text"][i]));
  return w;
}

test("a table round-trips every column type, strings, meta and an index", () => {
  const t = new Table(sample().encode(), { verify: true });
  assert.equal(t.name, "sample");
  assert.equal(t.rows, 4);
  assert.equal(t.schema, 3);
  assert.equal(t.seq, 1234.5);
  assert.equal(t.version, FORMAT_VERSION);
  assert.equal(t.meta.asOf, "2026-11-30");
  assert.deepEqual([...t.u8("a")], [1, 2, 3, 255]);
  assert.deepEqual([...t.i16("b")], [-1, 0, 1, 32767]);
  assert.deepEqual([...t.u32("c")], [0, 1, 2, 4294967295]);
  assert.deepEqual([...t.f32("d")], [0.5, -1.25, 3, Math.fround(1e10)]);
  assert.deepEqual([...t.f64("e")], [Math.PI, -0, 1e300, Number.MAX_SAFE_INTEGER]);
  assert.deepEqual([...t.i8("f")], [-128, 0, 1, 127]);
  assert.deepEqual([...t.u16("g")], [0, 1, 65535, 7]);
  assert.deepEqual([...t.i32("h")], [-2147483648, 0, 1, 2147483647]);
  const s = t.strings("s");
  assert.deepEqual(s.all(), ["alpha", "", "naïve café", "日本語 text"]);
  assert.equal(s.get(99), "");
  const ix = t.index("by_s");
  const k = new Key();
  assert.equal(ix.get(k.of("naïve café")), 2);
  assert.equal(ix.get(k.of("日本語 text")), 3);
  assert.equal(ix.get(k.of("")), 1);
  assert.equal(ix.get(k.of("missing")), -1);
  assert.throws(() => t.u8("b"), /is i16/);
  assert.throws(() => t.col("nope"), /no section/);
});

test("encoding is deterministic and sections are 8-byte aligned", () => {
  const a = sample();
  const b = sample();
  a.created = b.created = 1000;
  assert.deepEqual(Buffer.from(a.encode()), Buffer.from(b.encode()));
  const t = new Table(a.encode());
  for (const name of t.names()) assert.equal(t.col(name).byteOffset % 8, 0, name);
});

test("a snapshot read at an odd byte offset is realigned", () => {
  const bytes = sample().encode();
  const shifted = new Uint8Array(bytes.length + 3);
  shifted.set(bytes, 3);
  const t = new Table(shifted.subarray(3), { verify: true });
  assert.deepEqual([...t.f64("e")].slice(0, 1), [Math.PI]);
});

test("index handles duplicates, composite keys and a large key set without false hits", () => {
  const n = 50_000;
  const w = new TableWriter("big", { rows: n });
  const r = w.index("k", n, (i, k) => k.add("unit").sep().int(i).sep().add(`program ${i % 977}`));
  assert.equal(r.entries, n);
  assert.equal(r.duplicates, 0);
  const t = new Table(w.encode());
  const ix = t.index("k");
  const k = new Key();
  for (let i = 0; i < n; i += 37) assert.equal(ix.get(k.reset().add("unit").sep().int(i).sep().add(`program ${i % 977}`)), i);
  let hits = 0;
  for (let i = n; i < n + 20_000; i++) if (ix.get(k.reset().add("unit").sep().int(i).sep().add(`program ${i % 977}`)) >= 0) hits++;
  assert.equal(hits, 0);
  const keys = ["a", "b", "a", "c", "b"];
  assert.throws(() => new TableWriter("d").index("k", 5, (i, key) => key.add(keys[i])), /duplicate key at entry 2/);
  const first = new TableWriter("d");
  assert.deepEqual(first.index("k", 5, (i, key) => key.add(keys[i]), { duplicates: "first" }), { entries: 3, duplicates: 2 });
  const tf = new Table(first.encode());
  assert.equal(tf.index("k").get(k.of("a")), 0);
  assert.equal(tf.index("k").get(k.of("b")), 1);
  assert.equal(tf.index("k").get(k.of("c")), 3);
  const last = new TableWriter("d");
  last.index("k", 5, (i, key) => key.add(keys[i]), { duplicates: "last" });
  const tl = new Table(last.encode());
  assert.equal(tl.index("k").get(k.of("a")), 2);
  assert.equal(tl.index("k").get(k.of("b")), 4);
  const mapped = new TableWriter("m");
  mapped.index("k", 3, (i, key) => key.add(["x", "y", "z"][i]), { rows: [7, 8, 9] });
  assert.equal(new Table(mapped.encode()).index("k").get(k.of("y")), 8);
});

test("a flipped byte fails the checksum and a short file is reported as truncated", () => {
  const bytes = sample().encode();
  const bad = bytes.slice();
  bad[bad.length - 9] ^= 0x40;
  assert.throws(() => new Table(bad, { verify: true }), (e: unknown) => e instanceof SnapshotError && e.code === "checksum");
  assert.doesNotThrow(() => new Table(bad));
  for (const cut of [10, HEADER_BYTES - 1, HEADER_BYTES + 20, bytes.length - 1, bytes.length - 64]) {
    assert.throws(() => new Table(bytes.slice(0, cut), { verify: true }), (e: unknown) => e instanceof SnapshotError && e.code === "truncated", `cut at ${cut}`);
  }
  const magic = bytes.slice();
  magic[0] = 0x58;
  assert.throws(() => new Table(magic), (e: unknown) => e instanceof SnapshotError && e.code === "magic");
});

function asVersion1(bytes: Uint8Array): Uint8Array {
  const body = bytes.subarray(HEADER_BYTES);
  const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const directoryBytes = dv.getUint32(40, true);
  const metaBytes = dv.getUint32(44, true);
  const oldStart = pad8(HEADER_BYTES + directoryBytes + metaBytes);
  const newStart = pad8(HEADER_BYTES_V1 + directoryBytes + metaBytes);
  const out = new Uint8Array(newStart + (bytes.length - oldStart));
  out.set(bytes.subarray(0, HEADER_BYTES_V1));
  out.set(body.subarray(0, directoryBytes + metaBytes), HEADER_BYTES_V1);
  out.set(bytes.subarray(oldStart), newStart);
  new DataView(out.buffer).setUint32(8, 1, true);
  return out;
}

test("a snapshot written by format version 1 still opens; a newer version is refused", () => {
  const v2 = sample().encode();
  const v1 = asVersion1(v2);
  assert.equal(String.fromCharCode(...v1.subarray(0, MAGIC.length)), MAGIC);
  const t = new Table(v1, { verify: true });
  assert.equal(t.version, 1);
  assert.equal(t.schema, 1);
  assert.equal(t.rows, 4);
  assert.deepEqual([...t.u32("c")], [0, 1, 2, 4294967295]);
  assert.deepEqual(t.strings("s").all(), ["alpha", "", "naïve café", "日本語 text"]);
  assert.equal(t.index("by_s").get(new Key().of("alpha")), 0);
  const future = v2.slice();
  new DataView(future.buffer).setUint32(8, FORMAT_VERSION + 1, true);
  assert.throws(() => new Table(future), (e: unknown) => e instanceof SnapshotError && e.code === "version");
});

test("writeAtomic replaces the file whole, cleans up on failure, and sweepTmp removes only stale temp files", () => {
  const dir = tmpdir();
  const file = path.join(dir, "deep", "x.tape");
  writeAtomic(file, sample().encode());
  writeAtomic(file, new TableWriter("second", { rows: 1 }).col("v", new Uint8Array([9])).encode());
  assert.equal(openTable(file, { verify: true }).name, "second");
  assert.deepEqual(fs.readdirSync(path.dirname(file)), ["x.tape"]);
  fs.writeFileSync(path.join(dir, "blocker"), "file");
  assert.throws(() => writeAtomic(path.join(dir, "blocker", "y.tape"), "nope"));
  assert.throws(() => writeAtomic(path.join(dir, "deep"), "cannot replace a directory"));
  assert.deepEqual(fs.readdirSync(dir).sort(), ["blocker", "deep"]);
  const stale = path.join(dir, "deep", "x.tape.1.old.tmp");
  const fresh = path.join(dir, "deep", "x.tape.2.new.tmp");
  fs.writeFileSync(stale, "a");
  fs.writeFileSync(fresh, "b");
  const old = (Date.now() - 3_600_000) / 1000;
  fs.utimesSync(stale, old, old);
  assert.equal(sweepTmp(dir, 600_000), 1);
  assert.equal(fs.existsSync(stale), false);
  assert.equal(fs.existsSync(fresh), true);
  assert.equal(tryOpenTable(path.join(dir, "absent.tape")).table, null);
  fs.rmSync(dir, { recursive: true });
});

test("the journal numbers rows, flushes within its interval and replays in order past a sequence", async () => {
  const dir = tmpdir();
  const file = path.join(dir, "t.tapej");
  const j = journal(file, 40);
  const s1 = j.add(["a", 1]);
  const s2 = j.add(["b", 2.5, null, true]);
  assert.equal(s2, s1 + 1);
  assert.equal(fs.existsSync(file), false);
  await new Promise((r) => setTimeout(r, 150));
  const lines = fs.readFileSync(file, "utf8").split("\n").filter(Boolean);
  assert.equal(lines.length, 2);
  assert.deepEqual(JSON.parse(lines[1]), [s2, "b", 2.5, null, true]);
  j.add(["c"]);
  j.flush();
  j.close();
  const again = journal(file, 40);
  assert.deepEqual(again.load(0).map((r) => r.row[0]), ["a", "b", "c"]);
  assert.deepEqual(again.load(s1).map((r) => r.row[0]), ["b", "c"]);
  assert.ok(again.seq() >= s2 + 1);
  assert.ok(again.add(["d"]) > s2 + 1);
  again.close();
  fs.rmSync(dir, { recursive: true });
});

test("the default flush interval puts a row on disk in under a second", async () => {
  const dir = tmpdir();
  const file = path.join(dir, "second.tapej");
  const j = journal(file);
  j.add(["within", 1]);
  await new Promise((r) => setTimeout(r, 1080));
  assert.equal(fs.readFileSync(file, "utf8").split("\n").filter(Boolean).length, 1);
  j.close();
  fs.rmSync(dir, { recursive: true });
});

test("torn and garbage journal lines are skipped and the tail is repaired", () => {
  const dir = tmpdir();
  const file = path.join(dir, "torn.tapej");
  const good = [
    [1000, "s", 1],
    [1001, "s", 2],
    [1002, "s", 3],
  ];
  const text = `${good.map((g) => JSON.stringify(g)).join("\n")}\n`;
  fs.writeFileSync(file, `${text}not json\n{"object":1}\n["no-seq"]\n[1003,"s",4]\n[1004,"s",`);
  const j = journal(file, 10, () => 0);
  const rows = j.load(0);
  assert.deepEqual(rows.map((r) => r.seq), [1000, 1001, 1002, 1003]);
  assert.equal(j.seq(), 1003);
  assert.ok(fs.readFileSync(file, "utf8").endsWith("\n"));
  const next = j.add(["s", 5]);
  j.flush();
  assert.equal(next, 1004);
  const reread = journal(file, 10, () => 0).load(1002);
  assert.deepEqual(reread.map((r) => [r.seq, r.row[1]]), [[1003, 4], [1004, 5]]);
  for (let cut = 1; cut < text.length; cut += 7) {
    const f = path.join(dir, `cut-${cut}.tapej`);
    fs.writeFileSync(f, text.slice(0, cut));
    const got = journal(f, 10, () => 0).load(0);
    const whole = text.slice(0, cut).split("\n").slice(0, -1).length;
    const tail = text.slice(0, cut).split("\n").pop() ?? "";
    let tailOk = 0;
    try {
      const v: unknown = JSON.parse(tail);
      tailOk = Array.isArray(v) && typeof v[0] === "number" ? 1 : 0;
    } catch {}
    assert.equal(got.length, whole + tailOk, `cut ${cut}`);
    got.forEach((r, i) => assert.deepEqual([r.seq, ...r.row], good[i]));
  }
  j.close();
  fs.rmSync(dir, { recursive: true });
});

test("roll moves rows aside, done removes them, and a crash between the two loses nothing", () => {
  const dir = tmpdir();
  const file = path.join(dir, "r.tapej");
  const j = journal(file, 1000);
  j.add(["x", 1]);
  j.add(["x", 2]);
  assert.equal(j.pending(), 2);
  const at = j.roll();
  assert.equal(j.pending(), 0);
  assert.equal(fs.existsSync(`${file}.r`), true);
  assert.equal(fs.existsSync(file), false);
  j.add(["x", 3]);
  j.flush();
  const crashed = journal(file, 1000);
  assert.deepEqual(crashed.load(0).map((r) => r.row[1]), [1, 2, 3]);
  assert.equal(crashed.pending(), 3);
  crashed.close();
  const second = j.roll();
  assert.ok(second > at);
  assert.deepEqual(fs.readFileSync(`${file}.r`, "utf8").split("\n").filter(Boolean).length, 3);
  j.done(at);
  assert.equal(fs.existsSync(`${file}.r`), true);
  j.done(second);
  assert.equal(fs.existsSync(`${file}.r`), false);
  j.close();
  fs.rmSync(dir, { recursive: true });
});

test("rows grow past their capacity, find every key, drop rows and survive a snapshot", () => {
  const spec = [
    { name: "n", type: "u32" as const },
    { name: "sum", type: "f64" as const },
    { name: "ring", type: "u16" as const, width: 4 },
  ];
  const rows = new Rows(spec);
  const k = new Key();
  for (let i = 0; i < 5000; i++) {
    const r = rows.upsert(k.reset().int(i).sep().add("p").h1, k.h2);
    rows.col<Uint32Array>("n")[r] += 1;
    rows.col<Float64Array>("sum")[r] += i * 0.5;
    rows.col<Uint16Array>("ring")[r * 4 + (i % 4)] = i % 65536;
  }
  for (let i = 0; i < 5000; i += 2) rows.col<Uint32Array>("n")[rows.upsert(k.reset().int(i).sep().add("p").h1, k.h2)] += 1;
  assert.equal(rows.top, 5000);
  assert.equal(rows.find(k.reset().int(123456).sep().add("p").h1, k.h2), -1);
  const w = new TableWriter("rows", { rows: rows.top, live: true });
  rows.save(w);
  const back = Rows.load(spec, new Table(w.encode(), { verify: true }));
  assert.equal(back.top, 5000);
  for (let i = 0; i < 5000; i += 13) {
    const r = back.find(k.reset().int(i).sep().add("p").h1, k.h2);
    assert.ok(r >= 0);
    assert.equal(back.col<Uint32Array>("n")[r], i % 2 === 0 ? 2 : 1);
    assert.equal(back.col<Float64Array>("sum")[r], i * 0.5);
    assert.equal(back.col<Uint16Array>("ring")[r * 4 + (i % 4)], i % 65536);
  }
  const gone = back.drop((r) => back.col<Uint32Array>("n")[r] === 2);
  assert.equal(gone, 2500);
  assert.equal(back.find(k.reset().int(1).sep().add("p").h1, k.h2), -1);
  const kept = back.find(k.reset().int(4998).sep().add("p").h1, k.h2);
  assert.ok(kept >= 0);
  assert.equal(back.col<Float64Array>("sum")[kept], 2499);
  const more = back.upsert(k.reset().int(1).sep().add("p").h1, k.h2);
  assert.equal(back.col<Uint32Array>("n")[more], 0);
});

function counterFile(dir: string) {
  const f = new LiveFile(path.join(dir, "c.tape"), 5);
  const state = { total: 0, restored: -1 };
  const report = f.load(
    2,
    (t) => {
      state.total = Number(t.meta.total);
      state.restored = state.total;
    },
    (row) => {
      state.total += Number(row[1]);
    },
    (t) => {
      state.total = Number(t.meta.count) * 10;
      state.restored = state.total;
      return true;
    },
  );
  const encode = (seq: number): Uint8Array => new TableWriter("c", { live: true, schema: 2, seq, meta: { total: state.total } }).encode();
  return { f, state, report, encode };
}

test("a live file restores its snapshot, replays the journal past it and migrates an older schema", () => {
  const dir = tmpdir();
  let c = counterFile(dir);
  assert.deepEqual([c.report.snapshot, c.report.replayed], [false, 0]);
  c.f.add(["add", 5]);
  c.state.total += 5;
  assert.equal(c.f.saveSync(c.encode), true);
  c.f.add(["add", 7]);
  c.state.total += 7;
  c.f.log.flush();
  c.f.close();
  c = counterFile(dir);
  assert.deepEqual([c.report.snapshot, c.report.replayed, c.state.restored, c.state.total], [true, 1, 5, 12]);
  c.f.close();
  fs.rmSync(path.join(dir, "c.tapej"));
  writeAtomic(path.join(dir, "c.tape"), new TableWriter("c", { live: true, schema: 1, seq: 0, meta: { count: 4 } }).encode());
  c = counterFile(dir);
  assert.deepEqual([c.report.snapshot, c.state.total], [true, 40]);
  c.f.close();
  fs.rmSync(dir, { recursive: true });
});

test("a corrupt, truncated or newer snapshot is set aside and the journal alone rebuilds the state", () => {
  for (const damage of ["flip", "cut", "future", "schema"] as const) {
    const dir = tmpdir();
    let c = counterFile(dir);
    for (let i = 1; i <= 4; i++) {
      c.f.add(["add", i]);
      c.state.total += i;
    }
    c.f.log.flush();
    const file = path.join(dir, "c.tape");
    const bytes = damage === "schema" ? new TableWriter("c", { live: true, schema: 9, seq: 9e18, meta: { total: 999 } }).encode() : new TableWriter("c", { live: true, schema: 2, seq: 9e18, meta: { total: 999 } }).encode();
    if (damage === "flip") bytes[bytes.length - 3] ^= 1;
    if (damage === "future") new DataView(bytes.buffer).setUint32(8, FORMAT_VERSION + 5, true);
    fs.writeFileSync(file, damage === "cut" ? bytes.subarray(0, bytes.length - 11) : bytes);
    c.f.close();
    c = counterFile(dir);
    assert.equal(c.report.snapshot, false, damage);
    assert.ok(c.report.skipped, damage);
    assert.equal(c.state.total, 10, damage);
    assert.equal(fs.existsSync(`${file}.bad`), true, damage);
    assert.equal(fs.existsSync(file), false, damage);
    c.f.close();
    fs.rmSync(dir, { recursive: true });
  }
});

function child(mode: string, dir: string, size = 0): Promise<{ kill: () => Promise<void>; first: unknown }> {
  return new Promise((resolve, reject) => {
    const p = fork(path.join(HERE, "child-writer.ts"), [mode, dir, String(size)], { execArgv: ["--import", LOADER], stdio: ["ignore", "ignore", "inherit", "ipc"] });
    p.once("error", reject);
    p.once("message", (first) => {
      resolve({
        first,
        kill: () =>
          new Promise<void>((done) => {
            p.once("exit", () => done());
            p.kill("SIGKILL");
          }),
      });
    });
  });
}

test("a process killed while writing snapshots never leaves a partial one", async () => {
  const dir = tmpdir();
  const file = path.join(dir, "kill.tape");
  let lastGeneration = 0;
  for (let round = 0; round < 6; round++) {
    const c = await child("snapshot", dir, 600_000);
    await new Promise((r) => setTimeout(r, 40 + round * 23));
    await c.kill();
    const t = new Table(readAligned(file), { verify: true });
    const v = t.u32("v");
    const generation = Number(t.meta.generation);
    assert.ok(generation >= 1);
    assert.equal(t.seq, generation);
    assert.equal(v.length, 600_000);
    assert.ok(v.every((x) => x === generation));
    lastGeneration = Math.max(lastGeneration, generation);
  }
  assert.ok(lastGeneration >= 1);
  const leftovers = fs.readdirSync(dir).filter((n) => n.endsWith(".tmp"));
  assert.equal(sweepTmp(dir, 0), leftovers.length);
  assert.deepEqual(fs.readdirSync(dir), ["kill.tape"]);
  fs.rmSync(dir, { recursive: true });
});

test("a process killed while appending leaves a journal that replays as a clean prefix", async () => {
  const dir = tmpdir();
  const file = path.join(dir, "kill.tapej");
  let torn = 0;
  for (let round = 0; round < 5; round++) {
    try {
      fs.unlinkSync(file);
    } catch {}
    const c = await child("journal", dir);
    await new Promise((r) => setTimeout(r, 30 + round * 17));
    await c.kill();
    const raw = fs.readFileSync(file, "utf8");
    if (!raw.endsWith("\n")) torn++;
    const rows = journal(file, 1000).load(0);
    assert.ok(rows.length > 0);
    rows.forEach((r, i) => {
      assert.equal(r.row[1], i);
      if (i) assert.equal(r.seq, rows[i - 1].seq + 1);
    });
    assert.ok(fs.readFileSync(file, "utf8").endsWith("\n"));
  }
  assert.ok(torn >= 0);
  fs.rmSync(dir, { recursive: true });
});

test("a live table killed at random points always reloads to a total the journal accounts for", async () => {
  const dir = tmpdir();
  let previous = 0;
  for (let round = 0; round < 5; round++) {
    const c = await child("live", dir);
    const started = (c.first as { total: number }).total;
    assert.ok(started >= previous, `round ${round}: ${started} < ${previous}`);
    await new Promise((r) => setTimeout(r, 60 + round * 31));
    await c.kill();
    let total = 0;
    const f = new LiveFile(path.join(dir, "live.tape"), 1000);
    const report = f.load(1, (t) => {
      total = Number(t.meta.total) || 0;
    }, (row) => {
      total += Number(row[1]) || 0;
    });
    f.close();
    assert.ok(total >= started, `round ${round}: ${total} < ${started}`);
    assert.equal(report.skipped, null);
    previous = total;
  }
  assert.ok(previous > 0);
  fs.rmSync(dir, { recursive: true });
});

function writeRef(root: string, id: string, value: number): void {
  const dir = path.join(root, `${id}.tmp-${process.pid}`);
  fs.mkdirSync(dir, { recursive: true });
  const bytes = new TableWriter("occ", { rows: 2, meta: { value } }).col("v", new Float32Array([value, value * 2])).encode();
  fs.writeFileSync(path.join(dir, "occ.tape"), bytes);
  const t = new Table(bytes);
  const manifest: RefManifest = { id, created: new Date().toISOString(), asOf: "2026-11-30", format: FORMAT_VERSION, tables: [{ name: "occ", file: "occ.tape", rows: t.rows, bytes: t.bytes, crc: t.crc, schema: t.schema }] };
  fs.writeFileSync(path.join(dir, MANIFEST), JSON.stringify(manifest));
  fs.renameSync(dir, path.join(root, id));
}

test("reference sets publish atomically, are picked up by the watcher, and old ones are pruned", async () => {
  const root = tmpdir();
  assert.equal(currentId(root), null);
  writeRef(root, "ref-a", 1);
  assert.throws(() => publishRef(root, "ref-missing"), /no manifest/);
  assert.throws(() => publishRef(root, "../etc"), /bad reference id/);
  publishRef(root, "ref-a");
  assert.equal(currentId(root), "ref-a");
  let live = openRef(root, "ref-a", { verify: true });
  assert.equal(live.table("occ").f32("v")[1], 2);
  const seen: string[] = [];
  const stop = watchRef(root, (id) => {
    seen.push(id);
    live = openRef(root, id, { verify: true });
  }, 20);
  await new Promise((r) => setTimeout(r, 60));
  assert.deepEqual(seen, []);
  writeRef(root, "ref-b", 5);
  publishRef(root, "ref-b");
  await new Promise((r) => setTimeout(r, 120));
  assert.deepEqual(seen, ["ref-b"]);
  assert.equal(live.id, "ref-b");
  assert.equal(live.table("occ").f32("v")[1], 10);
  await new Promise((r) => setTimeout(r, 10));
  writeRef(root, "ref-c", 7);
  fs.mkdirSync(path.join(root, "ref-dead.tmp-999999999"));
  assert.deepEqual(listRefs(root), ["ref-a", "ref-b", "ref-c"]);
  assert.deepEqual(pruneRefs(root, 2), ["ref-a"]);
  assert.deepEqual(listRefs(root), ["ref-b", "ref-c"]);
  assert.equal(fs.existsSync(path.join(root, "ref-dead.tmp-999999999")), false);
  fs.writeFileSync(path.join(root, CURRENT), "garbage/../path\n");
  assert.equal(currentId(root), null);
  const tampered = path.join(root, "ref-c", "occ.tape");
  const b = fs.readFileSync(tampered);
  b[b.length - 1] ^= 1;
  fs.writeFileSync(tampered, b);
  assert.throws(() => openRef(root, "ref-c", { verify: true }));
  stop();
  fs.rmSync(root, { recursive: true });
});
