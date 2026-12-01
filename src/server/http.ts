import { createHash } from "node:crypto";
import type http from "node:http";
import path from "node:path";
import { promisify } from "node:util";
import zlib from "node:zlib";

export type Req = http.IncomingMessage;
export type Res = http.ServerResponse;

export type Packed = {
  type: string;
  body: Buffer;
  br: Buffer | null;
  gz: Buffer | null;
  etag: string;
};

export const JSON_TYPE = "application/json; charset=utf-8";
export const HTML_TYPE = "text/html; charset=utf-8";
export const TEXT_TYPE = "text/plain; charset=utf-8";

const TYPES: Record<string, string> = {
  ".html": HTML_TYPE,
  ".js": "text/javascript; charset=utf-8",
  ".mjs": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": JSON_TYPE,
  ".map": JSON_TYPE,
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".gif": "image/gif",
  ".webp": "image/webp",
  ".avif": "image/avif",
  ".ico": "image/x-icon",
  ".woff": "font/woff",
  ".woff2": "font/woff2",
  ".txt": TEXT_TYPE,
  ".xml": "application/xml; charset=utf-8",
  ".webmanifest": "application/manifest+json",
};

const COMPRESSIBLE = /^(text\/|application\/(json|xml|manifest\+json)|image\/svg\+xml|image\/x-icon)/;
const MIN_COMPRESS = 1024;

const brotli = promisify(zlib.brotliCompress);
const gzip = promisify(zlib.gzip);

export function typeOf(file: string): string {
  return TYPES[path.extname(file).toLowerCase()] ?? "application/octet-stream";
}

export function etagOf(body: Buffer): string {
  return `W/"${createHash("sha1").update(body).digest("base64url").slice(0, 22)}"`;
}

export async function pack(body: Buffer, type: string, quality = 11): Promise<Packed> {
  const etag = etagOf(body);
  if (body.length < MIN_COMPRESS || !COMPRESSIBLE.test(type)) return { type, body, br: null, gz: null, etag };
  const [br, gz] = await Promise.all([
    brotli(body, {
      params: {
        [zlib.constants.BROTLI_PARAM_QUALITY]: quality,
        [zlib.constants.BROTLI_PARAM_MODE]: zlib.constants.BROTLI_MODE_TEXT,
        [zlib.constants.BROTLI_PARAM_SIZE_HINT]: body.length,
      },
    }),
    gzip(body, { level: quality >= 9 ? 9 : 6 }),
  ]);
  return { type, body, br: br.length < body.length ? br : null, gz: gz.length < body.length ? gz : null, etag };
}

function accepted(req: Req): { br: boolean; gzip: boolean } {
  const raw = req.headers["accept-encoding"];
  const out = { br: false, gzip: false };
  if (typeof raw !== "string") return out;
  for (const part of raw.toLowerCase().split(",")) {
    const [name, ...params] = part.trim().split(";");
    let q = 1;
    for (const p of params) {
      const m = /^\s*q\s*=\s*([\d.]+)\s*$/.exec(p);
      if (m) q = Number(m[1]);
    }
    if (!(q > 0)) continue;
    if (name === "br") out.br = true;
    else if (name === "gzip" || name === "x-gzip") out.gzip = true;
    else if (name === "*") {
      out.br = true;
      out.gzip = true;
    }
  }
  return out;
}

export function fresh(req: Req, etag: string): boolean {
  const inm = req.headers["if-none-match"];
  if (typeof inm !== "string" || !inm) return false;
  if (inm.trim() === "*") return true;
  const bare = etag.replace(/^W\//, "");
  return inm.split(",").some((t) => t.trim().replace(/^W\//, "") === bare);
}

export function sendPacked(req: Req, res: Res, p: Packed, cache: string, extra: Record<string, string> = {}): void {
  const headers: Record<string, string | number> = { "Content-Type": p.type, "Cache-Control": cache, ETag: p.etag, ...extra };
  if (p.br || p.gz) headers.Vary = "Accept-Encoding";
  if (fresh(req, p.etag)) {
    delete headers["Content-Type"];
    res.writeHead(304, headers);
    res.end();
    return;
  }
  let body = p.body;
  if (p.br || p.gz) {
    const acc = accepted(req);
    if (p.br && acc.br) {
      body = p.br;
      headers["Content-Encoding"] = "br";
    } else if (p.gz && acc.gzip) {
      body = p.gz;
      headers["Content-Encoding"] = "gzip";
    }
  }
  headers["Content-Length"] = body.length;
  res.writeHead(200, headers);
  res.end(req.method === "HEAD" ? undefined : body);
}

export function sendBody(req: Req, res: Res, status: number, type: string, body: string, headers: Record<string, string> = {}): void {
  const buf = Buffer.from(body);
  res.writeHead(status, { "Content-Type": type, "Content-Length": buf.length, "Cache-Control": "no-store", ...headers });
  res.end(req.method === "HEAD" ? undefined : buf);
}

export function sendJson(req: Req, res: Res, status: number, value: unknown, headers: Record<string, string> = {}): void {
  sendBody(req, res, status, JSON_TYPE, JSON.stringify(value), headers);
}

export function sendError(req: Req, res: Res, status: number, error: string, headers: Record<string, string> = {}): void {
  sendJson(req, res, status, { error }, headers);
}
