import fs from "node:fs";
import path from "node:path";

export type ManifestColumn = { name: string; type: string; unit?: string; nullable?: boolean };
export type ManifestTable = { file: string; format: string; key?: string[]; columns?: ManifestColumn[]; source?: string; source_date?: string; rows?: number; bytes?: number };
export type Manifest = { stage: string; generated_at?: string; tables: Record<string, ManifestTable> };

export type Sheet = {
  name: string;
  entry: ManifestTable;
  header: string[];
  rows: string[][];
  at(name: string): number;
};

export type Problem = { level: "error" | "warn"; table: string; message: string };

export function parseCsv(text: string, onRow: (row: string[]) => void): void {
  const n = text.length;
  let i = text.charCodeAt(0) === 0xfeff ? 1 : 0;
  let row: string[] = [];
  let field = "";
  while (i < n) {
    const c = text.charCodeAt(i);
    if (c === 34) {
      i++;
      let start = i;
      let out = "";
      for (;;) {
        const q = text.indexOf('"', i);
        if (q < 0) {
          out += text.slice(start);
          i = n;
          break;
        }
        if (text.charCodeAt(q + 1) === 34) {
          out += text.slice(start, q + 1);
          i = q + 2;
          start = i;
          continue;
        }
        out += text.slice(start, q);
        i = q + 1;
        break;
      }
      field = out;
      continue;
    }
    if (c === 44) {
      row.push(field);
      field = "";
      i++;
      continue;
    }
    if (c === 10 || c === 13) {
      row.push(field);
      field = "";
      onRow(row);
      row = [];
      i += c === 13 && text.charCodeAt(i + 1) === 10 ? 2 : 1;
      continue;
    }
    let end = i;
    while (end < n) {
      const d = text.charCodeAt(end);
      if (d === 44 || d === 10 || d === 13) break;
      end++;
    }
    field += text.slice(i, end);
    i = end;
  }
  if (field !== "" || row.length) {
    row.push(field);
    onRow(row);
  }
}

export class Stage {
  readonly root: string;
  readonly manifests: Record<string, Manifest> = {};
  readonly problems: Problem[] = [];
  readonly read = new Map<string, { rows: number; bytes: number }>();

  constructor(root: string) {
    this.root = root;
    for (const stage of ["occ", "ent"]) {
      const file = path.join(root, stage, "MANIFEST.json");
      const m = JSON.parse(fs.readFileSync(file, "utf8")) as Manifest;
      if (!m || typeof m.tables !== "object") throw new Error(`${file}: no tables`);
      this.manifests[stage] = m;
    }
  }

  entry(stage: string, name: string): ManifestTable {
    const e = this.manifests[stage]?.tables[name];
    if (!e) throw new Error(`manifest of ${stage} has no table ${name}`);
    return e;
  }

  date(stage: string, name: string): string {
    return String(this.entry(stage, name).source_date ?? "");
  }

  file(stage: string, name: string): string {
    return path.join(this.root, stage, this.entry(stage, name).file);
  }

  warn(table: string, message: string): void {
    this.problems.push({ level: "warn", table, message });
  }

  fail(table: string, message: string): void {
    this.problems.push({ level: "error", table, message });
  }

  json<T>(stage: string, name: string): T {
    const file = this.file(stage, name);
    const text = fs.readFileSync(file, "utf8");
    this.read.set(`${stage}/${name}`, { rows: 1, bytes: Buffer.byteLength(text) });
    return JSON.parse(text) as T;
  }

  scan(stage: string, name: string, onRow: (row: string[], at: (col: string) => number) => void): number {
    const id = `${stage}/${name}`;
    const entry = this.entry(stage, name);
    if (entry.format !== "csv") throw new Error(`${id} is ${entry.format}, not csv`);
    const text = fs.readFileSync(this.file(stage, name), "utf8");
    let header: string[] | null = null;
    const pos = new Map<string, number>();
    const at = (col: string): number => {
      const i = pos.get(col);
      if (i === undefined) throw new Error(`${id} has no column ${col}`);
      return i;
    };
    let count = 0;
    let ragged = 0;
    parseCsv(text, (row) => {
      if (!header) {
        header = row;
        row.forEach((h, i) => pos.set(h, i));
        const declared = (entry.columns ?? []).map((c) => c.name);
        if (declared.length && declared.join("\u0001") !== row.join("\u0001")) this.fail(id, `header does not match the manifest (${row.length} columns in the file, ${declared.length} declared)`);
        return;
      }
      if (row.length !== header.length) {
        ragged++;
        return;
      }
      count++;
      onRow(row, at);
    });
    if (!header) this.fail(id, "empty file");
    if (ragged) this.fail(id, `${ragged} rows with the wrong number of fields`);
    if (typeof entry.rows === "number" && entry.rows !== count) this.warn(id, `${count} rows read, manifest says ${entry.rows}`);
    this.read.set(id, { rows: count, bytes: Buffer.byteLength(text) });
    return count;
  }

  sheet(stage: string, name: string): Sheet {
    const rows: string[][] = [];
    let header: string[] = [];
    let lookup: ((col: string) => number) | null = null;
    this.scan(stage, name, (row, at) => {
      if (!lookup) lookup = at;
      rows.push(row);
    });
    const entry = this.entry(stage, name);
    header = (entry.columns ?? []).map((c) => c.name);
    const pos = new Map(header.map((h, i) => [h, i]));
    return {
      name: `${stage}/${name}`,
      entry,
      header,
      rows,
      at: (col) => {
        const i = pos.get(col);
        if (i === undefined) throw new Error(`${stage}/${name} has no column ${col}`);
        return i;
      },
    };
  }
}

export function num(v: string | undefined): number {
  if (v === undefined || v === "") return NaN;
  const n = Number(v);
  return Number.isFinite(n) ? n : NaN;
}

export function dateNumber(v: string | undefined): number {
  if (!v) return 0;
  const m = /^(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?/.exec(v);
  if (!m) return 0;
  return Number(m[1]) * 10000 + Number(m[2] ?? 0) * 100 + Number(m[3] ?? 0);
}
