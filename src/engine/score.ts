import { areaWage, blank, clamp, earnedShare, keepShare, midpointScale, position, rescore, runway, stateWage, type Params, type Position, type Runway } from "./model";
import type { Ref } from "./ref";
import type { CompanyMatch, DegreeMatch, PlaceMatch, RoleMatch, SchoolMatch } from "./resolve";
import { KIND_DETAILED, SPAN_HOURS } from "./schema";
import { Key } from "./store";

export const CAPS = { company: 10, place: 5, person: 10, companyPay: 3, placeWage: 6 } as const;
export const WEIGHTS = {
  adoption: 4,
  cuts: 3,
  warnNotice: 1,
  warnRising: 0.5,
  exitFiling: 1,
  cutsWithAi: 0.5,
  hiring: 3,
  filingTrend: 2,
  entryListings: 1,
  openPostings: 0.5,
  placeAdoption: 2.5,
  unemployment: 1,
  postings: 0.75,
  fit: 3,
  major: 1.5,
  fieldEarnings: 1.5,
  schoolEarnings: 1,
  gpa: 2,
  gpaMissing: 0.5,
  experienceNone: 1.5,
  experienceYear: 1,
  experienceKnown: 0.9,
  experienceOther: 0.45,
  experienceFloor: -3,
  credentialShort: 1,
  credentialOver: 0.5,
} as const;
export const GPA_PIVOT = 3.3;
export const GPA_SPAN = 0.7;
export const WARN_RISING = 1.5;
export const MIN_TREND_BASE = 10;
export const MIN_TREND_BASE_ALL = 20;
export const ABSENT_FIT = 0.1;
const NONE16 = 0xffff;
const CREDLEV = [2, 3, 5, 6];
const DEGREE_RANK = [5, 6, 7, 8];
const LOG2_HALF_MORE = Math.log2(1.5);

export type CompanyMod = {
  points: number;
  raw: number;
  industry: number;
  byNaics: boolean;
  aiUse: number;
  adoption: number;
  cuts: number;
  hiring: number;
  pay: number;
  payRow: number;
  payGeo: string;
  trendRow: number;
  trendBase: number;
  trendLast: number;
  trendOwn: boolean;
  openRow: number;
  entryOpen: number;
};

export type PlaceMod = {
  points: number;
  raw: number;
  wage: number;
  wageBasis: "area" | "state" | "none";
  wageDelta: number;
  aiUse: number;
  aiBasis: "metro" | "state" | "none";
  adoption: number;
  market: number;
};

export type PersonMod = {
  points: number;
  raw: number;
  fit: number;
  fitRow: number;
  fitValue: number;
  major: number;
  majorRow: number;
  earnings: number;
  fosRow: number;
  fosNational: number;
  earnPeriod: 1 | 4;
  schoolRank: number;
  gpa: number;
  experience: number;
  known: number;
  credential: number;
  tenure: number;
  earned: number;
  standing: number;
};

export type Scored = {
  position: Position;
  local: Position;
  company: CompanyMod;
  place: PlaceMod;
  person: PersonMod;
  total: number;
  score: number;
  parts: { position: number; company: number; place: number; person: number };
  have: boolean;
  runway: Runway | null;
};

export type PersonInput = { gpa: number | null; years: number | undefined; pastKnown: number; pastOther: number; have?: boolean };

export class Scorer {
  private readonly ref: Ref;
  private readonly key = new Key();
  private readonly scratch = blank();

  constructor(ref: Ref) {
    this.ref = ref;
  }

  private rescore(base: Position, wage: number, p: Params): number {
    return rescore(this.ref, base, wage, p, this.scratch);
  }

