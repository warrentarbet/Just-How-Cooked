import type { Ref } from "./ref";
import { DEGREE_LEVELS, FAMILIES, KIND_DETAILED, STATES } from "./schema";
import { Key, type Index, type Strings } from "./store";
import { canon, norm } from "./text";

export type RoleMatch = {
  occ: number;
  soc: number;
  level: number;
  explicit: boolean;
  confidence: number;
  method: "index" | "exact" | "suffix" | "grams" | "none";
  family: number;
  degraded: 0 | 1 | 2 | 3;
  approximate: boolean;
  indexRow: number;
};

export type CompanyMatch = { row: number; confidence: number; named: boolean; display?: string; listed?: boolean; basis?: "index" | "list" | "kind" };
export type SchoolMatch = { row: number; unitid: number; state: number };
export type DegreeMatch = { cip: number; level: number; awards: number; basis: "school" | "name" | "none" };
export type PlaceMatch = { state: number; metro: number; area: number; display: string; basis: "location" | "school" | "none" };

export const USE_OCCUPATION = 0.3;
export const USE_GROUP = 0.5;
export const TYPED_MINOR = 0.9;
export const TYPED_MAJOR = 0.5;
export const GRAMS_MINOR = 16;
export const GRAMS_MAJOR = 0.2;
export const GRAMS_MAJOR_P = 0.8;
export const APPROXIMATE = 0.5;
export const NAMED_FACTS = 0.9;
export const LOOSE_MATCH = 0.89;

const FAMILY_MAJOR: Record<string, string> = {
  swe: "15-0000",
  data: "15-0000",
  product: "15-0000",
  it: "15-0000",
  finance: "13-0000",
  accounting: "13-0000",
  consulting: "13-0000",
  marketing: "13-0000",
  sales: "41-0000",
  ops: "43-0000",
  hr: "13-0000",
  legal: "23-0000",
  healthcare: "29-0000",
  science: "19-0000",
  engineering: "17-0000",
  creative: "27-0000",
  education: "25-0000",
  government: "21-0000",
  trades: "47-0000",
  service: "35-0000",
};

const MAJOR_FAMILY: Record<string, string> = {
  "11": "ops",
  "13": "finance",
  "15": "swe",
  "17": "engineering",
  "19": "science",
  "21": "government",
  "23": "legal",
  "25": "education",
  "27": "creative",
  "29": "healthcare",
  "31": "healthcare",
  "33": "government",
  "35": "service",
  "37": "service",
  "39": "service",
  "41": "sales",
  "43": "ops",
  "45": "trades",
  "47": "trades",
  "49": "trades",
  "51": "trades",
  "53": "trades",
  "55": "government",
};

