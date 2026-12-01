import type { UncookedRequest, UncookedResult } from "../lib/types";
import { normalizeContact } from "./contact";

const BEAT_MS = 600;

export async function subscribe(req: UncookedRequest): Promise<UncookedResult> {
  const contact = normalizeContact(req.channel, req.contact);
  const p = req.position;
  if (!contact || !p || typeof p.company !== "string" || typeof p.role !== "string" || !Number.isFinite(p.score)) {
    throw new Error("invalid");
  }
  await new Promise<void>((r) => setTimeout(r, BEAT_MS));
  return { ok: true, channel: req.channel, contact };
}
