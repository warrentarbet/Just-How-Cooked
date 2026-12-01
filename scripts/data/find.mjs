import fs from "node:fs";
import { ROOT, LIMIT, STATES, SECTORS, FAMILIES, loadAll, createLog, prepare, search } from "./lib.mjs";

const USAGE = `usage:
  node scripts/data/find.mjs school "<query>"
  node scripts/data/find.mjs degree <unitid> ["<query>"]
  node scripts/data/find.mjs company "<query>"
  node scripts/data/find.mjs role "<query>"
  node scripts/data/find.mjs batch <school|company|role> <file|->
  node scripts/data/find.mjs stats
options: --json  machine-readable output; --quiet  hide source warnings`;

const argv = process.argv.slice(2);
const json = argv.includes("--json");
const quiet = argv.includes("--quiet");
const args = argv.filter((a) => a !== "--json" && a !== "--quiet");
const cmd = args[0];

function fail(msg, code = 2) {
  console.error(msg);
  process.exit(code);
}

if (!["school", "degree", "company", "role", "batch", "stats"].includes(cmd)) fail(USAGE);

let data;
try {
  data = loadAll(ROOT, createLog({ quiet }));
} catch (e) {
  fail(`find: ${e.message}`, 1);
}

const out = (v) => process.stdout.write(typeof v === "string" ? v + "\n" : JSON.stringify(v, null, 1) + "\n");

const kinds = {
  school: {
    index: () => prepare(data.schools.kept),
    obj: (s, tier) => ({ id: s.id, name: s.name, city: s.city, state: s.state, weight: s.weight, aliases: s.aliases, tier }),
    line: (s) => `${String(s.id).padEnd(7)} ${s.name}  |  ${s.city}, ${s.state}  |  w${s.weight}  |  ${s.aliases.length ? s.aliases.join("; ") : "-"}`,
    short: (s) => `${s.name} (${s.state} ${s.id})`,
  },
  company: {
    index: () => prepare(data.companies.rows),
    obj: (c, tier) => ({ id: c.id, name: c.name, sector: c.group, weight: c.weight, aliases: c.aliases, tier }),
    line: (c) => `${String(c.id).padEnd(5)} ${c.name}  |  ${c.group}  |  w${c.weight}  |  ${c.aliases.length ? c.aliases.join("; ") : "-"}`,
    short: (c) => `${c.name} (${c.group})`,
  },
  role: {
    index: () => prepare(data.roles.rows),
    obj: (r, tier) => ({ id: r.id, title: r.name, family: r.group, weight: r.weight, aliases: r.aliases, tier }),
    line: (r) => `${String(r.id).padEnd(5)} ${r.name}  |  ${r.group}  |  w${r.weight}  |  ${r.aliases.length ? r.aliases.join("; ") : "-"}`,
    short: (r) => `${r.name} (${r.group})`,
  },
};

function lookup(kind, query) {
  const k = kinds[kind];
  const hits = search(k.index(), query, LIMIT);
  if (json) return out(hits.map((h) => k.obj(h.item, h.tier)));
  if (!hits.length) return out(`no match for "${query}"`);
  out(hits.map((h) => k.line(h.item)).join("\n"));
}

function degree(idArg, query) {
  const id = Number(idArg);
  const s = data.schools.byId.get(id);
  if (!Number.isInteger(id) || !s) fail(`find: unknown school id ${idArg}`, 1);
  const index = prepare(s.programs, { aliases: (p) => p.syn, weight: () => 0 });
  const q = String(query ?? "").trim();
  const hits = q ? search(index, q, 0) : index.map((r) => ({ item: r.item, tier: null }));
  const head = { id: s.id, name: s.name, city: s.city, state: s.state, kept: s.keep, drop: s.drop, programs: s.programs.length };
  if (json) return out({ school: head, query: q, matches: hits.length, results: hits.map((h) => ({ name: h.item.name, level: h.item.level, syn: h.item.syn, cips: h.item.cips, tier: h.tier })) });
  const status = s.keep ? "" : `  [not in index: ${s.drop}]`;
  const lines = [`${s.id} ${s.name} (${s.city}, ${s.state}), ${s.programs.length} program${s.programs.length === 1 ? "" : "s"}${status}`];
  lines.push(q ? `${hits.length} match "${q}"${hits.length > LIMIT ? `, the dropdown shows the first ${LIMIT}` : ""}` : "all programs");
  hits.forEach((h, i) => {
    const p = h.item;
    const extra = [p.cips.length ? p.cips.join(",") : "added", p.syn.length ? `syn: ${p.syn.join("; ")}` : ""].filter(Boolean).join("  ");
    lines.push(`${String(i + 1).padStart(4)}. ${p.name} (${p.level})  ${extra}`);
  });
  out(lines.join("\n"));
}

