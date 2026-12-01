import fs from "node:fs";
import path from "node:path";
import { SnapshotError } from "./format";
import { Table } from "./table";

const TMP = /\.tmp$/;
let counter = 0;

export function tmpName(file: string): string {
  counter = (counter + 1) % 0x7fffffff;
  return `${file}.${process.pid}.${Date.now().toString(36)}${counter.toString(36)}.tmp`;
}

export function writeAtomic(file: string, data: Uint8Array | string, opts: { sync?: boolean } = {}): void {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const tmp = tmpName(file);
  let fd = -1;
  try {
    fd = fs.openSync(tmp, "w", 0o644);
    if (typeof data === "string") fs.writeSync(fd, data);
    else {
      let o = 0;
      while (o < data.length) o += fs.writeSync(fd, data, o, data.length - o);
    }
    if (opts.sync !== false) fs.fsyncSync(fd);
    fs.closeSync(fd);
    fd = -1;
    fs.renameSync(tmp, file);
  } catch (e) {
    if (fd >= 0) {
      try {
        fs.closeSync(fd);
      } catch {}
    }
    try {
      fs.unlinkSync(tmp);
    } catch {}
    throw e;
  }
}

export function readAligned(file: string): Uint8Array {
  const fd = fs.openSync(file, "r");
  try {
    const size = fs.fstatSync(fd).size;
    const out = new Uint8Array(new ArrayBuffer(size));
    let o = 0;
    while (o < size) {
      const n = fs.readSync(fd, out, o, size - o, o);
      if (n <= 0) break;
      o += n;
    }
    return o === size ? out : out.subarray(0, o);
  } finally {
    fs.closeSync(fd);
  }
}

export function openTable(file: string, opts: { verify?: boolean } = {}): Table {
  return new Table(readAligned(file), opts);
}

export function tryOpenTable(file: string, opts: { verify?: boolean } = {}): { table: Table | null; error: SnapshotError | NodeJS.ErrnoException | null } {
  try {
    return { table: openTable(file, opts), error: null };
  } catch (e) {
    return { table: null, error: e as SnapshotError | NodeJS.ErrnoException };
  }
}

export function sweepTmp(dir: string, olderMs = 600_000, depth = 2): number {
  let removed = 0;
  let entries: fs.Dirent[];
  try {
    entries = fs.readdirSync(dir, { withFileTypes: true });
  } catch {
    return 0;
  }
  const now = Date.now();
  for (const e of entries) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) {
      if (depth > 0) removed += sweepTmp(p, olderMs, depth - 1);
      continue;
    }
    if (!TMP.test(e.name)) continue;
    try {
      if (now - fs.statSync(p).mtimeMs >= olderMs) {
        fs.unlinkSync(p);
        removed++;
      }
    } catch {}
  }
  return removed;
}