  private placeMod(place: PlaceMatch, base: Position, p: Params, local: Position): PlaceMod {
    const ref = this.ref;
    const m: PlaceMod = { points: 0, raw: 0, wage: NaN, wageBasis: "none", wageDelta: 0, aiUse: NaN, aiBasis: "none", adoption: 0, market: 0 };
    Object.assign(local, base);
    if (place.state < 0) return m;
    let wage = areaWage(ref, base.occ, base.level, place.area, p);
    if (wage === wage) m.wageBasis = "area";
    else {
      wage = stateWage(ref, base.occ, base.level, place.state, p);
      if (wage === wage) m.wageBasis = "state";
    }
    if (wage === wage) {
      m.wage = wage;
      rescore(ref, base, wage, p, local);
      m.wageDelta = clamp(local.score - base.score, -CAPS.placeWage, CAPS.placeWage);
    }
    const national = ref.model.nationalAiUse;
    let use = place.metro >= 0 ? ref.metroAiUse[place.metro] : NaN;
    if (use === use && use > 0) m.aiBasis = "metro";
    else {
      use = ref.state.aiUse[place.state];
      if (use === use && use > 0) m.aiBasis = "state";
    }
    if (m.aiBasis !== "none") {
      m.aiUse = use;
      m.adoption = WEIGHTS.placeAdoption * clamp(Math.log2(use / national), -1, 1);
    }
    const change = ref.state.unempChange[place.state];
    const postings = ref.state.postingsYoy[place.state];
    if (change === change) m.market += WEIGHTS.unemployment * clamp(change, -1, 1);
    if (postings === postings) m.market += WEIGHTS.postings * clamp(-postings / 10, -1, 1);
    m.raw = clamp(m.adoption + m.market, -CAPS.place, CAPS.place);
    m.points = m.wageDelta + m.raw * midpointScale(base.score);
    return m;
  }

  private companyMod(c: CompanyMatch, role: RoleMatch, place: PlaceMatch, base: Position, local: Position, p: Params): CompanyMod {
    const ref = this.ref;
    const m: CompanyMod = { points: 0, raw: 0, industry: -1, byNaics: false, aiUse: NaN, adoption: 0, cuts: 0, hiring: 0, pay: 0, payRow: -1, payGeo: "", trendRow: -1, trendBase: 0, trendLast: 0, trendOwn: false, openRow: -1, entryOpen: 0 };
    const row = c.row;
    if (row < 0) return m;
    const col = ref.c;
    m.byNaics = c.named && col.industry[row] >= 0;
    m.industry = m.byNaics ? col.industry[row] : col.sectorRow[row];
    if (m.industry >= 0) {
      const use = ref.industry.aiUse[m.industry];
      if (use === use && use > 0) {
        m.aiUse = use;
        m.adoption = WEIGHTS.adoption * clamp(Math.log2(use / ref.model.nationalAiUse), -1, 1);
      }
    }
    if (c.named) {
      let cuts = 0;
      if (col.warnWorkers12[row] > 0) {
        cuts += WEIGHTS.warnNotice;
        if (col.warnWorkers12[row] > WARN_RISING * col.warnWorkersPrior[row]) cuts += WEIGHTS.warnRising;
      }
      if (col.secExits12[row] > 0) cuts += WEIGHTS.exitFiling;
      if (col.secCutsAi[row] > 0) cuts += WEIGHTS.cutsWithAi;
      m.cuts = Math.min(WEIGHTS.cuts, cuts);

      const soc = role.soc >= 0 && role.degraded === 0 ? role.soc : -1;
      const years = ref.trendYears.length;
      const read = (r: number): [number, number] => {
        const f = ref.trendFilings;
        const at = r * years;
        return [(f[at + years - 4] + f[at + years - 3] + f[at + years - 2]) / 3, f[at + years - 1]];
      };
      let hiring = 0;
      if (years >= 4) {
        let tr = soc >= 0 ? ref.trendByKey.get(this.key.reset().int(row).int(soc)) : -1;
        let own = tr >= 0;
        let series = tr >= 0 ? read(tr) : [0, 0];
        if (!(series[0] >= MIN_TREND_BASE)) {
          tr = ref.trendByKey.get(this.key.reset().int(row).int(NONE16));
          own = false;
          series = tr >= 0 ? read(tr) : [0, 0];
          if (!(series[0] >= MIN_TREND_BASE_ALL)) tr = -1;
        }
        if (tr >= 0) {
          m.trendRow = tr;
          m.trendOwn = own;
          m.trendBase = series[0];
          m.trendLast = series[1];
          hiring += WEIGHTS.filingTrend * clamp(-Math.log2(Math.max(series[1], 0.5) / series[0]), -1, 1);
        }
      }
      m.entryOpen = col.entryNewGradOpen[row] + col.entryInternOpen[row];
      if (base.level <= 1 && m.entryOpen > 0) hiring -= WEIGHTS.entryListings;
      if (soc >= 0) {
        const or = ref.openByKey.get(this.key.reset().int(row).int(soc));
        if (or >= 0) {
          let any = 0;
          for (let k = 0; k < 6; k++) any += ref.openPostings[or * 6 + k];
          if (any > 0) {
            m.openRow = or;
            hiring -= WEIGHTS.openPostings;
          }
        }
      }
      m.hiring = clamp(hiring, -WEIGHTS.hiring, WEIGHTS.hiring);

      if (soc >= 0) {
        let pr = -1;
        let geo = "";
        if (place.state >= 0) {
          geo = `S:${ref.stateCode(place.state)}`;
          pr = ref.payByKey.get(this.key.reset().int(row).int(soc).add(geo));
        }
        if (pr < 0) {
          geo = "US";
          pr = ref.payByKey.get(this.key.reset().int(row).int(soc).add(geo));
        }
        if (pr >= 0) {
          const premium = ref.pay.premium[pr];
          if (premium === premium) {
            m.payRow = pr;
            m.payGeo = geo;
            m.pay = clamp(this.rescore(local, local.wage * (1 + clamp(premium, -60, 200) / 100), p) - local.score, -CAPS.companyPay, CAPS.companyPay);
          }
        }
      }
    }
    m.raw = clamp(m.adoption + m.cuts + m.hiring, -CAPS.company, CAPS.company);
    m.points = m.pay + m.raw * midpointScale(base.score);
    return m;
  }

