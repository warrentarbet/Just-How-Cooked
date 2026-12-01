import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { Engine, type EngineResponse } from "../engine";
import { dayNumber } from "../live";
import { currentId, publishRef } from "../store";
import { workload } from "../tools/workload";
import { ROOT, STORE, forkRef, request, tempStore } from "./helpers";

const DAY = 86_400_000;
const NOW = Date.parse("2026-11-30T15:00:00Z");

function open(root: string): Engine {
  const e = Engine.open(root, { watch: false });
  assert.ok(e);
  return e;
}

test("the engine reports nothing to open when the store is absent or its pointer is bad", () => {
  const root = fs.mkdtempSync(path.join(fs.realpathSync("/tmp"), "jhc-empty-"));
  assert.equal(Engine.open(root, { watch: false }), null);
  fs.writeFileSync(path.join(root, "CURRENT"), "ref-missing\n");
  assert.equal(Engine.open(root, { watch: false }), null);
  fs.rmSync(root, { recursive: true });
});

test("every score served is journaled within a second without anything that identifies a person", async () => {
  const root = tempStore();
  const e = open(root);
  const req = request({ role: { name: "Paralegal" }, company: { name: "Salesforce" }, school: { id: 110635, name: "University of California-Berkeley" }, degree: { name: "Political Science", level: "B" }, gpa: 3.14, past: ["Unmistakable Past Employer LLC"], location: "Sacramento" });
  const r = e.score(req, NOW);
  e.score(request({ role: { name: "Chief Vibes Officer" }, company: { name: "my uncle's secret firm" } }), NOW);
  const file = path.join(root, "live", "served.tapej");
  assert.equal(fs.existsSync(file), false);
  await new Promise((done) => setTimeout(done, 1100));
  const lines = fs.readFileSync(file, "utf8").trim().split("\n").map((l) => JSON.parse(l) as unknown[]);
  assert.equal(lines.length, 2);
  const [seq, kind, ts, soc, level, company, state, score, a, b, c, d] = lines[0];
  assert.ok(typeof seq === "number" && seq > NOW * 1000 - 1e12);
  assert.deepEqual([kind, ts, soc, level, company, state], ["s", NOW, "23-2011", 2, "salesforce", "CA"]);
  assert.equal(Math.round(score as number), r.score);
  assert.deepEqual([a, b, c, d], [r.parts.position, r.parts.company, r.parts.place, r.parts.person]);
  assert.equal(lines[1][5], "");
  const raw = fs.readFileSync(file, "utf8");
  for (const secret of ["Berkeley", "110635", "3.14", "Political", "Unmistakable", "uncle", "Vibes", "Sacramento"]) assert.ok(!raw.includes(secret), `${secret} was journaled`);
  e.close();
  fs.rmSync(root, { recursive: true });
});

