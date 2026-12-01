import zlib from "node:zlib";
import { FLAG_LIVE, HEADER_BYTES, SnapshotError, TYPES, WIDTH, pad8, readHeader, typeOf, view, writeHeader, type Col, type Header, type Section, type SectionType } from "./format";
import { Key, slotsFor } from "./hash";

const utf8 = new TextDecoder("utf-8");
const encoder = new TextEncoder();
const ENTRY_FIXED = 16;

export class Strings {
  readonly off: Uint32Array;
  readonly pool: Uint8Array;
  readonly length: number;
  private cache: (string | undefined)[] | null = null;

  constructor(off: Uint32Array, pool: Uint8Array) {
    this.off = off;
    this.pool = pool;
    this.length = off.length > 0 ? off.length - 1 : 0;
  }

  get(i: number): string {
    if (i < 0 || i >= this.length) return "";
    const c = this.cache;
    if (c) {
      const hit = c[i];
      if (hit !== undefined) return hit;
    }
    const a = this.off[i];
    const b = this.off[i + 1];
    const s = a === b ? "" : utf8.decode(this.pool.subarray(a, b));
    if (c) c[i] = s;
    return s;
  }

  keep(): this {
    if (!this.cache) this.cache = new Array<string | undefined>(this.length);
    return this;
  }

  all(): string[] {
    const out = new Array<string>(this.length);
    for (let i = 0; i < this.length; i++) out[i] = this.get(i);
    return out;
  }
}

export class Index {
  readonly ha: Uint32Array;
  readonly hb: Uint32Array;
  readonly slot: Int32Array;
  readonly row: Uint32Array | null;
  readonly mask: number;
  readonly size: number;

  constructor(ha: Uint32Array, hb: Uint32Array, slot: Int32Array, row: Uint32Array | null) {
    this.ha = ha;
    this.hb = hb;
    this.slot = slot;
    this.row = row;
    this.mask = slot.length - 1;
    this.size = ha.length;
  }

  find(a: number, b: number): number {
    const slot = this.slot;
    const mask = this.mask;
    const ha = this.ha;
    const hb = this.hb;
    let i = a & mask;
    for (;;) {
      const v = slot[i];
      if (v === 0) return -1;
      const e = v - 1;
      if (ha[e] === a && hb[e] === b) return this.row ? this.row[e] : e;
      i = (i + 1) & mask;
    }
  }

  get(key: Key): number {
    return this.find(key.h1, key.h2);
  }
}

export type TableInfo = Pick<Header, "version" | "flags" | "seq" | "created" | "rows" | "schema" | "crc">;

export class Table {
  readonly name: string;
  readonly rows: number;
  readonly seq: number;
  readonly created: number;
  readonly schema: number;
  readonly version: number;
  readonly flags: number;
  readonly crc: number;
  readonly bytes: number;
  readonly meta: Record<string, unknown>;
  private readonly buffer: ArrayBufferLike;
  private readonly start: number;
  private readonly dir = new Map<string, Section>();