  private personMod(role: RoleMatch, school: SchoolMatch, degree: DegreeMatch, input: PersonInput, base: Position): PersonMod {
    const ref = this.ref;
    const m: PersonMod = { points: 0, raw: 0, fit: 0, fitRow: -1, fitValue: NaN, major: 0, majorRow: -1, earnings: 0, fosRow: -1, fosNational: -1, earnPeriod: 1, schoolRank: NaN, gpa: 0, experience: 0, known: input.pastKnown, credential: 0, tenure: 0, earned: 1, standing: 0 };
    const occ = base.occ;
    const have = input.have === true;
    if (degree.cip >= 0 && !have) {
      if (role.soc >= 0 && role.degraded === 0) {
        m.fitRow = ref.fitByKey.get(this.key.reset().int(degree.cip).int(role.soc));
        m.fitValue = m.fitRow >= 0 ? ref.fit.fit[m.fitRow] : ABSENT_FIT;
        if (m.fitValue === m.fitValue) m.fit = WEIGHTS.fit * clamp(1 - 2 * m.fitValue, -1, 1);
      }
      const major = ref.cipMajor[degree.cip];
      if (major >= 0) {
        const rank = ref.major.underemploymentRank[major];
        if (rank === rank) {
          m.majorRow = major;
          m.major = WEIGHTS.major * (2 * rank - 1);
        }
      }
      if (school.row >= 0) {
        const code = ref.cipCode.get(degree.cip).slice(0, 5);
        const cred = CREDLEV[degree.level >= 0 ? degree.level : 1];
        const fr = ref.fosByKey.get(this.key.reset().int(school.unitid).add(code).int(cred));
        const nr = ref.fosNational.get(this.key.reset().add(code).int(cred));
        if (fr >= 0 && nr >= 0) {
          let mine = ref.fos.earn1[fr];
          let all = ref.fos.natEarn1[nr];
          let period: 1 | 4 = 1;
          if (!(mine > 0 && all > 0)) {
            mine = ref.fos.earn4[fr];
            all = ref.fos.natEarn4[nr];
            period = 4;
          }
          if (mine > 0 && all > 0) {
            m.fosRow = fr;
            m.fosNational = nr;
            m.earnPeriod = period;
            m.earnings = WEIGHTS.fieldEarnings * clamp(-Math.log2(mine / all) / LOG2_HALF_MORE, -1, 1);
          }
        }
      }
    }
    if (m.fosRow < 0 && school.row >= 0 && !have) {
      const rank = ref.school.earn10Rank[school.row];
      if (rank === rank) {
        m.schoolRank = rank;
        m.earnings = WEIGHTS.schoolEarnings * (1 - 2 * rank);
      }
    }
    const gpa = input.gpa !== null && Number.isFinite(input.gpa) ? input.gpa : null;
    const years = input.years !== undefined && Number.isFinite(input.years) && input.years >= 0 ? input.years : undefined;
    const listed = WEIGHTS.experienceKnown * input.pastKnown + WEIGHTS.experienceOther * input.pastOther;
    if (have) m.experience = years !== undefined ? clamp(WEIGHTS.experienceNone - WEIGHTS.experienceYear * years, WEIGHTS.experienceFloor, WEIGHTS.experienceNone) : clamp(-listed, WEIGHTS.experienceFloor, 0);
    else {
      m.gpa = gpa === null ? WEIGHTS.gpaMissing : WEIGHTS.gpa * clamp((GPA_PIVOT - Math.min(gpa, 4)) / GPA_SPAN, -1, 1);
      m.experience = years !== undefined ? clamp(WEIGHTS.experienceNone - WEIGHTS.experienceYear * years, WEIGHTS.experienceFloor, WEIGHTS.experienceNone) : clamp(WEIGHTS.experienceNone - listed, WEIGHTS.experienceFloor, WEIGHTS.experienceNone);
    }
    const need = ref.occEduRank[occ];
    if (!have && degree.level >= 0 && need > 0 && ref.occKind[occ] === KIND_DETAILED) {
      const gap = need - DEGREE_RANK[degree.level];
      m.credential = gap > 0 ? Math.min(2, gap) * WEIGHTS.credentialShort : Math.max(-2, gap) * WEIGHTS.credentialOver;
    }
    m.raw = clamp(m.fit + m.major + m.earnings + m.gpa + m.experience + m.credential, -CAPS.person, CAPS.person);
    m.tenure = years !== undefined ? years : listed;
    m.earned = have && years === undefined ? 1 : earnedShare(m.tenure);
    if (base.book > 0 && base.own > 0 && m.earned < 1) m.standing = base.open * (keepShare(base.seat, base.book, base.own * m.earned) - base.keep);
    m.points = m.raw * midpointScale(base.score) + m.standing;
    return m;
  }

