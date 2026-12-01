import { LEVELS, STATES, TIERS } from "./schema";
import { Key, Strings, openRef, type Index, type RefSet, type Table } from "./store";
import { TitleResolver } from "./titles";

export type TierInfo = { tier: (typeof TIERS)[number]; model: string; name: string; lagDays: number; input: number; output: number; blended: number; costPerHour: number };
export type FrontierPoint = { value: number; model: string; date: string; prior: number; priorDate: string };

export type ModelMeta = {
  asOf: string;
  horizon: { hours: number; p80Hours: number; measured: string; model: string; doublingDays: number; doublingLow?: number; doublingHigh?: number; slope: number; exponent: number };
  tokens: { perHour: number; spreadLog10: number; outputShare: number };
  tiers: TierInfo[];
  levelMix: number[][];
  nationalAiUse: number;
  frontier: Record<string, FrontierPoint>;
  horizons: { model: string; date: string; hours: number }[];
  priceThen: { model: string; date: string; blended: number } | null;
  sources: Record<string, { name: string; date: string }>;
};

function f32(t: Table, names: readonly string[]): Record<string, Float32Array> {
  const out: Record<string, Float32Array> = {};
  for (const n of names) out[n] = t.f32(n);
  return out;
}

const OCC_F32 = ["emp", "x", "dig", "ltask", "cons", "theory", "usage", "dis", "theta", "jz", "chg", "wageMed", "lv1", "lv2", "lv3", "lv4", "pocc", "costF", "costM", "costC", "consC", "thetaRank", "topGamma", "cover", "topShare", "safeShare", "aeiObs", "msft", "beta", "phys", "openings", "license", "telework", "p10", "p25", "p75", "p90", "youngGap", "youngShare22", "youngShare25", "gradPerOpening", "gradBachelors", "autoPct", "savedShare", "lca23", "lca26", "postYoy", "postBase"] as const;
const INDUSTRY_F32 = ["aiUse", "aiNext", "aiChange", "aiHeadcountDown", "aiHiringDown", "openings", "openingsYearAgo", "hires", "hiresYearAgo", "layoffs", "layoffsYearAgo", "empYoy", "emp3y", "cuts12", "cutsYtd", "cutsYtdPrior"] as const;
const STATE_F32 = ["unemp", "unempYearAgo", "unempChange", "aiUse", "aiNext", "aiChange", "postings", "postingsYoy", "empYoy", "wageYoy", "claimsYoy", "warnWorkers12", "warnWorkersPrior", "warnPer100k", "lqInfo", "lqProf", "lqSoftware", "hires", "hiresYearAgo", "usageIndex", "aiUseRank"] as const;

const OCC_F32_LATER = ["seatCare", "seatHeld", "book", "machQ", "mach", "machReady", "deploy", "careImp", "relImp", "advImp", "careIdx", "advIdx", "licShare"] as const;

export type OccCols = Record<(typeof OCC_F32)[number] | (typeof OCC_F32_LATER)[number], Float32Array>;
export type IndustryCols = Record<(typeof INDUSTRY_F32)[number], Float32Array>;
export type StateCols = Record<(typeof STATE_F32)[number], Float32Array>;

export class Ref {
  readonly set: RefSet;
  readonly id: string;
  readonly asOf: string;
  readonly asOfDay: number;
  readonly bytes: number;
  readonly loadMs: number;
  readonly model: ModelMeta;
  readonly sources: Record<string, string>;

  readonly occRows: number;
  readonly detailed: number;
  readonly allRow: number;
  readonly occ: OccCols;
  readonly occSoc: string[];
  readonly occTitle: string[];
  readonly occLower: string[];
  readonly occKind: Uint8Array;
  readonly occMinor: Uint16Array;
  readonly occMajor: Uint16Array;
  readonly occBlsRank: Uint8Array;
  readonly occMeasures: Uint8Array;
  readonly occLicenseOwn: Uint8Array;
  readonly occEduRank: Uint8Array;
  readonly occFill: { x: Uint8Array; cons: Uint8Array; theta: Uint8Array; wage: Uint8Array; chg: Uint8Array; jz: Uint8Array };
  readonly occTopTask: Strings;
  readonly occSafeTask: Strings;
  readonly occFactor: Strings;
  readonly occPostSector: Strings;
  readonly occGrade: Int8Array;
  readonly occLicBasis: Uint8Array;
  readonly occPremiumGround: Strings;
  readonly occPremiumView: Strings;
  readonly occMachFactor: Strings;
  readonly occBySoc: Index;
  readonly thetaMin: number;
  readonly usagePeriod: string;
  readonly postingsAsOf: string;

