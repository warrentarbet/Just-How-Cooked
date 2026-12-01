import fs from "node:fs";
import path from "node:path";
import { openTable, writeAtomic } from "./files";
import { Table } from "./table";

export const CURRENT = "CURRENT";
export const MANIFEST = "MANIFEST.json";
const SHAPE = /^ref-[0-9A-Za-z][0-9A-Za-z._-]{0,80}$/;
const PARTIAL = /\.tmp-\d+$/;
const ID = { test: (id: string): boolean => SHAPE.test(id) && !PARTIAL.test(id) };

export type RefTableEntry = { name: string; file: string; rows: number; bytes: number; crc: number; schema: number; sources?: string[] };
export type RefManifest = { id: string; created: string; asOf: string; format: number; tables: RefTableEntry[]; [k: string]: unknown };

export type RefSet = {
  id: string;
  dir: string;
  manifest: RefManifest;
  tables: ReadonlyMap<string, Table>;
  bytes: number;
  loadMs: number;
  reused: number;
  table(name: string): Table;
};

export function currentId(root: string): string | null {
  try {
    const id = fs.readFileSync(path.join(root, CURRENT), "utf8").trim();
    return ID.test(id) ? id : null;
  } catch {
    return null;
  }
}

export function currentStamp(root: string): string {
  try {
    const st = fs.statSync(path.join(root, CURRENT));
    return `${st.ino}:${st.size}:${st.mtimeMs}`;
  } catch {
    return "";
  }
}

export function openRef(root: string, id: string, opts: { verify?: boolean; reuse?: RefSet | null } = {}): RefSet {
  if (!ID.test(id)) throw new Error(`bad reference id ${id}`);
  const t0 = performance.now();
  const dir = path.join(root, id);
  const manifest = JSON.parse(fs.readFileSync(path.join(dir, MANIFEST), "utf8")) as RefManifest;
  if (!manifest || manifest.id !== id || !Array.isArray(manifest.tables)) throw new Error(`${id}: manifest does not describe this set`);
  const tables = new Map<string, Table>();
  let bytes = 0;
  let reused = 0;
  for (const e of manifest.tables) {
    const held = opts.reuse?.tables.get(e.name);
    let t: Table;
    if (held && held.bytes === e.bytes && held.crc === e.crc && held.rows === e.rows && held.schema === e.schema) {
      t = held;
      reused++;
    } else {
      t = openTable(path.join(dir, e.file), { verify: opts.verify });
      if (t.bytes !== e.bytes || t.crc !== e.crc || t.rows !== e.rows) throw new Error(`${id}/${e.file}: does not match its manifest entry`);
    }
    tables.set(e.name, t);
    bytes += t.bytes;
  }
  const set: RefSet = {
    id,
    dir,
    manifest,
    tables,
    bytes,
    loadMs: 0,
    reused,
    table(name) {
      const t = tables.get(name);
      if (!t) throw new Error(`${id}: no table ${name}`);
      return t;
    },
  };
  set.loadMs = performance.now() - t0;
  return set;
}

export function publishRef(root: string, id: string): void {
  if (!ID.test(id)) throw new Error(`bad reference id ${id}`);
  if (!fs.existsSync(path.join(root, id, MANIFEST))) throw new Error(`${id} has no manifest`);
  writeAtomic(path.join(root, CURRENT), `${id}\n`);
}

export function listRefs(root: string): string[] {
  try {
    return fs
      .readdirSync(root, { withFileTypes: true })
      .filter((e) => e.isDirectory() && ID.test(e.name))
      .map((e) => e.name)
      .sort();
  } catch {
    return [];
  }
}

export function pruneRefs(root: string, keep = 2): string[] {
  const current = currentId(root);
  const all = listRefs(root);
  const byAge = all
    .map((id) => {
      let at = 0;
      try {
        at = fs.statSync(path.join(root, id, MANIFEST)).mtimeMs;
      } catch {}
      return { id, at };
    })
    .sort((a, b) => b.at - a.at);
  const kept = new Set<string>();
  if (current) kept.add(current);
  for (const r of byAge) {
    if (kept.size >= keep) break;
    kept.add(r.id);
  }
  const removed: string[] = [];
  for (const r of byAge) {
    if (kept.has(r.id)) continue;
    fs.rmSync(path.join(root, r.id), { recursive: true, force: true });
    removed.push(r.id);
  }
  try {
    for (const e of fs.readdirSync(root, { withFileTypes: true })) {
      if (!e.isDirectory() || !SHAPE.test(e.name) || !PARTIAL.test(e.name)) continue;
      const pid = Number(e.name.slice(e.name.lastIndexOf("-") + 1));
      let alive = false;
      try {
        process.kill(pid, 0);
        alive = true;
      } catch (err) {
        alive = (err as NodeJS.ErrnoException).code === "EPERM";
      }
      if (!alive) fs.rmSync(path.join(root, e.name), { recursive: true, force: true });
    }
  } catch {}
  return removed;
}

export function watchRef(root: string, onChange: (id: string) => void, everyMs = 2000): () => void {
  let stamp = currentStamp(root);
  let seen = currentId(root);
  const timer = setInterval(() => {
    const next = currentStamp(root);
    if (next === stamp) return;
    stamp = next;
    const id = currentId(root);
    if (!id || id === seen) return;
    seen = id;
    try {
      onChange(id);
    } catch {}
  }, everyMs);
  timer.unref?.();
  return () => clearInterval(timer);
}
