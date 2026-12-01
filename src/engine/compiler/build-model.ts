import { PREMIUM } from "../model";
import { EXPOSURE_FLOOR, LEVELS, OUTLOOK_CAP, SPAN_HOURS, TIERS, WINDOW_DAYS } from "../schema";
import { TableWriter } from "../store";
import type { OccContext } from "./build-occ";
import { Stage, dateNumber, num } from "./stage";

type Param = { name: string; value: unknown; kind?: string; source?: string; source_date?: string };

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

export function sayDate(raw: string): string {
  const s = String(raw ?? "").trim();
  let m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s);
  if (m) return `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[1]}`;
  m = /^(\d{4})-(\d{2})$/.exec(s);
  if (m) return `${MONTHS[Number(m[2]) - 1]} ${m[1]}`;
  m = /^(\d{4})Q(\d)$/.exec(s);
  if (m) return `Q${m[2]} ${m[1]}`;
  const cut = s.search(/[;(]/);
  return (cut > 0 ? s.slice(0, cut) : s).trim();
}

export const SOURCES: Record<string, [string, string, string]> = {
  oews: ["BLS Occupational Employment and Wage Statistics", "occ", "oews_national"],
  oflc: ["DOL prevailing wage levels", "occ", "oflc_wage_levels"],
  onet: ["O*NET 31.0", "occ", "onet_tasks"],
  ratings: ["Eloundou et al., GPTs are GPTs task ratings", "occ", "x_eloundou_task"],
  timeshare: ["Anthropic, What work can robots do", "occ", "aei_robot_task"],
  consensus: ["Seven published exposure measures, reconciled", "occ", "exposure_occ"],
  imf: ["IMF complementarity method on O*NET 31.0", "occ", "complementarity"],
  projections: ["BLS Employment Projections 2025-35", "occ", "ep_occupations"],
  metr: ["METR time horizons", "occ", "metr_horizons"],
  prices: ["OpenRouter list prices", "occ", "model_prices"],
  tokens: ["METR agent runs", "occ", "metr_token_bins"],
  benchmarks: ["Epoch AI benchmarking hub", "occ", "epoch_benchmarks"],
  usage: ["Anthropic Economic Index", "occ", "aei_occ"],
  observed: ["Anthropic, Labor market impacts of AI", "occ", "aei_job_exposure"],
  btos: ["Census Business Trends and Outlook Survey", "ent", "market/btos_ai_latest"],
  warn: ["State WARN notices", "ent", "companies/warn_summary"],
  edgar: ["SEC EDGAR filings", "ent", "companies/edgar_fulltext"],
  lca: ["DOL labor condition applications", "ent", "companies/lca_pay"],
  boards: ["Public job boards", "ent", "companies/ats_summary"],
  listings: ["Community new-graduate and internship lists", "ent", "companies/entry_listings_summary"],
  laus: ["BLS Local Area Unemployment Statistics", "ent", "place/laus_state_monthly"],
  indeed: ["Indeed Hiring Lab postings tracker", "ent", "market/indeed_sector_latest"],
  acs: ["Census American Community Survey microdata", "occ", "acs_major_occ"],
  nyfed: ["New York Fed, Labor Market for Recent College Graduates", "occ", "nyfed_majors"],
  scorecard: ["College Scorecard", "occ", "scorecard_fos"],
  cps: ["BLS Current Population Survey", "occ", "cps_young_trend"],
  ors: ["BLS Occupational Requirements Survey", "occ", "ors_key"],
  premium: ["The site's own view", "occ", "human_premium"],
  licensing: ["BLS Current Population Survey, licensing", "occ", "cps_licensing"],
  supply: ["NCES IPEDS completions and BLS projected openings", "occ", "soc_grad_supply"],
  filings: ["DOL labor condition applications by title level", "ent", "titles/seniority_evidence"],
};