  readonly areaCount: number;
  readonly areaLv: Uint16Array;
  readonly areaGeo: Uint8Array;
  readonly areaName: Strings;
  readonly stateLv: Float32Array;
  readonly stateMed: Float32Array;
  readonly stateLq: Float32Array;

  readonly roleByNorm: Index;
  readonly roleSoc: Uint16Array;
  readonly roleLevel: Uint8Array;
  readonly roleExplicit: Uint8Array;
  readonly roleFamily: Uint8Array;
  readonly roleConfidence: Float32Array;
  readonly roleMinorP: Float32Array;
  readonly roleIsTitle: Uint8Array;
  readonly roleWeight: Uint8Array;
  readonly roleTitle: Strings;
  readonly roleRows: number;
  readonly titles: TitleResolver;

  readonly industryByCode: Index;
  readonly industry: IndustryCols;
  readonly industryTitle: Strings;
  readonly industryBtos: Strings;
  readonly industryChallenger: Strings;
  readonly nationalRow: number;

  readonly company: Table;
  readonly companyByNorm: Index;
  readonly companyByAlias: Index;
  readonly companyName: Strings;
  readonly c: {
    sector: Uint8Array;
    conf: Float32Array;
    weight: Uint8Array;
    hq: Uint8Array;
    industry: Int32Array;
    sectorRow: Int32Array;
    warnNotices12: Uint32Array;
    warnWorkers12: Uint32Array;
    warnWorkersPrior: Uint32Array;
    warnNotices2019: Uint32Array;
    warnWorkers2019: Uint32Array;
    warnLastDate: Uint32Array;
    warnLastWorkers: Uint32Array;
    warnLastState: Uint8Array;
    warnLargest: Uint32Array;
    warnLargestDate: Uint32Array;
    warnConf: Float32Array;
    secRegistrant: Uint8Array;
    secCuts: Uint16Array;
    secCutsAi: Uint16Array;
    secCutsFloor: Uint8Array;
    secCutsLast: Uint32Array;
    secExits: Uint16Array;
    secExits12: Uint16Array;
    secExitLast: Uint32Array;
    headcount: Float32Array;
    headcountDate: Uint32Array;
    headcountPrior: Float32Array;
    headcountPriorDate: Uint32Array;
    eliminated: Float32Array;
    eliminatedDate: Uint32Array;
    atsPostings: Uint32Array;
    atsJunior: Float32Array;
    atsAiShare: Float32Array;
    atsDate: Uint32Array;
    atsConf: Float32Array;
    entryNewGrad: Uint16Array;
    entryNewGradOpen: Uint16Array;
    entryIntern: Uint16Array;
    entryInternOpen: Uint16Array;
    entryLast: Uint32Array;
  };
  readonly trendByKey: Index;
  readonly trendFilings: Uint32Array;
  readonly trendYears: number[];
  readonly payByKey: Index;
  readonly pay: { wage: Float32Array; p25: Float32Array; p75: Float32Array; market: Float32Array; premium: Float32Array; filings: Uint32Array; level1: Float32Array };
  readonly payWindow: string;
  readonly openByKey: Index;
  readonly openPostings: Uint16Array;

  readonly state: StateCols;
  readonly stateName: string[];
  readonly stateMeta: { unemp: string; ai: string; postings: string; warn: string; usagePeriod: string };
  readonly metroByCbsa: Index;
  readonly metroTitle: Strings;
  readonly metroState: Uint8Array;
  readonly metroArea: Int32Array;
  readonly metroUnemp: Float32Array;
  readonly metroAiUse: Float32Array;
  readonly metroPostingsYoy: Float32Array;
  readonly placeByName: Index;
  readonly placeDisplay: Strings;
  readonly placeState: Uint8Array;
  readonly placeMetro: Int32Array;
  readonly placeKind: Uint8Array;

