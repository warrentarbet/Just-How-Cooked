import { FAMILY_LABELS, LEVEL_LABELS, SECTOR_LABELS, place } from "../lib/labels";
import type { ChoiceOf, Family, Level, Sector, Source } from "../lib/types";

export interface SearchIndex<S extends Source = Source> {
  readonly source: S;
  readonly size: number;
  search(query: string, limit?: number): readonly number[];
  primary(i: number): string;
  secondary(i: number): string;
  choice(i: number): ChoiceOf[S];
}

export type Listed = "company" | "role" | "school";

export interface Engine<S extends Source = Source> extends SearchIndex<S> {
  key(i: number): string;
}

export const LIMIT = 8;

const NORM_BUF = new Uint16Array(1024);

function normalizeFull(s: string): string {
  return s
    .toLowerCase()
    .normalize("NFKD")
    .replace(/\p{M}+/gu, "")
    .replace(/&/g, " and ")
    .replace(/['‘’ʼ`´.]/g, "")
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim();
}

export function normalize(s: string): string {
  const str = String(s ?? "");
  const n = str.length;
  if (n * 5 > NORM_BUF.length) return normalizeFull(str);
  const buf = NORM_BUF;
  let o = 0;
  let gap = false;
  for (let i = 0; i < n; i++) {
    let c = str.charCodeAt(i);
    if (c > 127) return normalizeFull(str);
    if (c >= 65 && c <= 90) c += 32;
    if ((c >= 97 && c <= 122) || (c >= 48 && c <= 57)) {
      if (gap) {
        if (o) buf[o++] = 32;
        gap = false;
      }
      buf[o++] = c;
    } else if (c === 38) {
      if (o) buf[o++] = 32;
      buf[o++] = 97;
      buf[o++] = 110;
      buf[o++] = 100;
      gap = true;
    } else if (c !== 39 && c !== 46 && c !== 96) gap = true;
  }
  return o ? String.fromCharCode.apply(null, buf.subarray(0, o) as unknown as number[]) : "";
}

const NONE: readonly number[] = Object.freeze([]);
const ALT = "\u0001";
const ROW = "\u0002";
const ODD = /[^\x00-\x7f]|[\n\u0001\u0002]/;

const ENDS = new Int32Array(64);

type Prepared = { keys: string[]; hays: string[]; bars: string[] };

function prepareOne(name: string, alts: readonly string[], spaced: boolean, out: Prepared, i: number) {
  const key = normalize(name);
  const al: string[] = [];
  for (const x of alts) {
    const a = normalize(x);
    if (a) al.push(a);
  }
  out.keys[i] = key;
  out.hays[i] = " " + (al.length ? key + " " + al.join(" ") : key);
  out.bars[i] = spaced ? (al.length ? " " + al.join(" ") + " " : "") : ALT + al.join(ALT) + ALT;
}

function prepareBulk(names: readonly string[], alts: readonly (readonly string[])[], spaced: boolean): Prepared {
  const n = names.length;
  const src = new Array<string>(n);
  const odd: number[] = [];
  for (let i = 0; i < n; i++) {
    const al = alts[i];
    let plain = !ODD.test(names[i]);
    for (let k = 0; plain && k < al.length; k++) if (ODD.test(al[k])) plain = false;
    if (plain) src[i] = al.length ? names[i] + "\n" + al.join("\n") : names[i];
    else {
      src[i] = "";
      odd.push(i);
    }
  }
  const norm = src
    .join(ROW)
    .toLowerCase()
    .replace(/&/g, " and ")
    .replace(/['`.]/g, "")
    .replace(/[^a-z0-9\n\u0002]+/g, " ")
    .replace(/ ?([\n\u0002]) ?/g, "$1")
    .trim();
  const rests = norm.replace(/(^|\u0002)[^\n\u0002]*/g, "$1");
  const out: Prepared = {
    keys: norm.replace(/\n[^\u0002]*/g, "").split(ROW),
    hays: (" " + norm.replace(/\n+/g, " ").replace(/\u0002/g, ROW + " ")).split(ROW),
    bars: spaced
      ? rests.replace(/\n+/g, " ").replace(/\u0002/g, " " + ROW).concat(" ").split(ROW)
      : rests.replace(/\n+/g, ALT).replace(/\u0002/g, ALT + ROW).concat(ALT).split(ROW),
  };
  if (out.keys.length !== n || out.hays.length !== n || out.bars.length !== n) {
    out.keys = new Array<string>(n);
    out.hays = new Array<string>(n);
    out.bars = new Array<string>(n);
    for (let i = 0; i < n; i++) prepareOne(names[i], alts[i], spaced, out, i);
    return out;
  }
  for (const i of odd) prepareOne(names[i], alts[i], spaced, out, i);
  return out;
}

function emit(s: string, buf: Uint8Array, at: number): number {
  let o = at;
  let gap = false;
  for (let i = 0, n = s.length; i < n; i++) {
    let c = s.charCodeAt(i);
    if (c >= 65 && c <= 90) c += 32;
    if ((c >= 97 && c <= 122) || (c >= 48 && c <= 57)) {
      if (gap) {
        if (o > at) buf[o++] = 32;
        gap = false;
      }
      buf[o++] = c;
    } else if (c === 38) {
      if (o > at) buf[o++] = 32;
      buf[o++] = 97;
      buf[o++] = 110;
      buf[o++] = 100;
      gap = true;
    } else if (c > 127 || c === 10 || c === 1 || c === 2) return -1;
    else if (c !== 39 && c !== 46 && c !== 96) gap = true;
  }
  return o;
}

function prepareRows(names: readonly string[], alts: readonly (readonly string[])[], spaced: boolean): Prepared {
  if (typeof TextDecoder !== "function") return prepareBulk(names, alts, spaced);
  const n = names.length;
  let chars = 0;
  let segs = n;
  for (let i = 0; i < n; i++) {
    const al = alts[i];
    chars += names[i].length;
    segs += al.length;
    for (let k = 0; k < al.length; k++) chars += al[k].length;
  }
  const buf = new Uint8Array(8 * chars + 2 * segs + 2 * n + 16);
  const cut = new Int32Array(n * 4);
  const odd: number[] = [];
  let o = 0;
  rows: for (let i = 0; i < n; i++) {
    const row = o;
    buf[o++] = 32;
    let p = emit(names[i], buf, o);
    if (p === o) return prepareBulk(names, alts, spaced);
    if (p < 0) {
      o = row;
      odd.push(i);
      continue;
    }
    o = p;
    const keyEnd = o;
    const al = alts[i];
    if (al.length > ENDS.length) return prepareBulk(names, alts, spaced);
    for (let k = 0; k < al.length; k++) {
      buf[o++] = 32;
      p = emit(al[k], buf, o);
      if (p === o) return prepareBulk(names, alts, spaced);
      if (p < 0) {
        o = row;
        odd.push(i);
        continue rows;
      }
      o = p;
      ENDS[k] = o;
    }
    const hayEnd = o;
    buf[o++] = 32;
    if (!spaced) {
      buf[o++] = 1;
      let a = keyEnd + 1;
      for (let k = 0; k < al.length; k++) {
        const e = ENDS[k];
        buf.copyWithin(o, a, e);
        o += e - a;
        buf[o++] = 1;
        a = e + 1;
      }
    }
    const j = i * 4;
    cut[j] = row;
    cut[j + 1] = keyEnd;
    cut[j + 2] = hayEnd;
    cut[j + 3] = o;
  }
  const text = new TextDecoder().decode(buf.subarray(0, o));
  const out: Prepared = { keys: new Array<string>(n), hays: new Array<string>(n), bars: new Array<string>(n) };
  let next = 0;
  for (let i = 0; i < n; i++) {
    if (next < odd.length && odd[next] === i) {
      next++;
      prepareOne(names[i], alts[i], spaced, out, i);
      continue;
    }
    const j = i * 4;
    out.keys[i] = text.substring(cut[j] + 1, cut[j + 1]);
    out.hays[i] = text.substring(cut[j], cut[j + 2]);
    out.bars[i] = spaced ? text.substring(cut[j + 1], cut[j + 2] + 1) : text.substring(cut[j + 2] + 1, cut[j + 3]);
  }
  return out;
}

type Spec = {
  name: (r: unknown[]) => unknown;
  alts: (r: unknown[]) => unknown;
  weight: (r: unknown[]) => unknown;
  sep: string;
};

const LISTED: Spec = { name: (r) => r[1], alts: (r) => (Array.isArray(r[r.length - 2]) ? r[r.length - 2] : null), weight: (r) => r[r.length - 1], sep: ALT };
const PROGRAMS: Spec = { name: (r) => r[0], alts: (r) => r[2], weight: () => 0, sep: " " };
const NO_ALTS: readonly string[] = [];

function bit(c: number): number {
  if (c >= 97 && c <= 122) return 1 << (c - 97);
  if (c >= 48 && c <= 57) return 1 << (26 + ((c - 48) % 5));
  return 1 << 31;
}

function lenBit(n: number): number {
  return 1 << (n < 31 ? n : 31);
}

function pair(c0: number, c1: number): number {
  return (c0 * 41 + c1) & 63;
}

class Index<S extends Source> implements Engine<S> {
  readonly source: S;
  readonly size: number;
  private readonly rows: unknown[][];
  private readonly keys: string[];
  private readonly hays: string[];
  private readonly bars: string[];
  private readonly sep: string;
  private readonly m1: Uint32Array;
  private readonly m2: Uint32Array;
  private readonly m3: Uint32Array;
  private readonly lens: Uint32Array;
  private readonly order: Uint32Array | null;
  private b0: Int32Array;
  private b1: Int32Array;
  private b2: Int32Array;
  private readonly weights: Float64Array;
  n0 = 0;
  n1 = 0;

  constructor(source: S, input: unknown[], spec: Spec) {
    this.source = source;
    this.sep = spec.sep;
    const spaced = spec.sep === " ";
    const rows: unknown[][] = [];
    const names: string[] = [];
    const altList: (readonly string[])[] = [];
    for (const r of input) {
      if (!Array.isArray(r)) continue;
      const name = spec.name(r);
      if (typeof name !== "string" || !name.trim()) continue;
      const raw = spec.alts(r);
      let al: readonly string[] = NO_ALTS;
      if (typeof raw === "string") {
        if (raw) al = [raw];
      } else if (Array.isArray(raw) && raw.length) {
        al = raw.every((x) => typeof x === "string") ? (raw as string[]) : raw.filter((x): x is string => typeof x === "string");
      }
      rows.push(r);
      names.push(name);
      altList.push(al);
    }
    const n = rows.length;
    const { keys, hays, bars } = prepareRows(names, altList, spaced);
    const m1 = new Uint32Array(n);
    const m2 = new Uint32Array(n);
    const m3 = new Uint32Array(n);
    const lens = new Uint32Array(n);
    const weights = new Float64Array(n);
    let sorted = true;
    for (let i = 0; i < n; i++) {
      const bar = bars[i];
      if (bar.length > 2) {
        if (spaced) lens[i] = 0xffffffff;
        else {
          let lm = 0;
          let a = 1;
          while (a < bar.length) {
            const b = bar.indexOf(ALT, a);
            if (b < 0) break;
            if (b > a) lm |= lenBit(b - a);
            a = b + 1;
          }
          lens[i] = lm;
        }
      }
      const hay = hays[i];
      let a1 = 0;
      let a2 = 0;
      let a3 = 0;
      let p = 0;
      const hl = hay.length;
      while (p >= 0 && p + 1 < hl) {
        const c0 = hay.charCodeAt(p + 1);
        if (c0 !== 32) {
          a1 |= bit(c0);
          const c1 = p + 2 < hl ? hay.charCodeAt(p + 2) : 32;
          if (c1 !== 32) {
            const h = pair(c0, c1);
            if (h < 32) a2 |= 1 << h;
            else a3 |= 1 << (h - 32);
          }
        }
        p = hay.indexOf(" ", p + 1);
      }
      m1[i] = a1;
      m2[i] = a2;
      m3[i] = a3;
      const w = Number(spec.weight(rows[i]));
      weights[i] = Number.isFinite(w) ? w : 0;
      if (i && weights[i] > weights[i - 1]) sorted = false;
    }
    let order: Uint32Array | null = null;
    if (!sorted) {
      const idx = Array.from({ length: n }, (_, i) => i);
      idx.sort((a, b) => weights[b] - weights[a] || a - b);
      order = Uint32Array.from(idx);
    }
    this.rows = rows;
    this.size = n;
    this.keys = keys;
    this.hays = hays;
    this.bars = bars;
    this.m1 = m1;
    this.m2 = m2;
    this.m3 = m3;
    this.lens = lens;
    this.order = order;
    this.weights = weights;
    this.b0 = new Int32Array(LIMIT * 2);
    this.b1 = new Int32Array(LIMIT * 2);
    this.b2 = new Int32Array(LIMIT * 2);
  }

  key(i: number): string {
    return this.keys[i] ?? "";
  }

  weight(i: number): number {
    return this.weights[i] ?? 0;
  }

  search(query: string, limit: number = LIMIT): readonly number[] {
    this.n0 = 0;
    this.n1 = 0;
    const max = Math.floor(limit);
    if (!(max > 0)) return NONE;
    const q = normalize(query);
    if (!q) return String(query ?? "").trim() ? NONE : this.top(max);
    if (this.b0.length < max) {
      this.b0 = new Int32Array(max);
      this.b1 = new Int32Array(max);
      this.b2 = new Int32Array(max);
    }
    const b0 = this.b0;
    const b1 = this.b1;
    const b2 = this.b2;
    const toks = q.split(" ").sort((a, b) => b.length - a.length);
    const nt = toks.length;
    let q1 = 0;
    let q2 = 0;
    let q3 = 0;
    for (let t = 0; t < nt; t++) {
      const tok = toks[t];
      const c0 = tok.charCodeAt(0);
      q1 |= bit(c0);
      if (tok.length > 1) {
        const h = pair(c0, tok.charCodeAt(1));
        if (h < 32) q2 |= 1 << h;
        else q3 |= 1 << (h - 32);
      }
      toks[t] = " " + tok;
    }
    q1 >>>= 0;
    q2 >>>= 0;
    q3 >>>= 0;
    const ql = q.length;
    const pq = this.sep + q + this.sep;
    const keys = this.keys;
    const hays = this.hays;
    const bars = this.bars;
    const m1 = this.m1;
    const m2 = this.m2;
    const m3 = this.m3;
    const lens = this.lens;
    const ql1 = lenBit(ql);
    const order = this.order;
    const size = this.size;
    let c0 = 0;
    let c1 = 0;
    let c2 = 0;
    for (let k = 0; k < size; k++) {
      const i = order === null ? k : order[k];
      if ((m1[i] & q1) >>> 0 !== q1 || (m2[i] & q2) >>> 0 !== q2 || (m3[i] & q3) >>> 0 !== q3) continue;
      const key = keys[i];
      if (key === q) {
        b0[c0++] = i;
        if (c0 === max) break;
        continue;
      }
      if ((lens[i] & ql1) !== 0 && bars[i].includes(pq)) {
        b0[c0++] = i;
        if (c0 === max) break;
        continue;
      }
      if (c0 + c1 >= max) continue;
      if (key.startsWith(q)) {
        b1[c1++] = i;
        continue;
      }
      if (c0 + c1 + c2 >= max) continue;
      const hay = hays[i];
      let t = 0;
      while (t < nt && hay.includes(toks[t])) t++;
      if (t === nt) b2[c2++] = i;
    }
    const total = Math.min(max, c0 + c1 + c2);
    this.n0 = c0;
    this.n1 = c1;
    const out = new Array<number>(total);
    let o = 0;
    for (let k = 0; k < c0 && o < total; k++) out[o++] = b0[k];
    for (let k = 0; k < c1 && o < total; k++) out[o++] = b1[k];
    for (let k = 0; k < c2 && o < total; k++) out[o++] = b2[k];
    return out;
  }

  private top(max: number): readonly number[] {
    const total = Math.min(max, this.size);
    const out = new Array<number>(total);
    for (let k = 0; k < total; k++) out[k] = this.order === null ? k : this.order[k];
    return out;
  }

  primary(i: number): string {
    const r = this.rows[i];
    if (!r) return "";
    return String(this.source === "degree" ? r[0] : r[1]);
  }

  secondary(i: number): string {
    const r = this.rows[i];
    if (!r) return "";
    switch (this.source) {
      case "company":
        return text(r[3]) || label(SECTOR_LABELS, r[2]);
      case "role":
        return label(FAMILY_LABELS, r[2]);
      case "school":
        return place(text(r[2]), text(r[3]));
      default:
        return label(LEVEL_LABELS, r[1]);
    }
  }

  choice(i: number): ChoiceOf[S] {
    const r = this.rows[i];
    const name = this.primary(i).trim();
    if (!r) return { name } as ChoiceOf[S];
    const id = typeof r[0] === "number" && Number.isFinite(r[0]) ? r[0] : undefined;
    switch (this.source) {
      case "company": {
        const c: ChoiceOf["company"] = { name };
        if (id !== undefined) c.id = id;
        if (has(SECTOR_LABELS, r[2])) c.sector = r[2] as Sector;
        return c as ChoiceOf[S];
      }
      case "role": {
        const c: ChoiceOf["role"] = { name };
        if (id !== undefined) c.id = id;
        if (has(FAMILY_LABELS, r[2])) c.family = r[2] as Family;
        return c as ChoiceOf[S];
      }
      case "school": {
        const c: ChoiceOf["school"] = { name };
        if (id !== undefined) c.id = id;
        const city = text(r[2]);
        const state = text(r[3]);
        if (city) c.city = city;
        if (state) c.state = state;
        return c as ChoiceOf[S];
      }
      default: {
        const c: ChoiceOf["degree"] = { name };
        if (has(LEVEL_LABELS, r[1])) c.level = r[1] as Level;
        return c as ChoiceOf[S];
      }
    }
  }
}

function text(v: unknown): string {
  return typeof v === "string" ? v.trim() : "";
}

function has(map: Record<string, string>, k: unknown): boolean {
  return typeof k === "string" && Object.prototype.hasOwnProperty.call(map, k);
}

function label(map: Record<string, string>, k: unknown): string {
  return has(map, k) ? map[k as string] : "";
}

const SHARD = 1 << 16;

class Union implements Engine<"company"> {
  readonly source = "company" as const;
  private readonly parts: Index<"company">[];
  private readonly at: number[] = [];
  private readonly rank: number[] = [];
  private readonly wt: number[] = [];

  constructor(first: Index<"company">) {
    this.parts = [first];
  }

  get size(): number {
    let n = 0;
    for (const p of this.parts) n += p.size;
    return n;
  }

  add(part: Index<"company">): void {
    if (part.size && part.size < SHARD) this.parts.push(part);
  }

  search(query: string, limit: number = LIMIT): readonly number[] {
    const parts = this.parts;
    if (parts.length === 1 || !normalize(query)) return parts[0].search(query, limit);
    const max = Math.floor(limit);
    if (!(max > 0)) return NONE;
    const at = this.at;
    const rank = this.rank;
    const wt = this.wt;
    let n = 0;
    for (let p = 0; p < parts.length; p++) {
      const part = parts[p];
      const hits = part.search(query, max);
      const n0 = part.n0;
      const n01 = n0 + part.n1;
      for (let k = 0; k < hits.length; k++) {
        const i = hits[k];
        const r = k < n0 ? 0 : k < n01 ? 1 : 2;
        const w = part.weight(i);
        let j = n++;
        while (j > 0 && (rank[j - 1] > r || (rank[j - 1] === r && wt[j - 1] < w))) {
          at[j] = at[j - 1];
          rank[j] = rank[j - 1];
          wt[j] = wt[j - 1];
          j--;
        }
        at[j] = p * SHARD + i;
        rank[j] = r;
        wt[j] = w;
      }
    }
    const total = Math.min(max, n);
    const out = new Array<number>(total);
    for (let k = 0; k < total; k++) out[k] = at[k];
    return out;
  }

  private part(i: number): Index<"company"> | undefined {
    return this.parts[Math.floor(i / SHARD)];
  }

  key(i: number): string {
    return this.part(i)?.key(i % SHARD) ?? "";
  }

  primary(i: number): string {
    return this.part(i)?.primary(i % SHARD) ?? "";
  }

  secondary(i: number): string {
    return this.part(i)?.secondary(i % SHARD) ?? "";
  }

  choice(i: number): ChoiceOf["company"] {
    return this.part(i)?.choice(i % SHARD) ?? { name: "" };
  }
}

export function buildIndex<S extends Source>(source: S, json: unknown): Engine<S> {
  if (source === "degree") {
    if (!Array.isArray(json)) throw new TypeError("programs");
    return new Index(source, json, PROGRAMS);
  }
  const rows = json && typeof json === "object" ? (json as { rows?: unknown }).rows : undefined;
  if (!Array.isArray(rows)) throw new TypeError(source);
  if (source === "company") return new Union(new Index("company", rows, LISTED)) as unknown as Engine<S>;
  return new Index(source, rows, LISTED);
}

const MAX_SHARDS = 32;
const idle: (run: () => void) => void =
  typeof requestIdleCallback === "function" ? (run) => requestIdleCallback(run, { timeout: 1200 }) : (run) => setTimeout(run, 60);

function extend(union: Union, n: number): void {
  if (n >= MAX_SHARDS) return;
  const v = version();
  const url = v ? `/data/e/${n}.json?v=${encodeURIComponent(v)}` : `/data/e/${n}.json`;
  idle(() => {
    fetch(url, { credentials: "same-origin", priority: "low" } as RequestInit)
      .then((res) => (res.ok ? (res.json() as Promise<{ rows?: unknown; more?: unknown }>) : null))
      .then((json) => {
        if (!json || !Array.isArray(json.rows)) return;
        const rows = json.rows;
        idle(() => {
          union.add(new Index("company", rows, LISTED));
          if (json.more === true) extend(union, n + 1);
        });
      })
      .catch(ignore);
  });
}

const FILES: Record<Listed, string> = {
  company: "/data/companies.json",
  role: "/data/roles.json",
  school: "/data/schools.json",
};

const cache = new Map<string, Promise<Engine>>();
const ready = new Map<string, Engine>();
let stamp: string | undefined;

function version(): string {
  if (stamp === undefined) {
    const meta = typeof document === "undefined" ? null : document.querySelector('meta[name="jhc-data"]');
    stamp = meta?.getAttribute("content")?.trim() ?? "";
  }
  return stamp;
}

export function validSchool(id: unknown): id is number {
  return typeof id === "number" && Number.isInteger(id) && id > 0;
}

function urlOf(source: Source, schoolId?: number): string | null {
  let path: string;
  if (source === "degree") {
    if (!validSchool(schoolId)) return null;
    path = `/data/p/${schoolId}.json`;
  } else {
    path = FILES[source];
    if (!path) return null;
  }
  const v = version();
  return v ? `${path}?v=${encodeURIComponent(v)}` : path;
}

function load<S extends Source>(source: S, schoolId?: number): Promise<Engine<S>> {
  if (typeof window === "undefined" || typeof fetch !== "function") return Promise.reject(new Error(source));
  const url = urlOf(source, schoolId);
  if (!url) return Promise.reject(new Error(source));
  let p = cache.get(url);
  if (!p) {
    p = fetch(url, { credentials: "same-origin" })
      .then((res) => {
        if (!res.ok) throw new Error(`${res.status}`);
        return res.json() as Promise<unknown>;
      })
      .then((json) => {
        const ix = buildIndex(source, json);
        ready.set(url, ix);
        if (ix instanceof Union) extend(ix, 0);
        return ix as Engine;
      })
      .catch((err: unknown) => {
        cache.delete(url);
        throw err;
      });
    cache.set(url, p);
  }
  return p as Promise<Engine<S>>;
}

export function loadIndex<S extends Listed>(source: S): Promise<SearchIndex<S>> {
  return load(source);
}

export function loadPrograms(schoolId: number): Promise<SearchIndex<"degree">> {
  return load("degree", schoolId);
}

export function loadEngine<S extends Source>(source: S, schoolId?: number): Promise<Engine<S>> {
  return load(source, schoolId);
}

export function peekEngine<S extends Source>(source: S, schoolId?: number): Engine<S> | undefined {
  if (typeof window === "undefined") return undefined;
  const url = urlOf(source, schoolId);
  return url ? (ready.get(url) as Engine<S> | undefined) : undefined;
}

export function peekIndex<S extends Source>(source: S, schoolId?: number): SearchIndex<S> | undefined {
  return peekEngine(source, schoolId);
}

const ignore = () => {};

export function prefetch(source: Source, schoolId?: number): void {
  if (typeof window === "undefined") return;
  if (source === "degree" && !validSchool(schoolId)) return;
  if (peekEngine(source, schoolId)) return;
  load(source, schoolId).catch(ignore);
}
