import { FAMILY_LABELS } from "../lib/labels";
import { rng, shuffle } from "../lib/template";
import type { Family } from "../lib/types";

export type Bars = readonly [number, number];
export type Top = { at: string; value: number; jobs: string; bar: number };
export type Cut = { at: string; jobs: string; bar: number; count: string };
export type Blurred = { bars: Bars[]; top: Top; cuts: Cut[] };

const FAMILIES = Object.keys(FAMILY_LABELS) as Family[];
const HEADS = [140, 210, 260, 340, 410, 520, 640, 780, 900, 1100, 1300, 1600, 1850, 2200, 2600, 3100, 3800, 4500, 5200, 6400, 8000, 9500, 12000, 14000];

const two = (n: number) => String(n).padStart(2, "0");
const group = (n: number) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
const between = (r: () => number, lo: number, hi: number) => lo + Math.floor(r() * (hi - lo + 1));

export function blurred(seed: number, locked: number, rows = 9): Blurred {
  const r = rng(seed ^ 0x5bd1e995);
  const bars: Bars[] = [];
  for (let i = 0; i < locked; i++) bars.push([between(r, 78, 96), between(r, 44, 72)]);
  const fams = shuffle(FAMILIES, r);
  const top: Top = { at: "06:00", value: between(r, 94, 99), jobs: FAMILY_LABELS[fams[0]], bar: between(r, 46, 68) };
  const heads = shuffle(HEADS, r);
  const cuts: Cut[] = [];
  let m = 9 * 60 + between(r, 20, 50);
  for (let i = 0; i < rows; i++) {
    const f = fams[1 + (i % (fams.length - 1))];
    cuts.push({ at: `${two(Math.floor(m / 60))}:${two(m % 60)}`, jobs: FAMILY_LABELS[f], bar: between(r, 34, 62), count: `−${group(heads[i % heads.length])}` });
    m -= between(r, 7, 48);
  }
  return { bars, top, cuts };
}
