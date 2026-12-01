import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";

export const ROOT = path.resolve(process.env.JHC_ROOT || path.join(import.meta.dirname, "../.."));

export const STATES = "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split(" ");
export const FAMILIES = ["swe", "data", "product", "it", "finance", "accounting", "consulting", "marketing", "sales", "ops", "hr", "legal", "healthcare", "science", "engineering", "creative", "education", "government", "trades", "service"];
export const SECTORS = ["tech", "ai", "finance", "consulting", "healthcare", "consumer", "industrial", "media", "transport", "public"];
export const LEVELS = ["A", "B", "M", "D"];
export const ADD_ID_MIN = 900000;
export const ADD_ID_MAX = 999999;
export const LIMIT = 8;

const CIP_RE = /^\d\d\.\d{4}$/;
const collator = new Intl.Collator("en", { sensitivity: "base", numeric: true });

export function normalize(s) {
  return String(s ?? "")
    .toLowerCase()
    .normalize("NFKD")
    .replace(/\p{M}+/gu, "")
    .replace(/&/g, " and ")
    .replace(/['‘’ʼ`´.]/g, "")
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim();
}

const normCache = new Map();
function norm(s) {
  let v = normCache.get(s);
  if (v === undefined) {
    v = normalize(s);
    if (normCache.size > 200000) normCache.clear();
    normCache.set(s, v);
  }
  return v;
}

export function compareNames(a, b) {
  return collator.compare(a, b) || (a < b ? -1 : a > b ? 1 : 0);
}

const squash = (s) => String(s ?? "").replace(/\s+/g, " ").trim();

export function createLog({ quiet = false } = {}) {
  const lines = [];
  return {
    lines,
    warn(msg) {
      lines.push(msg);
      if (!quiet) process.stderr.write(`warn: ${msg}\n`);
    },
  };
}

function rel(root, file) {
  return path.relative(root, file) || file;
}

export function listJsonFiles(dir) {
  let ents;
  try {
    ents = fs.readdirSync(dir, { withFileTypes: true });
  } catch {
    return [];
  }
  return ents
    .filter((e) => (e.isFile() || e.isSymbolicLink()) && e.name.endsWith(".json") && !e.name.startsWith("."))
    .map((e) => e.name)
    .sort()
    .map((n) => path.join(dir, n));
}

export function readJson(file, root, log) {
  let text;
  try {
    text = fs.readFileSync(file, "utf8");
  } catch (e) {
    log.warn(`skip ${rel(root, file)}: ${e.code || e.message}`);
    return undefined;
  }
  try {
    return JSON.parse(text.replace(/^﻿/, ""));
  } catch (e) {
    log.warn(`skip ${rel(root, file)}: ${String(e.message).split("\n")[0]}`);
    return undefined;
  }
}

export function loadIpeds(root = ROOT) {
  const dir = path.join(root, "data/work/ipeds");
  const read = (name) => {
    const file = path.join(dir, name);
    try {
      return JSON.parse(fs.readFileSync(file, "utf8"));
    } catch (e) {
      throw new Error(`cannot read ${rel(root, file)} (${e.code || String(e.message).split("\n")[0]}); run scripts/data/ipeds-extract.mjs first`);
    }
  };
  return { institutions: read("institutions.json"), programs: read("programs.json"), titles: read("cip-titles.json") };
}

export function cleanSchoolName(name) {
  return squash(name).replace(/\s*-\s*Main Campus$/i, "").replace(/\s+Main Campus$/i, "").trim();
}

export function parseAliases(raw) {
  const out = [];
  for (const part of String(raw ?? "").split(/\s*[|,;]\s*|\s+or\s+|\s{2,}/)) {
    const a = squash(part);
    if (a && a.length <= 40) out.push(a);
  }
  return out;
}

export function cleanCipTitle(title) {
  return squash(title).replace(/\.$/, "").replace(/,\s*General$/i, "").replace(/,\s*Other$/i, " (Other)");
}

export function schoolWeight(degrees, max) {
  if (!(max > 0)) return 1;
  const w = Math.round((100 * Math.log10(1 + Math.max(0, Number(degrees) || 0))) / Math.log10(1 + max));
  return Math.min(100, Math.max(1, w));
}

function clampWeight(v) {
  if (typeof v !== "number" && !(typeof v === "string" && v.trim())) return null;
  const n = Number(v);
  if (!Number.isFinite(n)) return null;
  return Math.min(100, Math.max(1, Math.round(n)));
}

function cleanList(list, exclude) {
  const seen = new Set(exclude.filter(Boolean));
  const out = [];
  for (const a of Array.isArray(list) ? list : []) {
    if (typeof a !== "string") continue;
    const s = squash(a);
    const n = norm(s);
    if (!n || seen.has(n)) continue;
    seen.add(n);
    out.push(s);
  }
  return out;
}

export function loadCip(root, log) {
  const map = new Map();
  const files = listJsonFiles(path.join(root, "data/src/cip"));
  let used = 0;
  for (const file of files) {
    const data = readJson(file, root, log);
    if (data === undefined) continue;
    if (!data || typeof data !== "object" || Array.isArray(data)) {
      log.warn(`skip ${rel(root, file)}: expected an object keyed by CIP code`);
      continue;
    }
    used++;
    let bad = 0;
    for (const [code, v] of Object.entries(data)) {
      if (!CIP_RE.test(code) || !v || typeof v !== "object") {
        bad++;
        continue;
      }
      const prev = map.get(code) || { name: "", syn: [] };
      const name = typeof v.name === "string" && squash(v.name) ? squash(v.name) : prev.name;
      const syn = [...prev.syn];
      for (const s of Array.isArray(v.syn) ? v.syn : []) if (typeof s === "string" && squash(s)) syn.push(squash(s));
      map.set(code, { name, syn });
    }
    if (bad) log.warn(`${rel(root, file)}: ${bad} entries ignored (key must be like 11.0701 with an object value)`);
  }
  return { map, files: used };
}

function asArray(v) {
  return Array.isArray(v) ? v : [];
}

function readSchoolSources(root, log) {
  const dir = path.join(root, "data/src/schools");
  const early = [];
  const late = [];
  for (const file of listJsonFiles(dir)) {
    const base = path.basename(file, ".json");
    if (base.startsWith("_")) late.push(file);
    else if (STATES.includes(base.toUpperCase())) early.push(file);
    else log.warn(`skip ${rel(root, file)}: not a state file (<ST>.json) or an override file (_name.json)`);
  }
  const out = [];
  for (const file of [...early, ...late]) {
    const data = readJson(file, root, log);
    if (data === undefined) continue;
    const r = rel(root, file);
    if (!data || typeof data !== "object" || Array.isArray(data)) {
      log.warn(`skip ${r}: expected an object with edits, add, programEdits`);
      continue;
    }
    const base = path.basename(file, ".json");
    let state = null;
    if (!base.startsWith("_")) {
      state = base.toUpperCase();
      if (data.state !== undefined && String(data.state).toUpperCase() !== state) log.warn(`${r}: state "${data.state}" does not match the filename, using ${state}`);
    }
    out.push({ file: r, state, edits: asArray(data.edits), add: asArray(data.add), programEdits: asArray(data.programEdits) });
  }
  return out;
}

function hashId(key) {
  const h = crypto.createHash("sha1").update(key).digest();
  return ADD_ID_MIN + (h.readUInt32BE(0) % (ADD_ID_MAX - ADD_ID_MIN + 1));
}

function parsePairs(list, file, id, what, log, check) {
  const out = [];
  for (const p of asArray(list)) {
    const ok = Array.isArray(p) && check(p);
    if (ok) out.push(p.map((x) => (typeof x === "string" ? squash(x) : x)));
    else log.warn(`${file}: programEdits ${id}: bad ${what} entry ${JSON.stringify(p)}`);
  }
  return out;
}

export function loadSchools(root, ipeds, cip, log) {
  const max = ipeds.institutions.reduce((m, i) => Math.max(m, Number(i.degreesAwarded) || 0), 0);
  const byId = new Map();
  for (const inst of ipeds.institutions) {
    const id = Number(inst.id);
    byId.set(id, {
      id,
      source: "ipeds",
      ipedsName: inst.name,
      name: cleanSchoolName(inst.name),
      city: squash(inst.city),
      state: inst.state,
      sector: inst.sector,
      degreesAwarded: Number(inst.degreesAwarded) || 0,
      weight: schoolWeight(inst.degreesAwarded, max),
      aliases: parseAliases(inst.alias),
      keepDefault: !!inst.keep,
      keepEdit: undefined,
      raw: asArray(ipeds.programs[String(id)]),
      pe: [],
      edited: [],
    });
  }

  const sources = readSchoolSources(root, log);
  const ipedsKey = new Map();
  for (const s of byId.values()) if (s.keepDefault) ipedsKey.set(`${s.state}|${norm(s.name)}`, s.id);

  const pendingAdds = [];
  for (const src of sources) {
    for (const a of src.add) {
      const name = a && typeof a.name === "string" ? squash(a.name) : "";
      const state = String(src.state || (a && a.state) || "").toUpperCase();
      if (!name) {
        log.warn(`${src.file}: add entry without a name skipped`);
        continue;
      }
      if (!STATES.includes(state)) {
        log.warn(`${src.file}: add "${name}" has no valid state, skipped`);
        continue;
      }
      const key = `${state}|${normalize(name)}`;
      if (ipedsKey.has(key)) {
        log.warn(`${src.file}: add "${name}" duplicates IPEDS ${ipedsKey.get(key)} in ${state}; use an edit instead, skipped`);
        continue;
      }
      if (pendingAdds.some((p) => p.key === key)) {
        log.warn(`${src.file}: add "${name}" (${state}) is already added by another entry, skipped`);
        continue;
      }
      pendingAdds.push({ key, name, state, entry: a, file: src.file });
    }
  }
  const taken = new Set(byId.keys());
  const explicit = [];
  const hashed = [];
  for (const p of pendingAdds) {
    const want = Number(p.entry.id);
    if (Number.isInteger(want) && want >= ADD_ID_MIN && want <= ADD_ID_MAX && !taken.has(want)) {
      p.id = want;
      taken.add(want);
      explicit.push(p);
    } else {
      if (p.entry.id !== undefined) log.warn(`${p.file}: add "${p.name}" id ${p.entry.id} is unusable, assigning one`);
      hashed.push(p);
    }
  }
  hashed.sort((a, b) => (a.key < b.key ? -1 : a.key > b.key ? 1 : 0));
  for (const p of hashed) {
    let id = hashId(p.key);
    while (taken.has(id)) id = id >= ADD_ID_MAX ? ADD_ID_MIN : id + 1;
    p.id = id;
    taken.add(id);
  }
  for (const p of [...explicit, ...hashed]) {
    const a = p.entry;
    const adds = [];
    for (const pr of asArray(a.programs)) {
      if (Array.isArray(pr) && typeof pr[0] === "string" && squash(pr[0]) && LEVELS.includes(pr[1])) adds.push([squash(pr[0]), pr[1]]);
      else log.warn(`${p.file}: add "${p.name}": bad program ${JSON.stringify(pr)}`);
    }
    byId.set(p.id, {
      id: p.id,
      source: "add",
      ipedsName: null,
      name: p.name,
      city: squash(a.city),
      state: p.state,
      sector: "",
      degreesAwarded: 0,
      weight: clampWeight(a.weight) ?? 1,
      aliases: Array.isArray(a.aliases) ? a.aliases : [],
      keepDefault: true,
      keepEdit: typeof a.keep === "boolean" ? a.keep : undefined,
      raw: [],
      pe: [{ file: p.file, add: adds, remove: [], rename: [] }],
      edited: [],
      file: p.file,
    });
  }

  for (const src of sources) {
    for (const e of src.edits) {
      const id = Number(e && e.id);
      const s = byId.get(id);
      if (!s) {
        log.warn(`${src.file}: edit for unknown id ${e && e.id}`);
        continue;
      }
      if (src.state && s.state !== src.state) log.warn(`${src.file}: edit for ${id} which is in ${s.state}`);
      if (typeof e.name === "string" && squash(e.name)) s.name = squash(e.name);
      if (Array.isArray(e.aliases)) s.aliases = e.aliases;
      if (typeof e.keep === "boolean") s.keepEdit = e.keep;
      s.edited.push(src.file);
    }
    for (const e of src.programEdits) {
      const id = Number(e && e.id);
      const s = byId.get(id);
      if (!s) {
        log.warn(`${src.file}: programEdits for unknown id ${e && e.id}`);
        continue;
      }
      if (src.state && s.state !== src.state) log.warn(`${src.file}: programEdits for ${id} which is in ${s.state}`);
      s.pe.push({
        file: src.file,
        add: parsePairs(e.add, src.file, id, "add", log, (p) => typeof p[0] === "string" && squash(p[0]) && LEVELS.includes(p[1])),
        remove: parsePairs(e.remove, src.file, id, "remove", log, (p) => typeof p[0] === "string" && squash(p[0]) && (p[1] === undefined || p[1] === "*" || LEVELS.includes(p[1]))),
        rename: parsePairs(e.rename, src.file, id, "rename", log, (p) => typeof p[0] === "string" && CIP_RE.test(p[0].trim()) && typeof p[1] === "string" && squash(p[1])),
      });
    }
  }

  const synByName = new Map();
  for (const [, v] of cip.map) {
    if (!v.name) continue;
    const k = normalize(v.name);
    synByName.set(k, [...(synByName.get(k) || []), ...v.syn]);
  }
  const titleCache = new Map();
  const titleFor = (code) => {
    let t = titleCache.get(code);
    if (t === undefined) {
      const c = cip.map.get(code);
      t = c && c.name ? c.name : ipeds.titles[code] ? cleanCipTitle(ipeds.titles[code]) : code;
      titleCache.set(code, t);
    }
    return t;
  };

  for (const s of byId.values()) {
    s.programs = mergePrograms(s, { cip, titleFor, synByName, log });
    s.aliases = cleanList(s.aliases, [norm(s.name)]);
    const keep = s.keepEdit !== undefined ? s.keepEdit : s.keepDefault;
    if (!keep) s.drop = s.keepEdit === false ? "edit" : "default";
    else if (!s.programs.length && s.keepEdit !== true) s.drop = "no-programs";
    else s.drop = null;
    s.keep = !s.drop;
    delete s.raw;
    delete s.pe;
  }
  const all = [...byId.values()];
  const kept = all.filter((s) => s.keep).sort((a, b) => b.weight - a.weight || compareNames(a.name, b.name) || a.id - b.id);
  return { all, byId, kept, maxDegrees: max, files: sources.length };
}

function mergePrograms(s, { cip, titleFor, synByName, log }) {
  const removeKey = new Map();
  const removeName = new Map();
  const renames = new Map();
  const adds = [];
  for (const e of s.pe) {
    for (const [what, level] of e.remove) {
      const lv = level === undefined || level === "*" ? "*" : level;
      if (CIP_RE.test(what)) removeKey.set(`${what}|${lv}`, { file: e.file, hit: false });
      else removeName.set(`${norm(what)}|${lv}`, { file: e.file, hit: false, label: what });
    }
    for (const [code, name] of e.rename) renames.set(code.trim(), { name, file: e.file, hit: false });
    for (const a of e.add) adds.push(a);
  }
  const out = new Map();
  const put = (name, nk, level, syn, code) => {
    const k = nk + "|" + level;
    let p = out.get(k);
    if (!p) out.set(k, (p = { name, level, syn: [], cips: [], key: nk }));
    for (const x of syn) if (!p.syn.includes(x)) p.syn.push(x);
    if (code && !p.cips.includes(code)) p.cips.push(code);
  };
  const hit = (m, k) => {
    const r = m.get(k);
    if (r) r.hit = true;
    return !!r;
  };
  const anyRemoveKey = removeKey.size > 0;
  const anyRemoveName = removeName.size > 0;
  const anyRename = renames.size > 0;
  for (const row of s.raw) {
    if (!Array.isArray(row)) continue;
    const code = row[0];
    const level = row[1];
    if (!LEVELS.includes(level)) continue;
    if (anyRemoveKey && hit(removeKey, `${code}|${level}`) | hit(removeKey, `${code}|*`)) continue;
    const rn = anyRename ? renames.get(code) : undefined;
    if (rn) rn.hit = true;
    const name = rn ? rn.name : titleFor(code);
    const nk = norm(name);
    if (anyRemoveName && hit(removeName, `${nk}|${level}`) | hit(removeName, `${nk}|*`)) continue;
    const c = cip.map.get(code);
    put(name, nk, level, c ? c.syn : [], code);
  }
  for (const [name, level] of adds) {
    const nk = norm(name);
    put(name, nk, level, synByName.get(nk) || [], null);
  }
  for (const [k, r] of removeKey) if (!r.hit) log.warn(`${r.file}: programEdits ${s.id}: remove ${k.replace("|", " ")} matched nothing`);
  for (const [k, r] of removeName) if (!r.hit) log.warn(`${r.file}: programEdits ${s.id}: remove "${r.label}" ${k.split("|")[1]} matched nothing`);
  for (const [code, r] of renames) if (!r.hit) log.warn(`${r.file}: programEdits ${s.id}: rename ${code} matched nothing`);
  const list = [...out.values()];
  for (const p of list) if (p.syn.length) p.syn = cleanList(p.syn, [p.key]);
  list.sort((a, b) => (a.key < b.key ? -1 : a.key > b.key ? 1 : 0) || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0) || LEVELS.indexOf(a.level) - LEVELS.indexOf(b.level));
  for (const p of list) delete p.key;
  return list;
}

function groupOf(file, valid) {
  const base = path.basename(file, ".json").toLowerCase();
  if (valid.includes(base)) return base;
  const head = base.split(/[-_.\s]/)[0];
  return valid.includes(head) ? head : null;
}

export function loadRanked(root, kind, log) {
  const valid = kind === "companies" ? SECTORS : FAMILIES;
  const label = kind === "companies" ? "sector" : "family";
  const byKey = new Map();
  let files = 0;
  for (const file of listJsonFiles(path.join(root, "data/src", kind))) {
    const r = rel(root, file);
    const group = groupOf(file, valid);
    if (!group) {
      log.warn(`skip ${r}: "${path.basename(file, ".json")}" is not a known ${label}`);
      continue;
    }
    const data = readJson(file, root, log);
    if (data === undefined) continue;
    if (!Array.isArray(data)) {
      log.warn(`skip ${r}: expected an array`);
      continue;
    }
    files++;
    let bad = 0;
    let noWeight = 0;
    for (const e of data) {
      const raw = e && typeof e === "object" ? (typeof e.name === "string" ? e.name : typeof e.title === "string" ? e.title : "") : "";
      const name = squash(raw);
      const key = normalize(name);
      if (!key) {
        bad++;
        continue;
      }
      let weight = clampWeight(e.weight);
      if (weight === null) {
        noWeight++;
        weight = 1;
      }
      const aliases = asArray(e.aliases).filter((a) => typeof a === "string");
      const prev = byKey.get(key);
      if (!prev) byKey.set(key, { name, group, weight, aliases: [...aliases], files: [r] });
      else {
        prev.files.push(r);
        if (weight > prev.weight) Object.assign(prev, { name, group, weight, aliases: [...aliases, ...prev.aliases] });
        else prev.aliases.push(...aliases);
      }
    }
    if (bad) log.warn(`${r}: ${bad} entries without a name ignored`);
    if (noWeight) log.warn(`${r}: ${noWeight} entries without a numeric weight, using 1`);
  }
  const rows = [...byKey.values()].sort((a, b) => b.weight - a.weight || compareNames(a.name, b.name));
  rows.forEach((x, i) => {
    x.id = i + 1;
    x.aliases = cleanList(x.aliases, [normalize(x.name)]);
  });
  return { rows, files };
}

export function loadAll(root = ROOT, log = createLog()) {
  const ipeds = loadIpeds(root);
  const cip = loadCip(root, log);
  const schools = loadSchools(root, ipeds, cip, log);
  const companies = loadRanked(root, "companies", log);
  const roles = loadRanked(root, "roles", log);
  return { root, ipeds, cip, schools, companies, roles, warnings: log.lines };
}

export function schoolRow(s) {
  return [s.id, s.name, s.city, s.state, s.aliases, s.weight];
}

export function programRows(s) {
  return s.programs.map((p) => [p.name, p.level, p.syn.map(normalize).filter(Boolean).join(" ")]);
}

export function companyRow(c) {
  return [c.id, c.name, c.group, c.aliases, c.weight];
}

export const roleRow = companyRow;

export function prepare(items, { name = (x) => x.name, aliases = (x) => x.aliases || [], weight = (x) => x.weight || 0 } = {}) {
  return items.map((item, i) => {
    const n = normalize(name(item));
    const al = aliases(item).map(normalize).filter(Boolean);
    const words = new Set();
    for (const s of [n, ...al]) for (const w of s.split(" ")) if (w) words.add(w);
    return { item, i, n, al, words: [...words], w: weight(item) };
  });
}

export function search(index, query, limit = LIMIT) {
  const q = normalize(query);
  if (!q) return [];
  const toks = q.split(" ");
  const hits = [];
  for (const r of index) {
    let tier;
    if (r.n === q || r.al.includes(q)) tier = 0;
    else {
      let ok = true;
      for (const t of toks) {
        let found = false;
        for (const w of r.words) {
          if (w.startsWith(t)) {
            found = true;
            break;
          }
        }
        if (!found) {
          ok = false;
          break;
        }
      }
      if (!ok) continue;
      tier = r.n.startsWith(q) ? 1 : 2;
    }
    hits.push({ r, tier });
  }
  hits.sort((a, b) => a.tier - b.tier || b.r.w - a.r.w || a.r.i - b.r.i);
  return (limit > 0 ? hits.slice(0, limit) : hits).map((h) => ({ item: h.r.item, tier: h.tier }));
}
