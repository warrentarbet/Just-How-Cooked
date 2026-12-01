import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";
import crypto from "node:crypto";
import { ROOT, loadAll, createLog, schoolRow, programRows, companyRow, roleRow } from "./lib.mjs";
import { employerRows } from "./employers.mjs";

const argv = process.argv.slice(2);
const quiet = argv.includes("--quiet");
const outAt = argv.indexOf("--out");
if (outAt >= 0 && !argv[outAt + 1]) {
  console.error("usage: node scripts/data/build.mjs [--out <dir>] [--quiet]");
  process.exit(2);
}
const log = createLog({ quiet });
const t0 = performance.now();

let data;
try {
  data = loadAll(ROOT, log);
} catch (e) {
  console.error(`build: ${e.message}`);
  process.exit(1);
}

const dist = outAt >= 0 ? path.resolve(argv[outAt + 1]) : path.join(ROOT, "data/dist");
const dataDir = path.dirname(dist);
const base = path.basename(dist);
const stamp = `${process.pid}-${Date.now()}`;
const tmp = path.join(dataDir, `.${base}-tmp-${stamp}`);
const old = path.join(dataDir, `.${base}-old-${stamp}`);
const staleRe = new RegExp(`^\\.${base.replace(/[^\w-]/g, "\\$&")}-(tmp|old)-(\\d+)-(\\d+)$`);

function sweepStale() {
  let names = [];
  try {
    names = fs.readdirSync(dataDir);
  } catch {
    return;
  }
  for (const n of names) {
    const m = staleRe.exec(n);
    if (!m) continue;
    let alive = false;
    try {
      process.kill(Number(m[2]), 0);
      alive = true;
    } catch (e) {
      alive = e.code === "EPERM";
    }
    if (!alive || Date.now() - Number(m[3]) > 3600e3) fs.rmSync(path.join(dataDir, n), { recursive: true, force: true });
  }
}

const kb = (n) => (n >= 1048576 ? `${(n / 1048576).toFixed(2)} MB` : `${(n / 1024).toFixed(1)} KB`);

const schoolsJson = JSON.stringify({ rows: data.schools.kept.map(schoolRow) });
const companiesJson = JSON.stringify({ rows: data.companies.rows.map(companyRow) });
const rolesJson = JSON.stringify({ rows: data.roles.rows.map(roleRow) });
const employers = employerRows(ROOT);
const EMPLOYER_CHUNK = 4000;
const eFiles = [];
for (let i = 0; i < employers.length; i += EMPLOYER_CHUNK) eFiles.push(JSON.stringify({ rows: employers.slice(i, i + EMPLOYER_CHUNK), more: i + EMPLOYER_CHUNK < employers.length }));
if (!eFiles.length) eFiles.push(JSON.stringify({ rows: [], more: false }));
const awards = new Map();
const national = new Map();
for (const [unitid, list] of Object.entries(data.ipeds.programs)) {
  for (const row of list) {
    if (!Array.isArray(row)) continue;
    const n = Number(row[2]) || 0;
    awards.set(`${unitid}|${row[0]}|${row[1]}`, n);
    national.set(row[0], (national.get(row[0]) || 0) + n);
  }
}
const cipOf = (school, program) => {
  if (!program.cips.length) return "";
  if (program.cips.length === 1) return program.cips[0];
  const at = (cip) => awards.get(`${school.id}|${cip}|${program.level}`) || 0;
  return program.cips.slice().sort((a, b) => at(b) - at(a) || (national.get(b) || 0) - (national.get(a) || 0) || (a < b ? -1 : 1))[0];
};
const withCip = (s) => programRows(s).map((row, i) => [...row, cipOf(s, s.programs[i])]);
const pFiles = [...data.schools.kept].sort((a, b) => a.id - b.id).map((s) => [s.id, JSON.stringify(withCip(s)), s.programs.length]);
const programCount = pFiles.reduce((n, f) => n + f[2], 0);

