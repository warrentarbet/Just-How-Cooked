import path from "node:path";
import type { ModelMeta } from "./ref";
import { LEVELS } from "./schema";
import { Key, LiveFile, Rows, TableWriter, sweepTmp, type Table } from "./store";

export const DAYS = 400;
export const RING = 2048;
export const KEEP_DAYS = 400;
const SAVE_MS = 300_000;
const SAVE_ROWS = 5000;
const DAY_MS = 86_400_000;
const SERVED_SCHEMA = 1;
const DAILY_SCHEMA = 1;
const CAPABILITY_SCHEMA = 1;
const NONE = 0;

export type Serve = { ts: number; soc: string; level: number; company: string; state: string; score: number; parts: [number, number, number, number] };
export type DayTop = { soc: string; level: number; served: number; mean: number };
export type Capability = {
  asOf: string;
  ref: string;
  seen: number;
  horizonHours: number;
  horizonMeasured: string;
  horizonModel: string;
  doublingDays: number;
  exponent: number;
  tokensPerHour: number;
  spread: number;
  tiers: { name: string; blended: number; lagDays: number }[];
};

export const dayNumber = (ms: number): number => Math.floor(ms / DAY_MS);

const SERVED_COLS = [
  { name: "day", type: "u32" as const },
  { name: "level", type: "u8" as const },
  { name: "n", type: "u32" as const },
  { name: "sum", type: "f64" as const },
];

class Served {
  readonly file: LiveFile;
  rows = new Rows(SERVED_COLS);
  socs: string[] = [];
  total = 0;
  readonly ring = { ts: new Float64Array(RING), level: new Uint8Array(RING), score: new Float32Array(RING), parts: new Float32Array(RING * 4), soc: new Array<string>(RING).fill(""), company: new Array<string>(RING).fill(""), state: new Array<string>(RING).fill("") };
  head = 0;
  private readonly key = new Key();
  report;

  constructor(dir: string) {
    this.file = new LiveFile(path.join(dir, "served.tape"));
    this.report = this.file.load(
      SERVED_SCHEMA,
      (t) => this.restore(t),
      (row) => {
        if (row[0] === "s") this.apply({ ts: Number(row[1]), soc: String(row[2]), level: Number(row[3]), company: String(row[4] ?? ""), state: String(row[5] ?? ""), score: Number(row[6]), parts: [Number(row[7]), Number(row[8]), Number(row[9]), Number(row[10])] });
      },
    );
  }

  private restore(t: Table): void {
    this.rows = Rows.load(SERVED_COLS, t);
    this.socs = t.strings("soc").all();
    this.total = Number(t.meta.total) || 0;
    this.head = Number(t.meta.head) || 0;
    const r = this.ring;
    r.ts.set(t.f64("ringTs").subarray(0, RING));
    r.level.set(t.u8("ringLevel").subarray(0, RING));
    r.score.set(t.f32("ringScore").subarray(0, RING));
    r.parts.set(t.f32("ringParts").subarray(0, RING * 4));
    const soc = t.strings("ringSoc");
    const company = t.strings("ringCompany");
    const state = t.strings("ringState");
    for (let i = 0; i < RING; i++) {
      r.soc[i] = soc.get(i);
      r.company[i] = company.get(i);
      r.state[i] = state.get(i);
    }
  }

  private apply(s: Serve): void {
    if (!s.soc || !(s.level >= 0 && s.level < LEVELS.length) || !Number.isFinite(s.score) || !Number.isFinite(s.ts)) return;
    const day = dayNumber(s.ts);
    this.key.reset().int(day).add(s.soc).int(s.level);
    const before = this.rows.top;
    const r = this.rows.upsert(this.key.h1, this.key.h2);
    if (r >= before) {
      this.socs[r] = s.soc;
      this.rows.col<Uint32Array>("day")[r] = day;
      this.rows.col<Uint8Array>("level")[r] = s.level;
    }
    this.rows.col<Uint32Array>("n")[r] += 1;
    this.rows.col<Float64Array>("sum")[r] += s.score;
    this.total++;
    const i = this.head;
    const ring = this.ring;
    ring.ts[i] = s.ts;
    ring.level[i] = s.level;
    ring.score[i] = s.score;
    ring.parts.set(s.parts, i * 4);
    ring.soc[i] = s.soc;
    ring.company[i] = s.company;
    ring.state[i] = s.state;
    this.head = (i + 1) % RING;
  }

  add(s: Serve): void {
    this.apply(s);
    this.file.add(["s", s.ts, s.soc, s.level, s.company, s.state, s.score, s.parts[0], s.parts[1], s.parts[2], s.parts[3]]);
  }

  prune(today: number): void {
    const day = this.rows.col<Uint32Array>("day");
    const keep: string[] = [];
    const cut = today - KEEP_DAYS;
    for (let r = 0; r < this.rows.top; r++) if (day[r] >= cut) keep.push(this.socs[r]);
    if (keep.length === this.rows.top) return;
    this.rows.drop((r) => this.rows.col<Uint32Array>("day")[r] >= cut);
    this.socs = keep;
  }

