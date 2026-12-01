const TOKEN = /\{(company|role|school|degree|gpa|n:(-?\d+)-(-?\d+))\}/g;
const NAMES = ["company", "role", "school", "degree", "gpa"] as const;
export const GPA_BIT = 1 << 4;

type Part = string | number | { lo: number; span: number };
export type Template = { parts: Part[]; needs: number };

export function compileTemplate(text: string): Template {
  const parts: Part[] = [];
  let needs = 0;
  let last = 0;
  for (const m of text.matchAll(TOKEN)) {
    const at = m.index ?? 0;
    if (at > last) parts.push(text.slice(last, at));
    if (m[2] !== undefined && m[3] !== undefined) {
      const a = Number(m[2]);
      const b = Number(m[3]);
      parts.push({ lo: Math.min(a, b), span: Math.abs(b - a) + 1 });
    } else {
      const id = (NAMES as readonly string[]).indexOf(m[1]);
      needs |= 1 << id;
      parts.push(id);
    }
    last = at + m[0].length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return { parts, needs };
}

export function render(t: Template, vars: readonly string[], rand: () => number): string {
  let out = "";
  for (const p of t.parts) {
    if (typeof p === "string") out += p;
    else if (typeof p === "number") out += vars[p] ?? "";
    else out += String(p.lo + Math.floor(rand() * p.span));
  }
  return out;
}