  score(role: RoleMatch, company: CompanyMatch, school: SchoolMatch, degree: DegreeMatch, place: PlaceMatch, input: PersonInput, p: Params): Scored {
    const base = blank();
    position(this.ref, role.occ, role.level, p, base);
    const local = blank();
    const pl = this.placeMod(place, base, p, local);
    const co = this.companyMod(company, role, place, base, local, p);
    const pe = this.personMod(role, school, degree, input, base);
    let total = base.score + pl.points + co.points + pe.points;
    if (total < 0 || total > 100) {
      const target = clamp(total, 0, 100);
      const moved = pl.points + co.points + pe.points;
      const k = moved !== 0 ? (target - base.score) / moved : 0;
      pl.points *= k;
      co.points *= k;
      pe.points *= k;
      total = target;
    }
    const score = Math.round(total);
    const exact = [base.score, co.points, pl.points, pe.points];
    const parts = exact.map((v) => Math.round(v) + 0);
    let drift = score - (parts[0] + parts[1] + parts[2] + parts[3]);
    for (let guard = 0; drift !== 0 && guard < 8; guard++) {
      let pick = 1;
      let best = -Infinity;
      for (let i = 1; i < 4; i++) {
        const lean = drift > 0 ? exact[i] - parts[i] : parts[i] - exact[i];
        if (lean > best) {
          best = lean;
          pick = i;
        }
      }
      parts[pick] += drift > 0 ? 1 : -1;
      drift += drift > 0 ? -1 : 1;
    }
    const have = input.have === true;
    return { position: base, local, company: co, place: pl, person: pe, total, score, parts: { position: parts[0], company: parts[1], place: parts[2], person: parts[3] }, have, runway: have ? runway(this.ref, base, p, this.scratch) : null };
  }

  national(occ: number, level: number, p: Params, out: Position = blank()): number {
    return position(this.ref, occ, level, p, out);
  }

  spanHours(span: number, task: number): number {
    return span === 0 ? task : Math.max(SPAN_HOURS[span], task);
  }
}
