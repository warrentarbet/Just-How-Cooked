import { BOOK_GROUNDS, GRADE_NONE, SEAT_GROUNDS, advisoryIndex, bookPremium, carePremium, heldPremium, importanceIndex } from "../model";
import { FILL_ALL, FILL_BROAD, FILL_MAJOR, FILL_MINOR, FILL_OWN, KIND_ALL, KIND_MAJOR, KIND_MINOR, LEVELS, STATES, stateIndex } from "../schema";
import { TableWriter } from "../store";
import { Stage, num } from "./stage";
import { clean, mean, nan, percentileRanks, push, wmean } from "./util";

const GAMMA: Record<string, number> = { E0: 0, E1: 1, E2: 1 };
const MIN_TASK_HOURS = 0.05;
const MAX_TASK_HOURS = 40;
const LEVEL_COUNT = 4;
const MAX_HOURLY = 600;

export type OccContext = {
  socs: string[];
  rowOf: Map<string, number>;
  detailed: number;
  rows: number;
  emp: Float32Array;
  titles: string[];
  kind: Uint8Array;
  minorRow: Uint16Array;
  majorRow: Uint16Array;
  areas: string[];
  areaRow: Map<string, number>;
  levelMix: number[][];
};

type Scored = {
  x: Float32Array;
  dig: Float32Array;
  ltask: Float32Array;
  cover: Float32Array;
  topTask: string[];
  topShare: Float32Array;
  topGamma: Float32Array;
  safeTask: string[];
  safeShare: Float32Array;
  tasks: Uint16Array;
};

function taskAggregates(stage: Stage, rowOf: Map<string, number>, n: number): Scored {
  const labels = new Map<string, [number, number]>();
  stage.scan("occ", "x_eloundou_task", (r, at) => {
    const h = GAMMA[r[at("human_label")]];
    const g = GAMMA[r[at("gpt4_label")]];
    labels.set(r[at("task_id")], [h === undefined ? NaN : h, g === undefined ? NaN : g]);
  });
  const text = new Map<string, string>();
  stage.scan("occ", "onet_tasks", (r, at) => {
    text.set(r[at("task_id")], clean(r[at("task")]));
  });
  type T = { id: string; base: boolean; share: number; physical: boolean; hours: number; gamma: number };
  const bySoc = new Map<number, T[]>();
  stage.scan("occ", "cost_test_task", (r, at) => {
    const row = rowOf.get(r[at("soc")]);
    if (row === undefined) return;
    const id = r[at("task_id")];
    const physical = r[at("physical")] === "1";
    const l = labels.get(id);
    let gamma = NaN;
    if (physical) gamma = 0;
    else if (l) gamma = l[0] === l[0] && l[1] === l[1] ? (l[0] + l[1]) / 2 : l[0] === l[0] ? l[0] : l[1];
    push(bySoc, row, { id, base: r[at("onet_soc")].endsWith(".00"), share: num(r[at("time_share")]), physical, hours: num(r[at("hours_per_occurrence")]), gamma });
  });
  const out: Scored = { x: nan(n), dig: nan(n), ltask: nan(n), cover: nan(n), topTask: new Array<string>(n).fill(""), topShare: nan(n), topGamma: nan(n), safeTask: new Array<string>(n).fill(""), safeShare: nan(n), tasks: new Uint16Array(n) };
  for (const [row, all] of bySoc) {
    const base = all.filter((t) => t.base);
    const use = base.length ? base : all;
    let total = 0;
    for (const t of use) total += t.share === t.share && t.share > 0 ? t.share : 0;
    const weight = (t: T): number => (total > 0 ? (t.share === t.share && t.share > 0 ? t.share / total : 0) : 1 / use.length);
    let rated = 0;
    let exposed = 0;
    let digital = 0;
    let logSum = 0;
    let logWeight = 0;
    let logSumAny = 0;
    let logWeightAny = 0;
    let top: T | null = null;
    let topW = 0;
    let safe: T | null = null;
    let safeW = 0;
    for (const t of use) {
      const w = weight(t);
      if (!t.physical) digital += w;
      if (t.gamma === t.gamma) {
        rated += w;
        exposed += w * t.gamma;
        if (t.gamma >= 0.5 && w > topW && text.has(t.id)) {
          top = t;
          topW = w;
        }
        if (t.gamma === 0 && w > safeW && text.has(t.id)) {
          safe = t;
          safeW = w;
        }
      }
      if (!t.physical && t.hours > 0) {
        const h = Math.min(MAX_TASK_HOURS, Math.max(MIN_TASK_HOURS, t.hours));
        logSumAny += w * Math.log(h);
        logWeightAny += w;
        if (t.gamma > 0) {
          logSum += w * Math.log(h);
          logWeight += w;
        }
      }
    }
    out.tasks[row] = use.length;
    out.dig[row] = digital;
    out.cover[row] = rated;
    if (rated > 0) out.x[row] = exposed / rated;
    if (logWeight > 0) out.ltask[row] = Math.exp(logSum / logWeight);
    else if (logWeightAny > 0) out.ltask[row] = Math.exp(logSumAny / logWeightAny);
    if (top) {
      out.topTask[row] = text.get(top.id) ?? "";
      out.topShare[row] = topW;
      out.topGamma[row] = top.gamma;
    }
    if (safe) {
      out.safeTask[row] = text.get(safe.id) ?? "";
      out.safeShare[row] = safeW;
    }
  }
  return out;
}

