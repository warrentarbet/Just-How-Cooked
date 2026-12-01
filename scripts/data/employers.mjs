import fs from "node:fs";
import path from "node:path";

const KINDS = {
  college: "University",
  community_college: "Community college",
  trade_school: "Trade school",
  school_district: "School district",
  school: "School",
  federal: "Federal government",
  state_government: "State government",
  local_government: "Local government",
  nonprofit: "Nonprofit",
  hospital: "Hospital",
  health: "Health care",
};
const SECTORS = new Set(["tech", "ai", "finance", "consulting", "healthcare", "consumer", "industrial", "media", "transport", "public"]);
const TOP = 194;
const MAX_ALIASES = 6;

function parse(text) {
  const rows = [];
  let row = [];
  let cell = "";
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c === '"') {
        if (text[i + 1] === '"') {
          cell += '"';
          i++;
        } else quoted = false;
      } else cell += c;
    } else if (c === '"') quoted = true;
    else if (c === ",") {
      row.push(cell);
      cell = "";
    } else if (c === "\n") {
      row.push(cell);
      rows.push(row);
      row = [];
      cell = "";
    } else if (c !== "\r") cell += c;
  }
  if (cell || row.length) {
    row.push(cell);
    rows.push(row);
  }
  const head = rows.shift() ?? [];
  return rows.filter((r) => r.length === head.length).map((r) => Object.fromEntries(head.map((h, i) => [h, r[i]])));
}

function read(file) {
  try {
    return parse(fs.readFileSync(file, "utf8"));
  } catch (e) {
    if (e.code === "ENOENT") return [];
    throw e;
  }
}

export function employerRows(root) {
  const dir = path.join(root, "data/engine/stage/ent/companies");
  const aliases = new Map();
  for (const a of read(path.join(dir, "employer_aliases.csv"))) {
    if (a.target !== "employer" || !a.alias) continue;
    const list = aliases.get(a.norm);
    if (list) list.push(a.alias);
    else aliases.set(a.norm, [a.alias]);
  }
  const rows = [];
  for (const e of read(path.join(dir, "employers.csv"))) {
    const name = String(e.name ?? "").trim();
    if (!name || !SECTORS.has(e.sector)) continue;
    const kind = KINDS[e.kind] ?? "";
    const state = /^[A-Z]{2}$/.test(e.hq_state) ? e.hq_state : "";
    const sub = kind && state ? `${kind} · ${state}` : kind || state;
    const w = Number(e.weight);
    const weight = Number.isFinite(w) ? Math.max(1, Math.min(90, Math.round((w * 90) / TOP))) : 1;
    const alts = (aliases.get(e.norm) ?? []).filter((a) => a !== name).slice(0, MAX_ALIASES);
    rows.push([null, name, e.sector, sub, alts, weight]);
  }
  rows.sort((a, b) => b[5] - a[5] || (a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0));
  return rows;
}