  constructor(input: Uint8Array, opts: { verify?: boolean } = {}) {
    let buf = input;
    if (buf.byteOffset % 8 !== 0) {
      const copy = new Uint8Array(new ArrayBuffer(buf.length));
      copy.set(buf);
      buf = copy;
    }
    const h = readHeader(buf);
    const dirEnd = h.headerBytes + h.directoryBytes;
    const metaEnd = dirEnd + h.metaBytes;
    const dataStart = pad8(metaEnd);
    if (buf.length < dataStart) throw new SnapshotError("truncated", "directory or meta cut short");
    const dv = new DataView(buf.buffer, buf.byteOffset, buf.byteLength);
    let o = h.headerBytes;
    let end = dataStart;
    for (let i = 0; i < h.sections; i++) {
      if (o + ENTRY_FIXED > dirEnd) throw new SnapshotError("layout", "directory entry outside the directory");
      const nameLen = dv.getUint16(o, true);
      const type = TYPES[dv.getUint8(o + 2)];
      const offset = dv.getUint32(o + 4, true);
      const bytes = dv.getUint32(o + 8, true);
      const count = dv.getUint32(o + 12, true);
      if (!type || o + ENTRY_FIXED + nameLen > dirEnd || offset % 8 !== 0 || count * WIDTH[type] !== bytes) throw new SnapshotError("layout", "bad directory entry");
      const name = utf8.decode(buf.subarray(o + ENTRY_FIXED, o + ENTRY_FIXED + nameLen));
      this.dir.set(name, { name, type, offset, bytes, count });
      end = Math.max(end, dataStart + offset + bytes);
      o += ENTRY_FIXED + nameLen;
    }
    if (buf.length < end) throw new SnapshotError("truncated", `data cut short: ${buf.length} of ${end} bytes`);
    if (h.version >= 2) {
      if (buf.length < dataStart + h.dataBytes) throw new SnapshotError("truncated", "data cut short");
      if (opts.verify && zlib.crc32(buf.subarray(h.headerBytes, dataStart + h.dataBytes)) !== h.crc) throw new SnapshotError("checksum", "checksum mismatch");
    }
    let meta: Record<string, unknown> = {};
    if (h.metaBytes) {
      try {
        const parsed: unknown = JSON.parse(utf8.decode(buf.subarray(dirEnd, metaEnd)));
        if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) meta = parsed as Record<string, unknown>;
      } catch {
        throw new SnapshotError("layout", "meta is not JSON");
      }
    }
    this.meta = meta;
    this.name = typeof meta.name === "string" ? meta.name : "";
    this.rows = h.rows;
    this.seq = h.seq;
    this.created = h.created;
    this.schema = h.schema;
    this.version = h.version;
    this.flags = h.flags;
    this.crc = h.crc;
    this.bytes = buf.length;
    this.buffer = buf.buffer;
    this.start = buf.byteOffset + dataStart;
  }

  get live(): boolean {
    return (this.flags & FLAG_LIVE) !== 0;
  }

  has(name: string): boolean {
    return this.dir.has(name);
  }

  names(): string[] {
    return [...this.dir.keys()];
  }

  private section(name: string, type?: SectionType): Section {
    const s = this.dir.get(name);
    if (!s) throw new Error(`${this.name || "table"}: no section ${name}`);
    if (type && s.type !== type) throw new Error(`${this.name || "table"}: section ${name} is ${s.type}, not ${type}`);
    return s;
  }

  col(name: string): Col {
    const s = this.section(name);
    return view(s.type, this.buffer, this.start + s.offset, s.count);
  }

  u8(name: string): Uint8Array {
    const s = this.section(name, "u8");
    return new Uint8Array(this.buffer, this.start + s.offset, s.count);
  }

  raw(name: string): Uint8Array {
    const s = this.section(name, "bytes");
    return new Uint8Array(this.buffer, this.start + s.offset, s.count);
  }

  i8(name: string): Int8Array {
    const s = this.section(name, "i8");
    return new Int8Array(this.buffer, this.start + s.offset, s.count);
  }

  u16(name: string): Uint16Array {
    const s = this.section(name, "u16");
    return new Uint16Array(this.buffer, this.start + s.offset, s.count);
  }

  i16(name: string): Int16Array {
    const s = this.section(name, "i16");
    return new Int16Array(this.buffer, this.start + s.offset, s.count);
  }

  u32(name: string): Uint32Array {
    const s = this.section(name, "u32");
    return new Uint32Array(this.buffer, this.start + s.offset, s.count);
  }

  i32(name: string): Int32Array {
    const s = this.section(name, "i32");
    return new Int32Array(this.buffer, this.start + s.offset, s.count);
  }

  f32(name: string): Float32Array {
    const s = this.section(name, "f32");
    return new Float32Array(this.buffer, this.start + s.offset, s.count);
  }

  f64(name: string): Float64Array {
    const s = this.section(name, "f64");
    return new Float64Array(this.buffer, this.start + s.offset, s.count);
  }

  strings(name: string): Strings {
    const off = this.section(`${name}.off`, "u32");
    const pool = this.section(`${name}.pool`, "bytes");
    return new Strings(new Uint32Array(this.buffer, this.start + off.offset, off.count), new Uint8Array(this.buffer, this.start + pool.offset, pool.count));
  }

  index(name: string): Index {
    const row = this.dir.has(`${name}.row`) ? this.u32(`${name}.row`) : null;
    return new Index(this.u32(`${name}.ha`), this.u32(`${name}.hb`), this.i32(`${name}.slot`), row);
  }
}

type Pending = { name: string; type: SectionType; data: Uint8Array; count: number };

export type IndexOptions = { rows?: ArrayLike<number>; duplicates?: "error" | "first" | "last"; label?: (i: number) => string };

export class TableWriter {
  readonly name: string;
  rows: number;
  schema: number;
  flags: number;
  seq: number;
  created: number;
  meta: Record<string, unknown>;
  private readonly parts: Pending[] = [];
  private readonly seen = new Set<string>();

  constructor(name: string, opts: { rows?: number; schema?: number; live?: boolean; seq?: number; created?: number; meta?: Record<string, unknown> } = {}) {
    this.name = name;
    this.rows = opts.rows ?? 0;
    this.schema = opts.schema ?? 1;
    this.flags = opts.live ? FLAG_LIVE : 0;
    this.seq = opts.seq ?? 0;
    this.created = opts.created ?? Date.now();
    this.meta = opts.meta ?? {};
  }