const EMPLOYER_KINDS: [string, RegExp][] = [
  ["hospital", /^(?!.*\b(?:animal|veterinary|pet|vet)\b).* (?:hospital|hospitals|medical center|medical centre|health system|healthcare system|health care system|health network|cancer center)$|^(?:a |the |my |local )*(?:va )?hospital$|^(?!.*\b(?:animal|veterinary|pet|vet)\b).* hospital (?:of|at|for|in) [a-z ]+$/],
  ["school_district", / (?:school district|isd|public schools|city schools|county schools|community schools|area schools|schools|board of education|school board)$/],
  ["school", / (?:high school|middle school|elementary school|elementary|junior high|primary school|charter school|preparatory school|prep school|day school|school)$/],
  ["college", /^(?:the )?(?:university|college) of [a-z ]+$| (?:university|college|polytechnic|seminary|conservatory)$| (?:university|college) (?:at|in) [a-z ]+$|(?:^| )(?:community|technical|state|junior) college(?: |$)|(?:^| )institute of technology(?: |$)/],
  ["federal", /^(?:us|united states|federal) (?:[a-z]+ ){0,4}(?:department|agency|administration|bureau|service|commission|court|courts|corps|office|government|attorney|attorneys office|embassy|mint|senate|congress|military)(?: of [a-z ]+)?$|^(?:the )?(?:federal government|military|armed forces|national guard|army national guard|air national guard|army reserve|navy reserve|air force reserve)$/],
  ["state_government", /^(?:the )?(?:state|commonwealth) of [a-z ]+$| state (?:government|police|patrol|troopers|legislature|senate|capitol)$|^state government$/],
  ["local_government", /^(?:the )?(?:city|town|village|township|borough|county|parish) of [a-z ]+$| (?:county|parish)$| (?:county|parish|city|town|township|village) (?:government|sheriff|sheriffs office|sheriffs department|clerk|court|courts|commission|council|hall|jail|library|parks|health department|public works|utilities|fire rescue|ems|attorney|tax collector|property appraiser)$| (?:police department|fire department|sheriffs office|sheriffs department|police|fire rescue|public works|public library|parks and recreation|housing authority|port authority|transit authority|water district|city council|city hall|municipal court|district attorneys office|public defenders office|department of [a-z ]+|dept of [a-z ]+)$|^(?:department|dept|office|bureau|division) of [a-z ]+$|^(?:local|city|county|municipal) government$/],
  ["health", /^(?!.*\b(?:animal|veterinary|pet|vet)\b).* (?:health|healthcare|health care|clinic|clinics|medical group|physician group|physicians group|physicians|medical associates|hospice|urgent care|nursing home|home health|medicine|dental|dentistry|orthodontics|pediatrics|dermatology|cardiology|orthopedics|orthopaedics|family practice|medical practice|surgery center|rehabilitation center|assisted living|senior living)$/],
  ["nonprofit", / (?:foundation|church|ministries|ministry|synagogue|mosque|diocese|archdiocese|museum|zoo|food bank|humane society|chamber of commerce)$|(?:^| )(?:ymca|ywca|united way|red cross|habitat for humanity|boys and girls club|nonprofit|non profit)(?: |$)/],
];
const SMALL_WORDS = new Set(["of", "and", "the", "at", "for", "in", "on", "a", "an", "to", "by", "de", "la"]);
const PLACE_COUNTRY = / (?:usa|us|united states|united states of america)$/;
const PLACE_ZIP = / \d{5}(?: \d{4})?$/;
const PLACE_LEAD = /^(?:greater|downtown|metro|near|the|uptown|midtown|suburban|outside|outside of|north|south|east|west|northern|southern|eastern|western|central) /;
const PLACE_TAIL = / (?:area|metro|metro area|metropolitan area|region|suburbs|vicinity)$/;
const WORD_CODES = new Set(["in", "or", "me", "ok", "hi", "pa", "ma", "de", "id", "al", "co", "mo", "la", "oh"]);
const KIND_STATE_CODE = 1;
const KIND_CITY = 3;
const RANKS = 4;

function tidy(raw: string): string | undefined {
  const text = raw.trim().replace(/\s+/g, " ");
  if (!text) return undefined;
  if (text !== text.toLowerCase()) return text;
  let out = "";
  let first = true;
  for (const word of text.split(" ")) {
    const shown = !first && SMALL_WORDS.has(word) ? word : word.charAt(0).toUpperCase() + word.slice(1);
    out = first ? shown : `${out} ${shown}`;
    first = false;
  }
  return out;
}

export class Resolver {
  private readonly ref: Ref;
  private readonly key = new Key();
  private readonly familyGroup: Int32Array;
  private readonly listed: number;
  private readonly companyByCanon: Index | null;
  private readonly schoolByCanon: Index | null;
  private readonly employerByCanon: Index | null;
  private readonly employerName: Strings | null;
  private readonly employerCompany: Int32Array | null;
  private readonly kindRow: Int32Array;

