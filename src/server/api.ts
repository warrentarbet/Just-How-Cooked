import { MAX_GPA, MAX_NAME, MAX_PAST } from "../lib/store";
import type { Family, Level, ScoreRequest } from "../lib/types";
import { haveView } from "./have";
import { sendError, sendJson, type Req, type Res } from "./http";
import { positionInfo, score, topPositions } from "./score";

export const MAX_BODY = 4096;

const FAMILIES = new Set<string>(["swe", "data", "product", "it", "finance", "accounting", "consulting", "marketing", "sales", "ops", "hr", "legal", "healthcare", "science", "engineering", "creative", "education", "government", "trades", "service"]);
const LEVELS = new Set<string>(["A", "B", "M", "D"]);
const TOP_KEYS = new Set(["company", "role", "school", "degree", "gpa", "past", "location", "years", "mode"]);
const BLANK = { name: "" };
const LEVEL_NAMES = new Set(["intern", "entry", "mid", "senior", "lead", "executive"]);
const SOC = /^\d\d-\d{4}$/;
const MAX_YEARS = 60;
const MAX_TOP = 50;
const CONTROL = /[\u0000-\u001f\u007f-\u009f\u2028\u2029]/;
const MAX_ID = 2_147_483_647;

class Invalid extends Error {}

function fail(): never {
  throw new Invalid();
}

function obj(x: unknown, allowed: readonly string[]): Record<string, unknown> {
  if (!x || typeof x !== "object" || Array.isArray(x)) fail();
  const o = x as Record<string, unknown>;
  for (const k of Object.keys(o)) if (!allowed.includes(k)) fail();
  return o;
}

function name(x: unknown): string {
  if (typeof x !== "string") fail();
  const s = x.trim().replace(/\s+/g, " ");
  if (!s || s.length > MAX_NAME || CONTROL.test(s)) fail();
  return s;
}

function id(x: unknown): number | undefined {
  if (x === undefined) return undefined;
  if (typeof x !== "number" || !Number.isInteger(x) || x < 1 || x > MAX_ID) fail();
  return x;
}

function entity(x: unknown): { id?: number; name: string } {
  const o = obj(x, ["id", "name"]);
  const i = id(o.id);
  const n = name(o.name);
  return i === undefined ? { name: n } : { id: i, name: n };
}

function degreeOf(x: unknown): ScoreRequest["degree"] {
  const dg = obj(x, ["name", "level"]);
  const degreeName = name(dg.name);
  let level: Level | undefined;
  if (dg.level !== undefined) {
    if (typeof dg.level !== "string" || !LEVELS.has(dg.level)) fail();
    level = dg.level as Level;
  }
  return level === undefined ? { name: degreeName } : { name: degreeName, level };
}

export function parseRequest(x: unknown): ScoreRequest {
  if (!x || typeof x !== "object" || Array.isArray(x)) fail();
  const top = x as Record<string, unknown>;
  for (const k of Object.keys(top)) if (!TOP_KEYS.has(k)) fail();

  if (top.mode !== undefined && top.mode !== "want" && top.mode !== "have") fail();
  const have = top.mode === "have";

  const company = entity(top.company);
  const school = have && top.school === undefined ? { ...BLANK } : entity(top.school);

  const ro = obj(top.role, ["id", "name", "family"]);
  const roleId = id(ro.id);
  const roleName = name(ro.name);
  let family: Family | undefined;
  if (ro.family !== undefined) {
    if (typeof ro.family !== "string" || !FAMILIES.has(ro.family)) fail();
    family = ro.family as Family;
  }
  const role: ScoreRequest["role"] = {
    ...(roleId === undefined ? {} : { id: roleId }),
    name: roleName,
    ...(family === undefined ? {} : { family }),
  };

  const degree = have && top.degree === undefined ? { ...BLANK } : degreeOf(top.degree);

  let gpa: number | null = null;
  if (top.gpa !== undefined && top.gpa !== null) {
    if (typeof top.gpa !== "number" || !Number.isFinite(top.gpa) || top.gpa < 0 || top.gpa > MAX_GPA) fail();
    gpa = top.gpa;
  }

  const past: string[] = [];
  if (top.past !== undefined) {
    if (!Array.isArray(top.past) || top.past.length > MAX_PAST) fail();
    for (const p of top.past) past.push(name(p));
  }

  const out: ScoreRequest = { company, role, school, degree, gpa, past };
  if (top.location !== undefined && top.location !== null && top.location !== "") {
    if (typeof top.location !== "string" || !top.location.trim()) fail();
    out.location = name(top.location);
  }
  if (top.years !== undefined && top.years !== null) {
    if (typeof top.years !== "number" || !Number.isFinite(top.years) || top.years < 0 || top.years > MAX_YEARS) fail();
    out.years = top.years;
  }
  if (have) out.mode = "have";
  return out;
}

