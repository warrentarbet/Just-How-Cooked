import fs from "node:fs";
import path from "node:path";
import type { CompanyRow, Family, RoleRow, SchoolRow, Sector } from "../lib/types";
import { JSON_TYPE, pack, type Packed } from "./http";
import { norm } from "./text";

export type DataSource = "dist" | "fixture";

export type Snapshot = {
  source: DataSource | null;
  dir: string;
  v: string;
  files: ReadonlyMap<string, Packed>;
  companies: ReadonlyMap<number, CompanyRow>;
  companyNames: ReadonlyMap<string, CompanyRow>;
  roles: ReadonlyMap<number, RoleRow>;
  roleNames: ReadonlyMap<string, RoleRow>;
  schools: ReadonlyMap<number, SchoolRow>;
  schoolNames: ReadonlyMap<string, SchoolRow>;
};

const SOURCES: readonly DataSource[] = ["dist", "fixture"];
const TOP = ["manifest.json", "schools.json", "companies.json", "roles.json"] as const;
const FAMILIES = new Set<string>(["swe", "data", "product", "it", "finance", "accounting", "consulting", "marketing", "sales", "ops", "hr", "legal", "healthcare", "science", "engineering", "creative", "education", "government", "trades", "service"]);
const SECTORS = new Set<string>(["tech", "ai", "finance", "consulting", "healthcare", "consumer", "industrial", "media", "transport", "public"]);
const CHECK_MS = 2000;
const PROGRAM_CACHE = 400;

let root = "";
let current: Snapshot = blank();
let signature = "";
let failed = "";
let checkedAt = 0;
let loading: Promise<void> | null = null;
const listeners: ((s: Snapshot) => void)[] = [];
const programs = new Map<string, Packed>();

function blank(): Snapshot {
  return {
    source: null,
    dir: "",
    v: "",
    files: new Map(),
    companies: new Map(),
    companyNames: new Map(),
    roles: new Map(),
    roleNames: new Map(),
    schools: new Map(),
    schoolNames: new Map(),
  };
}

function stamp(dir: string): string | null {
  try {
    const st = fs.statSync(path.join(dir, "manifest.json"));
    return st.isFile() ? `${st.ino}:${st.size}:${st.mtimeMs}` : null;
  } catch {
    return null;
  }
}

function candidates(): { source: DataSource; dir: string; sig: string }[] {
  const out: { source: DataSource; dir: string; sig: string }[] = [];
  for (const source of SOURCES) {
    const dir = path.join(root, source);
    const s = stamp(dir);
    if (s) out.push({ source, dir, sig: `${source}:${s}` });
  }
  return out;
}

const isStr = (x: unknown): x is string => typeof x === "string";
const isInt = (x: unknown): x is number => Number.isInteger(x);
const isNum = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);
const isList = (x: unknown): x is string[] => Array.isArray(x) && x.every(isStr);

function rowsOf(x: unknown): unknown[] {
  if (!x || typeof x !== "object" || !Array.isArray((x as { rows?: unknown }).rows)) throw new Error("rows");
  return (x as { rows: unknown[] }).rows;
}

function companyRow(r: unknown): r is CompanyRow {
  return Array.isArray(r) && isInt(r[0]) && isStr(r[1]) && isStr(r[2]) && SECTORS.has(r[2]) && isList(r[3]) && isNum(r[4]);
}

function roleRow(r: unknown): r is RoleRow {
  return Array.isArray(r) && isInt(r[0]) && isStr(r[1]) && isStr(r[2]) && FAMILIES.has(r[2]) && isList(r[3]) && isNum(r[4]);
}

function schoolRow(r: unknown): r is SchoolRow {
  return Array.isArray(r) && isInt(r[0]) && isStr(r[1]) && isStr(r[2]) && isStr(r[3]) && isList(r[4]) && isNum(r[5]);
}

function index<R extends readonly unknown[]>(rows: R[], name: (r: R) => string, aliases: (r: R) => readonly string[], weight: (r: R) => number) {
  const byId = new Map<number, R>();
  const byName = new Map<string, R>();
  const put = (key: string, r: R) => {
    if (!key) return;
    const prev = byName.get(key);
    if (!prev || weight(prev) < weight(r)) byName.set(key, r);
  };
  for (const r of rows) {
    byId.set(r[0] as number, r);
    put(norm(name(r)), r);
  }
  for (const r of rows) for (const a of aliases(r)) if (!byName.has(norm(a))) put(norm(a), r);
  return { byId, byName };
}