  readonly cipByCode: Index;
  readonly cipTitle: Strings;
  readonly cipCode: Strings;
  readonly cipMajor: Int16Array;
  readonly cipAwards: Uint32Array[];
  readonly majorName: string[];
  readonly major: { unemployment: Float32Array; underemployment: Float32Array; wageEarly: Float32Array; unemploymentRank: Float32Array; underemploymentRank: Float32Array };
  readonly programByKey: Index;
  readonly programByName: Index;
  readonly programCip: Uint16Array;
  readonly programAwards: Uint16Array;
  readonly fitByKey: Index;
  readonly fit: { fit: Float32Array; shareRecent: Float32Array; shareAll: Float32Array; lift: Float32Array; rank: Uint16Array; crosswalk: Uint8Array };
  readonly fosByKey: Index;
  readonly fosNational: Index;
  readonly fos: { earn1: Float32Array; earn4: Float32Array; n1: Uint32Array; natEarn1: Float32Array; natP25: Float32Array; natP75: Float32Array; natEarn4: Float32Array };
  readonly schoolByUnit: Index;
  readonly schoolByName: Index;
  readonly school: { unitid: Uint32Array; state: Uint8Array; admit: Float32Array; earn10: Float32Array; earn1: Float32Array; earn10Rank: Float32Array; admitRank: Float32Array };
  readonly siteIndex: string;