  encode(seq: number): Uint8Array {
    const w = new TableWriter("served", { live: true, schema: SERVED_SCHEMA, seq, rows: this.rows.top, meta: { total: this.total, head: this.head } });
    this.rows.save(w);
    w.strings("soc", this.socs.slice(0, this.rows.top));
    const r = this.ring;
    w.col("ringTs", r.ts).col("ringLevel", r.level).col("ringScore", r.score).col("ringParts", r.parts);
    w.strings("ringSoc", r.soc).strings("ringCompany", r.company).strings("ringState", r.state);
    return w.encode();
  }

  day(day: number): DayTop[] {
    const out: DayTop[] = [];
    const d = this.rows.col<Uint32Array>("day");
    const n = this.rows.col<Uint32Array>("n");
    const sum = this.rows.col<Float64Array>("sum");
    const level = this.rows.col<Uint8Array>("level");
    for (let r = 0; r < this.rows.top; r++) if (d[r] === day && n[r] > 0) out.push({ soc: this.socs[r], level: level[r], served: n[r], mean: sum[r] / n[r] });
    return out;
  }

  count(soc: string, level: number, from: number, to: number): { served: number; mean: number } {
    const n = this.rows.col<Uint32Array>("n");
    const sum = this.rows.col<Float64Array>("sum");
    let served = 0;
    let total = 0;
    for (let day = from; day <= to; day++) {
      this.key.reset().int(day).add(soc).int(level);
      const r = this.rows.find(this.key.h1, this.key.h2);
      if (r < 0) continue;
      served += n[r];
      total += sum[r];
    }
    return { served, mean: served ? total / served : NaN };
  }
}

const DAILY_COLS = [
  { name: "level", type: "u8" as const },
  { name: "ring", type: "u16" as const, width: DAYS },
];

class Daily {
  readonly file: LiveFile;
  rows = new Rows(DAILY_COLS);
  socs: string[] = [];
  dayAt = new Uint32Array(DAYS);
  refAt = new Array<string>(DAYS).fill("");
  private readonly key = new Key();
  report;

  constructor(dir: string) {
    this.file = new LiveFile(path.join(dir, "daily.tape"));
    this.report = this.file.load(
      DAILY_SCHEMA,
      (t) => this.restore(t),
      (row) => {
        if (row[0] === "k") this.rowOf(String(row[1]), Number(row[2]), true);
        else if (row[0] === "d") this.apply(Number(row[1]), String(row[2]), Buffer.from(String(row[3]), "base64"));
      },
    );
  }

  private restore(t: Table): void {
    this.rows = Rows.load(DAILY_COLS, t);
    this.socs = t.strings("soc").all();
    this.dayAt.set(t.u32("dayAt").subarray(0, DAYS));
    const refs = t.strings("refAt");
    for (let i = 0; i < DAYS; i++) this.refAt[i] = refs.get(i);
  }

  rowOf(soc: string, level: number, make: boolean): number {
    this.key.reset().add(soc).int(level);
    if (!make) return this.rows.find(this.key.h1, this.key.h2);
    const before = this.rows.top;
    const r = this.rows.upsert(this.key.h1, this.key.h2);
    if (r >= before) {
      this.socs[r] = soc;
      this.rows.col<Uint8Array>("level")[r] = level;
    }
    return r;
  }

  private slot(day: number): number {
    const s = day % DAYS;
    if (this.dayAt[s] !== day) {
      const ring = this.rows.col<Uint16Array>("ring");
      for (let r = 0; r < this.rows.top; r++) ring[r * DAYS + s] = NONE;
      this.dayAt[s] = day;
      this.refAt[s] = "";
    }
    return s;
  }

  private apply(day: number, ref: string, bytes: Uint8Array): void {
    if (!(day > 0)) return;
    const n = Math.min(this.rows.top, bytes.length >> 1);
    const s = this.slot(day);
    const ring = this.rows.col<Uint16Array>("ring");
    for (let r = 0; r < n; r++) ring[r * DAYS + s] = bytes[r * 2] | (bytes[r * 2 + 1] << 8);
    this.refAt[s] = ref;
  }

  record(day: number, ref: string, positions: { soc: string; level: number; score: number }[]): boolean {
    const s0 = day % DAYS;
    if (this.dayAt[s0] === day && this.refAt[s0] === ref) return false;
    for (const p of positions) {
      const before = this.rows.top;
      const r = this.rowOf(p.soc, p.level, true);
      if (r >= before) this.file.add(["k", p.soc, p.level]);
    }
    const bytes = new Uint8Array(this.rows.top * 2);
    const ring = this.rows.col<Uint16Array>("ring");
    const s = this.slot(day);
    for (let r = 0; r < this.rows.top; r++) {
      const v = ring[r * DAYS + s];
      bytes[r * 2] = v & 0xff;
      bytes[r * 2 + 1] = v >> 8;
    }
    for (const p of positions) {
      const r = this.rowOf(p.soc, p.level, false);
      const v = Math.max(0, Math.min(1000, Math.round(p.score * 10))) + 1;
      bytes[r * 2] = v & 0xff;
      bytes[r * 2 + 1] = v >> 8;
    }
    this.apply(day, ref, bytes);
    this.file.add(["d", day, ref, Buffer.from(bytes).toString("base64")]);
    return true;
  }