export function levelMix(stage: Stage): number[][] {
  const rows = new Map<string, { n: number; pct: number[] }>();
  stage.scan("ent", "titles/seniority_evidence", (r, at) => {
    rows.set(r[at("level")], { n: num(r[at("lca_with_wage_level")]), pct: [1, 2, 3, 4].map((k) => num(r[at(`wage_level_${k}_pct`)])) });
  });
  return LEVELS.map((level) => {
    const parts = level === "mid" ? [rows.get("mid"), rows.get("unmarked")] : [rows.get(level)];
    const mix = [0, 0, 0, 0];
    let total = 0;
    for (const p of parts) {
      if (!p || !(p.n > 0)) continue;
      for (let k = 0; k < 4; k++) mix[k] += p.n * p.pct[k];
      total += p.n;
    }
    if (!(total > 0)) throw new Error(`no wage level evidence for ${level}`);
    const sum = mix.reduce((a, b) => a + b, 0);
    return mix.map((v) => v / sum);
  });
}

export function buildOcc(stage: Stage): { occ: TableWriter; wage: TableWriter; ctx: OccContext; summary: Record<string, unknown> } {
  const spine = stage.sheet("occ", "occupations");
  const order = spine.rows.slice().sort((a, b) => (a[spine.at("soc")] < b[spine.at("soc")] ? -1 : 1));
  const detailed = order.length;
  const hierarchy = stage.sheet("occ", "soc");
  const minors = hierarchy.rows.filter((r) => r[hierarchy.at("level")] === "minor").sort((a, b) => (a[0] < b[0] ? -1 : 1));
  const majors = hierarchy.rows.filter((r) => r[hierarchy.at("level")] === "major").sort((a, b) => (a[0] < b[0] ? -1 : 1));
  const n = detailed + minors.length + majors.length + 1;
  const socs: string[] = [];
  const titles: string[] = [];
  const kind = new Uint8Array(n);
  const rowOf = new Map<string, number>();
  order.forEach((r, i) => {
    socs.push(r[spine.at("soc")]);
    titles.push(r[spine.at("title")]);
    rowOf.set(socs[i], i);
  });
  minors.forEach((r, k) => {
    const i = detailed + k;
    socs.push(r[hierarchy.at("soc")]);
    titles.push(r[hierarchy.at("title")]);
    kind[i] = KIND_MINOR;
    rowOf.set(socs[i], i);
  });
  majors.forEach((r, k) => {
    const i = detailed + minors.length + k;
    socs.push(r[hierarchy.at("soc")]);
    titles.push(r[hierarchy.at("title")]);
    kind[i] = KIND_MAJOR;
    rowOf.set(socs[i], i);
  });
  const allRow = n - 1;
  socs.push("00-0000");
  titles.push("All Occupations");
  kind[allRow] = KIND_ALL;
  rowOf.set("00-0000", allRow);
  const minorRow = new Uint16Array(n).fill(0xffff);
  const majorRow = new Uint16Array(n).fill(0xffff);
  const broadOf: string[] = new Array<string>(n).fill("");
  const members = new Map<number, number[]>();
  const broadMembers = new Map<string, number[]>();
  order.forEach((r, i) => {
    const mi = rowOf.get(r[spine.at("minor")]);
    const ma = rowOf.get(r[spine.at("major")]);
    if (mi === undefined || ma === undefined) throw new Error(`${socs[i]}: group rows missing`);
    minorRow[i] = mi;
    majorRow[i] = ma;
    broadOf[i] = r[spine.at("broad")];
    push(members, mi, i);
    push(members, ma, i);
    push(members, allRow, i);
    push(broadMembers, broadOf[i], i);
  });
  for (let k = 0; k < minors.length; k++) {
    const i = detailed + k;
    const ma = rowOf.get(`${socs[i].slice(0, 2)}-0000`);
    if (ma !== undefined) majorRow[i] = ma;
  }

  const emp = nan(n);
  const jz = nan(n);
  const oewsCode: string[] = new Array<string>(n).fill("");
  const nemCode: string[] = new Array<string>(n).fill("");
  const censusCode: string[] = new Array<string>(n).fill("");
  order.forEach((r, i) => {
    const share = Math.max(1, num(r[spine.at("oews_members")]) || 1);
    const e = num(r[spine.at("emp_oews")]);
    emp[i] = e === e ? e / share : NaN;
    jz[i] = num(r[spine.at("job_zone")]);
    oewsCode[i] = r[spine.at("oews_code")];
    nemCode[i] = r[spine.at("nem_code")];
    censusCode[i] = r[spine.at("census_code")];
  });
  const weight = new Float32Array(n);
  for (let i = 0; i < detailed; i++) weight[i] = emp[i] > 0 ? emp[i] : 1;

  const tasks = taskAggregates(stage, rowOf, n);

  const cons = nan(n);
  const theory = nan(n);
  const usage = nan(n);
  const dis = nan(n);
  const aeiObs = nan(n);
  const msft = nan(n);
  const beta = nan(n);
  const phys = nan(n);
  const blsRank = new Uint8Array(n);
  const measures = new Uint8Array(n);
  stage.scan("occ", "exposure_occ", (r, at) => {
    const i = rowOf.get(r[at("soc")]);
    if (i === undefined) return;
    cons[i] = num(r[at("consensus")]);
    theory[i] = num(r[at("consensus_theory")]);
    usage[i] = num(r[at("consensus_usage")]);
    dis[i] = num(r[at("disagreement")]);
    aeiObs[i] = num(r[at("aei_observed")]);
    msft[i] = num(r[at("msft_applicability")]);
    beta[i] = num(r[at("eloundou_gpt4_beta")]);
    phys[i] = num(r[at("physical_time_share")]);
    blsRank[i] = num(r[at("bls_rank")]) || 0;
    measures[i] = num(r[at("n_measures")]) || 0;
  });
  const theta = nan(n);
  stage.scan("occ", "complementarity", (r, at) => {
    const i = rowOf.get(r[at("soc")]);
    if (i !== undefined) theta[i] = num(r[at("theta")]);
  });
  let thetaMin = Infinity;
  for (let i = 0; i < detailed; i++) if (theta[i] === theta[i] && theta[i] < thetaMin) thetaMin = theta[i];

  const pocc = nan(n);
  const costF = nan(n);
  const costM = nan(n);
  const costC = nan(n);
  stage.scan("occ", "cost_test_occ", (r, at) => {
    const i = rowOf.get(r[at("soc")]);
    if (i === undefined) return;
    pocc[i] = num(r[at("p_occurrence_frontier")]);
    costF[i] = num(r[at("ai_cost_per_hour_frontier")]);
    costM[i] = num(r[at("ai_cost_per_hour_mid")]);
    costC[i] = num(r[at("ai_cost_per_hour_cheap")]);
  });

  const byNem = new Map<string, string[]>();
  let epAt: ((c: string) => number) | null = null;
  stage.scan("occ", "ep_occupations", (r, at) => {
    epAt = at;
    byNem.set(r[at("nem_code")], r);
  });
  const chg = nan(n);
  const openings = nan(n);
  const eduRank = new Uint8Array(n);
  const entryEdu: string[] = new Array<string>(n).fill("");
  for (let i = 0; i < detailed; i++) {
    const r = byNem.get(nemCode[i]);
    if (!r || !epAt) continue;
    const at = epAt as (c: string) => number;
    chg[i] = num(r[at("change_pct")]);
    openings[i] = num(r[at("openings")]);
    eduRank[i] = num(r[at("entry_education_rank")]) || 0;
    entryEdu[i] = r[at("entry_education")];
  }
  const factor: string[] = new Array<string>(n).fill("");
  const factorRank = new Uint8Array(n);
  const nemRows = new Map<string, number[]>();
  for (let i = 0; i < detailed; i++) push(nemRows, nemCode[i], i);
  stage.scan("occ", "ep_factors", (r, at) => {
    if (r[at("mentions_ai")] !== "1") return;
    const rank = r[at("industry_code")] === "TE1000" ? 2 : 1;
    for (const i of nemRows.get(r[at("nem_code")]) ?? []) {
      if (rank <= factorRank[i]) continue;
      factorRank[i] = rank;
      const text = clean(r[at("factor")]);
      const cut = text.indexOf(" - ");
      factor[i] = cut > 0 && cut < 40 ? text.slice(cut + 3) : text;
    }
  });

  const wageMed = nan(n);
  const pct = [nan(n), nan(n), nan(n), nan(n)];
  const byOews = new Map<string, number[]>();
  for (let i = 0; i < detailed; i++) push(byOews, oewsCode[i], i);
  stage.scan("occ", "oews_national", (r, at) => {
    const rows = byOews.get(r[at("occ_code")]);
    if (!rows) return;
    for (const i of rows) {
      wageMed[i] = num(r[at("h_median")]);
      pct[0][i] = num(r[at("h_p10")]);
      pct[1][i] = num(r[at("h_p25")]);
      pct[2][i] = num(r[at("h_p75")]);
      pct[3][i] = num(r[at("h_p90")]);
    }
  });

  const license = nan(n);
  const telework = nan(n);
  stage.scan("occ", "ors_key", (r, at) => {
    const i = rowOf.get(r[at("soc")]);
    if (i === undefined || i >= detailed) return;
    license[i] = num(r[at("license_required")]);
    telework[i] = num(r[at("telework")]);
  });
  const licenseGroup = new Map<string, number>();
  stage.scan("occ", "cps_licensing", (r, at) => {
    if (r[at("soc_major")]) licenseGroup.set(r[at("soc_major")], num(r[at("pct_license")]));
  });
  const licenseOwn = new Uint8Array(n);
  for (let i = 0; i < detailed; i++) {
    if (license[i] === license[i]) licenseOwn[i] = 1;
    else license[i] = licenseGroup.get(`${socs[i].slice(0, 2)}-0000`) ?? NaN;
  }

  const careImp = nan(n);
  const relImp = nan(n);
  const advImp = nan(n);
  const careIdx = nan(n);
  const advIdx = nan(n);
  const licShare = nan(n);
  const licBasis = new Uint8Array(n);
  const grade = new Int8Array(n).fill(GRADE_NONE);
  const seatCare = nan(n);
  const seatHeld = nan(n);
  const book = nan(n);
  const ground: string[] = new Array<string>(n).fill("");
  const view: string[] = new Array<string>(n).fill("");
  stage.scan("occ", "premium_occ", (r, at) => {
    const i = rowOf.get(r[at("soc")]);
    if (i === undefined || i >= detailed) return;
    careImp[i] = num(r[at("care")]);
    relImp[i] = num(r[at("relationships")]);
    advImp[i] = num(r[at("advice")]);
    const share = num(r[at("licence_share")]);
    licShare[i] = share === share ? share : 0;
    licBasis[i] = r[at("licence_basis")] === "own" ? 1 : r[at("licence_basis")] === "group" ? 2 : 0;
    const g = num(r[at("grade")]);
    if (g === g) grade[i] = g;
    ground[i] = r[at("ground")];
    view[i] = clean(r[at("view")]);
    if (careImp[i] === careImp[i]) careIdx[i] = importanceIndex(careImp[i]);
    if (relImp[i] === relImp[i] && advImp[i] === advImp[i]) advIdx[i] = advisoryIndex(relImp[i], advImp[i], num(r[at("freedom")]), num(r[at("priorities")]), num(r[at("repeat")]));
  });

  const mach = nan(n);
  const machReady = nan(n);
  const deploy = nan(n);
  const machQ = nan(n);
  const machFactor: string[] = new Array<string>(n).fill("");
  stage.scan("occ", "machine_occ", (r, at) => {
    const i = rowOf.get(r[at("soc")]);
    if (i === undefined || i >= detailed) return;
    mach[i] = num(r[at("machine_share")]);
    machReady[i] = num(r[at("machine_ready")]);
    deploy[i] = num(r[at("deploy_share")]);
    if (machReady[i] === machReady[i]) machQ[i] = machReady[i] * (deploy[i] === deploy[i] ? deploy[i] : 0);
    if (machQ[i] > 0) machFactor[i] = clean(r[at("factor")]).split(/(?<=\.)\s+(?=[A-Z])/)[0];
  });

  const youngGap = nan(n);
  const youngShare22 = nan(n);
  const youngShare25 = nan(n);
  const byCensus = new Map<string, number[]>();
  for (let i = 0; i < detailed; i++) push(byCensus, censusCode[i], i);
  stage.scan("occ", "cps_young_trend", (r, at) => {
    if (r[at("reliable")] !== "1") return;
    for (const i of byCensus.get(r[at("census_code")]) ?? []) {
      youngGap[i] = num(r[at("under25_minus_total_growth")]);
      youngShare22[i] = num(r[at("share_under25_2022")]);
      youngShare25[i] = num(r[at("share_under25_2025")]);
    }
  });

  const gradPerOpening = nan(n);
  const gradBachelors = nan(n);
  stage.scan("occ", "soc_grad_supply", (r, at) => {
    const i = rowOf.get(r[at("soc")]);
    if (i === undefined) return;
    gradPerOpening[i] = num(r[at("alloc_per_opening")]);
    gradBachelors[i] = num(r[at("alloc_bachelor")]);
  });

  const autoPct = nan(n);
  const savedShare = nan(n);
  let usagePeriod = "";
  const usageRows: string[][] = [];
  let usageAt: ((c: string) => number) | null = null;
  stage.scan("occ", "aei_occ", (r, at) => {
    usageAt = at;
    if (r[at("source")] !== "claude_ai") return;
    if (r[at("period")] > usagePeriod) usagePeriod = r[at("period")];
    usageRows.push(r);
  });
  if (usageAt) {
    const at = usageAt as (c: string) => number;
    for (const r of usageRows) {
      if (r[at("period")] !== usagePeriod) continue;
      const i = rowOf.get(r[at("soc")]);
      if (i === undefined) continue;
      autoPct[i] = num(r[at("automation_pct")]);
      const alone = num(r[at("human_only_time_mean")]);
      const withAi = num(r[at("human_with_ai_time_mean")]);
      if (alone > 0 && withAi >= 0) savedShare[i] = Math.max(0, Math.min(1, 1 - withAi / 60 / alone));
    }
  }

  const lca = [nan(n), nan(n)];
  stage.scan("ent", "market/lca_soc_trend", (r, at) => {
    const i = rowOf.get(r[at("soc")]);
    if (i === undefined) return;
    lca[0][i] = num(r[at("filings_fy2023")]);
    lca[1][i] = num(r[at("filings_fy2026")]);
  });

  const sectorNames: string[] = [];
  const sectorYoy: number[] = [];
  const sectorBase: number[] = [];
  const sectorPeak: number[] = [];
  let sectorAsOf = "";
  stage.scan("ent", "market/indeed_sector_latest", (r, at) => {
    sectorNames.push(r[at("indeed_sector")]);
    sectorYoy.push(num(r[at("total_yoy_pct")]));
    sectorBase.push(num(r[at("total_vs_feb2020_pct")]));
    sectorPeak.push(num(r[at("total_vs_peak_pct")]));
    sectorAsOf = r[at("as_of")];
  });
  const postYoy = nan(n);
  const postBase = nan(n);
  const postSector: string[] = new Array<string>(n).fill("");
  stage.scan("ent", "market/indeed_sector_soc", (r, at) => {
    const i = rowOf.get(r[at("soc")]);
    const s = sectorNames.indexOf(r[at("indeed_sector")]);
    if (i === undefined || s < 0 || r[at("confidence")] !== "high") return;
    postYoy[i] = sectorYoy[s];
    postBase[i] = sectorBase[s];
    postSector[i] = sectorNames[s];
  });

  const areaSheet = stage.sheet("occ", "oflc_areas");
  const areas = areaSheet.rows.map((r) => r[areaSheet.at("area")]).sort();
  const areaRow = new Map(areas.map((a, i) => [a, i]));
  const areaNames: string[] = new Array<string>(areas.length).fill("");
  const areaStates: number[][] = areas.map(() => []);
  for (const r of areaSheet.rows) {
    const i = areaRow.get(r[areaSheet.at("area")]) as number;
    areaNames[i] = r[areaSheet.at("name")];
    areaStates[i] = r[areaSheet.at("states")].split(/[\s,-]+/).map((s) => stateIndex(s.trim())).filter((s) => s >= 0);
  }
  const areaEmp = new Float32Array(areas.length * detailed);
  stage.scan("occ", "oews_metro", (r, at) => {
    const a = areaRow.get(r[at("area")]);
    const rows = byOews.get(r[at("occ_code")]);
    if (a === undefined || !rows) return;
    const e = num(r[at("tot_emp")]);
    if (!(e > 0)) return;
    for (const i of rows) areaEmp[a * detailed + i] = e / rows.length;
  });
  const lv = new Uint16Array(areas.length * detailed * LEVEL_COUNT);
  const geo = new Uint8Array(areas.length * detailed);
  let cells = 0;
  let flat = 0;
  let implausible = 0;
  stage.scan("occ", "oflc_wage_levels", (r, at) => {
    const a = areaRow.get(r[at("area")]);
    const i = rowOf.get(r[at("soc")]);
    if (a === undefined || i === undefined || i >= detailed) return;
    const base = (a * detailed + i) * LEVEL_COUNT;
    const average = num(r[at("average")]);
    for (let k = 0; k < LEVEL_COUNT; k++) {
      const own = num(r[at(`level${k + 1}`)]);
      const v = own > 0 ? own : average;
      if (v > MAX_HOURLY) implausible++;
      lv[base + k] = v > 0 ? Math.min(65535, Math.round(v * 100)) : 0;
    }
    if (!(num(r[at("level1")]) > 0) && average > 0) flat++;
    geo[a * detailed + i] = num(r[at("geo_level")]) || 0;
    cells++;
  });
  const natLv = [nan(n), nan(n), nan(n), nan(n)];
  const stateLv = new Float32Array(STATES.length * detailed * LEVEL_COUNT).fill(NaN);
  const stateEmp = new Float32Array(STATES.length * detailed);
  for (let i = 0; i < detailed; i++) {
    const sum = [0, 0, 0, 0];
    let w = 0;
    let plain = [0, 0, 0, 0];
    let count = 0;
    const st = new Float64Array(STATES.length * 5);
    for (let a = 0; a < areas.length; a++) {
      const base = (a * detailed + i) * LEVEL_COUNT;
      if (!lv[base]) continue;
      const e = areaEmp[a * detailed + i];
      count++;
      for (let k = 0; k < LEVEL_COUNT; k++) plain[k] += lv[base + k] / 100;
      if (!(e > 0)) continue;
      w += e;
      for (let k = 0; k < LEVEL_COUNT; k++) sum[k] += e * (lv[base + k] / 100);
      for (const s of areaStates[a]) {
        st[s * 5 + 4] += e;
        for (let k = 0; k < LEVEL_COUNT; k++) st[s * 5 + k] += e * (lv[base + k] / 100);
      }
    }
    if (w > 0) for (let k = 0; k < LEVEL_COUNT; k++) natLv[k][i] = sum[k] / w;
    else if (count > 0) for (let k = 0; k < LEVEL_COUNT; k++) natLv[k][i] = plain[k] / count;
    for (let s = 0; s < STATES.length; s++) {
      const e = st[s * 5 + 4];
      if (!(e > 0)) continue;
      stateEmp[s * detailed + i] = e;
      for (let k = 0; k < LEVEL_COUNT; k++) stateLv[(s * detailed + i) * LEVEL_COUNT + k] = st[s * 5 + k] / e;
    }
  }
  const stateMed = new Float32Array(STATES.length * detailed).fill(NaN);
  const stateLq = new Float32Array(STATES.length * detailed).fill(NaN);
  stage.scan("occ", "oews_state", (r, at) => {
    const s = stateIndex(r[at("state")]);
    const rows = byOews.get(r[at("occ_code")]);
    if (s < 0 || !rows) return;
    for (const i of rows) {
      stateMed[s * detailed + i] = num(r[at("h_median")]);
      stateLq[s * detailed + i] = num(r[at("loc_quotient")]);
    }
  });

  const fills: Record<string, Uint8Array> = {};
  const scored: Record<string, Float32Array> = {
    x: tasks.x,
    dig: tasks.dig,
    ltask: tasks.ltask,
    cons,
    theory,
    usage,
    dis,
    theta,
    jz,
    chg,
    wageMed,
    lv1: natLv[0],
    lv2: natLv[1],
    lv3: natLv[2],
    lv4: natLv[3],
    pocc,
    costF,
    costM,
    costC,
    careIdx,
    advIdx,
    machQ,
  };
  const everyone = Array.from({ length: detailed }, (_, i) => i);
  for (const [name, col] of Object.entries(scored)) {
    const fill = new Uint8Array(n);
    const own = col.slice();
    const all = wmean(own, weight, everyone);
    for (let i = 0; i < detailed; i++) {
      if (own[i] === own[i]) continue;
      const steps: [number, Iterable<number>][] = [
        [FILL_BROAD, broadMembers.get(broadOf[i]) ?? []],
        [FILL_MINOR, members.get(minorRow[i]) ?? []],
        [FILL_MAJOR, members.get(majorRow[i]) ?? []],
      ];
      let done = false;
      for (const [level, rows] of steps) {
        const v = wmean(own, weight, rows);
        if (v === v) {
          col[i] = v;
          fill[i] = level;
          done = true;
          break;
        }
      }
      if (!done) {
        col[i] = all;
        fill[i] = FILL_ALL;
      }
    }
    for (let g = detailed; g < n; g++) {
      const v = wmean(own, weight, members.get(g) ?? []);
      col[g] = v === v ? v : all;
      fill[g] = v === v ? FILL_OWN : FILL_ALL;
    }
    fills[name] = fill;
  }
  for (let i = 0; i < detailed; i++) {
    seatCare[i] = carePremium(careIdx[i], grade[i]);
    seatHeld[i] = heldPremium(licShare[i] / 100, grade[i], ground[i]);
    book[i] = bookPremium(advIdx[i], grade[i], ground[i]);
    if (grade[i] > 0 && !SEAT_GROUNDS.includes(ground[i]) && !BOOK_GROUNDS.includes(ground[i])) stage.fail("occ/premium_occ", `${socs[i]}: ground ${ground[i]} belongs to no channel`);
  }
  for (let g = detailed; g < n; g++) {
    const rows = members.get(g) ?? [];
    seatCare[g] = wmean(seatCare, weight, rows) || 0;
    seatHeld[g] = wmean(seatHeld, weight, rows) || 0;
    book[g] = wmean(book, weight, rows) || 0;
  }
  for (let i = 0; i < n; i++) jz[i] = Math.min(5, Math.max(1, Math.round(jz[i])));
  for (let g = detailed; g < n; g++) {
    const rows = members.get(g) ?? [];
    let total = 0;
    for (const r of rows) total += emp[r] > 0 ? emp[r] : 0;
    emp[g] = total;
    for (const col of [aeiObs, msft, beta, phys, license, telework, openings, pct[0], pct[1], pct[2], pct[3]]) col[g] = wmean(col, weight, rows);
    openings[g] = rows.reduce((s, r) => s + (openings[r] > 0 ? openings[r] : 0), 0);
  }
  const consC = nan(n);
  for (let i = 0; i < n; i++) consC[i] = cons[i] * (1 - (theta[i] - thetaMin));
  const ownTheta = nan(n);
  for (let i = 0; i < detailed; i++) if (!fills.theta[i]) ownTheta[i] = theta[i];
  const thetaRank = percentileRanks(ownTheta);
  const topGamma = nan(n);

  const occ = new TableWriter("occ", { rows: n, meta: { detailed, minors: minors.length, majors: majors.length, all: allRow, thetaMin, usagePeriod, postingsAsOf: sectorAsOf } });
  occ.strings("soc", socs).strings("title", titles).strings("topTask", tasks.topTask).strings("safeTask", tasks.safeTask).strings("factor", factor).strings("entryEdu", entryEdu).strings("postSector", postSector);
  occ.strings("premiumGround", ground).strings("premiumView", view).strings("machFactor", machFactor);
  occ.col("grade", grade).col("licBasis", licBasis).col("careImp", careImp).col("relImp", relImp).col("advImp", advImp).col("licShare", licShare).col("seatCare", seatCare).col("seatHeld", seatHeld).col("book", book).col("mach", mach).col("machReady", machReady).col("deploy", deploy);
  occ.index("bySoc", n, (i, k) => k.add(socs[i]));
  occ.col("kind", kind).col("minorRow", minorRow).col("majorRow", majorRow).col("blsRank", blsRank).col("measures", measures).col("eduRank", eduRank).col("licenseOwn", licenseOwn).col("taskCount", tasks.tasks);
  occ.col("emp", emp);
  for (const [name, col] of Object.entries(scored)) occ.col(name, col).col(`${name}Fill`, fills[name]);
  for (let i = 0; i < n; i++) topGamma[i] = tasks.topGamma[i];
  occ.col("thetaRank", thetaRank).col("topGamma", topGamma);
  occ.col("consC", consC).col("cover", tasks.cover).col("topShare", tasks.topShare).col("safeShare", tasks.safeShare);
  occ.col("aeiObs", aeiObs).col("msft", msft).col("beta", beta).col("phys", phys).col("openings", openings).col("license", license).col("telework", telework);
  occ.col("p10", pct[0]).col("p25", pct[1]).col("p75", pct[2]).col("p90", pct[3]);
  occ.col("youngGap", youngGap).col("youngShare22", youngShare22).col("youngShare25", youngShare25).col("gradPerOpening", gradPerOpening).col("gradBachelors", gradBachelors);
  occ.col("autoPct", autoPct).col("savedShare", savedShare).col("lca23", lca[0]).col("lca26", lca[1]).col("postYoy", postYoy).col("postBase", postBase);

  const wage = new TableWriter("wage", { rows: areas.length, meta: { detailed, levels: LEVEL_COUNT, states: STATES.length, cells } });
  wage.strings("area", areas).strings("name", areaNames);
  wage.index("byArea", areas.length, (i, k) => k.add(areas[i]));
  wage.col("lv", lv).col("geo", geo).col("stateLv", stateLv).col("stateMed", stateMed).col("stateLq", stateLq).col("stateEmp", stateEmp);

  let missingWage = 0;
  let filledX = 0;
  for (let i = 0; i < detailed; i++) {
    if (fills.wageMed[i]) missingWage++;
    if (fills.x[i]) filledX++;
  }
  if (cells < areas.length * 800) stage.fail("occ/oflc_wage_levels", `only ${cells} wage cells`);
  if (implausible) stage.fail("occ/oflc_wage_levels", `${implausible} level wages above ${MAX_HOURLY} dollars an hour: annual figures in an hourly column`);
  let outside = 0;
  for (const s of areaStates) if (!s.length) outside++;
  if (outside > 12) stage.fail("occ/oflc_areas", `${outside} wage areas name no state`);
  if (!(thetaMin > 0.2 && thetaMin < 0.6)) stage.fail("occ/complementarity", `theta minimum ${thetaMin} is out of range`);
  let graded = 0;
  let commodity = 0;
  let shielded = 0;
  let machined = 0;
  for (let i = 0; i < detailed; i++) {
    if (grade[i] > 0) graded++;
    if (grade[i] === 0) commodity++;
    if (seatCare[i] + seatHeld[i] + book[i] >= 0.05) shielded++;
    if (machQ[i] >= 0.01) machined++;
    if (!(seatCare[i] >= 0 && seatCare[i] < 1 && seatHeld[i] >= 0 && seatHeld[i] < 1 && book[i] >= 0 && book[i] < 1)) stage.fail("occ/premium_occ", `${socs[i]}: premium out of range`);
    if (!(machQ[i] >= 0 && machQ[i] + tasks.x[i] <= 1.0001)) stage.fail("occ/machine_occ", `${socs[i]}: machine share and model share exceed the working week`);
  }
  if (graded < 20 || commodity < 5) stage.fail("occ/human_premium", `only ${graded} graded and ${commodity} commodity occupations`);
  const levelRows = levelMix(stage);
  const ctx: OccContext = { socs, rowOf, detailed, rows: n, emp, titles, kind, minorRow, majorRow, areas, areaRow, levelMix: levelRows };
  return {
    occ,
    wage,
    ctx,
    summary: { occupations: detailed, groups: n - detailed - 1, withOwnExposure: detailed - filledX, withOwnWage: detailed - missingWage, wageAreas: areas.length, wageCells: cells, wageCellsAverageOnly: flat, wageAreasOutsideStates: outside, thetaMin: Number(thetaMin.toFixed(4)), premiumGraded: graded, premiumCommodity: commodity, premiumOfFivePercent: shielded, machineOfOnePoint: machined, usagePeriod, aiFactors: factor.filter(Boolean).length, meanTaskHours: Number(mean(tasks.ltask, everyone).toFixed(3)) },
  };
}