  constructor(ref: Ref) {
    this.ref = ref;
    this.familyGroup = new Int32Array(FAMILIES.length).fill(ref.allRow);
    FAMILIES.forEach((f, i) => {
      const row = ref.occBySoc.get(this.key.of(FAMILY_MAJOR[f]));
      if (row >= 0) this.familyGroup[i] = row;
    });
    const listed = Number(ref.company.meta.listed);
    this.listed = listed > 0 ? listed : ref.company.rows;
    this.companyByCanon = ref.company.has("byCanon.ha") ? ref.company.index("byCanon") : null;
    const school = ref.set.tables.get("school");
    this.schoolByCanon = school?.has("byCanon.ha") ? school.index("byCanon") : null;
    const employer = ref.set.tables.get("employer");
    this.employerByCanon = employer ? employer.index("byCanon") : null;
    this.employerName = employer ? employer.strings("name") : null;
    this.employerCompany = employer ? employer.i32("company") : null;
    this.kindRow = new Int32Array(EMPLOYER_KINDS.length).fill(-1);
    EMPLOYER_KINDS.forEach(([kind], i) => {
      this.kindRow[i] = ref.companyByNorm.get(this.key.of(`generic:${kind}`));
    });
  }

  familyOf(occ: number): number {
    const code = this.ref.occSoc[occ];
    const f = MAJOR_FAMILY[code.slice(0, 2)];
    return f ? (FAMILIES as readonly string[]).indexOf(f) : -1;
  }

  private indexed(hit: number, level: number, explicit: boolean): RoleMatch {
    const ref = this.ref;
    const confidence = ref.roleConfidence[hit];
    const soc = ref.roleSoc[hit];
    let occ = soc;
    let degraded: RoleMatch["degraded"] = 0;
    if (confidence < USE_OCCUPATION) {
      const minor = ref.roleMinorP[hit] >= USE_GROUP;
      occ = minor ? ref.occMinor[soc] : ref.occMajor[soc];
      degraded = minor ? 1 : 2;
    }
    return { occ, soc, level, explicit, confidence, method: "index", family: ref.roleFamily[hit], degraded, approximate: confidence < APPROXIMATE, indexRow: hit };
  }

  role(name: string, family?: string): RoleMatch {
    const ref = this.ref;
    const n = norm(name);
    const hit = n ? ref.roleByNorm.get(this.key.of(n)) : -1;
    if (hit >= 0) return this.indexed(hit, ref.roleLevel[hit], ref.roleExplicit[hit] === 1);
    const familyIndex = family ? (FAMILIES as readonly string[]).indexOf(family) : -1;
    const r = ref.titles.resolve(name, familyIndex >= 0 ? family : undefined);
    if (r.core && r.core !== n) {
      const base = ref.roleByNorm.get(this.key.of(r.core));
      if (base >= 0) return this.indexed(base, r.explicit ? r.levelIndex : ref.roleLevel[base], r.explicit || ref.roleExplicit[base] === 1);
    }
    const fallback = familyIndex >= 0 ? this.familyGroup[familyIndex] : ref.allRow;
    const fallbackLevel: RoleMatch["degraded"] = fallback === ref.allRow ? 3 : 2;
    if (r.method === "none" || r.soc < 0) {
      return { occ: fallback, soc: -1, level: r.levelIndex, explicit: r.explicit, confidence: 0, method: "none", family: familyIndex, degraded: fallbackLevel, approximate: true, indexRow: -1 };
    }
    let occ = r.soc;
    let degraded: RoleMatch["degraded"] = 0;
    if (r.confidence < USE_OCCUPATION) {
      const grams = r.method === "grams";
      if (grams ? r.nEff >= GRAMS_MINOR : r.minorP >= TYPED_MINOR) {
        occ = ref.occMinor[r.soc];
        degraded = 1;
      } else if (grams ? r.nEff >= GRAMS_MAJOR && r.majorP >= GRAMS_MAJOR_P : r.majorP >= TYPED_MAJOR) {
        occ = ref.occMajor[r.soc];
        degraded = 2;
      } else {
        occ = fallback;
        degraded = fallbackLevel;
      }
    }
    return { occ, soc: r.soc, level: r.levelIndex, explicit: r.explicit, confidence: r.confidence, method: r.method, family: familyIndex >= 0 ? familyIndex : this.familyOf(r.soc), degraded, approximate: degraded > 0 || r.confidence < APPROXIMATE, indexRow: -1 };
  }

