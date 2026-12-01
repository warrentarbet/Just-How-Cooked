import fs from "node:fs";
import path from "node:path";

export type JournalRow = readonly unknown[];

export type Journal = {
  readonly file: string;
  add(row: JournalRow): number;
  flush(): void;
  roll(): number;
  done(upTo: number): void;
  load(after: number): { seq: number; row: unknown[] }[];
  pending(): number;
  seq(): number;
  close(): void;
};

const open = new Set<Journal>();

export function flushJournals(): void {
  for (const j of open) j.flush();
}

export function journal(file: string, flushMs = 1000, now: () => number = Date.now): Journal {
  const rolled = `${file}.r`;
  let seq = now() * 1000;
  let rolledAt = seq;
  let ownRoll = false;
  let buf: string[] = [];
  let timer: ReturnType<typeof setTimeout> | null = null;
  let io: Promise<void> = Promise.resolve();
  let closed = false;
  let ready = false;
  let uncovered = 0;

  const ensureDir = (): void => {
    if (ready) return;
    fs.mkdirSync(path.dirname(file), { recursive: true });
    ready = true;
  };

  const drainSync = (): void => {
    if (timer) {
      clearTimeout(timer);
      timer = null;
    }
    if (!buf.length) return;
    const text = buf.join("");
    buf = [];
    try {
      ensureDir();
      fs.appendFileSync(file, text);
    } catch {
      buf.unshift(text);
    }
  };

  const drain = (): void => {
    timer = null;
    if (!buf.length) return;
    const text = buf.join("");
    buf = [];
    io = io
      .then(() => {
        ensureDir();
        return fs.promises.appendFile(file, text);
      })
      .catch(() => {
        buf.unshift(text);
        arm();
      });
  };

  const arm = (): void => {
    if (timer || closed) return;
    timer = setTimeout(drain, flushMs);
    timer.unref?.();
  };

  const self: Journal = {
    file,
    add(row) {
      seq += 1;
      uncovered += 1;
      buf.push(`${JSON.stringify([seq, ...row])}\n`);
      arm();
      return seq;
    },
    flush() {
      drainSync();
    },
    roll() {
      drainSync();
      ownRoll = true;
      try {
        if (fs.existsSync(rolled)) {
          if (fs.existsSync(file)) {
            fs.appendFileSync(rolled, fs.readFileSync(file));
            fs.unlinkSync(file);
          }
        } else if (fs.existsSync(file)) fs.renameSync(file, rolled);
      } catch {}
      rolledAt = seq;
      uncovered = 0;
      return seq;
    },
    done(upTo) {
      if (!ownRoll || upTo < rolledAt) return;
      try {
        fs.unlinkSync(rolled);
      } catch {}
    },
    load(after) {
      const floor = Number.isFinite(after) ? after : 0;
      const rows: { seq: number; row: unknown[] }[] = [];
      let top = floor;
      for (const p of [rolled, file]) {
        let text: string;
        try {
          text = fs.readFileSync(p, "utf8");
        } catch {
          continue;
        }
        if (text && !text.endsWith("\n")) {
          try {
            fs.appendFileSync(p, "\n");
          } catch {}
        }
        let start = 0;
        while (start < text.length) {
          let end = text.indexOf("\n", start);
          if (end < 0) end = text.length;
          if (end > start) {
            let r: unknown;
            try {
              r = JSON.parse(text.slice(start, end));
            } catch {
              r = null;
            }
            if (Array.isArray(r) && typeof r[0] === "number" && Number.isFinite(r[0])) {
              if (r[0] > top) top = r[0];
              if (r[0] > floor) rows.push({ seq: r[0], row: r.slice(1) });
            }
          }
          start = end + 1;
        }
      }
      rows.sort((a, b) => a.seq - b.seq);
      if (top > seq) seq = top;
      uncovered += rows.length;
      return rows;
    },
    pending: () => uncovered,
    seq: () => seq,
    close() {
      drainSync();
      closed = true;
      open.delete(self);
    },
  };
  open.add(self);
  return self;
}
