import type { ScoreRequest, Vars } from "./types";

const TOKEN = /\{(company|role|school|degree|gpa|n:(-?\d+)-(-?\d+))\}/g;
const NAMED = /\{(company|role|school|degree|gpa)\}/g;

export function hash(s: string): number {
  let h = 0x811c9dc5;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  return h >>> 0;
}

export function seedOf(req: ScoreRequest): number {
  return hash(JSON.stringify(req));
}

export function caseId(req: ScoreRequest): string {
  return seedOf(req).toString(16).toUpperCase().padStart(8, "0").slice(0, 6);
}

export function rng(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function canFill(tpl: string, vars: Vars): boolean {
  for (const m of tpl.matchAll(NAMED)) {
    const v = vars[m[1] as keyof Vars];
    if (v === undefined || v === "") return false;
  }
  return true;
}

export function fill(tpl: string, vars: Vars, rand: () => number): string {
  return tpl.replace(TOKEN, (_, key: string, lo?: string, hi?: string) => {
    if (lo !== undefined && hi !== undefined) {
      const a = Number(lo);
      const b = Number(hi);
      const min = Math.min(a, b);
      return String(min + Math.floor(rand() * (Math.abs(b - a) + 1)));
    }
    return vars[key as keyof Vars] ?? "";
  });
}

export function pick<T>(list: readonly T[], rand: () => number): T | undefined {
  return list.length ? list[Math.floor(rand() * list.length)] : undefined;
}

export function shuffle<T>(list: readonly T[], rand: () => number): T[] {
  const out = list.slice();
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(rand() * (i + 1));
    const t = out[i];
    out[i] = out[j];
    out[j] = t;
  }
  return out;
}