test("the top position of the day and a position's history come from what was served and recorded", () => {
  const root = tempStore();
  let e = open(root);
  const idle = e.top(5, NOW);
  assert.equal(idle.basis, "index");
  assert.equal(idle.positions.length, 5);
  assert.ok(idle.positions[0].score >= idle.positions[4].score && idle.positions[0].score > 90);
  const roles: [string, number][] = [["Customer Service Representative", 3], ["Plumber", 5], ["Software Engineer", 4], ["Junior Copywriter", 2]];
  const scores = new Map<string, number[]>();
  for (const [role, n] of roles) {
    for (let i = 0; i < n; i++) {
      const d = e.detail(request({ role: { name: role }, gpa: 2 + i * 0.4 }));
      e.score(request({ role: { name: role }, gpa: 2 + i * 0.4 }), NOW + i * 1000);
      scores.set(role, [...(scores.get(role) ?? []), d.scored.total]);
    }
  }
  e.score(request({ role: { name: "Plumber" } }), NOW - DAY);
  const top = e.top(10, NOW);
  assert.equal(top.basis, "served");
  assert.equal(top.date, "2026-11-30");
  assert.deepEqual(top.positions.map((p) => p.soc), ["43-4051", "27-3043", "15-1252", "47-2152"]);
  assert.deepEqual(top.positions.map((p) => p.served), [3, 2, 4, 5]);
  const mean = (v: number[]): number => Math.round((v.reduce((x, y) => x + Math.round(y * 10) / 10, 0) / v.length) * 10) / 10;
  assert.equal(top.positions[0].score, mean(scores.get("Customer Service Representative") as number[]));
  assert.equal(top.positions[1].seniority, "entry");
  const plumber = e.position({ role: "Plumber" }, NOW);
  assert.ok(plumber);
  assert.deepEqual(plumber.served.today, 5);
  assert.equal(plumber.served.week, 6);
  assert.equal(plumber.position.soc, "47-2152");
  assert.equal(e.position({ soc: "15-1252", seniority: "lead" }, NOW)?.position.seniority, "lead");
  assert.equal(e.position({ soc: "99-9999" }, NOW), null);
  assert.equal(e.position({}, NOW), null);
  e.close();
  e = open(root);
  assert.deepEqual(e.top(10, NOW).positions.map((p) => [p.soc, p.served]), top.positions.map((p) => [p.soc, p.served]));
  assert.equal(e.live?.served.total, 15);
  for (let i = 0; i < 3; i++) e.score(request({ role: { name: "Plumber" } }), NOW + 5000 + i);
  e.live?.flush();
  const crashed = open(root);
  assert.equal(crashed.live?.served.total, 18);
  assert.equal(crashed.position({ role: "Plumber" }, NOW)?.served.today, 8);
  crashed.close();
  e.close();
  fs.rmSync(root, { recursive: true });
});

test("a daily score is kept for every position, and a week of history gives the move", () => {
  const root = tempStore();
  const e = open(root);
  const today = dayNumber(Date.now());
  const live = e.live;
  assert.ok(live);
  assert.equal(live.daily.rows.top, e.ref.detailed * 6);
  const now = e.position({ role: "Software Engineer" });
  assert.ok(now);
  assert.equal(now.history.length, 1);
  assert.equal(now.history[0].score, Math.round(now.score * 10) / 10);
  assert.equal(now.change7d, null);
  assert.equal(e.recordDay(), false);
  const positions = [];
  for (let occ = 0; occ < e.ref.detailed; occ++) for (let level = 0; level < 6; level++) positions.push({ soc: e.ref.occSoc[occ], level, score: 40 });
  assert.equal(live.daily.record(today - 7, "ref-earlier", positions), true);
  const later = e.position({ role: "Software Engineer" });
  assert.ok(later);
  assert.equal(later.change7d, Math.round((later.score - 40) * 10) / 10);
  assert.equal(later.history.length, 2);
  assert.deepEqual(later.history[0], { date: new Date((today - 7) * DAY).toISOString().slice(0, 10), score: 40, snapshot: "ref-earlier" });
  assert.equal(e.top(3).positions[0].change7d, Math.round((e.top(3).positions[0].score - 40) * 10) / 10);
  e.close();
  const again = open(root);
  assert.equal(again.position({ role: "Software Engineer" })?.change7d, later.change7d);
  assert.equal(again.live?.daily.at("15-1252", 2, today - 7), 40);
  assert.ok(Number.isNaN(again.live?.daily.at("15-1252", 2, today - 3)));
  again.close();
  fs.rmSync(root, { recursive: true });
});

