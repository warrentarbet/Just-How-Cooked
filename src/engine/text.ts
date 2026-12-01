const SPACE = 32;

function slow(raw: string): string {
  return raw
    .toLowerCase()
    .normalize("NFKD")
    .replace(/\p{M}+/gu, "")
    .replace(/&/g, " and ")
    .replace(/['‘’ʼ`´.]/g, "")
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim();
}

export function norm(s: string): string {
  const raw = String(s ?? "");
  const n = raw.length;
  let out = "";
  let start = -1;
  let gap = false;
  let changed = false;
  for (let i = 0; i < n; i++) {
    const c = raw.charCodeAt(i);
    if (c > 127) return slow(raw);
    const lower = c >= 97 && c <= 122;
    const upper = c >= 65 && c <= 90;
    const digit = c >= 48 && c <= 57;
    if (lower || digit) {
      if (start < 0) start = i;
      continue;
    }
    if (start >= 0) {
      if (gap) out += " ";
      out += raw.slice(start, i);
      gap = false;
      start = -1;
    }
    if (upper) {
      if (gap) {
        out += " ";
        gap = false;
      }
      out += String.fromCharCode(c + 32);
      changed = true;
      continue;
    }
    changed = changed || c !== SPACE || gap || out.length === 0;
    if (c === 39 || c === 96 || c === 46) continue;
    if (c === 38) {
      if (out.length) out += " ";
      out += "and";
      gap = true;
      continue;
    }
    if (out.length) gap = true;
  }
  if (start >= 0) {
    if (!changed && start === 0) return raw;
    if (gap) out += " ";
    out += raw.slice(start);
  }
  return out;
}

export const normSlow = slow;

const CANON_HINT = /(?:^| )(?:saint|sainte|mount|fort|univ|ctr|centre|hosp|dept|cty|natl|intl|assn|inst|coll|u|the|inc|incorporated|llc|llp|lp|ltd|corp|corporation|co|company|plc|pllc|pc)(?: |$)/;
const CANON_WORD: Record<string, string> = { saint: "st", sainte: "ste", mount: "mt", fort: "ft", univ: "university", ctr: "center", centre: "center", hosp: "hospital", dept: "department", cty: "county", natl: "national", intl: "international", assn: "association", inst: "institute", coll: "college" };
const CANON_TAIL = new Set(["inc", "incorporated", "llc", "llp", "lp", "ltd", "corp", "corporation", "co", "company", "plc", "pllc", "pc"]);

export function canon(n: string): string {
  if (!CANON_HINT.test(n)) return n;
  const tokens = n.split(" ");
  let end = tokens.length;
  while (end > 1 && CANON_TAIL.has(tokens[end - 1])) end--;
  let out = "";
  for (let i = tokens[0] === "the" && end > 1 ? 1 : 0; i < end; i++) {
    const t = tokens[i];
    const word = t === "u" && tokens[i + 1] === "of" ? "university" : (Object.hasOwn(CANON_WORD, t) ? CANON_WORD[t] : t);
    out = out ? `${out} ${word}` : word;
  }
  return out;
}
