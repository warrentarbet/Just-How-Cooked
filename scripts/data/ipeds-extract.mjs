import fs from "node:fs";
import path from "node:path";

const [vendorDir, outDir] = process.argv.slice(2);
if (!vendorDir || !outDir) {
  console.error("usage: node ipeds-extract.mjs <vendorDir> <outDir>");
  process.exit(1);
}

function parseCsv(text) {
  const rows = [];
  let row = [], field = "", q = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (q) {
      if (c === '"') {
        if (text[i + 1] === '"') { field += '"'; i++; } else q = false;
      } else field += c;
    } else if (c === '"') q = true;
    else if (c === ",") { row.push(field); field = ""; }
    else if (c === "\n") { row.push(field); rows.push(row); row = []; field = ""; }
    else if (c !== "\r") field += c;
  }
  if (field.length || row.length) { row.push(field); rows.push(row); }
  return rows;
}

function table(file) {
  const rows = parseCsv(fs.readFileSync(path.join(vendorDir, file), "utf8").replace(/^﻿/, ""));
  const head = rows[0].map((h) => h.trim());
  return rows.slice(1).filter((r) => r.length === head.length).map((r) => Object.fromEntries(head.map((h, i) => [h, r[i].trim()])));
}

const STATES = "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split(" ");
const SECTOR = { 0: "admin-unit", 1: "public-4yr", 2: "private-nonprofit-4yr", 3: "for-profit-4yr", 4: "public-2yr", 5: "private-nonprofit-2yr", 6: "for-profit-2yr", 7: "public-lt2yr", 8: "private-nonprofit-lt2yr", 9: "for-profit-lt2yr", 99: "unknown" };
const LEVEL = { 3: "A", 5: "B", 7: "M", 17: "D", 18: "D", 19: "D" };

const cip = new Map();
for (const r of table("CIPCode2020.csv")) {
  const code = r.CIPCode.replace(/[="]/g, "");
  if (/^\d\d\.\d{4}$/.test(code)) cip.set(code, r.CIPTitle.replace(/\.$/, ""));
}

const programs = new Map();
const weight = new Map();
const cipUse = new Map();
for (const r of table("C2024_a.csv")) {
  const lv = LEVEL[r.AWLEVEL];
  if (!lv || r.CIPCODE === "99" || !cip.has(r.CIPCODE)) continue;
  const n = Number(r.CTOTALT) || 0;
  const key = `${r.CIPCODE}|${lv}`;
  let m = programs.get(r.UNITID);
  if (!m) programs.set(r.UNITID, (m = new Map()));
  m.set(key, (m.get(key) || 0) + n);
  if (r.MAJORNUM === "1") weight.set(r.UNITID, (weight.get(r.UNITID) || 0) + n);
  const u = cipUse.get(r.CIPCODE) || { n: 0, schools: new Set() };
  u.n += n;
  u.schools.add(r.UNITID);
  cipUse.set(r.CIPCODE, u);
}

fs.mkdirSync(outDir, { recursive: true });
const institutions = [];
const byState = new Map(STATES.map((s) => [s, []]));
for (const r of table("HD2024.csv")) {
  if (!byState.has(r.STABBR) || r.CYACTIVE !== "1") continue;
  const progs = programs.get(r.UNITID);
  const inst = {
    id: Number(r.UNITID),
    name: r.INSTNM,
    alias: r.IALIAS === "" ? "" : r.IALIAS,
    city: r.CITY,
    state: r.STABBR,
    sector: SECTOR[r.SECTOR] ?? "unknown",
    size: Number(r.INSTSIZE),
    hbcu: r.HBCU === "1",
    system: r.F1SYSNAM.startsWith("-") ? "" : r.F1SYSNAM,
    web: r.WEBADDR,
    degreesAwarded: weight.get(r.UNITID) || 0,
    programCount: progs ? progs.size : 0,
    keep: !!progs && r.SECTOR !== "0",
  };
  institutions.push(inst);
  byState.get(r.STABBR).push(inst);
}

const clean = (s) => String(s).replace(/[\t\n]/g, " ");
for (const [st, list] of byState) {
  list.sort((a, b) => b.degreesAwarded - a.degreesAwarded);
  const lines = ["id\tname\tialias\tcity\tsector\tdegreesAwarded\tprogramCount\tkeepByDefault\tsystem\tweb"];
  for (const i of list) lines.push([i.id, i.name, i.alias, i.city, i.sector, i.degreesAwarded, i.programCount, i.keep ? "yes" : "no", i.system, i.web].map(clean).join("\t"));
  fs.writeFileSync(path.join(outDir, `${st}.tsv`), lines.join("\n") + "\n");
}

const progOut = {};
for (const [id, m] of programs) progOut[id] = [...m].map(([k, n]) => { const [c, lv] = k.split("|"); return [c, lv, n]; });
fs.writeFileSync(path.join(outDir, "institutions.json"), JSON.stringify(institutions));
fs.writeFileSync(path.join(outDir, "programs.json"), JSON.stringify(progOut));
fs.writeFileSync(path.join(outDir, "cip-titles.json"), JSON.stringify(Object.fromEntries(cip)));
const cipLines = ["cip\ttitle\ttotalAwards\tschools"];
for (const [c, u] of [...cipUse].sort((a, b) => a[0].localeCompare(b[0]))) cipLines.push([c, cip.get(c), u.n, u.schools.size].join("\t"));
fs.writeFileSync(path.join(outDir, "cip-used.tsv"), cipLines.join("\n") + "\n");

const kept = institutions.filter((i) => i.keep).length;
console.log(`institutions ${institutions.length} keepByDefault ${kept} cipUsed ${cipUse.size}`);
for (const st of STATES) process.stdout.write(`${st}:${byState.get(st).length}/${byState.get(st).filter((i) => i.keep).length} `);
console.log();