const hash = crypto.createHash("sha256");
for (const [name, body] of [["schools.json", schoolsJson], ["companies.json", companiesJson], ["roles.json", rolesJson]]) hash.update(`${name}\0${body}\0`);
eFiles.forEach((body, i) => hash.update(`e/${i}.json\0${body}\0`));
for (const [id, body] of pFiles) hash.update(`p/${id}.json\0${body}\0`);
const v = hash.digest("hex").slice(0, 16);
const manifestJson = JSON.stringify({ v, counts: { schools: data.schools.kept.length, programs: programCount, companies: data.companies.rows.length, roles: data.roles.rows.length, employers: employers.length } });

sweepStale();
try {
  fs.mkdirSync(dataDir, { recursive: true });
  fs.mkdirSync(path.join(tmp, "p"), { recursive: true });
  fs.writeFileSync(path.join(tmp, "schools.json"), schoolsJson);
  fs.writeFileSync(path.join(tmp, "companies.json"), companiesJson);
  fs.writeFileSync(path.join(tmp, "roles.json"), rolesJson);
  fs.mkdirSync(path.join(tmp, "e"), { recursive: true });
  eFiles.forEach((body, i) => fs.writeFileSync(path.join(tmp, "e", `${i}.json`), body));
  for (const [id, body] of pFiles) fs.writeFileSync(path.join(tmp, "p", `${id}.json`), body);
  fs.writeFileSync(path.join(tmp, "manifest.json"), manifestJson);
} catch (e) {
  fs.rmSync(tmp, { recursive: true, force: true });
  console.error(`build: writing ${path.relative(ROOT, tmp)} failed: ${e.message}`);
  process.exit(1);
}

let moved = false;
try {
  fs.renameSync(dist, old);
  moved = true;
} catch (e) {
  if (e.code !== "ENOENT") {
    fs.rmSync(tmp, { recursive: true, force: true });
    console.error(`build: cannot move the current index aside: ${e.message}`);
    process.exit(1);
  }
}
try {
  fs.renameSync(tmp, dist);
} catch (e) {
  if (moved) {
    try {
      fs.renameSync(old, dist);
    } catch {}
  }
  fs.rmSync(tmp, { recursive: true, force: true });
  console.error(`build: cannot swap in the new index: ${e.message}`);
  process.exit(1);
}
if (moved) fs.rmSync(old, { recursive: true, force: true });

const gz = (s) => zlib.gzipSync(s, { level: 9 }).length;
const pBytes = pFiles.reduce((n, f) => n + Buffer.byteLength(f[1]), 0);
const largest = pFiles.reduce((m, f) => (Buffer.byteLength(f[1]) > m[1] ? [f[0], Buffer.byteLength(f[1])] : m), [0, 0]);
const drops = {};
for (const s of data.schools.all) if (s.drop) drops[s.drop] = (drops[s.drop] || 0) + 1;
const added = data.schools.kept.filter((s) => s.source === "add").length;
const line = (name, body) => console.log(`  ${name.padEnd(15)} ${kb(Buffer.byteLength(body)).padStart(10)}  gzip ${kb(gz(body)).padStart(9)}`);

const shown = path.relative(ROOT, dist);
console.log(`built ${shown && !shown.startsWith("..") ? shown : dist} v=${v} in ${Math.round(performance.now() - t0)} ms`);
console.log(`  schools ${data.schools.kept.length} (${added} added; dropped ${Object.entries(drops).map(([k, n]) => `${k} ${n}`).join(", ") || "none"})  programs ${programCount}  companies ${data.companies.rows.length}  roles ${data.roles.rows.length}`);
line("schools.json", schoolsJson);
console.log(`  ${"p/<id>.json".padEnd(15)} ${kb(pBytes).padStart(10)}  ${pFiles.length} files, largest ${largest[0]} ${kb(largest[1])}`);
line("companies.json", companiesJson);
line("roles.json", rolesJson);
console.log(`  ${"e/<n>.json".padEnd(15)} ${kb(eFiles.reduce((n, f) => n + Buffer.byteLength(f), 0)).padStart(10)}  ${eFiles.length} files, ${employers.length} employers, gzip ${kb(eFiles.reduce((n, f) => n + gz(f), 0))}`);
line("manifest.json", manifestJson);
if (log.lines.length) console.log(`  ${log.lines.length} warning${log.lines.length === 1 ? "" : "s"}${quiet ? " (suppressed by --quiet)" : " (see stderr)"}`);
