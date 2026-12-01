import fs from "node:fs";
import path from "node:path";
import { DEGREE_LEVELS, LEVELS, OWNERSHIP, SECTORS, STATES, stateIndex } from "../schema";
import { TableWriter } from "../store";
import { canon } from "../text";
import type { OccContext } from "./build-occ";
import { Stage, dateNumber, num } from "./stage";
import { nan, percentileRanks, push } from "./util";

const NONE16 = 0xffff;
const GENERIC = "generic:";
const GENERIC_CONFIDENCE = 0.8;
const YEARS = [2021, 2022, 2023, 2024, 2025, 2026];

export type EntityContext = { companyRow: Map<string, number>; asOf: string; root: string };

function normalize(s: string): string {
  return String(s ?? "")
    .toLowerCase()
    .normalize("NFKD")
    .replace(/\p{M}+/gu, "")
    .replace(/&/g, " and ")
    .replace(/['‘’ʼ`´.]/g, "")
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim();
}

function daysBefore(asOf: string, days: number): number {
  const d = new Date(`${asOf}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() - days);
  return d.getUTCFullYear() * 10000 + (d.getUTCMonth() + 1) * 100 + d.getUTCDate();
}

export type IndustryContext = { table: TableWriter; rowOf: Map<string, number>; national: number; btosOf: Map<string, string>; sectorBtos: Map<string, Set<string>>; summary: Record<string, unknown> };

export function buildIndustry(stage: Stage): IndustryContext {
  const fields = ["ai_use_pct", "ai_use_next_6m_pct", "ai_use_change_pts", "ai_headcount_decreased_pct", "ai_hiring_decreased_pct", "openings_rate", "openings_rate_year_ago", "hires_rate", "hires_rate_year_ago", "layoffs_rate", "layoffs_rate_year_ago", "employment_yoy_pct", "employment_change_3y_pct", "challenger_cuts_12m", "challenger_cuts_ytd", "challenger_cuts_ytd_prior_year"];
  const names = ["aiUse", "aiNext", "aiChange", "aiHeadcountDown", "aiHiringDown", "openings", "openingsYearAgo", "hires", "hiresYearAgo", "layoffs", "layoffsYearAgo", "empYoy", "emp3y", "cuts12", "cutsYtd", "cutsYtdPrior"];
  const btosNames = new Map<string, string>();
  let national = NaN;
  let nationalNext = NaN;
  let nationalHeadcount = NaN;
  let nationalHiring = NaN;
  stage.scan("ent", "market/btos_ai_latest", (r, at) => {
    if (r[at("geo_type")] === "sector") btosNames.set(r[at("geo")], r[at("geo_name")]);
    if (r[at("geo_type")] === "national") {
      national = num(r[at("use_now_avg6_pct")]);
      nationalNext = num(r[at("use_next_6m_avg6_pct")]);
      nationalHeadcount = num(r[at("headcount_decreased_pct")]);
      nationalHiring = num(r[at("hiring_decreased_pct")]);
    }
  });
  const titles = new Map<string, string>();
  stage.scan("ent", "market/naics_map", (r, at) => {
    titles.set(r[at("naics")], r[at("naics_title")]);
  });
  const codes: string[] = [];
  const title: string[] = [];
  const btos: string[] = [];
  const challenger: string[] = [];
  const data: number[][] = names.map(() => []);
  const btosOf = new Map<string, string>();
  const sectorBtos = new Map<string, Set<string>>();
  stage.scan("ent", "market/sector_map", (r, at) => {
    const set = sectorBtos.get(r[at("sector")]) ?? new Set<string>();
    if (r[at("btos_sector")]) set.add(r[at("btos_sector")]);
    sectorBtos.set(r[at("sector")], set);
  });
  stage.scan("ent", "market/industry_signals", (r, at) => {
    btosOf.set(r[at("naics")], r[at("btos_sector")]);
    codes.push(r[at("naics")]);
    title.push(titles.get(r[at("naics")]) ?? "");
    btos.push(btosNames.get(r[at("btos_sector")]) ?? "");
    challenger.push(r[at("challenger_industry")]);
    fields.forEach((f, k) => data[k].push(num(r[at(f)])));
  });
  stage.scan("ent", "market/sector_signals", (r, at) => {
    codes.push(`sector:${r[at("sector")]}`);
    title.push(r[at("sector_label")]);
    btos.push("");
    challenger.push("");
    fields.forEach((f, k) => data[k].push(num(r[at(f)])));
  });
  codes.push("US");
  title.push("United States");
  btos.push("all sectors");
  challenger.push("");
  fields.forEach((f, k) => data[k].push(f === "ai_use_pct" ? national : f === "ai_use_next_6m_pct" ? nationalNext : f === "ai_headcount_decreased_pct" ? nationalHeadcount : f === "ai_hiring_decreased_pct" ? nationalHiring : NaN));
  if (!(national > 1 && national < 90)) stage.fail("ent/market/btos_ai_latest", `national AI use ${national} is out of range`);
  const t = new TableWriter("industry", { rows: codes.length, meta: { nationalAiUse: national } });
  t.strings("code", codes).strings("title", title).strings("btos", btos).strings("challenger", challenger);
  t.index("byCode", codes.length, (i, k) => k.add(codes[i]));
  names.forEach((nm, k) => t.col(nm, Float32Array.from(data[k])));
  return { table: t, rowOf: new Map(codes.map((c, i) => [c, i])), national, btosOf, sectorBtos, summary: { industries: codes.length, nationalAiUsePct: national } };
}

function staged(stage: Stage, name: string): boolean {
  return !!stage.manifests.ent?.tables[name];
}

export function buildCompanies(stage: Stage, ctx: OccContext, industryContext: IndustryContext, asOf: string): { tables: TableWriter[]; rowOf: Map<string, number>; summary: Record<string, unknown> } {
  const industry = industryContext.rowOf;
  const id = stage.sheet("ent", "companies/identity");
  const listed = id.rows.length;
  const kinds: { kind: string; sector: string; naics: string }[] = [];
  if (staged(stage, "companies/employer_kinds")) {
    stage.scan("ent", "companies/employer_kinds", (r, at) => {
      kinds.push({ kind: r[at("kind")], sector: r[at("sector")], naics: r[at("naics")] });
    });
  }
  const n = listed + kinds.length;
  const rowOf = new Map<string, number>();
  const norms = id.rows.map((r) => r[id.at("norm")]);
  for (const k of kinds) norms.push(`${GENERIC}${k.kind}`);
  norms.forEach((s, i) => rowOf.set(s, i));
  const padded = (column: string): string[] => id.rows.map((r) => r[id.at(column)]).concat(kinds.map(() => ""));
  const industryRow = new Int32Array(n).fill(-1);
  const sectorRow = new Int32Array(n).fill(-1);
  const sector = new Uint8Array(n);
  const ownership = new Uint8Array(n);
  const conf = new Float32Array(n);
  const weight = new Uint8Array(n);
  const hq = new Uint8Array(n).fill(255);
  const employees = nan(n);
  const employeesDate = new Uint32Array(n);
  let withIndustry = 0;
  let offSector = 0;
  const place = (i: number, sectorName: string, naics: string, counted: boolean): void => {
    sector[i] = Math.max(0, (SECTORS as readonly string[]).indexOf(sectorName));
    sectorRow[i] = industry.get(`sector:${sectorName}`) ?? -1;
    let code = naics;
    while (code.length >= 2 && !industry.has(code)) code = code.slice(0, -1);
    if (code.length < 2) return;
    const sectors = industryContext.sectorBtos.get(sectorName);
    const own = industryContext.btosOf.get(code) ?? "";
    if (own && sectors?.has(own)) {
      industryRow[i] = industry.get(code) as number;
      if (counted) withIndustry++;
    } else if (counted) offSector++;
  };
  id.rows.forEach((r, i) => {
    place(i, r[id.at("sector")], r[id.at("naics")], true);
    ownership[i] = Math.max(0, (OWNERSHIP as readonly string[]).indexOf(r[id.at("ownership")]));
    conf[i] = num(r[id.at("match_confidence")]) || 0;
    weight[i] = num(r[id.at("weight")]) || 0;
    const st = stateIndex(r[id.at("hq_state")]);
    if (st >= 0) hq[i] = st;
    employees[i] = num(r[id.at("employees")]);
    employeesDate[i] = dateNumber(r[id.at("employees_date")]);
  });
  kinds.forEach((k, j) => {
    place(listed + j, k.sector, k.naics, false);
    conf[listed + j] = GENERIC_CONFIDENCE;
  });

  const warn = { notices12: new Uint32Array(n), workers12: new Uint32Array(n), noticesPrior: new Uint32Array(n), workersPrior: new Uint32Array(n), notices2019: new Uint32Array(n), workers2019: new Uint32Array(n), lastDate: new Uint32Array(n), lastWorkers: new Uint32Array(n), lastState: new Uint8Array(n).fill(255), largest: new Uint32Array(n), largestDate: new Uint32Array(n), conf: new Float32Array(n) };
  let warned = 0;
  stage.scan("ent", "companies/warn_summary", (r, at) => {
    const i = rowOf.get(r[at("norm")]);
    if (i === undefined) return;
    const c = num(r[at("match_confidence")]) || 0;
    if (c < 0.9) return;
    warned++;
    warn.conf[i] = c;
    warn.notices12[i] = num(r[at("notices_12m")]) || 0;
    warn.workers12[i] = num(r[at("workers_12m")]) || 0;
    warn.noticesPrior[i] = num(r[at("notices_prior_12m")]) || 0;
    warn.workersPrior[i] = num(r[at("workers_prior_12m")]) || 0;
    warn.notices2019[i] = num(r[at("notices_since_2019")]) || 0;
    warn.workers2019[i] = num(r[at("workers_since_2019")]) || 0;
    warn.lastDate[i] = dateNumber(r[at("last_notice_date")]);
    warn.lastWorkers[i] = num(r[at("last_notice_workers")]) || 0;
    const st = stateIndex(r[at("last_notice_state")]);
    if (st >= 0) warn.lastState[i] = st;
    warn.largest[i] = num(r[at("largest_notice_workers")]) || 0;
    warn.largestDate[i] = dateNumber(r[at("largest_notice_date")]);
  });

  const sec = { registrant: new Uint8Array(n), cuts: new Uint16Array(n), cutsAi: new Uint16Array(n), cutsFloor: new Uint8Array(n), cutsLast: new Uint32Array(n), cutsAiLast: new Uint32Array(n), exits: new Uint16Array(n), exits12: new Uint16Array(n), exitLast: new Uint32Array(n), headcount: nan(n), headcountDate: new Uint32Array(n), headcountPrior: nan(n), headcountPriorDate: new Uint32Array(n), eliminated: nan(n), eliminatedDate: new Uint32Array(n) };
  stage.scan("ent", "companies/edgar_identity", (r, at) => {
    const i = rowOf.get(r[at("norm")]);
    if (i !== undefined && (num(r[at("match_confidence")]) || 0) >= 0.9) sec.registrant[i] = 1;
  });
  stage.scan("ent", "companies/edgar_fulltext", (r, at) => {
    const i = rowOf.get(r[at("norm")]);
    if (i === undefined || !sec.registrant[i]) return;
    const count = Math.min(65535, num(r[at("filings")]) || 0);
    if (r[at("query")] === "workforce_reduction") {
      sec.cuts[i] = count;
      sec.cutsFloor[i] = r[at("is_floor")] === "1" ? 1 : 0;
      sec.cutsLast[i] = dateNumber(r[at("last_filed")]);
    } else if (r[at("query")] === "workforce_reduction_ai") {
      sec.cutsAi[i] = count;
      sec.cutsAiLast[i] = dateNumber(r[at("last_filed")]);
    }
  });
  const yearAgo = daysBefore(asOf, 365);
  stage.scan("ent", "companies/edgar_events", (r, at) => {
    if (r[at("is_restructuring")] !== "1") return;
    const i = rowOf.get(r[at("norm")]);
    if (i === undefined || !sec.registrant[i]) return;
    const d = dateNumber(r[at("filing_date")]);
    sec.exits[i]++;
    if (d >= yearAgo) sec.exits12[i]++;
    if (d > sec.exitLast[i]) sec.exitLast[i] = d;
  });
  const counts = new Map<number, { date: number; value: number }[]>();
  stage.scan("ent", "companies/edgar_facts", (r, at) => {
    const i = rowOf.get(r[at("norm")]);
    if (i === undefined || !sec.registrant[i]) return;
    const value = num(r[at("value")]);
    const date = dateNumber(r[at("period_end")]);
    if (!(value > 0) || !date) return;
    if (r[at("fact")] === "employees") push(counts, i, { date, value });
    else if (r[at("fact")] === "positions_eliminated" && date > sec.eliminatedDate[i]) {
      sec.eliminated[i] = value;
      sec.eliminatedDate[i] = date;
    }
  });
  for (const [i, list] of counts) {
    list.sort((a, b) => b.date - a.date);
    sec.headcount[i] = list[0].value;
    sec.headcountDate[i] = list[0].date;
    const prior = list.find((x) => list[0].date - x.date >= 9000 && list[0].date - x.date <= 11000);
    if (prior) {
      sec.headcountPrior[i] = prior.value;
      sec.headcountPriorDate[i] = prior.date;
    }
  }

  const ats = { postings: new Uint32Array(n), junior: nan(n), aiShare: nan(n), date: new Uint32Array(n), conf: new Float32Array(n) };
  stage.scan("ent", "companies/ats_summary", (r, at) => {
    const i = rowOf.get(r[at("norm")]);
    if (i === undefined) return;
    ats.postings[i] = num(r[at("postings")]) || 0;
    ats.junior[i] = num(r[at("junior_share")]);
    ats.aiShare[i] = num(r[at("ai_mention_share")]);
    ats.date[i] = dateNumber(r[at("snapshot_date")]);
    ats.conf[i] = num(r[at("match_confidence")]) || 0;
  });
  const entry = { newGrad: new Uint16Array(n), newGradOpen: new Uint16Array(n), intern: new Uint16Array(n), internOpen: new Uint16Array(n), last: new Uint32Array(n) };
  stage.scan("ent", "companies/entry_listings_summary", (r, at) => {
    const i = rowOf.get(r[at("norm")]);
    if (i === undefined || (num(r[at("match_confidence")]) || 0) < 0.9) return;
    entry.newGrad[i] = num(r[at("new_grad_listings")]) || 0;
    entry.newGradOpen[i] = num(r[at("new_grad_active")]) || 0;
    entry.intern[i] = num(r[at("internship_listings")]) || 0;
    entry.internOpen[i] = num(r[at("internship_active")]) || 0;
    entry.last[i] = dateNumber(r[at("last_listed")]);
  });

  const trendKeys: number[] = [];
  const trendIndex = new Map<number, number>();
  const trendData: number[] = [];
  const trendWage: number[] = [];
  stage.scan("ent", "companies/lca_trend", (r, at) => {
    const i = rowOf.get(r[at("norm")]);
    const code = r[at("soc")];
    const s = code === "all" ? NONE16 : ctx.rowOf.get(code);
    const y = YEARS.indexOf(num(r[at("fiscal_year")]));
    if (i === undefined || s === undefined || y < 0) return;
    const key = i * 65536 + s;
    let row = trendIndex.get(key);
    if (row === undefined) {
      row = trendKeys.length;
      trendIndex.set(key, row);
      trendKeys.push(key);
      for (let k = 0; k < YEARS.length; k++) trendData.push(0);
      trendWage.push(NaN);
    }
    trendData[row * YEARS.length + y] = num(r[at("filings")]) || 0;
    const w = num(r[at("wage_median")]);
    if (w > 0 && y >= 4) trendWage[row] = w;
  });
  const trend = new TableWriter("companytrend", { rows: trendKeys.length, meta: { years: YEARS } });
  trend.index("byKey", trendKeys.length, (i, k) => k.int(Math.floor(trendKeys[i] / 65536)).int(trendKeys[i] % 65536));
  trend.col("filings", Uint32Array.from(trendData)).col("wage", Float32Array.from(trendWage));

  const pay: { company: number; soc: number; geo: string; wage: number; p25: number; p75: number; market: number; premium: number; prevailing: number; filings: number; level1: number; junior: number }[] = [];
  let payWindow = "";
  stage.scan("ent", "companies/lca_pay", (r, at) => {
    const i = rowOf.get(r[at("norm")]);
    const s = ctx.rowOf.get(r[at("soc")]);
    if (i === undefined || s === undefined || (num(r[at("match_confidence")]) || 0) < 0.9) return;
    const type = r[at("geo_type")];
    const geo = type === "us" ? "US" : type === "state" ? `S:${r[at("geo")]}` : `C:${r[at("geo")]}`;
    payWindow = r[at("window")];
    pay.push({ company: i, soc: s, geo, wage: num(r[at("wage_median")]), p25: num(r[at("wage_p25")]), p75: num(r[at("wage_p75")]), market: num(r[at("market_wage_median")]), premium: num(r[at("premium_vs_market_pct")]), prevailing: num(r[at("premium_vs_prevailing_pct")]), filings: num(r[at("filings")]) || 0, level1: num(r[at("level_1_pct")]), junior: num(r[at("junior_title_share")]) });
  });
  const payTable = new TableWriter("companypay", { rows: pay.length, meta: { window: payWindow } });
  payTable.index("byKey", pay.length, (i, k) => k.int(pay[i].company).int(pay[i].soc).add(pay[i].geo));
  payTable.col("wage", Float32Array.from(pay.map((p) => p.wage))).col("p25", Float32Array.from(pay.map((p) => p.p25))).col("p75", Float32Array.from(pay.map((p) => p.p75))).col("market", Float32Array.from(pay.map((p) => p.market)));
  payTable.col("premium", Float32Array.from(pay.map((p) => p.premium))).col("prevailing", Float32Array.from(pay.map((p) => p.prevailing))).col("filings", Uint32Array.from(pay.map((p) => p.filings))).col("level1", Float32Array.from(pay.map((p) => p.level1))).col("junior", Float32Array.from(pay.map((p) => p.junior)));

  const open = new Map<number, Uint16Array>();
  stage.scan("ent", "companies/ats_positions", (r, at) => {
    const i = rowOf.get(r[at("norm")]);
    const s = ctx.rowOf.get(r[at("soc")]);
    const lv = (LEVELS as readonly string[]).indexOf(r[at("seniority")]);
    if (i === undefined || s === undefined || lv < 0) return;
    if ((num(r[at("match_confidence")]) || 0) < 0.9 || (num(r[at("mean_soc_confidence")]) || 0) < 0.5) return;
    const key = i * 65536 + s;
    let row = open.get(key);
    if (!row) open.set(key, (row = new Uint16Array(LEVELS.length)));
    row[lv] = Math.min(65535, row[lv] + (num(r[at("postings")]) || 0));
  });
  const openKeys = [...open.keys()].sort((a, b) => a - b);
  const openData = new Uint16Array(openKeys.length * LEVELS.length);
  openKeys.forEach((key, i) => openData.set(open.get(key) as Uint16Array, i * LEVELS.length));
  const openTable = new TableWriter("companyopenings", { rows: openKeys.length });
  openTable.index("byKey", openKeys.length, (i, k) => k.int(Math.floor(openKeys[i] / 65536)).int(openKeys[i] % 65536));
  openTable.col("postings", openData);

  const t = new TableWriter("company", { rows: n, meta: { payWindow, listed, kinds: kinds.map((k) => k.kind) } });
  t.strings("name", padded("name")).strings("legal", padded("legal_name")).strings("tickers", padded("tickers")).strings("employeesSource", padded("employees_source"));
  t.index("byNorm", n, (i, k) => k.add(norms[i]));
  const aliasKeys: string[] = [];
  const aliasRows: number[] = [];
  stage.scan("ent", "companies/aliases", (r, at) => {
    const i = rowOf.get(r[at("norm")]);
    if (i === undefined) return;
    aliasKeys.push(r[at("alias_norm")]);
    aliasRows.push(i);
  });
  const aliasOrder = aliasKeys.map((_, i) => i).sort((a, b) => weight[aliasRows[b]] - weight[aliasRows[a]] || a - b);
  const shared = t.index("byAlias", aliasKeys.length, (i, k) => k.add(aliasKeys[aliasOrder[i]]), { rows: aliasOrder.map((i) => aliasRows[i]), duplicates: "first" });

  const employerNames: string[] = [];
  const employerCompany: number[] = [];
  const employerHq: number[] = [];
  const employerRow = new Map<string, number>();
  const employerKeys: string[] = [];
  const employerTargets: number[] = [];
  const canonKeys: string[] = [];
  const canonRows: number[] = [];
  for (let i = 0; i < listed; i++) {
    canonKeys.push(canon(norms[i]));
    canonRows.push(i);
  }
  for (const i of aliasOrder) {
    canonKeys.push(canon(aliasKeys[i]));
    canonRows.push(aliasRows[i]);
  }
  if (kinds.length && staged(stage, "companies/employers")) {
    const found: { norm: string; name: string; company: number; hq: number; weight: number }[] = [];
    stage.scan("ent", "companies/employers", (r, at) => {
      const company = rowOf.get(`${GENERIC}${r[at("kind")]}`);
      if (company === undefined || rowOf.has(r[at("norm")])) return;
      const st = stateIndex(r[at("hq_state")]);
      found.push({ norm: r[at("norm")], name: r[at("name")], company, hq: st < 0 ? 255 : st, weight: num(r[at("weight")]) || 0 });
    });
    found.sort((a, b) => b.weight - a.weight || (a.norm < b.norm ? -1 : a.norm > b.norm ? 1 : 0));
    found.forEach((e, i) => {
      employerRow.set(e.norm, i);
      employerNames.push(e.name);
      employerCompany.push(e.company);
      employerHq.push(e.hq);
      employerKeys.push(canon(e.norm));
      employerTargets.push(i);
    });
    if (staged(stage, "companies/employer_aliases")) {
      stage.scan("ent", "companies/employer_aliases", (r, at) => {
        if (r[at("target")] === "company") {
          const i = rowOf.get(r[at("norm")]);
          if (i === undefined || i >= listed) return;
          canonKeys.push(canon(r[at("alias_norm")]));
          canonRows.push(i);
          return;
        }
        const i = employerRow.get(r[at("norm")]);
        if (i === undefined) return;
        employerKeys.push(canon(r[at("alias_norm")]));
        employerTargets.push(i);
      });
    }
  }
  const canonical = t.index("byCanon", canonKeys.length, (i, k) => k.add(canonKeys[i]), { rows: canonRows, duplicates: "first" });
  const employer = new TableWriter("employer", { rows: employerNames.length });
  employer.strings("name", employerNames);
  employer.col("company", Int32Array.from(employerCompany)).col("hq", Uint8Array.from(employerHq));
  const employerIndex = employer.index("byCanon", employerKeys.length, (i, k) => k.add(employerKeys[i]), { rows: employerTargets, duplicates: "first" });
  t.col("sector", sector).col("ownership", ownership).col("conf", conf).col("weight", weight).col("hq", hq).col("industry", industryRow).col("sectorRow", sectorRow).col("employees", employees).col("employeesDate", employeesDate);
  t.col("warnNotices12", warn.notices12).col("warnWorkers12", warn.workers12).col("warnNoticesPrior", warn.noticesPrior).col("warnWorkersPrior", warn.workersPrior).col("warnNotices2019", warn.notices2019).col("warnWorkers2019", warn.workers2019).col("warnLastDate", warn.lastDate).col("warnLastWorkers", warn.lastWorkers).col("warnLastState", warn.lastState).col("warnLargest", warn.largest).col("warnLargestDate", warn.largestDate).col("warnConf", warn.conf);
  t.col("secRegistrant", sec.registrant).col("secCuts", sec.cuts).col("secCutsAi", sec.cutsAi).col("secCutsFloor", sec.cutsFloor).col("secCutsLast", sec.cutsLast).col("secCutsAiLast", sec.cutsAiLast).col("secExits", sec.exits).col("secExits12", sec.exits12).col("secExitLast", sec.exitLast).col("headcount", sec.headcount).col("headcountDate", sec.headcountDate).col("headcountPrior", sec.headcountPrior).col("headcountPriorDate", sec.headcountPriorDate).col("eliminated", sec.eliminated).col("eliminatedDate", sec.eliminatedDate);
  t.col("atsPostings", ats.postings).col("atsJunior", ats.junior).col("atsAiShare", ats.aiShare).col("atsDate", ats.date).col("atsConf", ats.conf);
  t.col("entryNewGrad", entry.newGrad).col("entryNewGradOpen", entry.newGradOpen).col("entryIntern", entry.intern).col("entryInternOpen", entry.internOpen).col("entryLast", entry.last);

  return {
    tables: [t, trend, payTable, openTable, employer],
    rowOf,
    summary: { companies: listed, employerKinds: kinds.length, employers: employerNames.length, employerNames: employerIndex.entries, canonicalNames: canonical.entries, aliases: shared.entries, aliasesShared: shared.duplicates, withIndustry, industryCodeOutsideSector: offSector, withWarn: warned, registrants: sec.registrant.reduce((a, b) => a + b, 0), payCells: pay.length, trendSeries: trendKeys.length, openingCells: openKeys.length },
  };
}

export function buildPlaces(stage: Stage, ctx: OccContext): { tables: TableWriter[]; summary: Record<string, unknown> } {
  const stateFields = ["unemployment_rate", "unemployment_rate_year_ago", "unemployment_change_pts", "ai_use_pct", "ai_use_next_6m_pct", "ai_use_change_pts", "postings_index", "postings_yoy_pct", "employment_yoy_pct", "wage_yoy_pct", "ui_initial_claims_yoy_pct", "warn_workers_12m", "warn_workers_prior_12m", "warn_workers_12m_per_100k_jobs", "lq_51", "lq_54", "lq_5415", "jolts_hires_rate_3m", "jolts_hires_rate_3m_year_ago"];
  const stateNames = ["unemp", "unempYearAgo", "unempChange", "aiUse", "aiNext", "aiChange", "postings", "postingsYoy", "empYoy", "wageYoy", "claimsYoy", "warnWorkers12", "warnWorkersPrior", "warnPer100k", "lqInfo", "lqProf", "lqSoftware", "hires", "hiresYearAgo"];
  const S = STATES.length;
  const sdata = stateNames.map(() => nan(S));
  const sname: string[] = new Array<string>(S).fill("");
  const dates = { unemp: "", ai: "", postings: "", warn: "" };
  let seen = 0;
  stage.scan("ent", "place/states", (r, at) => {
    const s = stateIndex(r[at("state")]);
    if (s < 0) return;
    seen++;
    sname[s] = r[at("state_name")];
    stateFields.forEach((f, k) => (sdata[k][s] = num(r[at(f)])));
    dates.unemp = r[at("unemployment_month")] || dates.unemp;
    dates.ai = r[at("ai_use_ref_end")] || dates.ai;
    dates.postings = r[at("postings_as_of")] || dates.postings;
    dates.warn = r[at("warn_window_end")] || dates.warn;
  });
  if (seen !== S) stage.fail("ent/place/states", `${seen} states, expected ${S}`);
  const usage = nan(S);
  let usagePeriod = "";
  const usageRows: [number, string, number][] = [];
  stage.scan("occ", "aei_state", (r, at) => {
    const s = stateIndex(r[at("state")]);
    if (s < 0 || r[at("source")] !== "claude_ai") return;
    if (r[at("period")] > usagePeriod) usagePeriod = r[at("period")];
    usageRows.push([s, r[at("period")], num(r[at("usage_per_capita_index")])]);
  });
  for (const [s, p, v] of usageRows) if (p === usagePeriod) usage[s] = v;
  const states = new TableWriter("state", { rows: S, meta: { ...dates, usagePeriod } });
  states.strings("name", sname);
  stateNames.forEach((nm, k) => states.col(nm, sdata[k]));
  states.col("usageIndex", usage);
  states.col("aiUseRank", percentileRanks(sdata[stateNames.indexOf("aiUse")]));

  const metro = stage.sheet("ent", "place/metros");
  const M = metro.rows.length;
  const cbsa = metro.rows.map((r) => r[metro.at("cbsa")]);
  const metroRow = new Map(cbsa.map((c, i) => [c, i]));
  const mfields = ["unemployment_rate", "unemployment_change_pts", "postings_yoy_pct", "ai_use_pct", "employment_yoy_pct", "population"];
  const mnames = ["unemp", "unempChange", "postingsYoy", "aiUse", "empYoy", "population"];
  const metros = new TableWriter("metro", { rows: M });
  metros.strings("cbsa", cbsa).strings("title", metro.rows.map((r) => r[metro.at("title")]));
  metros.index("byCbsa", M, (i, k) => k.add(cbsa[i]));
  metros.col("state", Uint8Array.from(metro.rows.map((r) => {
    const s = stateIndex(r[metro.at("primary_state")]);
    return s < 0 ? 255 : s;
  })));
  metros.col("area", Int32Array.from(cbsa.map((c) => ctx.areaRow.get(c) ?? -1)));
  mfields.forEach((f, k) => metros.col(mnames[k], Float32Array.from(metro.rows.map((r) => num(r[metro.at(f)])))));

  const keys: string[] = [];
  const rank: number[] = [];
  const st: number[] = [];
  const mr: number[] = [];
  const display: string[] = [];
  const kind: number[] = [];
  const KINDS = ["state", "state_code", "nickname", "city", "city_state", "metro", "county", "zip"];
  stage.scan("ent", "place/place_names", (r, at) => {
    const s = stateIndex(r[at("state")]);
    if (s < 0) return;
    keys.push(r[at("name_norm")]);
    rank.push(num(r[at("rank")]) || 1);
    st.push(s);
    mr.push(metroRow.get(r[at("cbsa")]) ?? -1);
    display.push(r[at("display")]);
    kind.push(Math.max(0, KINDS.indexOf(r[at("kind")])));
  });
  const named = keys.length;
  if (staged(stage, "place/zip_codes")) {
    stage.scan("ent", "place/zip_codes", (r, at) => {
      const s = stateIndex(r[at("state")]);
      if (s < 0) return;
      keys.push(r[at("zip")]);
      rank.push(1);
      st.push(s);
      mr.push(metroRow.get(r[at("cbsa")]) ?? -1);
      display.push(r[at("display")]);
      kind.push(KINDS.indexOf("zip"));
    });
  }
  const lookKeys = keys.slice();
  const lookRank = rank.slice();
  const lookRow = keys.map((_, i) => i);
  for (let i = 0; i < named; i++) {
    const c = canon(keys[i]);
    if (c === keys[i]) continue;
    lookKeys.push(c);
    lookRank.push(rank[i]);
    lookRow.push(i);
  }
  const names = new TableWriter("placename", { rows: keys.length, meta: { kinds: KINDS } });
  const dup = names.index("byName", lookKeys.length, (i, k) => k.add(lookKeys[i]).sep().int(lookRank[i]), { rows: lookRow, duplicates: "first" });
  names.strings("display", display);
  names.col("state", Uint8Array.from(st)).col("metro", Int32Array.from(mr)).col("kind", Uint8Array.from(kind));
  return { tables: [states, metros, names], summary: { states: seen, metros: M, metrosWithWageArea: cbsa.filter((c) => ctx.areaRow.has(c)).length, placeNames: named, zipCodes: keys.length - named, placeNamesDropped: dup.duplicates } };
}

function programsOfIndex(root: string, cipRow: Map<string, number>): { keys: [number, number, string][]; cips: number[] } | null {
  const dir = path.join(root, "data", "dist", "p");
  let files: string[];
  try {
    files = fs.readdirSync(dir).filter((f) => /^\d+\.json$/.test(f)).sort((a, b) => Number(a.slice(0, -5)) - Number(b.slice(0, -5)));
  } catch {
    return null;
  }
  const keys: [number, number, string][] = [];
  const cips: number[] = [];
  for (const f of files) {
    const unit = Number(f.slice(0, -5));
    let list: unknown;
    try {
      list = JSON.parse(fs.readFileSync(path.join(dir, f), "utf8"));
    } catch {
      continue;
    }
    if (!Array.isArray(list)) continue;
    for (const row of list as unknown[][]) {
      if (!Array.isArray(row) || typeof row[0] !== "string" || typeof row[3] !== "string") continue;
      const level = DEGREE_LEVELS.indexOf(row[1] as (typeof DEGREE_LEVELS)[number]);
      const cip = cipRow.get(row[3]);
      if (level < 0 || cip === undefined) continue;
      keys.push([unit, level, normalize(row[0])]);
      cips.push(cip);
    }
  }
  return { keys, cips };
}

export function buildDegrees(stage: Stage, ctx: OccContext, root: string): { tables: TableWriter[]; summary: Record<string, unknown> } {
  const cips = stage.sheet("ent", "degrees/cip_codes");
  const C = cips.rows.length;
  const codes = cips.rows.map((r) => r[cips.at("cip")]);
  const cipRow = new Map(codes.map((c, i) => [c, i]));

  const majorSheet = stage.sheet("occ", "nyfed_majors");
  const majors = majorSheet.rows.map((r) => r[majorSheet.at("major")]);
  const majorRow = new Map(majors.map((m, i) => [m, i]));
  const mcol = (f: string): Float32Array => Float32Array.from(majorSheet.rows.map((r) => num(r[majorSheet.at(f)])));
  const unemployment = mcol("unemployment_rate");
  const under = mcol("underemployment_rate");
  const overall = majors.findIndex((m) => /^overall|^all majors/i.test(m));
  const rankable = (col: Float32Array): Float32Array => {
    const copy = col.slice();
    if (overall >= 0) copy[overall] = NaN;
    return percentileRanks(copy);
  };
  const major = new TableWriter("major", { rows: majors.length, meta: { overall } });
  major.strings("name", majors);
  major.col("unemployment", unemployment).col("underemployment", under).col("wageEarly", mcol("median_wage_early")).col("wageMid", mcol("median_wage_mid")).col("unemploymentRank", rankable(unemployment)).col("underemploymentRank", rankable(under));

  const cipMajor = new Int16Array(C).fill(-1);
  stage.scan("occ", "cip_nyfed", (r, at) => {
    const c = cipRow.get(r[at("cip")]);
    const m = majorRow.get(r[at("major")]);
    if (c !== undefined && m !== undefined) cipMajor[c] = m;
  });
  const cip = new TableWriter("cip", { rows: C });
  cip.strings("code", codes).strings("title", cips.rows.map((r) => r[cips.at("site_name")] || r[cips.at("cip_title")]));
  cip.index("byCode", C, (i, k) => k.add(codes[i]));
  cip.col("major", cipMajor);
  for (const [f, nm] of [["awards_associate", "awardsA"], ["awards_bachelor", "awardsB"], ["awards_master", "awardsM"], ["awards_doctorate", "awardsD"]]) cip.col(nm, Uint32Array.from(cips.rows.map((r) => num(r[cips.at(f)]) || 0)));

  const pk: [number, number, string][] = [];
  const pc: number[] = [];
  const pa: number[] = [];
  const schoolState = new Map<number, number>();
  let noCip = 0;
  stage.scan("ent", "degrees/school_programs", (r, at) => {
    const unit = num(r[at("unitid")]);
    const s = stateIndex(r[at("state")]);
    if (s >= 0) schoolState.set(unit, s);
    const c = cipRow.get(r[at("cip")]);
    if (c === undefined) {
      noCip++;
      return;
    }
    pk.push([unit, DEGREE_LEVELS.indexOf(r[at("level")] as (typeof DEGREE_LEVELS)[number]), r[at("program_norm")]]);
    pc.push(c);
    pa.push(Math.min(65535, num(r[at("awards")]) || 0));
  });
  const served = programsOfIndex(root, cipRow);
  let programSource = "stage";
  let disagree = 0;
  if (served && served.keys.length) {
    const staged = new Map<string, number>();
    pk.forEach((k, i) => staged.set(`${k[0]}|${k[1]}|${k[2]}`, i));
    const awardsOf: number[] = [];
    let missing = 0;
    served.keys.forEach((k, i) => {
      const at = staged.get(`${k[0]}|${k[1]}|${k[2]}`);
      if (at === undefined) missing++;
      else if (pc[at] !== served.cips[i]) disagree++;
      awardsOf.push(at === undefined ? 0 : pa[at]);
    });
    if (disagree || missing || served.keys.length !== pk.length) stage.warn("ent/degrees/school_programs", `the built index and the staged table differ: ${disagree} programs with another CIP code, ${missing} only in the index, ${pk.length - (served.keys.length - missing)} only in the stage; rebuild whichever is older with node scripts/data/build.mjs or the degrees group of scripts/ingest/ent/refresh.sh`);
    pk.length = 0;
    pc.length = 0;
    pa.length = 0;
    served.keys.forEach((k, i) => {
      pk.push(k);
      pc.push(served.cips[i]);
      pa.push(awardsOf[i]);
    });
    programSource = "index";
  } else if (served) stage.warn("data/dist/p", "the built index carries no CIP codes; programs come from the staged table");
  const program = new TableWriter("program", { rows: pk.length, meta: { source: programSource } });
  const pdup = program.index("byKey", pk.length, (i, k) => k.int(pk[i][0]).int(pk[i][1]).add(pk[i][2]), { duplicates: "first" });
  program.col("cip", Uint16Array.from(pc)).col("awards", Uint16Array.from(pa));
  const nk: string[] = [];
  const nc: number[] = [];
  stage.scan("ent", "degrees/program_names", (r, at) => {
    const c = cipRow.get(r[at("cip")]);
    if (c === undefined) return;
    nk.push(r[at("name_norm")]);
    nc.push(c);
  });
  program.index("byName", nk.length, (i, k) => k.add(nk[i]), { rows: nc, duplicates: "first" });

  const fk: [number, number][] = [];
  const fit: number[] = [];
  const recent: number[] = [];
  const all: number[] = [];
  const lift: number[] = [];
  const dest: number[] = [];
  const cross: number[] = [];
  stage.scan("ent", "degrees/cip_soc_fit", (r, at) => {
    const c = cipRow.get(r[at("cip")]);
    const s = ctx.rowOf.get(r[at("soc")]);
    if (c === undefined || s === undefined) return;
    fk.push([c, s]);
    fit.push(num(r[at("fit")]));
    recent.push(num(r[at("share_recent_pct")]));
    all.push(num(r[at("share_all_pct")]));
    lift.push(num(r[at("lift")]));
    dest.push(Math.min(65535, num(r[at("destination_rank")]) || 0));
    cross.push(r[at("in_crosswalk")] === "1" ? 1 : 0);
  });
  const fitTable = new TableWriter("fit", { rows: fk.length });
  fitTable.index("byKey", fk.length, (i, k) => k.int(fk[i][0]).int(fk[i][1]));
  fitTable.col("fit", Float32Array.from(fit)).col("shareRecent", Float32Array.from(recent)).col("shareAll", Float32Array.from(all)).col("lift", Float32Array.from(lift)).col("rank", Uint16Array.from(dest)).col("crosswalk", Uint8Array.from(cross));

  const sk: [number, string, number][] = [];
  const e1: number[] = [];
  const e4: number[] = [];
  const n1: number[] = [];
  stage.scan("occ", "scorecard_fos", (r, at) => {
    const a = num(r[at("earn_mdn_1yr")]);
    const b = num(r[at("earn_mdn_4yr")]);
    const c5 = num(r[at("earn_mdn_5yr")]);
    if (!(a > 0) && !(b > 0) && !(c5 > 0)) return;
    sk.push([num(r[at("unitid")]), r[at("cip4")], num(r[at("credlev")])]);
    e1.push(a);
    e4.push(b > 0 ? b : c5);
    n1.push(num(r[at("earn_n_1yr")]) || 0);
  });
  const fos = new TableWriter("fos", { rows: sk.length });
  fos.index("byKey", sk.length, (i, k) => k.int(sk[i][0]).add(sk[i][1]).int(sk[i][2]), { duplicates: "first" });
  fos.col("earn1", Float32Array.from(e1)).col("earn4", Float32Array.from(e4)).col("n1", Uint32Array.from(n1));
  const nat: [string, number][] = [];
  const nm1: number[] = [];
  const np25: number[] = [];
  const np75: number[] = [];
  const nm4: number[] = [];
  stage.scan("occ", "scorecard_fos_national", (r, at) => {
    nat.push([r[at("cip4")], num(r[at("credlev")])]);
    nm1.push(num(r[at("earn_mdn_1yr")]));
    np25.push(num(r[at("earn_p25_1yr")]));
    np75.push(num(r[at("earn_p75_1yr")]));
    const b = num(r[at("earn_mdn_4yr")]);
    nm4.push(b > 0 ? b : num(r[at("earn_mdn_5yr")]));
  });
  fos.index("national", nat.length, (i, k) => k.add(nat[i][0]).int(nat[i][1]), { duplicates: "first" });
  fos.col("natEarn1", Float32Array.from(nm1)).col("natP25", Float32Array.from(np25)).col("natP75", Float32Array.from(np75)).col("natEarn4", Float32Array.from(nm4));

  const units = new Map<number, number>();
  const unitIds: number[] = [];
  const add = (u: number): number => {
    let i = units.get(u);
    if (i === undefined) {
      i = unitIds.length;
      units.set(u, i);
      unitIds.push(u);
    }
    return i;
  };
  for (const u of schoolState.keys()) add(u);
  const inst = stage.sheet("occ", "scorecard_institution");
  for (const r of inst.rows) add(num(r[inst.at("unitid")]));
  const U = unitIds.length;
  const sState = new Uint8Array(U).fill(255);
  for (const [u, s] of schoolState) sState[units.get(u) as number] = s;
  const admit = nan(U);
  const earn10 = nan(U);
  const earn1 = nan(U);
  const completion = nan(U);
  const sat = nan(U);
  for (const r of inst.rows) {
    const i = units.get(num(r[inst.at("unitid")])) as number;
    const s = stateIndex(r[inst.at("state")]);
    if (s >= 0 && sState[i] === 255) sState[i] = s;
    admit[i] = num(r[inst.at("adm_rate")]);
    earn10[i] = num(r[inst.at("earn_mdn_10yr_entry")]);
    earn1[i] = num(r[inst.at("earn_mdn_1yr")]);
    completion[i] = num(r[inst.at("completion_4yr")]);
    sat[i] = num(r[inst.at("sat_avg")]);
  }
  const school = new TableWriter("school", { rows: U });
  school.index("byUnit", U, (i, k) => k.int(unitIds[i]));
  school.col("unitid", Uint32Array.from(unitIds)).col("state", sState).col("admit", admit).col("earn10", earn10).col("earn1", earn1).col("completion", completion).col("sat", sat);
  school.col("earn10Rank", percentileRanks(earn10)).col("admitRank", percentileRanks(admit));
  let named = 0;
  let version = "";
  try {
    const dist = path.join(root, "data", "dist");
    version = (JSON.parse(fs.readFileSync(path.join(dist, "manifest.json"), "utf8")) as { v?: string }).v ?? "";
    const rows = (JSON.parse(fs.readFileSync(path.join(dist, "schools.json"), "utf8")) as { rows: [number, string, string, string, string[], number][] }).rows;
    const sorted = rows.slice().sort((a, b) => b[5] - a[5] || a[0] - b[0]);
    const keys: string[] = [];
    const targets: number[] = [];
    for (const r of sorted) {
      const i = units.get(r[0]);
      if (i === undefined) continue;
      const k = normalize(r[1]);
      if (k) {
        keys.push(k);
        targets.push(i);
      }
    }
    for (const r of sorted) {
      const i = units.get(r[0]);
      if (i === undefined) continue;
      for (const a of r[4]) {
        const k = normalize(a);
        if (k) {
          keys.push(k);
          targets.push(i);
        }
      }
    }
    named = school.index("byName", keys.length, (i, k) => k.add(keys[i]), { rows: targets, duplicates: "first" }).entries;
    school.index("byCanon", keys.length, (i, k) => k.add(canon(keys[i])), { rows: targets, duplicates: "first" });
  } catch {
    stage.warn("data/dist/schools.json", "school names could not be read; schools resolve by id only");
    school.index("byName", 0, () => {});
    school.index("byCanon", 0, () => {});
  }
  school.meta = { siteIndex: version };

  if (noCip > 10000) stage.warn("ent/degrees/school_programs", `${noCip} programs without a CIP code`);
  return {
    tables: [cip, major, program, fitTable, fos, school],
    summary: { cipCodes: C, majors: majors.length, programs: pk.length, programsFrom: programSource, programsDifferingFromStage: disagree, programsShared: pdup.duplicates, programsWithoutCip: noCip, programNames: nk.length, fitPairs: fk.length, schoolFieldCells: sk.length, schools: U, schoolNames: named, siteIndex: version },
  };
}
