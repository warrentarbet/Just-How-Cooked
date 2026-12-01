import { createComponent, generateHydrationScript, renderToString } from "solid-js/web";
import App from "../App";
import { copy } from "../lib/copy";
import type { Client, ViteManifest } from "./client";
import { HTML_TYPE, pack, sendPacked, type Packed, type Req, type Res } from "./http";
import { escapeAttr } from "./text";

export const SITE = "https://justhowcooked.com";
const THEME = "#000000";
const FONT = "/fonts/host-grotesk-latin.woff2";
const CARD = "/og.png";
const APP_DIV = /<div id="app">\s*<\/div>/;
const SHEET = /<link rel="stylesheet"[^>]*\shref="(\/assets\/[^"]+\.css)"[^>]*>/g;
const INLINE_MAX = 64 * 1024;

type Rendered = { html: string; hydration: string } | null;

export type Doc = { ssr: boolean; v: string; packed: Packed };

function render(): Rendered {
  try {
    const html = renderToString(() => createComponent(App, {}));
    const hydration = generateHydrationScript().replace("<!--xs-->", "");
    return { html, hydration };
  } catch {
    return null;
  }
}

function entryAssets(manifest: ViteManifest): { js: string | null; css: string[] } {
  const entry = manifest["index.html"] ?? Object.values(manifest).find((c) => c.isEntry);
  if (!entry) return { js: null, css: [] };
  const css: string[] = [];
  const seen = new Set<string>();
  const walk = (key: string) => {
    if (seen.has(key)) return;
    seen.add(key);
    const c = manifest[key];
    if (!c) return;
    for (const i of c.imports ?? []) walk(i);
    for (const f of c.css ?? []) if (!css.includes(f)) css.push(f);
  };
  for (const i of entry.imports ?? []) walk(i);
  for (const f of entry.css ?? []) if (!css.includes(f)) css.push(f);
  return { js: entry.file, css };
}

function headTags(template: string, client: Client, v: string, hydration: string | null): string {
  const name = copy.brand.name;
  const tagline = copy.brand.tagline;
  const has = (re: RegExp) => re.test(template);
  const out: string[] = [];
  if (!has(/<title[\s>]/i)) out.push(`<title>${escapeAttr(name)}</title>`);
  if (!has(/<meta\s[^>]*name="description"/i)) out.push(`<meta name="description" content="${escapeAttr(tagline)}">`);
  if (!has(/<meta\s[^>]*name="theme-color"/i)) out.push(`<meta name="theme-color" content="${THEME}">`);
  if (!has(/rel="canonical"/i)) out.push(`<link rel="canonical" href="${SITE}/">`);
  out.push(
    `<meta property="og:type" content="website">`,
    `<meta property="og:site_name" content="${escapeAttr(name)}">`,
    `<meta property="og:title" content="${escapeAttr(name)}">`,
    `<meta property="og:description" content="${escapeAttr(tagline)}">`,
    `<meta property="og:url" content="${SITE}/">`,
    `<meta property="og:locale" content="en_US">`,
    `<meta name="twitter:card" content="${client.files.has(CARD) ? "summary_large_image" : "summary"}">`,
    `<meta name="twitter:title" content="${escapeAttr(name)}">`,
    `<meta name="twitter:description" content="${escapeAttr(tagline)}">`,
  );
  if (client.files.has(CARD)) {
    out.push(
      `<meta property="og:image" content="${SITE}${CARD}">`,
      `<meta property="og:image:type" content="image/png">`,
      `<meta property="og:image:width" content="1200">`,
      `<meta property="og:image:height" content="630">`,
      `<meta property="og:image:alt" content="${escapeAttr(name)}">`,
      `<meta name="twitter:image" content="${SITE}${CARD}">`,
      `<meta name="twitter:image:alt" content="${escapeAttr(name)}">`,
    );
  }
  if (client.files.has(FONT) && !template.includes(FONT)) out.push(`<link rel="preload" href="${FONT}" as="font" type="font/woff2" crossorigin>`);
  const { js, css } = entryAssets(client.manifest);
  for (const f of css) if (!template.includes(`/${f}"`)) out.push(`<link rel="stylesheet" crossorigin href="/${escapeAttr(f)}">`);
  if (js && !template.includes(`/${js}"`)) out.push(`<script type="module" crossorigin src="/${escapeAttr(js)}"></script>`);
  if (v) out.push(`<meta name="jhc-data" content="${escapeAttr(v)}">`);
  if (hydration) out.push(hydration);
  return out.join("");
}

export function createDocument(client: Client): { get(v: string): Promise<Doc>; ssr: boolean } {
  const template = client.template;
  if (!template.includes("</head>") || !APP_DIV.test(template)) throw new Error("dist/client/index.html has no </head> or empty #app");
  const rendered = render();
  const docs = new Map<string, Promise<Doc>>();
  const build = async (v: string): Promise<Doc> => {
    const head = headTags(template, client, v, rendered && rendered.hydration);
    const html = template
      .replace(SHEET, (tag, href: string) => {
        const file = client.files.get(href);
        const css = file ? file.body.toString("utf8") : "";
        return css && css.length <= INLINE_MAX && !/<\/style/i.test(css) ? `<style>${css}</style>` : tag;
      })
      .replace("</head>", () => `${head}</head>`)
      .replace(APP_DIV, () => `<div id="app">${rendered ? rendered.html : ""}</div>`);
    return { ssr: !!rendered, v, packed: await pack(Buffer.from(html), HTML_TYPE) };
  };
  return {
    ssr: !!rendered,
    get(v: string): Promise<Doc> {
      let hit = docs.get(v);
      if (!hit) {
        hit = build(v);
        docs.clear();
        docs.set(v, hit);
      }
      return hit;
    },
  };
}

export function sendDocument(req: Req, res: Res, doc: Doc): void {
  sendPacked(req, res, doc.packed, "no-cache");
}
