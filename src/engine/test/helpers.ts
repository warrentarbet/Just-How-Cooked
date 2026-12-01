import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { Engine, type EngineRequest } from "../engine";
import type { ModelMeta } from "../ref";
import { MANIFEST, Table, TableWriter, currentId, openTable, publishRef, type RefManifest } from "../store";

export const ROOT = path.resolve(import.meta.dirname, "../../..");
export const STORE = process.env.JHC_STORE || path.join(ROOT, "data/engine/store");
export const STAGE = process.env.JHC_STAGE || path.join(ROOT, "data/engine/stage");

export function openEngine(): Engine {
  const e = Engine.open(STORE, { live: false, watch: false });
  if (!e) throw new Error("no reference snapshot: run node scripts/engine/compile.mjs");
  return e;
}

export function tempStore(): string {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "jhc-engine-"));
  const id = currentId(STORE);
  if (!id) throw new Error("no reference snapshot: run node scripts/engine/compile.mjs");
  fs.symlinkSync(path.join(STORE, id), path.join(root, id));
  publishRef(root, id);
  return root;
}

export function forkRef(root: string, from: string, suffix: string, change: (model: ModelMeta) => void): string {
  const id = `${from}-${suffix}`;
  const source = fs.realpathSync(path.join(root, from));
  const dir = path.join(root, `${id}.tmp-${process.pid}`);
  fs.mkdirSync(dir, { recursive: true });
  const manifest = JSON.parse(fs.readFileSync(path.join(source, MANIFEST), "utf8")) as RefManifest;
  for (const t of manifest.tables) {
    if (t.name !== "model") {
      fs.copyFileSync(path.join(source, t.file), path.join(dir, t.file));
      continue;
    }
    const old = openTable(path.join(source, t.file));
    const meta = JSON.parse(JSON.stringify(old.meta)) as ModelMeta & { name?: string };
    delete meta.name;
    change(meta);
    const w = new TableWriter("model", { rows: old.rows, schema: old.schema, created: old.created, meta: meta as unknown as Record<string, unknown> });
    w.col("blended", old.f64("blended")).col("lagDays", old.f64("lagDays"));
    const bytes = w.encode();
    fs.writeFileSync(path.join(dir, t.file), bytes);
    const fresh = new Table(bytes);
    t.bytes = fresh.bytes;
    t.crc = fresh.crc;
  }
  manifest.id = id;
  fs.writeFileSync(path.join(dir, MANIFEST), JSON.stringify(manifest));
  fs.renameSync(dir, path.join(root, id));
  return id;
}

export function request(over: Partial<EngineRequest> & { role: EngineRequest["role"] }): EngineRequest {
  return { company: { name: "" }, school: { name: "" }, degree: { name: "" }, gpa: null, past: [], ...over };
}

export function csv(file: string): Record<string, string>[] {
  const text = fs.readFileSync(file, "utf8");
  const rows: string[][] = [];
  let row: string[] = [];
  let field = "";
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c === '"') {
        if (text[i + 1] === '"') {
          field += '"';
          i++;
        } else quoted = false;
      } else field += c;
    } else if (c === '"') quoted = true;
    else if (c === ",") {
      row.push(field);
      field = "";
    } else if (c === "\n") {
      row.push(field);
      rows.push(row);
      row = [];
      field = "";
    } else if (c !== "\r") field += c;
  }
  if (field || row.length) {
    row.push(field);
    rows.push(row);
  }
  const header = rows.shift() ?? [];
  return rows.map((r) => Object.fromEntries(header.map((h, i) => [h, r[i] ?? ""])));
}
