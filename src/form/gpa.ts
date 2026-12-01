import { MAX_GPA } from "../lib/store";

const SHAPE = /^(?:\d(?:\.\d{0,2})?|\.\d{1,2})$/;

export function parseGpa(s: string): number | null {
  if (!SHAPE.test(s)) return null;
  const n = Math.round(parseFloat(s) * 100) / 100;
  return n >= 0 && n <= MAX_GPA ? n : null;
}

export function cleanGpa(s: string, typed: boolean): string {
  let t = s.replace(/,/g, ".").replace(/[^\d.]/g, "");
  const dot = t.indexOf(".");
  if (dot >= 0) t = t.slice(0, dot + 1) + t.slice(dot + 1).replace(/\./g, "");
  if (t.startsWith(".")) t = "0" + t;
  if (typed && dot < 0 && t.length > 1) t = t[0] + "." + t.slice(1);
  const d = t.indexOf(".");
  if (d >= 0) t = t.slice(0, d + 3);
  return t.slice(0, 4);
}
