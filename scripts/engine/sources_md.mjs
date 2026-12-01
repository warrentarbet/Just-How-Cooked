import fs from "node:fs";
import path from "node:path";
import "./ts.mjs";

const root = path.resolve(import.meta.dirname, "../..");
const doc = path.join(root, "docs/SOURCES.md");
const store = path.join(root, "data/engine/store");
const TITLE = "## What the engine compiles and serves (engine)";
const { currentId, openRef } = await import("../../src/engine/store/index.ts");
const { SOURCES } = await import("../../src/engine/compiler/build-model.ts");

const id = currentId(store);
if (!id) {
  console.error("sources: no published reference set; run scripts/engine/compile.mjs first");
  process.exit(1);
}
const set = openRef(store, id);
const manifest = set.manifest;
const model = set.table("model").meta;
const stages = { occ: JSON.parse(fs.readFileSync(path.join(root, "data/engine/stage/occ/MANIFEST.json"), "utf8")), ent: JSON.parse(fs.readFileSync(path.join(root, "data/engine/stage/ent/MANIFEST.json"), "utf8")) };
const mb = (n) => `${(n / 1048576).toFixed(2)} MB`;
const count = (n) => Number(n).toLocaleString("en-US");
const cell = (s) => String(s ?? "").replace(/\|/g, "/").replace(/\s+/g, " ").trim();

const text = fs.existsSync(doc) ? fs.readFileSync(doc, "utf8") : "";
const status = { live: 0, archived: 0, local: 0, gated: 0 };
let section = "";
for (const line of text.split("\n")) {
  if (line.startsWith("## ")) section = line;
  if (section === TITLE || !line.startsWith("| ") || line.startsWith("| Source |") || line.startsWith("|---")) continue;
  const cells = line.split("|").map((c) => c.trim());
  if (cells.length < 8) continue;
  const s = cells[2].toLowerCase();
  if (s.startsWith("local")) status.local++;
  else if (s.startsWith("gated") && !cells[4]) status.gated++;
  else if (s.includes("web.archive.org")) status.archived++;
  else status.live++;
}

const inputs = Object.entries(manifest.inputs ?? {});
const all = [...Object.keys(stages.occ.tables).map((t) => `occ/${t}`), ...Object.keys(stages.ent.tables).map((t) => `ent/${t}`)];
const unread = all.filter((t) => !(manifest.inputs ?? {})[t]);
const lines = [];
lines.push(TITLE, "");
lines.push("The engine makes no request to any outside host. `scripts/engine/compile.mjs` reads the staged tables of the two sections above, checks each against its manifest, and writes one set of read-only binary snapshots under `data/engine/store/`; the running service loads the set named in `data/engine/store/CURRENT` and swaps to a new one within two seconds of that file changing. `scripts/ingest/refresh.sh` runs the whole chain: fetch, stage, check, compile, gate, swap. This section is rewritten by `scripts/engine/sources_md.mjs` from the published set, so it describes what is being served.", "");
lines.push(`Published set: \`${manifest.id}\`, as of ${manifest.asOf}, ${manifest.tables.length} tables, ${mb(manifest.bytes)}, compiled from ${inputs.length} of the ${all.length} staged tables. Occupation stage generated ${cell(manifest.stage?.occ) || "unknown"}; entities stage generated ${cell(manifest.stage?.ent) || "unknown"}. Compiler warnings: ${manifest.warnings?.length ? manifest.warnings.map(cell).join("; ") : "none"}.`, "");
lines.push(`Sources behind the two stages, by status in the tables above: ${status.live} fetched directly, ${status.archived} fetched through the Wayback Machine because the publisher blocks unattended clients, ${status.local} local project files, ${status.gated} gated and not fetched.`, "");
lines.push("### Source lines a visitor sees", "");
lines.push("Every reason in a score response names its source and the date of the data. The date is the `source_date` of the staged table named here, read at compile time.", "");
lines.push("| Line shown | Dated from staged table | Date shown |", "|---|---|---|");
for (const [key, [name, stage, table]] of Object.entries(SOURCES)) lines.push(`| ${cell(name)} | \`${stage}/${table}\` | ${cell(model.sources?.[key]?.date)} |`);
lines.push("");
lines.push("### Staged tables compiled into the published set", "");
lines.push("| Staged table | Rows read | Size | Source date |", "|---|---|---|---|");
for (const [name, v] of inputs) lines.push(`| \`${name}\` | ${count(v.rows)} | ${mb(v.bytes)} | ${cell(v.date)} |`);
lines.push("");
lines.push("### Compiled tables", "");
lines.push("| Table | Rows | Size |", "|---|---|---|");
for (const t of manifest.tables) lines.push(`| \`${t.name}\` | ${count(t.rows)} | ${mb(t.bytes)} |`);
lines.push("");
lines.push("### Staged and not read by the compiler", "");
lines.push(`${unread.length} staged tables are not read directly. They are inputs to staged tables that are read (the per-measure exposure files behind \`occ/exposure_occ\`, the task files behind \`occ/cost_test_task\`, the monthly series behind the latest-period tables), history kept so a trend can be drawn later, or evidence for the write-up: ${unread.map((t) => `\`${t}\``).join(", ")}.`, "");
lines.push("### Cadence", "");
lines.push("No timer or service is installed. The cadence each source deserves is in the Refresh column of the two tables above. In practice: `scripts/ingest/refresh.sh daily` once a day covers model prices, capability measurements, layoff notices, filings and postings; `scripts/ingest/refresh.sh` (everything) once a week picks up the weekly and monthly series; the entities stage re-downloads each file when its own maximum age has passed (a day for layoff notices and listings, a week for filings, longer for the rest); the occupation stage always re-downloads prices and capability measurements and keeps every other file until a run with `--fresh`, so run `scripts/ingest/refresh.sh --fresh` when a publisher releases (wages each spring, projections and O*NET in late August, completions and the Scorecard in autumn). Each run ends at the gate: a compiled set that breaks more than five of the ninety sanity cases, reorders the five named positions, or moves positions by more than four points on average stays unpublished until someone reads the printed moves and reruns with `--force`.");
const block = `${lines.join("\n").replace(/\n+$/, "")}\n`;

const body = text.split("\n");
const start = body.findIndex((l) => l.trim() === TITLE);
let out;
if (start >= 0) {
  let stop = body.length;
  for (let i = start + 1; i < body.length; i++) {
    if (body[i].startsWith("## ")) {
      stop = i;
      break;
    }
  }
  const head = body.slice(0, start).join("\n").replace(/\n+$/, "");
  const tail = body.slice(stop).join("\n").replace(/^\n+|\n+$/g, "");
  out = `${head ? `${head}\n\n` : ""}${block}${tail ? `\n${tail}\n` : ""}`;
} else {
  const base = text.trim() ? text.replace(/\n+$/, "") : "# Sources\n\nEvery source the backend reads: URL, what it gives, license, fetch date, size, refresh cadence and status. One section per stage owner.";
  out = `${base}\n\n${block}`;
}
const tmp = `${doc}.tmp.${process.pid}`;
fs.writeFileSync(tmp, out.endsWith("\n") ? out : `${out}\n`);
fs.renameSync(tmp, doc);
console.log(`sources: wrote the engine section of docs/SOURCES.md for ${manifest.id}: ${inputs.length} staged tables read, ${status.live + status.archived} sources fetched (${status.archived} through the Wayback Machine), ${status.gated} gated`);
