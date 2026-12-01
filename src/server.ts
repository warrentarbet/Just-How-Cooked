import http from "node:http";
import path from "node:path";
import { handlePosition, handleScore, handleTop } from "./server/api";
import { loadClient, serveStatic } from "./server/client";
import { createDocument, sendDocument } from "./server/document";
import { openData, programFile, snapshot, topFile } from "./server/data";
import { sendBody, sendError, sendJson, sendPacked, TEXT_TYPE, type Req, type Res } from "./server/http";
import { closeEngine, engineHealth, openEngine } from "./server/score";

const HERE = import.meta.dirname;
const CLIENT = path.resolve(HERE, "../client");
const DATA = path.resolve(HERE, "../../data");
const PORT = Number(process.env.PORT || 7470);
const HOST = process.env.HOSTNAME || "127.0.0.1";

const IMMUTABLE = "public, max-age=31536000, immutable";
const TOP_DATA = new Set(["manifest.json", "schools.json", "companies.json", "roles.json"]);
const PROGRAM = /^(p)\/(\d{1,7})\.json$|^(e)\/(\d{1,2})\.json$/;

const client = await loadClient(CLIENT);
await openData(DATA);
openEngine(DATA);
const shell = createDocument(client);
await shell.get(snapshot().v);

let closing = false;

function query(raw: string, key: string): string | null {
  return raw ? new URLSearchParams(raw).get(key) : null;
}

async function serveData(req: Req, res: Res, rest: string, rawQuery: string): Promise<void> {
  const snap = snapshot();
  const cache = snap.v && query(rawQuery, "v") === snap.v ? IMMUTABLE : "no-cache";
  if (TOP_DATA.has(rest)) {
    const file = topFile(rest);
    if (file) return sendPacked(req, res, file, cache);
  } else {
    const m = PROGRAM.exec(rest);
    const file = m ? await programFile(m[2] ?? m[4], m[1] ? "p" : "e") : null;
    if (file) return sendPacked(req, res, file, cache);
  }
  sendError(req, res, 404, "not_found");
}

async function handle(req: Req, res: Res): Promise<void> {
  if (closing) res.setHeader("Connection", "close");
  const url = req.url ?? "/";
  if (!url.startsWith("/") || url.startsWith("//")) return sendBody(req, res, 400, TEXT_TYPE, "Bad request\n");
  const q = url.indexOf("?");
  const rawPath = q < 0 ? url : url.slice(0, q);
  const rawQuery = q < 0 ? "" : url.slice(q + 1);

  if (rawPath === "/api/score") return handleScore(req, res);

  if (req.method !== "GET" && req.method !== "HEAD") {
    return sendBody(req, res, 405, TEXT_TYPE, "Method not allowed\n", { Allow: "GET, HEAD", Connection: "close" });
  }

  if (rawPath === "/") return sendDocument(req, res, await shell.get(snapshot().v));

  if (rawPath === "/health") {
    const snap = snapshot();
    return sendJson(req, res, 200, { ok: true, ssr: shell.ssr, data: snap.source, v: snap.v || null, engine: engineHealth() });
  }

  if (rawPath === "/api/top") return handleTop(req, res, rawQuery);

  if (rawPath === "/api/position") return handlePosition(req, res, rawQuery);

  if (rawPath.startsWith("/data/")) return serveData(req, res, rawPath.slice(6), rawQuery);

  if (rawPath.startsWith("/api/")) return sendError(req, res, 404, "not_found");

  if (serveStatic(req, res, client, rawPath)) return;

  if (rawPath === "/index.html" || !path.posix.extname(rawPath)) {
    res.writeHead(302, { Location: "/", "Cache-Control": "no-cache", "Content-Length": 0 });
    res.end();
    return;
  }

  sendBody(req, res, 404, TEXT_TYPE, "Not found\n");
}

const server = http.createServer((req, res) => {
  handle(req, res).catch(() => {
    if (!res.headersSent) sendBody(req, res, 500, TEXT_TYPE, "Internal error\n");
    else res.destroy();
  });
});

server.keepAliveTimeout = 65_000;
server.headersTimeout = 20_000;
server.requestTimeout = 30_000;

server.listen(PORT, HOST, () => console.log(`justhowcooked listening on http://${HOST}:${PORT}`));

function shutdown(): void {
  if (closing) return;
  closing = true;
  const finish = (): void => {
    closeEngine();
    process.exit(0);
  };
  server.close(finish);
  server.closeIdleConnections();
  setTimeout(finish, 5_000).unref();
}

process.on("SIGTERM", shutdown);
process.on("SIGINT", shutdown);