test("a refresh swaps the reference set in place, and a price cut or a new horizon is shown to move a score", async () => {
  const root = tempStore();
  const first = currentId(root) as string;
  const e = Engine.open(root, { watch: true });
  assert.ok(e);
  const req = request({ role: { name: "Technical Writer" } });
  const before = e.detail(req).scored.position.score;
  const heldGrams = e.ref.set.table("grams");
  const heldModel = e.ref.set.table("model");
  assert.equal(e.live?.capability.rows.length, 1);
  assert.deepEqual(e.moves(e.detail(req).scored.position.occ, 2), []);

  const cheaper = forkRef(root, first, "price", (m) => {
    m.asOf = "2026-12-01";
    m.tiers[0].blended = m.tiers[0].blended / 4;
    m.tiers[0].costPerHour = m.tiers[0].costPerHour / 4;
    m.tiers[0].name = "Cheaper Frontier";
  });
  publishRef(root, cheaper);
  for (let i = 0; i < 60 && e.ref.id !== cheaper; i++) await new Promise((done) => setTimeout(done, 100));
  assert.equal(e.ref.id, cheaper, "the watcher picked up the published set");
  assert.equal(e.ref.set.reused, e.ref.set.tables.size - 1, "only the table that changed is read again");
  assert.equal(e.health().tablesKept, e.ref.set.tables.size - 1);
  assert.equal(e.ref.set.table("grams"), heldGrams);
  assert.notEqual(e.ref.set.table("model"), heldModel);
  const afterPrice = e.detail(req);
  assert.ok(afterPrice.scored.position.score > before, `${afterPrice.scored.position.score} after a price cut, ${before} before`);
  assert.equal(afterPrice.response.snapshot, cheaper);

  const longer = forkRef(root, cheaper, "horizon", (m) => {
    m.asOf = "2026-12-02";
    m.horizon.hours = m.horizon.hours * 6;
    m.horizon.measured = "2026-11-15";
    m.horizon.model = "a newer model";
  });
  publishRef(root, longer);
  assert.equal(e.swap(longer), true);
  assert.equal(e.swap(longer), false);
  assert.equal(e.swap("ref-does-not-exist"), false);
  const occ = afterPrice.scored.position.occ;
  const afterHorizon = e.detail(req).scored.position.score;
  assert.ok(afterHorizon > afterPrice.scored.position.score);
  const moves = e.moves(occ, 2);
  const price = moves.find((m) => m.what.startsWith("frontier tier price"));
  const horizon = moves.find((m) => m.what.startsWith("measured horizon"));
  assert.ok(price && price.points > 0 && price.to.includes("Cheaper Frontier") && price.date === "2026-12-01", JSON.stringify(moves));
  assert.ok(horizon && horizon.date === "2026-12-02", JSON.stringify(moves));
  const total = moves.reduce((n, m) => n + m.points, 0);
  assert.ok(Math.abs(total - (afterHorizon - before)) < 0.05, `moves add up to ${total}, the score moved ${afterHorizon - before}`);
  assert.equal(e.live?.capability.rows.length, 3);
  const info = e.position({ role: "Technical Writer" });
  assert.ok(info && info.moves.length === moves.length && info.snapshot === longer);
  const short = forkRef(root, longer, "below", (m) => {
    m.asOf = "2026-12-03";
    m.horizon.hours = m.horizon.hours / 4;
  });
  publishRef(root, short);
  assert.equal(e.swap(short), true);
  assert.ok(e.detail(req).scored.position.score < afterHorizon, "a measurement below the trend lowers the score");
  const down = e.moves(occ, 2).find((m) => m.date === "2026-12-03" && m.what.startsWith("measured horizon"));
  assert.ok(down && down.points < 0);
  assert.equal(e.swap(longer), true);
  e.close();
  const again = open(root);
  assert.equal(again.ref.id, short);
  assert.equal(again.live?.capability.rows.length, 4);
  assert.ok(again.moves(occ, 2).length > moves.length);
  again.close();
  fs.rmSync(root, { recursive: true });
});

test("a clean shutdown leaves snapshots that cover the journals, and a mixed load survives a restart", () => {
  const root = tempStore();
  const e = open(root);
  const requests = workload(ROOT, 3000, 3);
  for (const [i, r] of requests.entries()) e.score(r, NOW + i);
  const top = e.top(20, NOW);
  e.close();
  const live = path.join(root, "live");
  const files = fs.readdirSync(live).sort();
  assert.deepEqual(files, ["capability.tape", "daily.tape", "served.tape"]);
  const again = open(root);
  assert.equal(again.live?.served.total, 3000);
  assert.equal(again.live?.served.report.replayed, 0);
  assert.deepEqual(again.top(20, NOW), top);
  assert.ok(Object.keys(again.health()).includes("snapshot"));
  again.close();
  fs.rmSync(root, { recursive: true });
});

