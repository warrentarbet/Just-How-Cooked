import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";
import { FORMAT_VERSION, MANIFEST, Table, TableWriter, currentId, openRef, pruneRefs, publishRef, type RefManifest, type RefTableEntry } from "../store";
import { buildCompanies, buildDegrees, buildIndustry, buildPlaces } from "./build-entities";
import { buildModel } from "./build-model";
import { buildOcc } from "./build-occ";
import { buildTitles } from "./build-titles";
import { Stage } from "./stage";

export type CompileOptions = { root: string; stage?: string; out?: string; asOf?: string; publish?: boolean; quiet?: boolean; keep?: number };
export type CompileResult = { id: string; dir: string; published: boolean; unchanged: boolean; bytes: number; tables: RefTableEntry[]; summary: Record<string, unknown>; problems: { level: string; table: string; message: string }[]; ms: number };

const today = (): string => new Date().toISOString().slice(0, 10);

export function compile(opts: CompileOptions): CompileResult {
  const t0 = performance.now();
  const stageRoot = opts.stage ?? path.join(opts.root, "data/engine/stage");
  const out = opts.out ?? path.join(opts.root, "data/engine/store");
  const asOf = opts.asOf ?? process.env.JHC_AS_OF ?? today();
  if (!/^\d{4}-\d{2}-\d{2}$/.test(asOf)) throw new Error(`as-of date ${asOf} is not YYYY-MM-DD`);
  const created = Date.parse(`${asOf}T00:00:00Z`);
  const stage = new Stage(stageRoot);
  const summary: Record<string, unknown> = {};
  const writers: TableWriter[] = [];

  const occ = buildOcc(stage);
  writers.push(occ.occ, occ.wage);
  summary.occupations = occ.summary;
  const titles = buildTitles(stage, occ.ctx);
  writers.push(...titles.tables);
  summary.titles = titles.summary;
  const industry = buildIndustry(stage);
  writers.push(industry.table);
  summary.industry = industry.summary;
  const companies = buildCompanies(stage, occ.ctx, industry, asOf);
  writers.push(...companies.tables);
  summary.companies = companies.summary;
  const places = buildPlaces(stage, occ.ctx);
  writers.push(...places.tables);
  summary.places = places.summary;
  const degrees = buildDegrees(stage, occ.ctx, opts.root);
  writers.push(...degrees.tables);
  summary.degrees = degrees.summary;
  const model = buildModel(stage, occ.ctx, asOf, industry.national);
  writers.push(model.table);
  summary.model = model.summary;

  const errors = stage.problems.filter((p) => p.level === "error");
  const encoded = writers.map((w) => {
    w.created = created;
    const bytes = w.encode();
    const t = new Table(bytes, { verify: true });
    return { name: w.name, file: `${w.name}.tape`, bytes, entry: { name: w.name, file: `${w.name}.tape`, rows: t.rows, bytes: t.bytes, crc: t.crc, schema: t.schema } as RefTableEntry };
  });
  const digest = zlib.crc32(Buffer.from(encoded.map((e) => `${e.name}:${e.entry.crc}:${e.entry.bytes}`).join("|")));
  const id = `ref-${asOf.replace(/-/g, "")}-${digest.toString(16).padStart(8, "0")}`;
  const total = encoded.reduce((n, e) => n + e.bytes.length, 0);
  const dir = path.join(out, id);
  const result: CompileResult = { id, dir, published: false, unchanged: false, bytes: total, tables: encoded.map((e) => e.entry), summary, problems: stage.problems, ms: 0 };
  if (errors.length) {
    result.ms = performance.now() - t0;
    return result;
  }
  const inputs: Record<string, { rows: number; bytes: number; date: string }> = {};
  for (const [name, v] of stage.read) {
    const [st, ...rest] = name.split("/");
    inputs[name] = { ...v, date: stage.date(st, rest.join("/")) };
  }
  const manifest: RefManifest = { id, created: new Date(created).toISOString(), asOf, format: FORMAT_VERSION, tables: result.tables, bytes: total, stage: { occ: stage.manifests.occ.generated_at ?? "", ent: stage.manifests.ent.generated_at ?? "" }, inputs, summary, warnings: stage.problems.map((p) => `${p.table}: ${p.message}`) };
  if (fs.existsSync(path.join(dir, MANIFEST))) {
    try {
      openRef(out, id, { verify: true });
      result.unchanged = true;
    } catch {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  }
  if (!result.unchanged) {
    const tmp = path.join(out, `${id}.tmp-${process.pid}`);
    fs.rmSync(tmp, { recursive: true, force: true });
    fs.mkdirSync(tmp, { recursive: true });
    for (const e of encoded) {
      const fd = fs.openSync(path.join(tmp, e.file), "w", 0o644);
      fs.writeSync(fd, e.bytes);
      fs.fsyncSync(fd);
      fs.closeSync(fd);
    }
    fs.writeFileSync(path.join(tmp, MANIFEST), `${JSON.stringify(manifest, null, 1)}\n`);
    fs.renameSync(tmp, dir);
    openRef(out, id, { verify: true });
  }
  if (opts.publish !== false) {
    if (currentId(out) !== id) publishRef(out, id);
    result.published = true;
    pruneRefs(out, opts.keep ?? 3);
  }
  result.ms = performance.now() - t0;
  return result;
}

export function report(r: CompileResult): string {
  const lines: string[] = [];
  const mb = (n: number): string => `${(n / 1048576).toFixed(2)} MB`;
  lines.push(`${r.id}: ${r.tables.length} tables, ${mb(r.bytes)}, ${Math.round(r.ms)} ms${r.unchanged ? " (identical to the set on disk)" : ""}${r.published ? ", published" : ", not published"}`);
  for (const t of r.tables) lines.push(`  ${t.name.padEnd(16)} ${String(t.rows).padStart(8)} rows ${mb(t.bytes).padStart(10)}  crc ${t.crc.toString(16).padStart(8, "0")}`);
  for (const [k, v] of Object.entries(r.summary)) lines.push(`  ${k}: ${JSON.stringify(v)}`);
  for (const p of r.problems) lines.push(`  ${p.level}: ${p.table}: ${p.message}`);
  return lines.join("\n");
}
