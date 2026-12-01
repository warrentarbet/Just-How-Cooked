import { make, type Col, type SectionType } from "./format";
import { slotsFor } from "./hash";
import { Table, TableWriter } from "./table";

const FILL = 0.6;
const MIN_ROWS = 64;

export type ColumnSpec = { name: string; type: SectionType; width?: number };

export class Rows {
  readonly spec: readonly ColumnSpec[];
  cap = 0;
  top = 0;
  ha = new Uint32Array(0);
  hb = new Uint32Array(0);
  slot = new Int32Array(16);
  mask = 15;
  private readonly cols = new Map<string, Col>();

  constructor(spec: readonly ColumnSpec[], rows = 0) {
    this.spec = spec;
    this.reserve(Math.max(MIN_ROWS, rows));
    this.rehash(rows);
  }

  col<T extends Col>(name: string): T {
    const c = this.cols.get(name);
    if (!c) throw new Error(`no column ${name}`);
    return c as T;
  }

  private reserve(n: number): void {
    if (n <= this.cap) return;
    const grow = <T extends Col>(old: T | undefined, type: SectionType, width: number): T => {
      const next = make(type, n * width) as T;
      if (old) next.set(old.subarray(0, this.top * width) as never);
      return next;
    };
    this.ha = grow(this.ha, "u32", 1);
    this.hb = grow(this.hb, "u32", 1);
    for (const s of this.spec) this.cols.set(s.name, grow(this.cols.get(s.name), s.type, s.width ?? 1));
    this.cap = n;
  }

  private rehash(rows: number): void {
    const size = slotsFor(Math.max(rows, this.top), FILL);
    const slot = new Int32Array(size);
    const mask = size - 1;
    for (let r = 0; r < this.top; r++) {
      let i = this.ha[r] & mask;
      while (slot[i] !== 0) i = (i + 1) & mask;
      slot[i] = r + 1;
    }
    this.slot = slot;
    this.mask = mask;
  }

  find(a: number, b: number): number {
    const slot = this.slot;
    const mask = this.mask;
    let i = a & mask;
    for (;;) {
      const v = slot[i];
      if (v === 0) return -1;
      if (this.ha[v - 1] === a && this.hb[v - 1] === b) return v - 1;
      i = (i + 1) & mask;
    }
  }

  upsert(a: number, b: number): number {
    const hit = this.find(a, b);
    if (hit >= 0) return hit;
    if (this.top >= this.cap) this.reserve(this.cap * 2);
    if ((this.top + 1) > this.slot.length * FILL) this.rehash(this.top * 2 + 1);
    const r = this.top++;
    this.ha[r] = a;
    this.hb[r] = b;
    let i = a & this.mask;
    while (this.slot[i] !== 0) i = (i + 1) & this.mask;
    this.slot[i] = r + 1;
    return r;
  }

  drop(keep: (row: number) => boolean): number {
    let w = 0;
    const widths = this.spec.map((s) => s.width ?? 1);
    const cols = this.spec.map((s) => this.cols.get(s.name) as Col);
    for (let r = 0; r < this.top; r++) {
      if (!keep(r)) continue;
      if (w !== r) {
        this.ha[w] = this.ha[r];
        this.hb[w] = this.hb[r];
        for (let c = 0; c < cols.length; c++) {
          const k = widths[c];
          cols[c].copyWithin(w * k, r * k, r * k + k);
        }
      }
      w++;
    }
    const gone = this.top - w;
    if (gone) {
      for (let c = 0; c < cols.length; c++) cols[c].fill(0 as never, w * widths[c], this.top * widths[c]);
      this.top = w;
      this.rehash(w);
    }
    return gone;
  }

  save(writer: TableWriter, prefix = ""): void {
    writer.col(`${prefix}ha`, this.ha, this.top);
    writer.col(`${prefix}hb`, this.hb, this.top);
    for (const s of this.spec) writer.col(`${prefix}${s.name}`, this.cols.get(s.name) as Col, this.top * (s.width ?? 1));
  }

  static load(spec: readonly ColumnSpec[], table: Table, prefix = ""): Rows {
    const ha = table.u32(`${prefix}ha`);
    const hb = table.u32(`${prefix}hb`);
    const n = Math.min(ha.length, hb.length);
    const rows = new Rows(spec, n);
    rows.ha.set(ha.subarray(0, n));
    rows.hb.set(hb.subarray(0, n));
    for (const s of spec) {
      const name = `${prefix}${s.name}`;
      if (!table.has(name)) continue;
      const src = table.col(name);
      const dst = rows.cols.get(s.name) as Col;
      const k = s.width ?? 1;
      dst.set(src.subarray(0, Math.min(src.length, n * k)) as never);
    }
    rows.top = n;
    rows.rehash(n);
    return rows;
  }
}