function param(query: URLSearchParams, key: string): string | undefined {
  const v = query.get(key);
  if (v === null) return undefined;
  const s = v.trim().replace(/\s+/g, " ");
  if (!s || s.length > MAX_NAME || CONTROL.test(s)) fail();
  return s;
}

export function handleTop(req: Req, res: Res, rawQuery: string): void {
  let limit = 10;
  try {
    const raw = param(new URLSearchParams(rawQuery), "limit");
    if (raw !== undefined) {
      if (!/^\d{1,2}$/.test(raw) || Number(raw) < 1 || Number(raw) > MAX_TOP) fail();
      limit = Number(raw);
    }
  } catch (e) {
    if (e instanceof Invalid) return sendError(req, res, 400, "invalid_request");
    throw e;
  }
  const top = topPositions(limit);
  if (!top) return sendError(req, res, 503, "engine_unavailable");
  sendJson(req, res, 200, top);
}

export function handlePosition(req: Req, res: Res, rawQuery: string): void {
  let query: { role?: string; family?: string; soc?: string; seniority?: string };
  try {
    const q = new URLSearchParams(rawQuery);
    query = { role: param(q, "role"), family: param(q, "family"), soc: param(q, "soc"), seniority: param(q, "seniority") };
    if (!query.role && !query.soc) fail();
    if (query.soc && !SOC.test(query.soc)) fail();
    if (query.family && !FAMILIES.has(query.family)) fail();
    if (query.seniority && !LEVEL_NAMES.has(query.seniority)) fail();
  } catch (e) {
    if (e instanceof Invalid) return sendError(req, res, 400, "invalid_request");
    throw e;
  }
  const info = positionInfo(query);
  if (info === undefined) return sendError(req, res, 503, "engine_unavailable");
  if (info === null) return sendError(req, res, 404, "not_found");
  sendJson(req, res, 200, info);
}

type Body = { ok: true; buf: Buffer } | { ok: false; status: 400 | 413 };

function readBody(req: Req): Promise<Body> {
  return new Promise((resolve) => {
    const declared = req.headers["content-length"];
    if (declared !== undefined && Number(declared) > MAX_BODY) {
      resolve({ ok: false, status: 413 });
      return;
    }
    const chunks: Buffer[] = [];
    let size = 0;
    let done = false;
    const finish = (b: Body) => {
      if (done) return;
      done = true;
      resolve(b);
    };
    req.on("data", (c: Buffer) => {
      if (done) return;
      size += c.length;
      if (size > MAX_BODY) {
        req.pause();
        finish({ ok: false, status: 413 });
        return;
      }
      chunks.push(c);
    });
    req.on("end", () => finish({ ok: true, buf: Buffer.concat(chunks) }));
    req.on("error", () => finish({ ok: false, status: 400 }));
    req.on("close", () => finish({ ok: false, status: 400 }));
  });
}

const utf8 = new TextDecoder("utf-8", { fatal: true });

export async function handleScore(req: Req, res: Res): Promise<void> {
  if (req.method !== "POST") {
    sendError(req, res, 405, "method_not_allowed", { Allow: "POST", Connection: "close" });
    return;
  }
  const type = String(req.headers["content-type"] ?? "").split(";")[0].trim().toLowerCase();
  if (type !== "application/json") {
    sendError(req, res, 415, "unsupported_media_type", { Connection: "close" });
    return;
  }
  const body = await readBody(req);
  if (!body.ok) {
    if (res.writableEnded || req.socket.destroyed) return;
    sendError(req, res, body.status, body.status === 413 ? "payload_too_large" : "bad_request", { Connection: "close" });
    return;
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(utf8.decode(body.buf));
  } catch {
    sendError(req, res, 400, "bad_json");
    return;
  }
  let request: ScoreRequest;
  try {
    request = parseRequest(parsed);
  } catch (e) {
    if (e instanceof Invalid) {
      sendError(req, res, 400, "invalid_request");
      return;
    }
    throw e;
  }
  const result = await score(request);
  sendJson(req, res, 200, request.mode === "have" ? haveView(request, result) : result);
}