  private employerKind(n: string): number {
    for (let i = 0; i < EMPLOYER_KINDS.length; i++) if (this.kindRow[i] >= 0 && EMPLOYER_KINDS[i][1].test(n)) return i;
    return -1;
  }

  company(name: string): CompanyMatch {
    const ref = this.ref;
    const n = norm(name);
    if (!n) return { row: -1, confidence: 0, named: false };
    this.key.of(n);
    let row = ref.companyByNorm.get(this.key);
    let exact = row >= 0;
    if (row < 0) {
      row = ref.companyByAlias.get(this.key);
      exact = row >= 0 && !norm(ref.companyName.get(row)).startsWith(`${n} `);
    }
    if (row >= this.listed) row = -1;
    if (row < 0 && this.companyByCanon) {
      this.key.of(canon(n));
      row = this.companyByCanon.get(this.key);
      if (row < 0 && this.employerByCanon && this.employerCompany && this.employerName) {
        const e = this.employerByCanon.get(this.key);
        if (e >= 0) {
          const generic = this.employerCompany[e];
          return { row: generic, confidence: ref.c.conf[generic], named: false, display: this.employerName.get(e), listed: false, basis: "list" };
        }
      }
      if (row < 0) {
        const kind = this.employerKind(n);
        if (kind >= 0) {
          const generic = this.kindRow[kind];
          return { row: generic, confidence: ref.c.conf[generic], named: false, display: tidy(name), listed: false, basis: "kind" };
        }
      }
    }
    if (row < 0) return { row: -1, confidence: 0, named: false };
    const confidence = exact ? ref.c.conf[row] : Math.min(ref.c.conf[row], LOOSE_MATCH);
    return { row, confidence, named: exact && confidence >= NAMED_FACTS, display: exact ? ref.companyName.get(row) : tidy(name), listed: true, basis: "index" };
  }

  school(name: string, id?: number): SchoolMatch {
    const ref = this.ref;
    let row = -1;
    if (id !== undefined && id > 0) row = ref.schoolByUnit.get(this.key.reset().int(id));
    if (row < 0) {
      const n = norm(name);
      if (n) {
        row = ref.schoolByName.get(this.key.of(n));
        if (row < 0 && this.schoolByCanon) row = this.schoolByCanon.get(this.key.of(canon(n)));
      }
    }
    if (row < 0) return { row: -1, unitid: 0, state: -1 };
    const state = ref.school.state[row];
    return { row, unitid: ref.school.unitid[row], state: state === 255 ? -1 : state };
  }

  degree(name: string, level: string | undefined, school: SchoolMatch): DegreeMatch {
    const ref = this.ref;
    const n = norm(name);
    const wanted = level ? (DEGREE_LEVELS as readonly string[]).indexOf(level) : -1;
    if (!n) return { cip: -1, level: wanted, awards: 0, basis: "none" };
    if (school.row >= 0) {
      const order = wanted >= 0 ? [wanted] : [1, 2, 0, 3];
      for (const lv of order) {
        const hit = ref.programByKey.get(this.key.reset().int(school.unitid).int(lv).add(n));
        if (hit >= 0) return { cip: ref.programCip[hit], level: lv, awards: ref.programAwards[hit], basis: "school" };
      }
    }
    const cip = ref.programByName.get(this.key.of(n));
    if (cip >= 0) return { cip, level: wanted, awards: 0, basis: "name" };
    return { cip: -1, level: wanted, awards: 0, basis: "none" };
  }