  at(soc: string, level: number, day: number): number {
    const r = this.rowOf(soc, level, false);
    const s = day % DAYS;
    if (r < 0 || this.dayAt[s] !== day) return NaN;
    const v = this.rows.col<Uint16Array>("ring")[r * DAYS + s];
    return v === NONE ? NaN : (v - 1) / 10;
  }

  history(soc: string, level: number, today: number, days: number): { day: number; score: number; ref: string }[] {
    const out: { day: number; score: number; ref: string }[] = [];
    for (let d = today - days + 1; d <= today; d++) {
      const v = this.at(soc, level, d);
      if (v === v) out.push({ day: d, score: v, ref: this.refAt[d % DAYS] });
    }
    return out;
  }

  encode(seq: number): Uint8Array {
    const w = new TableWriter("daily", { live: true, schema: DAILY_SCHEMA, seq, rows: this.rows.top, meta: { days: DAYS } });
    this.rows.save(w);
    w.strings("soc", this.socs.slice(0, this.rows.top)).col("dayAt", this.dayAt).strings("refAt", this.refAt);
    return w.encode();
  }
}

class CapabilityLog {
  readonly file: LiveFile;
  rows: Capability[] = [];
  report;

  constructor(dir: string) {
    this.file = new LiveFile(path.join(dir, "capability.tape"));
    this.report = this.file.load(
      CAPABILITY_SCHEMA,
      (t) => {
        const list = t.meta.rows;
        if (Array.isArray(list)) this.rows = list as Capability[];
      },
      (row) => {
        if (row[0] === "c" && row[1] && typeof row[1] === "object") this.push(row[1] as Capability);
      },
    );
  }

  private push(c: Capability): void {
    if (typeof c.asOf !== "string" || typeof c.ref !== "string" || !Array.isArray(c.tiers)) return;
    if (this.rows.some((r) => r.ref === c.ref)) return;
    this.rows.push(c);
    this.rows.sort((a, b) => (a.asOf < b.asOf ? -1 : a.asOf > b.asOf ? 1 : a.seen - b.seen));
  }

  record(model: ModelMeta, ref: string, now: number): boolean {
    if (this.rows.some((r) => r.ref === ref)) return false;
    const c: Capability = {
      asOf: model.asOf,
      ref,
      seen: now,
      horizonHours: model.horizon.hours,
      horizonMeasured: model.horizon.measured,
      horizonModel: model.horizon.model,
      doublingDays: model.horizon.doublingDays,
      exponent: model.horizon.exponent,
      tokensPerHour: model.tokens.perHour,
      spread: model.tokens.spreadLog10,
      tiers: model.tiers.map((t) => ({ name: t.name, blended: t.blended, lagDays: t.lagDays })),
    };
    this.push(c);
    this.file.add(["c", c]);
    return true;
  }

  encode(seq: number): Uint8Array {
    return new TableWriter("capability", { live: true, schema: CAPABILITY_SCHEMA, seq, rows: this.rows.length, meta: { rows: this.rows } }).encode();
  }
}

export class Live {
  readonly dir: string;
  readonly served: Served;
  readonly daily: Daily;
  readonly capability: CapabilityLog;
  private timer: ReturnType<typeof setInterval> | null = null;

  constructor(dir: string) {
    this.dir = dir;
    sweepTmp(dir, 600_000, 0);
    this.served = new Served(dir);
    this.daily = new Daily(dir);
    this.capability = new CapabilityLog(dir);
  }

  start(): void {
    if (this.timer) return;
    this.timer = setInterval(() => void this.saveSoon(false), SAVE_MS / 5);
    this.timer.unref?.();
  }

  private lastSave = Date.now();

  async saveSoon(force: boolean): Promise<void> {
    const due = force || Date.now() - this.lastSave >= SAVE_MS;
    if (this.served.file.changed && (due || this.served.file.pending >= SAVE_ROWS)) {
      this.served.prune(dayNumber(Date.now()));
      await this.served.file.save((seq) => this.served.encode(seq));
    }
    if (this.daily.file.changed) await this.daily.file.save((seq) => this.daily.encode(seq));
    if (this.capability.file.changed) await this.capability.file.save((seq) => this.capability.encode(seq));
    if (due) this.lastSave = Date.now();
  }

  flush(): void {
    this.served.file.log.flush();
    this.daily.file.log.flush();
    this.capability.file.log.flush();
  }

  close(): void {
    if (this.timer) clearInterval(this.timer);
    this.timer = null;
    if (this.served.file.changed) this.served.file.saveSync((seq) => this.served.encode(seq));
    if (this.daily.file.changed) this.daily.file.saveSync((seq) => this.daily.encode(seq));
    if (this.capability.file.changed) this.capability.file.saveSync((seq) => this.capability.encode(seq));
    this.served.file.close();
    this.daily.file.close();
    this.capability.file.close();
  }
}
