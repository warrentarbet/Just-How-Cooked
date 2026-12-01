import type { Runway, ScoreRequest, ScoreResponse } from "./types";

const MAX_RUNWAY = 600;

function valid(x: unknown): x is ScoreResponse {
  if (!x || typeof x !== "object") return false;
  const r = x as ScoreResponse;
  return (
    typeof r.score === "number" &&
    !!r.verdict &&
    typeof r.verdict.label === "string" &&
    typeof r.verdict.line === "string" &&
    Array.isArray(r.reasons) &&
    Array.isArray(r.locked)
  );
}

function runwayOf(x: unknown): Runway | undefined {
  if (!x || typeof x !== "object") return undefined;
  const { low, high } = x as Runway;
  if (!Number.isInteger(low) || !Number.isInteger(high)) return undefined;
  return low >= 0 && low <= high && high <= MAX_RUNWAY ? { low, high } : undefined;
}

function wire(req: ScoreRequest): Partial<ScoreRequest> {
  if (req.mode !== "have") return req;
  const out: Partial<ScoreRequest> = { ...req };
  delete out.school;
  delete out.degree;
  delete out.gpa;
  return out;
}

export async function postScore(req: ScoreRequest, signal?: AbortSignal): Promise<ScoreResponse> {
  const res = await fetch("/api/score", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(wire(req)),
    signal,
  });
  if (!res.ok) throw new Error(String(res.status));
  const body: unknown = await res.json();
  if (!valid(body)) throw new Error("shape");
  const runway = req.mode === "have" ? runwayOf(body.runway) : undefined;
  if (runway) body.runway = runway;
  else delete body.runway;
  return body;
}