  constructor(set: RefSet) {
    this.set = set;
    this.id = set.id;
    this.bytes = set.bytes;
    this.loadMs = set.loadMs;
    const model = set.table("model");
    this.model = model.meta as unknown as ModelMeta;
    this.asOf = this.model.asOf;
    this.asOfDay = Math.floor(Date.parse(`${this.asOf}T00:00:00Z`) / 86_400_000);
    this.sources = {};
    for (const [k, v] of Object.entries(this.model.sources)) this.sources[k] = v.date ? `${v.name}, ${v.date}` : v.name;

    const occ = set.table("occ");
    this.occRows = occ.rows;
    this.detailed = Number(occ.meta.detailed);
    this.allRow = Number(occ.meta.all);
    this.thetaMin = Number(occ.meta.thetaMin);
    this.usagePeriod = String(occ.meta.usagePeriod ?? "");
    this.postingsAsOf = String(occ.meta.postingsAsOf ?? "");
    this.occ = f32(occ, OCC_F32) as OccCols;
    for (const name of OCC_F32_LATER) this.occ[name] = occ.has(name) ? occ.f32(name) : new Float32Array(occ.rows);
    const noText = (): Strings => new Strings(new Uint32Array(occ.rows + 1), new Uint8Array(0));
    this.occGrade = occ.has("grade") ? occ.i8("grade") : new Int8Array(occ.rows).fill(-1);
    this.occLicBasis = occ.has("licBasis") ? occ.u8("licBasis") : new Uint8Array(occ.rows);
    this.occPremiumGround = occ.has("premiumGround.off") ? occ.strings("premiumGround").keep() : noText();
    this.occPremiumView = occ.has("premiumView.off") ? occ.strings("premiumView").keep() : noText();
    this.occMachFactor = occ.has("machFactor.off") ? occ.strings("machFactor").keep() : noText();
    this.occSoc = occ.strings("soc").all();
    this.occTitle = occ.strings("title").all();
    this.occLower = this.occTitle.map((t) => t.replace(/, All Other$/, "").toLowerCase());
    this.occKind = occ.u8("kind");
    this.occMinor = occ.u16("minorRow");
    this.occMajor = occ.u16("majorRow");
    this.occBlsRank = occ.u8("blsRank");
    this.occMeasures = occ.u8("measures");
    this.occLicenseOwn = occ.u8("licenseOwn");
    this.occEduRank = occ.u8("eduRank");
    this.occFill = { x: occ.u8("xFill"), cons: occ.u8("consFill"), theta: occ.u8("thetaFill"), wage: occ.u8("lv1Fill"), chg: occ.u8("chgFill"), jz: occ.u8("jzFill") };
    this.occTopTask = occ.strings("topTask").keep();
    this.occSafeTask = occ.strings("safeTask").keep();
    this.occFactor = occ.strings("factor").keep();
    this.occPostSector = occ.strings("postSector");
    this.occBySoc = occ.index("bySoc");

    const wage = set.table("wage");
    this.areaCount = wage.rows;
    this.areaLv = wage.u16("lv");
    this.areaGeo = wage.u8("geo");
    this.areaName = wage.strings("name");
    this.stateLv = wage.f32("stateLv");
    this.stateMed = wage.f32("stateMed");
    this.stateLq = wage.f32("stateLq");

    const roles = set.table("roles");
    this.roleRows = roles.rows;
    this.roleByNorm = roles.index("byNorm");
    this.roleSoc = roles.u16("soc");
    this.roleLevel = roles.u8("level");
    this.roleExplicit = roles.u8("explicit");
    this.roleFamily = roles.u8("family");
    this.roleConfidence = roles.f32("confidence");
    this.roleMinorP = roles.f32("minorP");
    this.roleIsTitle = roles.u8("isTitle");
    this.roleWeight = roles.u8("weight");
    this.roleTitle = roles.strings("title");

    const exact = set.table("exact");
    const grams = set.table("grams");
    const spec = set.table("titlespec");
    const decode = new TextDecoder();
    const doc = JSON.parse(decode.decode(spec.raw("spec"))) as ConstructorParameters<typeof TitleResolver>[0];
    const rules = JSON.parse(decode.decode(spec.raw("rules"))) as ConstructorParameters<typeof TitleResolver>[1];
    this.titles = new TitleResolver(
      doc,
      rules,
      { index: exact.index("byCore"), nEff: exact.f32("nEff"), soc: exact.u16("soc"), p: exact.f32("p") },
      { index: grams.index("byGram"), nEff: grams.f32("nEff"), soc: grams.u16("soc"), p: grams.f32("p") },
      spec.f32("prior"),
      this.occSoc.slice(0, this.detailed),
      this.occMinor,
      this.occMajor,
    );

    const industry = set.table("industry");
    this.industryByCode = industry.index("byCode");
    this.industry = f32(industry, INDUSTRY_F32) as IndustryCols;
    this.industryTitle = industry.strings("title").keep();
    this.industryBtos = industry.strings("btos").keep();
    this.industryChallenger = industry.strings("challenger");
    this.nationalRow = this.industryByCode.get(new Key().of("US"));

    const company = set.table("company");
    this.company = company;
    this.companyByNorm = company.index("byNorm");
    this.companyByAlias = company.index("byAlias");
    this.companyName = company.strings("name").keep();
    this.c = {
      sector: company.u8("sector"),
      conf: company.f32("conf"),
      weight: company.u8("weight"),
      hq: company.u8("hq"),
      industry: company.i32("industry"),
      sectorRow: company.i32("sectorRow"),
      warnNotices12: company.u32("warnNotices12"),
      warnWorkers12: company.u32("warnWorkers12"),
      warnWorkersPrior: company.u32("warnWorkersPrior"),
      warnNotices2019: company.u32("warnNotices2019"),
      warnWorkers2019: company.u32("warnWorkers2019"),
      warnLastDate: company.u32("warnLastDate"),
      warnLastWorkers: company.u32("warnLastWorkers"),
      warnLastState: company.u8("warnLastState"),
      warnLargest: company.u32("warnLargest"),
      warnLargestDate: company.u32("warnLargestDate"),
      warnConf: company.f32("warnConf"),
      secRegistrant: company.u8("secRegistrant"),
      secCuts: company.u16("secCuts"),
      secCutsAi: company.u16("secCutsAi"),
      secCutsFloor: company.u8("secCutsFloor"),
      secCutsLast: company.u32("secCutsLast"),
      secExits: company.u16("secExits"),
      secExits12: company.u16("secExits12"),
      secExitLast: company.u32("secExitLast"),
      headcount: company.f32("headcount"),
      headcountDate: company.u32("headcountDate"),
      headcountPrior: company.f32("headcountPrior"),
      headcountPriorDate: company.u32("headcountPriorDate"),
      eliminated: company.f32("eliminated"),
      eliminatedDate: company.u32("eliminatedDate"),
      atsPostings: company.u32("atsPostings"),
      atsJunior: company.f32("atsJunior"),
      atsAiShare: company.f32("atsAiShare"),
      atsDate: company.u32("atsDate"),
      atsConf: company.f32("atsConf"),
      entryNewGrad: company.u16("entryNewGrad"),
      entryNewGradOpen: company.u16("entryNewGradOpen"),
      entryIntern: company.u16("entryIntern"),
      entryInternOpen: company.u16("entryInternOpen"),
      entryLast: company.u32("entryLast"),
    };
    const trend = set.table("companytrend");
    this.trendByKey = trend.index("byKey");
    this.trendFilings = trend.u32("filings");
    this.trendYears = (trend.meta.years as number[]) ?? [];
    const pay = set.table("companypay");
    this.payByKey = pay.index("byKey");
    this.pay = { wage: pay.f32("wage"), p25: pay.f32("p25"), p75: pay.f32("p75"), market: pay.f32("market"), premium: pay.f32("premium"), filings: pay.u32("filings"), level1: pay.f32("level1") };
    this.payWindow = String(pay.meta.window ?? "");
    const open = set.table("companyopenings");
    this.openByKey = open.index("byKey");
    this.openPostings = open.u16("postings");

    const state = set.table("state");
    this.state = f32(state, STATE_F32) as StateCols;
    this.stateName = state.strings("name").all();
    this.stateMeta = state.meta as unknown as Ref["stateMeta"];
    const metro = set.table("metro");
    this.metroByCbsa = metro.index("byCbsa");
    this.metroTitle = metro.strings("title").keep();
    this.metroState = metro.u8("state");
    this.metroArea = metro.i32("area");
    this.metroUnemp = metro.f32("unemp");
    this.metroAiUse = metro.f32("aiUse");
    this.metroPostingsYoy = metro.f32("postingsYoy");
    const place = set.table("placename");
    this.placeByName = place.index("byName");
    this.placeDisplay = place.strings("display").keep();
    this.placeState = place.u8("state");
    this.placeMetro = place.i32("metro");
    this.placeKind = place.u8("kind");

    const cip = set.table("cip");
    this.cipByCode = cip.index("byCode");
    this.cipTitle = cip.strings("title").keep();
    this.cipCode = cip.strings("code").keep();
    this.cipMajor = cip.i16("major");
    this.cipAwards = [cip.u32("awardsA"), cip.u32("awardsB"), cip.u32("awardsM"), cip.u32("awardsD")];
    const major = set.table("major");
    this.majorName = major.strings("name").all();
    this.major = { unemployment: major.f32("unemployment"), underemployment: major.f32("underemployment"), wageEarly: major.f32("wageEarly"), unemploymentRank: major.f32("unemploymentRank"), underemploymentRank: major.f32("underemploymentRank") };
    const program = set.table("program");
    this.programByKey = program.index("byKey");
    this.programByName = program.index("byName");
    this.programCip = program.u16("cip");
    this.programAwards = program.u16("awards");
    const fit = set.table("fit");
    this.fitByKey = fit.index("byKey");
    this.fit = { fit: fit.f32("fit"), shareRecent: fit.f32("shareRecent"), shareAll: fit.f32("shareAll"), lift: fit.f32("lift"), rank: fit.u16("rank"), crosswalk: fit.u8("crosswalk") };
    const fos = set.table("fos");
    this.fosByKey = fos.index("byKey");
    this.fosNational = fos.index("national");
    this.fos = { earn1: fos.f32("earn1"), earn4: fos.f32("earn4"), n1: fos.u32("n1"), natEarn1: fos.f32("natEarn1"), natP25: fos.f32("natP25"), natP75: fos.f32("natP75"), natEarn4: fos.f32("natEarn4") };
    const school = set.table("school");
    this.schoolByUnit = school.index("byUnit");
    this.schoolByName = school.index("byName");
    this.school = { unitid: school.u32("unitid"), state: school.u8("state"), admit: school.f32("admit"), earn10: school.f32("earn10"), earn1: school.f32("earn1"), earn10Rank: school.f32("earn10Rank"), admitRank: school.f32("admitRank") };
    this.siteIndex = String(school.meta.siteIndex ?? "");
    if (this.model.levelMix.length !== LEVELS.length || this.model.tiers.length !== TIERS.length || this.stateName.length !== STATES.length) throw new Error(`${set.id}: model, tiers or states do not match this engine`);
  }

  stateCode(state: number): string {
    return STATES[state] ?? "";
  }

  static open(root: string, id: string, verify = false, held?: Ref): Ref {
    return new Ref(openRef(root, id, { verify, reuse: held?.set }));
  }
}
