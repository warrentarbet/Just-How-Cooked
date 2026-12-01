import { FAMILIES, LEVELS } from "../schema";
import { TableWriter } from "../store";
import type { OccContext } from "./build-occ";
import { Stage, num } from "./stage";

const NONE = 0xffff;
const TOP = 5;

function distributions(stage: Stage, name: string, keyColumn: string, ctx: OccContext): { keys: string[]; nEff: Float32Array; soc: Uint16Array; p: Float32Array; unknown: number } {
  const keys: string[] = [];
  const n: number[] = [];
  const socs: number[] = [];
  const ps: number[] = [];
  let unknown = 0;
  stage.scan("ent", name, (r, at) => {
    keys.push(r[at(keyColumn)]);
    n.push(num(r[at("n_eff")]));
    for (let k = 1; k <= TOP; k++) {
      const code = r[at(`soc${k}`)];
      const row = code ? ctx.rowOf.get(code) : undefined;
      if (code && row === undefined) unknown++;
      socs.push(row === undefined ? NONE : row);
      ps.push(row === undefined ? 0 : num(r[at(`p${k}`)]) || 0);
    }
  });
  return { keys, nEff: Float32Array.from(n), soc: Uint16Array.from(socs), p: Float32Array.from(ps), unknown };
}

export function buildTitles(stage: Stage, ctx: OccContext): { tables: TableWriter[]; summary: Record<string, unknown> } {
  const norms: string[] = [];
  const display: string[] = [];
  const soc: number[] = [];
  const level: number[] = [];
  const explicit: number[] = [];
  const family: number[] = [];
  const confidence: number[] = [];
  const minorP: number[] = [];
  const fit: number[] = [];
  const isTitle: number[] = [];
  const weightCol: number[] = [];
  const method: string[] = [];
  let unmapped = 0;
  stage.scan("ent", "titles/role_map", (r, at) => {
    const row = ctx.rowOf.get(r[at("soc")]);
    const lv = (LEVELS as readonly string[]).indexOf(r[at("seniority")]);
    if (row === undefined || lv < 0) {
      unmapped++;
      return;
    }
    norms.push(r[at("norm")]);
    display.push(r[at("title")]);
    soc.push(row);
    level.push(lv);
    explicit.push(r[at("seniority_explicit")] === "1" ? 1 : 0);
    family.push(Math.max(0, (FAMILIES as readonly string[]).indexOf(r[at("family")])));
    confidence.push(num(r[at("confidence")]) || 0);
    const mp = num(r[at("minor_p")]);
    minorP.push(mp === mp ? mp : 1);
    fit.push(r[at("family_fit")] === "1" ? 1 : 0);
    isTitle.push(r[at("kind")] === "title" ? 1 : 0);
    weightCol.push(num(r[at("weight")]) || 0);
    method.push(r[at("method")]);
  });
  if (unmapped) stage.fail("ent/titles/role_map", `${unmapped} rows without a known occupation or level`);
  const n = norms.length;
  const order = Array.from({ length: n }, (_, i) => i).sort((a, b) => isTitle[b] - isTitle[a] || weightCol[b] - weightCol[a] || a - b);
  const pick = <T>(list: T[]): T[] => order.map((i) => list[i]);
  const roles = new TableWriter("roles", { rows: n, meta: { titles: isTitle.reduce((a, b) => a + b, 0) } });
  const sortedNorms = pick(norms);
  const dup = roles.index("byNorm", n, (i, k) => k.add(sortedNorms[i]), { duplicates: "first" });
  roles.strings("title", pick(display)).strings("method", pick(method));
  roles.col("soc", Uint16Array.from(pick(soc))).col("level", Uint8Array.from(pick(level))).col("explicit", Uint8Array.from(pick(explicit))).col("family", Uint8Array.from(pick(family)));
  roles.col("confidence", Float32Array.from(pick(confidence))).col("minorP", Float32Array.from(pick(minorP))).col("familyFit", Uint8Array.from(pick(fit))).col("isTitle", Uint8Array.from(pick(isTitle))).col("weight", Uint8Array.from(pick(weightCol)));

  const exact = distributions(stage, "titles/resolver_exact", "core", ctx);
  const exactTable = new TableWriter("exact", { rows: exact.keys.length });
  exactTable.index("byCore", exact.keys.length, (i, k) => k.add(exact.keys[i]), { label: (i) => exact.keys[i] });
  exactTable.col("nEff", exact.nEff).col("soc", exact.soc).col("p", exact.p);

  const grams = distributions(stage, "titles/resolver_grams", "gram", ctx);
  const gramTable = new TableWriter("grams", { rows: grams.keys.length });
  gramTable.index("byGram", grams.keys.length, (i, k) => k.add(grams.keys[i]), { label: (i) => grams.keys[i] });
  gramTable.col("nEff", grams.nEff).col("soc", grams.soc).col("p", grams.p);
  if (exact.unknown || grams.unknown) stage.warn("ent/titles", `${exact.unknown + grams.unknown} distribution entries name an occupation outside SOC 2018`);

  const spec = stage.json<Record<string, unknown>>("ent", "titles/resolver_spec");
  const rules = stage.json<Record<string, unknown>>("ent", "titles/seniority_rules");
  const prior = new Float32Array(ctx.detailed);
  const rawPrior = (spec.prior ?? {}) as Record<string, number>;
  let priorSeen = 0;
  for (const [code, value] of Object.entries(rawPrior)) {
    const row = ctx.rowOf.get(code);
    if (row === undefined || row >= ctx.detailed) continue;
    prior[row] = value;
    priorSeen++;
  }
  const slim: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(spec)) if (k !== "prior" && k !== "soc_titles" && k !== "about" && k !== "calibration_meaning") slim[k] = v;
  const specTable = new TableWriter("titlespec", { rows: ctx.detailed });
  specTable.col("prior", prior).raw("spec", new TextEncoder().encode(JSON.stringify(slim))).raw("rules", new TextEncoder().encode(JSON.stringify(rules)));

  return {
    tables: [roles, exactTable, gramTable, specTable],
    summary: { roleNames: n, roleNamesShared: dup.duplicates, coreTitles: exact.keys.length, grams: grams.keys.length, priorCodes: priorSeen },
  };
}
