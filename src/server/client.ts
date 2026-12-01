import fs from "node:fs";
import path from "node:path";
import { pack, sendPacked, typeOf, type Packed, type Req, type Res } from "./http";

export type Chunk = { file: string; src?: string; isEntry?: boolean; css?: string[]; imports?: string[] };
export type ViteManifest = Record<string, Chunk>;

export type Client = {
  template: string;
  manifest: ViteManifest;
  files: ReadonlyMap<string, Packed>;
};

const MAX_FILE = 16 * 1024 * 1024;
const IMMUTABLE = "public, max-age=31536000, immutable";
const HOURLY = "public, max-age=3600";

async function walk(dir: string, base: string, out: [string, string][]): Promise<void> {
  const ents = await fs.promises.readdir(dir, { withFileTypes: true });
  for (const e of ents) {
    if (e.name.startsWith(".")) continue;
    const full = path.join(dir, e.name);
    const rel = `${base}/${e.name}`;
    if (e.isDirectory()) await walk(full, rel, out);
    else if (e.isFile()) out.push([rel, full]);
  }
}

export async function loadClient(dir: string): Promise<Client> {
  const template = await fs.promises.readFile(path.join(dir, "index.html"), "utf8");
  let manifest: ViteManifest = {};
  try {
    manifest = JSON.parse(await fs.promises.readFile(path.join(dir, ".vite/manifest.json"), "utf8")) as ViteManifest;
  } catch {
    manifest = {};
  }
  const list: [string, string][] = [];
  await walk(dir, "", list);
  const files = new Map<string, Packed>();
  await Promise.all(
    list.map(async ([url, file]) => {
      if (url === "/index.html") return;
      const st = await fs.promises.stat(file);
      if (st.size > MAX_FILE) return;
      files.set(url, await pack(await fs.promises.readFile(file), typeOf(file)));
    }),
  );
  return { template, manifest, files };
}

export function serveStatic(req: Req, res: Res, client: Client, rawPath: string): boolean {
  let p: string;
  try {
    p = decodeURIComponent(rawPath);
  } catch {
    return false;
  }
  const hit = client.files.get(p);
  if (!hit) return false;
  sendPacked(req, res, hit, p.startsWith("/assets/") ? IMMUTABLE : HOURLY);
  return true;
}
