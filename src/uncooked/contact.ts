import type { Channel } from "../lib/types";

const PHONE = /^[2-9]\d{9}$/;
const EMAIL = /^[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+$/;

export function phoneDigits(s: string): string {
  return s.replace(/\D/g, "").replace(/^1+/, "").slice(0, 10);
}

export function formatPhone(d: string): string {
  if (!d) return "";
  if (d.length <= 3) return `(${d}`;
  if (d.length <= 6) return `(${d.slice(0, 3)}) ${d.slice(3)}`;
  return `(${d.slice(0, 3)}) ${d.slice(3, 6)}-${d.slice(6)}`;
}

function caretAfter(f: string, n: number): number {
  if (n <= 0) return f.startsWith("(") ? 1 : 0;
  let seen = 0;
  for (let i = 0; i < f.length; i++) {
    const c = f.charCodeAt(i);
    if (c >= 48 && c <= 57 && ++seen === n) return i + 1;
  }
  return f.length;
}

export function editPhone(raw: string, caret: number, prev: string, inputType: string): { value: string; caret: number } {
  let all = raw.replace(/\D/g, "");
  let before = raw.slice(0, caret).replace(/\D/g, "").length;
  const was = prev.replace(/\D/g, "");
  if (all === was) {
    if (inputType === "deleteContentBackward" && before > 0) {
      all = all.slice(0, before - 1) + all.slice(before);
      before -= 1;
    } else if (inputType === "deleteContentForward" && before < all.length) {
      all = all.slice(0, before) + all.slice(before + 1);
    }
  }
  const lead = all.length - all.replace(/^1+/, "").length;
  const d = all.slice(lead, lead + 10);
  before = Math.min(Math.max(0, before - lead), d.length);
  const value = formatPhone(d);
  return { value, caret: caretAfter(value, before) };
}

export function normalizeContact(channel: Channel, raw: string): string | null {
  if (channel === "sms") {
    const d = phoneDigits(raw);
    return PHONE.test(d) ? `+1${d}` : null;
  }
  const e = raw.trim();
  return e.length <= 120 && EMAIL.test(e) ? e : null;
}

export function displayContact(channel: Channel, contact: string): string {
  if (channel === "email") return contact;
  const d = phoneDigits(contact);
  return `+1 ${d.slice(0, 3)} ${d.slice(3, 6)} ${d.slice(6)}`;
}