export function buildModel(stage: Stage, ctx: OccContext, asOf: string, nationalAiUse: number): { table: TableWriter; summary: Record<string, unknown> } {
  const params = stage.json<{ params: Param[] }>("occ", "params").params;
  const get = (name: string): Param => {
    const p = params.find((x) => x.name === name);
    if (!p) throw new Error(`params.json has no ${name}`);
    return p;
  };
  const measured = get("horizon_frontier_measured").value as { model: string; released: string; p50_minutes: number; p80_minutes: number };
  const doubling = Number(get("horizon_doubling_days").value);
  const published = ((get("horizon_doubling_days") as Param & { detail?: { published?: Record<string, Record<string, { ci_low?: number; ci_high?: number; point_estimate?: number }>> } }).detail?.published ?? {})["1.1"]?.from_2023_on;
  const doublingLow = published && published.point_estimate === doubling ? Number(published.ci_low) : NaN;
  const doublingHigh = published && published.point_estimate === doubling ? Number(published.ci_high) : NaN;
  const slope = Number(get("horizon_success_slope").value);
  const tokensPerHour = Number(get("tokens_per_human_hour").value);
  const tokenSpread = Number(get("tokens_resid_sd_log10").value);
  const outputShare = Number(get("agent_output_token_share").value);
  const tierParams = get("tiers").value as Record<string, { model_id: string; lag_days: number; input_per_mtok: number; output_per_mtok: number; blended_per_mtok: number }>;
  const tierNames = new Map<string, string>();
  stage.scan("occ", "model_tiers", (r, at) => {
    tierNames.set(r[at("tier")], r[at("name")].replace(/^[^:]+:\s*/, ""));
  });
  const tiers = TIERS.map((t) => {
    const p = tierParams[t];
    if (!p) throw new Error(`params.json has no tier ${t}`);
    return { tier: t, model: p.model_id, name: tierNames.get(t) ?? p.model_id, lagDays: p.lag_days, input: p.input_per_mtok, output: p.output_per_mtok, blended: p.blended_per_mtok, costPerHour: (tokensPerHour * p.blended_per_mtok) / 1e6 };
  });
  const horizonHours = measured.p50_minutes / 60;
  const checks: [boolean, string][] = [
    [horizonHours > 0.5 && horizonHours < 100000, `horizon ${horizonHours} h`],
    [doubling > 30 && doubling < 1000, `doubling time ${doubling} d`],
    [!(doublingLow === doublingLow) || (doublingLow > 30 && doublingLow <= doubling && doublingHigh >= doubling && doublingHigh < 1000), `doubling time interval ${doublingLow} to ${doublingHigh} d`],
    [slope < -0.1 && slope > -3, `success slope ${slope}`],
    [tokensPerHour > 1e3 && tokensPerHour < 1e9, `tokens per hour ${tokensPerHour}`],
    [tokenSpread > 0.05 && tokenSpread < 3, `token spread ${tokenSpread}`],
    [tiers.every((t) => t.blended > 0 && t.blended < 1000), "tier prices"],
    [tiers[0].blended >= tiers[1].blended && tiers[1].blended >= tiers[2].blended, "tier price order"],
  ];
  for (const [ok, what] of checks) if (!ok) stage.fail("occ/params", `${what} is out of range`);

  const frontier: Record<string, { value: number; model: string; date: string; prior: number; priorDate: string }> = {};
  const want = new Set(["Remote Labor Index", "GDPval", "APEX-Agents", "OSWorld 2", "SWE-bench Verified", "Epoch Capabilities Index"]);
  const series = new Map<string, { date: string; value: number; model: string }[]>();
  stage.scan("occ", "capability_frontier", (r, at) => {
    const s = r[at("series")];
    if (!want.has(s)) return;
    const list = series.get(s) ?? [];
    list.push({ date: r[at("date")], value: num(r[at("value")]), model: r[at("model")] });
    series.set(s, list);
  });
  for (const [s, list] of series) {
    list.sort((a, b) => (a.date < b.date ? -1 : 1));
    const last = list[list.length - 1];
    const before = list.length > 1 ? list[list.length - 2] : last;
    frontier[s] = { value: last.value, model: last.model, date: last.date, prior: before.value, priorDate: before.date };
  }

  const horizons: { model: string; date: string; hours: number }[] = [];
  stage.scan("occ", "metr_horizons", (r, at) => {
    if (r[at("is_sota")] !== "1" || r[at("version")] !== "1.1") return;
    horizons.push({ model: r[at("model")], date: r[at("release_date")], hours: num(r[at("p50_minutes")]) / 60 });
  });
  horizons.sort((a, b) => (a.date < b.date ? -1 : 1));

  const priceThen: { model: string; date: string; blended: number } | null = (() => {
    const cut = dateNumber(asOf) - 10000;
    let best: { key: string; eci: number; date: string; name: string } | null = null;
    stage.scan("occ", "epoch_eci", (r, at) => {
      const d = dateNumber(r[at("date")]);
      const eci = num(r[at("eci")]);
      if (!d || d > cut || !(eci === eci)) return;
      if (!best || eci > best.eci) best = { key: r[at("key")], eci, date: r[at("date")], name: r[at("model")] };
    });
    const top = best as { key: string; eci: number; date: string; name: string } | null;
    if (!top) return null;
    let hit: { snapshot: number; input: number; output: number } | null = null;
    stage.scan("occ", "model_price_history", (r, at) => {
      if (r[at("key")] !== top.key) return;
      const snap = dateNumber(r[at("snapshot")]);
      const input = num(r[at("input_per_mtok")]);
      const output = num(r[at("output_per_mtok")]);
      if (!(input > 0) || !(output > 0) || snap < dateNumber(top.date)) return;
      if (!hit || snap < hit.snapshot) hit = { snapshot: snap, input, output };
    });
    const found = hit as { snapshot: number; input: number; output: number } | null;
    return found ? { model: top.name, date: top.date, blended: (1 - outputShare) * found.input + outputShare * found.output } : null;
  })();

  const sources: Record<string, { name: string; date: string }> = {};
  for (const [id, [name, st, table]] of Object.entries(SOURCES)) sources[id] = { name, date: sayDate(stage.date(st, table)) };
  sources.metr.date = sayDate(String(get("horizon_frontier_measured").source_date ?? stage.date("occ", "metr_horizons")));

  const meta = {
    asOf,
    horizon: { hours: horizonHours, p80Hours: measured.p80_minutes / 60, measured: measured.released, model: measured.model, doublingDays: doubling, ...(doublingLow === doublingLow && doublingHigh === doublingHigh ? { doublingLow, doublingHigh } : {}), slope, exponent: -slope / Math.LN2 },
    tokens: { perHour: tokensPerHour, spreadLog10: tokenSpread, outputShare },
    tiers,
    levelMix: ctx.levelMix,
    assumptions: { windowDays: WINDOW_DAYS, exposureFloor: EXPOSURE_FLOOR, outlookCap: OUTLOOK_CAP, spanHours: SPAN_HOURS, levels: LEVELS, premium: PREMIUM },
    nationalAiUse,
    frontier,
    horizons: horizons.slice(-8),
    priceThen,
    sources,
  };
  const table = new TableWriter("model", { rows: tiers.length, meta });
  table.col("blended", Float64Array.from(tiers.map((t) => t.blended))).col("lagDays", Float64Array.from(tiers.map((t) => t.lagDays)));
  return { table, summary: { asOf, horizonHours: Number(horizonHours.toFixed(2)), horizonMeasured: measured.released, doublingDays: doubling, tiers: tiers.map((t) => `${t.tier} ${t.name} $${t.blended.toFixed(4)}/Mtok`), remoteLaborIndex: frontier["Remote Labor Index"]?.value ?? null, priceAYearAgo: priceThen } };
}
