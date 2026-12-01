const MAX_WORDS = 48;
const ws = new Int32Array(MAX_WORDS);
const we = new Int32Array(MAX_WORDS);
const amp = new Uint8Array(MAX_WORDS);
const taken = new Uint8Array(MAX_WORDS);
const WORDY = /[\p{L}\p{N}\p{M}]/u;
const MARKS = /\p{M}+/gu;

function dropped(c: number): boolean {
  return c === 39 || c === 46 || c === 96 || c === 0x2018 || c === 0x2019 || c === 0x2bc || c === 0xb4;
}

function wordy(c: number, s: string, i: number, len: number): boolean {
  if (c < 128) return (c >= 97 && c <= 122) || (c >= 65 && c <= 90) || (c >= 48 && c <= 57);
  return WORDY.test(s.slice(i, i + len));
}

function fold(ch: string): string {
  return ch.toLowerCase().normalize("NFKD").replace(MARKS, "");
}

function split(name: string): number {
  const n = name.length;
  let count = 0;
  let i = 0;
  while (i < n && count < MAX_WORDS) {
    const c = name.codePointAt(i)!;
    const len = c > 0xffff ? 2 : 1;
    if (c === 38) {
      ws[count] = i;
      we[count] = i + 1;
      amp[count] = 1;
      count++;
      i++;
      continue;
    }
    if (!dropped(c) && !wordy(c, name, i, len)) {
      i += len;
      continue;
    }
    const start = i;
    while (i < n) {
      const d = name.codePointAt(i)!;
      const l = d > 0xffff ? 2 : 1;
      if (d === 38 || (!dropped(d) && !wordy(d, name, i, l))) break;
      i += l;
    }
    ws[count] = start;
    we[count] = i;
    amp[count] = 0;
    count++;
  }
  return count;
}

function prefixEnd(name: string, w: number, tok: string): number {
  const tn = tok.length;
  if (amp[w]) return "and".startsWith(tok) ? we[w] : -1;
  let k = 0;
  let i = ws[w];
  const end = we[w];
  while (i < end) {
    const c = name.codePointAt(i)!;
    const len = c > 0xffff ? 2 : 1;
    if (dropped(c)) {
      i += len;
      continue;
    }
    if (c < 128) {
      const lc = c >= 65 && c <= 90 ? c + 32 : c;
      if (lc !== tok.charCodeAt(k)) return -1;
      k++;
    } else {
      const f = fold(name.slice(i, i + len));
      for (let j = 0; j < f.length && k < tn; j++) {
        if (f.charCodeAt(j) !== tok.charCodeAt(k)) return -1;
        k++;
      }
    }
    i += len;
    if (k === tn) return i;
  }
  return -1;
}

export function spans(name: string, toks: readonly string[], out: Int32Array): number {
  if (!toks.length || !name) return 0;
  const count = split(name);
  taken.fill(0, 0, count);
  let n = 0;
  const cap = out.length >> 1;
  for (let t = 0; t < toks.length && n < cap; t++) {
    const tok = toks[t];
    if (!tok) continue;
    for (let w = 0; w < count; w++) {
      if (taken[w]) continue;
      const e = prefixEnd(name, w, tok);
      if (e < 0) continue;
      taken[w] = 1;
      out[n * 2] = ws[w];
      out[n * 2 + 1] = e;
      n++;
      break;
    }
  }
  return n;
}

let registry: Highlight | null | undefined;

function shared(): Highlight | null {
  if (registry === undefined) {
    registry = null;
    if (typeof Highlight === "function" && typeof CSS !== "undefined" && CSS.highlights) {
      const existing = CSS.highlights.get("sx-hit");
      registry = existing ?? new Highlight();
      if (!existing) CSS.highlights.set("sx-hit", registry);
    }
  }
  return registry;
}

export type Marker = {
  readonly live: boolean;
  set(slot: number, node: Text, at: Int32Array, n: number): void;
  dispose(): void;
};

export function createMarker(slots: number): Marker {
  const hl = shared();
  const pool: Range[][] = Array.from({ length: slots }, () => []);
  const used = new Uint8Array(slots);
  return {
    live: hl !== null,
    set(slot, node, at, n) {
      if (!hl) return;
      const rs = pool[slot];
      const len = node.length;
      for (let k = 0; k < n; k++) {
        let r = rs[k];
        if (!r) {
          r = document.createRange();
          rs[k] = r;
          hl.add(r);
        }
        const a = Math.min(at[k * 2], len);
        const b = Math.min(at[k * 2 + 1], len);
        r.setStart(node, a);
        r.setEnd(node, b);
      }
      for (let k = n; k < used[slot]; k++) rs[k].collapse(true);
      used[slot] = n;
    },
    dispose() {
      if (!hl) return;
      for (const rs of pool) for (const r of rs) hl.delete(r);
    },
  };
}