  private push(name: string, type: SectionType, data: Uint8Array, count: number): void {
    if (this.seen.has(name)) throw new Error(`${this.name}: section ${name} written twice`);
    this.seen.add(name);
    this.parts.push({ name, type, data, count });
  }

  col(name: string, data: Col, count = data.length): this {
    const type = typeOf(data);
    this.push(name, type, new Uint8Array(data.buffer, data.byteOffset, count * WIDTH[type]), count);
    return this;
  }

  raw(name: string, data: Uint8Array): this {
    this.push(name, "bytes", data, data.length);
    return this;
  }

  strings(name: string, values: ArrayLike<string | null | undefined>): this {
    const n = values.length;
    const off = new Uint32Array(n + 1);
    const chunks: Uint8Array[] = [];
    let total = 0;
    for (let i = 0; i < n; i++) {
      const v = values[i];
      if (v) {
        const b = encoder.encode(v);
        chunks.push(b);
        total += b.length;
      }
      off[i + 1] = total;
    }
    const pool = new Uint8Array(total);
    let o = 0;
    for (const c of chunks) {
      pool.set(c, o);
      o += c.length;
    }
    this.push(`${name}.off`, "u32", new Uint8Array(off.buffer), off.length);
    this.push(`${name}.pool`, "bytes", pool, pool.length);
    return this;
  }

  index(name: string, count: number, fill: (i: number, key: Key) => void, opts: IndexOptions = {}): { entries: number; duplicates: number } {
    const mode = opts.duplicates ?? "error";
    const key = new Key();
    let ha = new Uint32Array(count);
    let hb = new Uint32Array(count);
    let row = new Uint32Array(count);
    const slot = new Int32Array(slotsFor(count));
    const mask = slot.length - 1;
    let n = 0;
    let duplicates = 0;
    for (let i = 0; i < count; i++) {
      key.reset();
      fill(i, key);
      const a = key.h1;
      const b = key.h2;
      const target = opts.rows ? opts.rows[i] : i;
      let s = a & mask;
      let found = -1;
      while (slot[s] !== 0) {
        const e = slot[s] - 1;
        if (ha[e] === a && hb[e] === b) {
          found = e;
          break;
        }
        s = (s + 1) & mask;
      }
      if (found >= 0) {
        duplicates++;
        if (mode === "error") throw new Error(`${this.name}.${name}: duplicate key at entry ${i}${opts.label ? ` (${opts.label(i)})` : ""}`);
        if (mode === "last") row[found] = target;
        continue;
      }
      ha[n] = a;
      hb[n] = b;
      row[n] = target;
      slot[s] = n + 1;
      n++;
    }
    if (n < count) {
      ha = ha.slice(0, n);
      hb = hb.slice(0, n);
      row = row.slice(0, n);
    }
    this.col(`${name}.ha`, ha);
    this.col(`${name}.hb`, hb);
    this.col(`${name}.slot`, slot);
    if (opts.rows || duplicates) this.col(`${name}.row`, row);
    return { entries: n, duplicates };
  }

  encode(): Uint8Array {
    const names = this.parts.map((p) => encoder.encode(p.name));
    const directoryBytes = names.reduce((n, b) => n + ENTRY_FIXED + b.length, 0);
    const meta = encoder.encode(JSON.stringify({ name: this.name, ...this.meta }));
    const dataStart = pad8(HEADER_BYTES + directoryBytes + meta.length);
    let dataBytes = 0;
    const offsets = this.parts.map((p) => {
      const at = dataBytes;
      dataBytes = pad8(dataBytes + p.data.length);
      return at;
    });
    const out = new Uint8Array(new ArrayBuffer(dataStart + dataBytes));
    const dv = new DataView(out.buffer);
    let o = HEADER_BYTES;
    this.parts.forEach((p, i) => {
      dv.setUint16(o, names[i].length, true);
      dv.setUint8(o + 2, TYPES.indexOf(p.type));
      dv.setUint32(o + 4, offsets[i], true);
      dv.setUint32(o + 8, p.data.length, true);
      dv.setUint32(o + 12, p.count, true);
      out.set(names[i], o + ENTRY_FIXED);
      o += ENTRY_FIXED + names[i].length;
      out.set(p.data, dataStart + offsets[i]);
    });
    out.set(meta, o);
    const crc = zlib.crc32(out.subarray(HEADER_BYTES));
    writeHeader(out, { flags: this.flags, seq: this.seq, created: this.created, rows: this.rows, sections: this.parts.length, directoryBytes, metaBytes: meta.length, crc, dataBytes, schema: this.schema });
    return out;
  }
}