test("hostile and nonsense input never throws and still returns a whole response", () => {
  const opened = Engine.open(STORE, { live: false, watch: false });
  assert.ok(opened);
  const e: Engine = opened;
  const bits = ["", " ", "a", "Software Engineer", "ＦＵＬＬ ＷＩＤＴＨ", "ünïcödé naïve café", "日本語のタイトル", "مهندس برمجيات", "​‍﻿", "🔥🔥🔥", "'; DROP TABLE roles;--", "<script>alert(1)</script>", "../../etc/passwd", "%00%0a", "null", "undefined", "NaN", "constructor", "__proto__", "toString", "hasOwnProperty", "0", "-1", "1e309", "senior senior senior lead intern chief", "VP", "of", "the", "&", "&&&", "C++", "C#", ".NET", "R&D", "a".repeat(120), "x ".repeat(60), "Ph.D.", "CA", "ZZ", "new york, ny", ",", ", ,", "Springfield", "123 Main St", "$$$", "ʼ‘’“”", "\\", "/", "{role}", "{n:1-5}", "${7*7}", "%s%s%s", "\ud83d", "ǅ", "İstanbul", "ß", "ﬁnance", "i̇"];
  let state = 12345;
  const next = (): number => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    return state / 4294967296;
  };
  const pick = (): string => {
    const n = 1 + Math.floor(next() * 3);
    let out = "";
    for (let i = 0; i < n; i++) out += (i ? " " : "") + bits[Math.floor(next() * bits.length)];
    return out;
  };
  const families = ["swe", "data", "trades", "legal", "service", "healthcare", undefined, "nonsense"];
  const levels = ["A", "B", "M", "D", undefined, "Q"];
  const numbers = [null, 0, -0, 4, 4.3, 5, 2.5, 1e-9, 3.999999, NaN, Infinity, -1, 1e9];
  let n = 0;
  for (let i = 0; i < 20000; i++) {
    const req = {
      company: next() < 0.2 ? { name: pick(), id: Math.floor(next() * 1e7) } : { name: pick() },
      role: { name: pick(), family: families[Math.floor(next() * families.length)], ...(next() < 0.3 ? { id: Math.floor(next() * 5000) } : {}) },
      school: next() < 0.5 ? { name: pick(), id: [110635, 999999999, 0, -5, 900001, 1.5][Math.floor(next() * 6)] } : { name: pick() },
      degree: { name: pick(), level: levels[Math.floor(next() * levels.length)] },
      gpa: numbers[Math.floor(next() * numbers.length)],
      past: Array.from({ length: Math.floor(next() * 7) }, pick),
      ...(next() < 0.6 ? { location: pick() } : {}),
      ...(next() < 0.5 ? { years: numbers[Math.floor(next() * numbers.length)] ?? undefined } : {}),
    } as unknown as Parameters<Engine["score"]>[0];
    const r: EngineResponse = e.score(req, NOW);
    n++;
    assert.ok(Number.isInteger(r.score) && r.score >= 0 && r.score <= 100, `score ${r.score} for ${JSON.stringify(req)}`);
    assert.equal(r.parts.position + r.parts.company + r.parts.place + r.parts.person, r.score, JSON.stringify(req));
    assert.ok(r.reasons.length >= 4 && r.reasons.length <= 6, `${r.reasons.length} reasons for ${JSON.stringify(req)}`);
    assert.ok(r.locked.length >= 5 && r.locked.length <= 8);
    assert.ok(r.verdict.label && r.verdict.line && r.position.soc && r.position.title);
    let text = r.reasons.map((x) => `${x.value} ${x.label} ${x.detail} ${x.source}`).join(" ") + " " + r.verdict.line + " " + r.locked.map((x) => x.label).join(" ");
    for (const name of [req.role.name, req.company.name, req.school.name, req.degree.name, req.location ?? "", ...req.past].map((x) => x.trim()).filter(Boolean).sort((a, b) => b.length - a.length)) text = text.split(name).join("_");
    assert.ok(!/NaN|undefined|Infinity|\[object/.test(text), `${text} for ${JSON.stringify(req)}`);
  }
  assert.equal(n, 20000);
  for (const q of [{ role: "🔥" }, { role: "a".repeat(120) }, { soc: "15-1252", seniority: "bogus" }, { soc: "00-0000" }, { role: "__proto__", family: "constructor" }]) assert.doesNotThrow(() => e.position(q, NOW));
  assert.doesNotThrow(() => e.top(0, NOW));
  assert.doesNotThrow(() => e.top(1e9, NOW));
  e.close();
});