function batch(kind, file) {
  const k = kinds[kind];
  if (!k) fail(USAGE);
  let text;
  try {
    text = fs.readFileSync(file === "-" ? 0 : file, "utf8");
  } catch (e) {
    fail(`find: cannot read ${file}: ${e.code || e.message}`, 1);
  }
  const index = k.index();
  const res = [];
  for (const raw of text.split("\n")) {
    const q = raw.trim();
    if (!q) continue;
    res.push({ query: q, hits: search(index, q, LIMIT) });
  }
  if (json) return out(res.map((r) => ({ query: r.query, results: r.hits.map((h) => k.obj(h.item, h.tier)) })));
  out(res.map((r) => `${r.query} => ${r.hits.length ? r.hits.slice(0, 3).map((h) => k.short(h.item)).join(" | ") : "MISS"}`).join("\n"));
}

function stats() {
  const perState = {};
  for (const st of STATES) perState[st] = { kept: 0, dropped: 0, added: 0 };
  const drops = { default: 0, edit: 0, "no-programs": 0 };
  let edited = 0;
  for (const s of data.schools.all) {
    const st = perState[s.state] || (perState[s.state] = { kept: 0, dropped: 0, added: 0 });
    if (s.keep) st.kept++;
    else {
      st.dropped++;
      drops[s.drop]++;
    }
    if (s.source === "add") st.added++;
    if (s.edited.length) edited++;
  }
  const count = (rows, keys) => {
    const m = Object.fromEntries(keys.map((k) => [k, 0]));
    for (const r of rows) m[r.group] = (m[r.group] || 0) + 1;
    return m;
  };
  const programs = data.schools.kept.reduce((n, s) => n + s.programs.length, 0);
  const named = data.cip.map.size;
  const r = {
    schools: { kept: data.schools.kept.length, dropped: data.schools.all.length - data.schools.kept.length, dropReasons: drops, added: data.schools.all.filter((s) => s.source === "add").length, edited },
    programs: { rows: programs, cipNamed: named },
    companies: { total: data.companies.rows.length, perSector: count(data.companies.rows, SECTORS) },
    roles: { total: data.roles.rows.length, perFamily: count(data.roles.rows, FAMILIES) },
    perState,
    sourceFiles: { schools: data.schools.files, cip: data.cip.files, companies: data.companies.files, roles: data.roles.files },
    warnings: data.warnings.length,
  };
  if (json) return out(r);
  const lines = [];
  lines.push(`schools  kept ${r.schools.kept}  dropped ${r.schools.dropped} (default ${drops.default}, edit ${drops.edit}, no programs ${drops["no-programs"]})  added ${r.schools.added}  edited ${edited}`);
  lines.push(`programs ${programs} rows in the index, ${named} CIP codes with curated names`);
  lines.push(`companies ${r.companies.total}: ${Object.entries(r.companies.perSector).map(([k, n]) => `${k} ${n}`).join(", ")}`);
  lines.push(`roles ${r.roles.total}: ${Object.entries(r.roles.perFamily).map(([k, n]) => `${k} ${n}`).join(", ")}`);
  lines.push("per state (kept/dropped, +added):");
  const cells = Object.entries(perState).map(([st, c]) => `${st} ${c.kept}/${c.dropped}${c.added ? ` +${c.added}` : ""}`.padEnd(16));
  for (let i = 0; i < cells.length; i += 6) lines.push("  " + cells.slice(i, i + 6).join("").trimEnd());
  lines.push(`source files: schools ${r.sourceFiles.schools}, cip ${r.sourceFiles.cip}, companies ${r.sourceFiles.companies}, roles ${r.sourceFiles.roles}; warnings ${r.warnings}`);
  out(lines.join("\n"));
}

if (cmd === "stats") stats();
else if (cmd === "batch") {
  if (args.length < 3) fail(USAGE);
  batch(args[1], args[2]);
} else if (cmd === "degree") {
  if (args.length < 2) fail(USAGE);
  degree(args[1], args.slice(2).join(" "));
} else {
  if (args.length < 2) fail(USAGE);
  lookup(cmd, args.slice(1).join(" "));
}