async function load(source: DataSource, dir: string): Promise<Snapshot> {
  const raw = await Promise.all(TOP.map((f) => fs.promises.readFile(path.join(dir, f))));
  const [manifest, schoolsJson, companiesJson, rolesJson] = raw.map((b) => JSON.parse(b.toString("utf8")) as unknown);
  const v = (manifest as { v?: unknown } | null)?.v;
  if (!isStr(v) || !/^[\w-]{1,64}$/.test(v)) throw new Error("manifest");
  const schools = rowsOf(schoolsJson).filter(schoolRow);
  const companies = rowsOf(companiesJson).filter(companyRow);
  const roles = rowsOf(rolesJson).filter(roleRow);
  const packed = await Promise.all(raw.map((b) => pack(b, JSON_TYPE)));
  const s = index(schools, (r) => r[1], (r) => r[4], (r) => r[5]);
  const c = index(companies, (r) => r[1], (r) => r[3], (r) => r[4]);
  const r = index(roles, (x) => x[1], (x) => x[3], (x) => x[4]);
  return {
    source,
    dir,
    v,
    files: new Map(TOP.map((f, i) => [f, packed[i]])),
    companies: c.byId,
    companyNames: c.byName,
    roles: r.byId,
    roleNames: r.byName,
    schools: s.byId,
    schoolNames: s.byName,
  };
}

function swap(next: Snapshot, sig: string): void {
  current = next;
  signature = sig;
  failed = "";
  programs.clear();
  for (const fn of listeners) fn(next);
}

async function refresh(): Promise<void> {
  const found = candidates();
  const sig = found.map((f) => f.sig).join("|");
  if (sig === signature || sig === failed) return;
  for (const f of found) {
    try {
      swap(await load(f.source, f.dir), sig);
      return;
    } catch {
      continue;
    }
  }
  if (found.length) failed = sig;
  else swap(blank(), sig);
}

function check(): void {
  const now = Date.now();
  if (loading || now - checkedAt < CHECK_MS) return;
  checkedAt = now;
  loading = refresh()
    .catch(() => {})
    .finally(() => {
      loading = null;
    });
}

export async function openData(dataRoot: string): Promise<void> {
  root = dataRoot;
  checkedAt = Date.now();
  await refresh().catch(() => {});
}

export function onData(fn: (s: Snapshot) => void): void {
  listeners.push(fn);
}

export function snapshot(): Snapshot {
  check();
  return current;
}

export function topFile(name: string): Packed | undefined {
  return snapshot().files.get(name);
}

export async function programFile(id: string, shard: "p" | "e" = "p"): Promise<Packed | null> {
  const snap = snapshot();
  if (!snap.dir || !/^\d{1,7}$/.test(id)) return null;
  const file = path.join(snap.dir, shard, `${id}.json`);
  let st: fs.Stats;
  try {
    st = await fs.promises.stat(file);
  } catch {
    return null;
  }
  if (!st.isFile()) return null;
  const key = `${file}:${st.ino}:${st.size}:${st.mtimeMs}`;
  const hit = programs.get(key);
  if (hit) {
    programs.delete(key);
    programs.set(key, hit);
    return hit;
  }
  let body: Buffer;
  try {
    body = await fs.promises.readFile(file);
  } catch {
    return null;
  }
  const p = await pack(body, JSON_TYPE, 9);
  programs.set(key, p);
  while (programs.size > PROGRAM_CACHE) programs.delete(programs.keys().next().value as string);
  return p;
}

function byIdOrName<R>(ids: ReadonlyMap<number, R>, names: ReadonlyMap<string, R>, q: { id?: number; name: string }): R | undefined {
  if (q.id !== undefined) {
    const hit = ids.get(q.id);
    if (hit) return hit;
  }
  return names.get(norm(q.name));
}

export function findCompany(q: { id?: number; name: string }): { name: string; sector: Sector; weight: number } | undefined {
  const s = current;
  const r = byIdOrName(s.companies, s.companyNames, q);
  return r && { name: r[1], sector: r[2], weight: r[4] };
}

export function findRole(q: { id?: number; name: string }): { name: string; family: Family; weight: number } | undefined {
  const s = current;
  const r = byIdOrName(s.roles, s.roleNames, q);
  return r && { name: r[1], family: r[2], weight: r[4] };
}

export function findSchool(q: { id?: number; name: string }): { name: string; state: string; weight: number } | undefined {
  const s = current;
  const r = byIdOrName(s.schools, s.schoolNames, q);
  return r && { name: r[1], state: r[3], weight: r[5] };
}
