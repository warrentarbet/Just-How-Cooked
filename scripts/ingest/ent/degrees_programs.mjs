import fs from "node:fs";
import path from "node:path";
import { loadAll, createLog, normalize, cleanCipTitle, ROOT } from "../../data/lib.mjs";

const STAGE = path.join(ROOT, "data/engine/stage/ent");
const FRAGMENTS = path.join(STAGE, "_manifest");
const LEVELS = ["A", "B", "M", "D"];

function cell(value) {
  if (value === null || value === undefined) return "";
  const text = String(value);
  return /[",\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

function writeCsv(relative, header, rows) {
  const file = path.join(STAGE, relative);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const tmp = `${file}.${process.pid}.tmp`;
  const out = fs.createWriteStream(tmp);
  out.write(header.join(",") + "\n");
  for (const row of rows) out.write(row.map(cell).join(",") + "\n");
  return new Promise((resolve, reject) => {
    out.end(() => {
      fs.renameSync(tmp, file);
      resolve(rows.length);
    });
    out.on("error", reject);
  });
}

function register(entry) {
  fs.mkdirSync(FRAGMENTS, { recursive: true });
  const file = path.join(FRAGMENTS, entry.table.replace(/\//g, "__") + ".json");
  const full = path.join(STAGE, entry.file);
  entry.bytes = fs.existsSync(full) ? fs.statSync(full).size : null;
  entry.built_at = new Date().toISOString().replace(/\.\d+Z$/, "Z");
  fs.writeFileSync(file + ".tmp", JSON.stringify(entry, null, 1));
  fs.renameSync(file + ".tmp", file);
}

const column = (name, type, unit = "", description = "") => ({ name, type, unit, description });

const log = createLog({ quiet: true });
const data = loadAll(ROOT, log);
const awards = new Map();
const national = new Map();
for (const [unitid, list] of Object.entries(data.ipeds.programs)) {
  for (const row of list) {
    if (!Array.isArray(row)) continue;
    const [cip, level, count] = row;
    const n = Number(count) || 0;
    awards.set(`${unitid}|${cip}|${level}`, n);
    national.set(`${cip}|${level}`, (national.get(`${cip}|${level}`) || 0) + n);
    national.set(cip, (national.get(cip) || 0) + n);
  }
}

const programRows = [];
let withCip = 0;
let schoolsWithPrograms = 0;
for (const school of data.schools.kept) {
  if (school.programs.length) schoolsWithPrograms++;
  for (const program of school.programs) {
    const ranked = program.cips
      .map((cip) => ({ cip, n: awards.get(`${school.id}|${cip}|${program.level}`) || 0 }))
      .sort((a, b) => b.n - a.n || (national.get(b.cip) || 0) - (national.get(a.cip) || 0) || (a.cip < b.cip ? -1 : 1));
    const total = ranked.reduce((sum, x) => sum + x.n, 0);
    if (ranked.length) withCip++;
    programRows.push([school.id, program.level, normalize(program.name), program.name, ranked.length ? ranked[0].cip : "", ranked.map((x) => x.cip).join("|"), ranked.length ? total : "", school.state]);
  }
}
programRows.sort((a, b) => a[0] - b[0] || LEVELS.indexOf(a[1]) - LEVELS.indexOf(b[1]) || (a[2] < b[2] ? -1 : a[2] > b[2] ? 1 : 0));

const nameIndex = new Map();
const addName = (name, cip, source, weight) => {
  const key = normalize(name);
  if (!key) return;
  let slot = nameIndex.get(key);
  if (!slot) nameIndex.set(key, (slot = new Map()));
  const previous = slot.get(cip);
  if (!previous || weight > previous.weight) slot.set(cip, { source, weight, name });
};
for (const [cip, title] of Object.entries(data.ipeds.titles)) {
  if (!/^\d\d\.\d{4}$/.test(cip)) continue;
  const total = national.get(cip) || 0;
  addName(cleanCipTitle(title), cip, "federal title", total);
  addName(String(title).replace(/\.$/, ""), cip, "federal title", total);
}
for (const [cip, entry] of data.cip.map) {
  const total = national.get(cip) || 0;
  if (entry.name) addName(entry.name, cip, "site name", total + 1);
  for (const synonym of entry.syn) addName(synonym, cip, "site synonym", total);
}
const nameRows = [];
for (const [key, slot] of nameIndex) {
  const ranked = [...slot.entries()].sort((a, b) => b[1].weight - a[1].weight || (a[0] < b[0] ? -1 : 1));
  const [cip, best] = ranked[0];
  nameRows.push([key, cip, best.source, ranked.length, ranked.slice(0, 6).map((x) => x[0]).join("|"), Math.round(national.get(cip) || 0)]);
}
nameRows.sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));

const cipRows = [];
for (const [cip, title] of Object.entries(data.ipeds.titles)) {
  if (!/^\d\d\.\d{4}$/.test(cip)) continue;
  const entry = data.cip.map.get(cip);
  cipRows.push([cip, cleanCipTitle(title), entry && entry.name ? entry.name : "", national.get(`${cip}|A`) || 0, national.get(`${cip}|B`) || 0, national.get(`${cip}|M`) || 0, national.get(`${cip}|D`) || 0]);
}
cipRows.sort((a, b) => (a[0] < b[0] ? -1 : 1));

await writeCsv("degrees/school_programs.csv", ["unitid", "level", "program_norm", "program_name", "cip", "cips", "awards", "state"], programRows);
await writeCsv("degrees/program_names.csv", ["name_norm", "cip", "matched_on", "cip_candidates", "cips", "national_awards"], nameRows);
await writeCsv("degrees/cip_codes.csv", ["cip", "cip_title", "site_name", "awards_associate", "awards_bachelor", "awards_master", "awards_doctorate"], cipRows);

const source = "IPEDS 2024 completions and institutions (NCES), merged with the site's school and program curation by scripts/data/lib.mjs";
const url = "https://nces.ed.gov/ipeds/datacenter/";
register({
  table: "degrees/school_programs", file: "degrees/school_programs.csv", format: "csv", key: ["unitid", "level", "program_norm"],
  columns: [
    column("unitid", "int", "", "IPEDS UNITID; ids from 900000 are schools added by hand in data/src/schools"),
    column("level", "string", "", "A associate, B bachelor's, M master's, D doctorate"),
    column("program_norm", "string", "", "the program name after the site normalize; equals normalize(degree.name) of the score request for a program picked from /data/p/<id>.json"),
    column("program_name", "string", "", "program name as shown in the dropdown"),
    column("cip", "string", "", "CIP 2020 six-digit code behind the program; when several codes share one display name, the one with the most awards at this school and level; empty for programs added by hand without a code"),
    column("cips", "string", "", "every CIP code merged into this name and level, most awards first, joined with |"),
    column("awards", "int", "degrees conferred, 2023-24", "awards at this school and level summed over cips; empty when the program has no code"),
    column("state", "string", "", "USPS state of the school"),
  ],
  source, source_url: url, source_date: "2024", fetched_at: null, license: "U.S. government work, public domain", rows: programRows.length,
  coverage: { schools_kept: data.schools.kept.length, schools_with_programs: schoolsWithPrograms, programs: programRows.length, programs_with_cip: withCip },
  notes: "Rebuilt from the same merge that writes data/dist, so it tracks every edit in data/src. Programs whose name was typed freely resolve through degrees/program_names instead.",
  built_by: "scripts/ingest/ent/degrees_programs.mjs",
});
register({
  table: "degrees/program_names", file: "degrees/program_names.csv", format: "csv", key: ["name_norm"],
  columns: [
    column("name_norm", "string", "", "normalized program name, synonym or federal CIP title"),
    column("cip", "string", "", "CIP 2020 six-digit code this name most likely means: the candidate with the most awards nationally"),
    column("matched_on", "string", "", "site name, site synonym or federal title"),
    column("cip_candidates", "int", "", "how many CIP codes carry this name"),
    column("cips", "string", "", "up to six candidate codes, most awards first, joined with |"),
    column("national_awards", "int", "degrees conferred, 2023-24, all levels", "awards of the chosen code"),
  ],
  source: "IPEDS CIP 2020 titles and the site's curated CIP names and synonyms (data/src/cip)", source_url: "https://nces.ed.gov/ipeds/cipcode/", source_date: "2024", fetched_at: null, license: "U.S. government work, public domain; curation is a project file", rows: nameRows.length,
  coverage: { names: nameRows.length, ambiguous_names: nameRows.filter((r) => r[3] > 1).length },
  notes: "Fallback for a degree typed freely or picked at a school added by hand. An exact match on name_norm is reliable; anything else should degrade to the CIP family or to no degree signal.",
  built_by: "scripts/ingest/ent/degrees_programs.mjs",
});
register({
  table: "degrees/cip_codes", file: "degrees/cip_codes.csv", format: "csv", key: ["cip"],
  columns: [
    column("cip", "string", "", "CIP 2020 six-digit code"), column("cip_title", "string", "", "federal title, cleaned as the site does"), column("site_name", "string", "", "the site's name for the major, where curated"),
    column("awards_associate", "int", "degrees conferred, 2023-24", "national associate awards"), column("awards_bachelor", "int", "degrees conferred, 2023-24", "national bachelor's awards"),
    column("awards_master", "int", "degrees conferred, 2023-24", "national master's awards"), column("awards_doctorate", "int", "degrees conferred, 2023-24", "national doctorates"),
  ],
  source: "IPEDS 2024 completions (NCES)", source_url: url, source_date: "2024", fetched_at: null, license: "U.S. government work, public domain", rows: cipRows.length,
  coverage: { cip_codes: cipRows.length, with_awards: cipRows.filter((r) => r[3] + r[4] + r[5] + r[6] > 0).length },
  notes: "National supply of graduates by field and level; the denominator for how crowded a degree is.",
  built_by: "scripts/ingest/ent/degrees_programs.mjs",
});
process.stderr.write(`degrees: ${programRows.length} school programs (${withCip} with a CIP code) at ${data.schools.kept.length} schools, ${nameRows.length} names, ${cipRows.length} CIP codes, ${log.lines.length} source warnings\n`);