  private placeRows(n: string, wantState: number, schoolState: number): number {
    const ref = this.ref;
    let first = -1;
    let preferred = -1;
    for (let rank = 1; rank <= RANKS; rank++) {
      const hit = ref.placeByName.get(this.key.reset().add(n).sep().int(rank));
      if (hit < 0) break;
      if (wantState >= 0) {
        if (ref.placeState[hit] === wantState) return hit;
        continue;
      }
      if (first < 0) first = hit;
      if (schoolState >= 0 && ref.placeState[hit] === schoolState) {
        preferred = hit;
        break;
      }
    }
    if (wantState >= 0) return -1;
    return preferred >= 0 && ref.placeKind[first] >= KIND_CITY ? preferred : first;
  }

  private placeNamed(n: string, wantState: number, schoolState: number): number {
    const hit = this.placeRows(n, wantState, schoolState);
    if (hit >= 0) return hit;
    const c = canon(n);
    return c === n ? -1 : this.placeRows(c, wantState, schoolState);
  }

  private stateNamed(n: string): number {
    const ref = this.ref;
    const hit = ref.placeByName.get(this.key.reset().add(n).sep().int(1));
    if (hit >= 0 && ref.placeKind[hit] <= KIND_STATE_CODE) return hit;
    const second = ref.placeByName.get(this.key.reset().add(n).sep().int(2));
    return second >= 0 && ref.placeKind[second] <= KIND_STATE_CODE ? second : -1;
  }

  private placeParsed(full: string, raw: string, schoolState: number): number {
    let n = full;
    let zip = "";
    for (let pass = 0; pass < 2; pass++) {
      const country = PLACE_COUNTRY.exec(n);
      if (country) n = n.slice(0, country.index);
      const code = PLACE_ZIP.exec(n);
      if (code) {
        zip = n.slice(code.index + 1, code.index + 6);
        n = n.slice(0, code.index);
      }
    }
    if (n !== full) {
      const hit = this.placeNamed(n, -1, schoolState);
      if (hit >= 0) return hit;
    }
    const lead = PLACE_LEAD.exec(n);
    const tail = PLACE_TAIL.exec(n);
    if (lead || tail) {
      const inner = n.slice(lead ? lead[0].length : 0, tail ? tail.index : n.length);
      const hit = inner ? this.placeNamed(inner, -1, schoolState) : -1;
      if (hit >= 0) return hit;
    }
    let cut = n.length;
    for (let words = 1; words <= 3; words++) {
      cut = n.lastIndexOf(" ", cut - 1);
      if (cut <= 0) break;
      const last = n.slice(cut + 1);
      if (WORD_CODES.has(last) && !raw.includes(",") && !raw.includes(last.toUpperCase())) continue;
      const state = this.stateNamed(last);
      if (state < 0) continue;
      const hit = this.placeNamed(n.slice(0, cut), this.ref.placeState[state], -1);
      if (hit >= 0) return hit;
      if (zip) break;
      return state;
    }
    return zip ? this.placeRows(zip, -1, -1) : -1;
  }

  place(location: string | undefined, school: SchoolMatch): PlaceMatch {
    const ref = this.ref;
    const raw = (location ?? "").trim();
    if (raw) {
      if (school.state >= 0 && raw.length === 2 && STATES[school.state] === raw) return { state: school.state, metro: -1, area: -1, display: ref.stateName[school.state], basis: "location" };
      const n = norm(raw);
      if (n) {
        let hit = this.placeNamed(n, -1, school.state);
        if (hit < 0) hit = this.placeParsed(n, raw, school.state);
        if (hit >= 0) {
          const metro = ref.placeMetro[hit];
          return { state: ref.placeState[hit], metro, area: metro >= 0 ? ref.metroArea[metro] : -1, display: ref.placeDisplay.get(hit), basis: "location" };
        }
      }
    }
    if (school.state >= 0) return { state: school.state, metro: -1, area: -1, display: ref.stateName[school.state], basis: "school" };
    return { state: -1, metro: -1, area: -1, display: "", basis: "none" };
  }

  occupationKind(occ: number): number {
    return this.ref.occKind[occ] ?? KIND_DETAILED;
  }
}
