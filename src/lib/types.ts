export type Family =
  | "swe"
  | "data"
  | "product"
  | "it"
  | "finance"
  | "accounting"
  | "consulting"
  | "marketing"
  | "sales"
  | "ops"
  | "hr"
  | "legal"
  | "healthcare"
  | "science"
  | "engineering"
  | "creative"
  | "education"
  | "government"
  | "trades"
  | "service";

export type Sector = "tech" | "ai" | "finance" | "consulting" | "healthcare" | "consumer" | "industrial" | "media" | "transport" | "public";

export type Level = "A" | "B" | "M" | "D";

export type SchoolRow = [id: number, name: string, city: string, state: string, aliases: string[], weight: number];
export type SchoolsIndex = { rows: SchoolRow[] };
export type ProgramRow = [name: string, level: Level, syn: string, cip?: string];
export type ProgramsIndex = ProgramRow[];
export type CompanyRow = [id: number, name: string, sector: Sector, aliases: string[], weight: number];
export type CompaniesIndex = { rows: CompanyRow[] };
export type RoleRow = [id: number, title: string, family: Family, aliases: string[], weight: number];
export type RolesIndex = { rows: RoleRow[] };
export type Manifest = { v: string; counts: { schools: number; programs: number; companies: number; roles: number } };

export type ScoreRequest = {
  company: { id?: number; name: string };
  role: { id?: number; name: string; family?: Family };
  school: { id?: number; name: string };
  degree: { name: string; level?: Level };
  gpa: number | null;
  past: string[];
  location?: string;
  years?: number;
  mode?: Mode;
};

export type Mode = "want" | "have";

export type Runway = { low: number; high: number };

export type Reason ={ value: string; label: string; detail: string; source?: string };

export type ScoreParts = { position: number; company: number; place: number; person: number };

export type ScorePosition = { soc: string; title: string; seniority: string; confidence: number; match: "index" | "exact" | "suffix" | "grams" | "none"; level: "occupation" | "minor group" | "major group" | "all occupations"; span: string };

export type ScorePlace = { name: string; state: string; basis: "location" | "school" | "none" };

export type ScoreResponse = {
  score: number;
  verdict: { label: string; line: string };
  reasons: Reason[];
  locked: { label: string }[];
  parts?: ScoreParts;
  position?: ScorePosition;
  place?: ScorePlace | null;
  snapshot?: string;
  runway?: Runway;
};

export type StepId = "company" | "role" | "school" | "degree" | "gpa" | "past";

export type HaveStepId = "company" | "role" | "years" | "place";

export type AnyStepId = StepId | HaveStepId;

export type StepCopy = { prompt: string; placeholder: string; hint: string; label?: string };

export type ChoiceCopy = { label: string; title: string; body: string; turn: string; cta: string };

export type HaveCopy = {
  tagline: string;
  steps: Record<HaveStepId, StepCopy>;
  cta: { submit: string; again: string };
  runway: { range: string; single: string; under: string; out: string; month: string; months: string; years: string };
};

export type HaveUncooked = { pitch: string; features: string[]; done: string };

export type HaveContent = { verdicts: { label: string; lines: string[] }[]; locked: string[]; uncooked: HaveUncooked };

export type Copy = {
  brand: { name: string; tagline: string };
  steps: Record<StepId, StepCopy>;
  cta: { next: string; back: string; skip: string; submit: string; again: string };
  uncooked: {
    eyebrow: string;
    title: string;
    pitch: string;
    price: { intro: string; introLabel: string; then: string };
    features: { title: string; body: string }[];
    form: { phonePlaceholder: string; emailPlaceholder: string; usePhone: string; useEmail: string; submit: string; fineprint: string };
    done: { title: string; body: string };
  };
  landing: { prompt: string; hint: string; count: string } & Record<Mode, ChoiceCopy>;
  have: HaveCopy;
};

export type ProcessingContent = { lines: string[]; byFamily: Partial<Record<Family, string[]>>; have: string[] };

export type VerdictTier = { min: number; max: number; label: string; lines: string[] };

export type FamilyReasons = { base: number; stats: Reason[]; locked: string[] };

export type ReasonsContent = {
  families: Partial<Record<Family, FamilyReasons>>;
  general: {
    gpa: { none: Reason[]; low: Reason[]; mid: Reason[]; high: Reason[] };
    school: Reason[];
    company: Reason[];
    past: Reason[];
  };
};

export type Vars = Partial<Record<"company" | "role" | "school" | "degree" | "gpa", string>>;

export type CompanyAnswer = { id?: number; name: string; sector?: Sector };
export type RoleAnswer = { id?: number; name: string; family?: Family };
export type SchoolAnswer = { id?: number; name: string; city?: string; state?: string };
export type DegreeAnswer = { name: string; level?: Level };
export type PastAnswer = CompanyAnswer;
export type GpaAnswer = number | "skip";
export type PlaceAnswer = { name: string } | "skip";

export type Answers = {
  company: CompanyAnswer | null;
  role: RoleAnswer | null;
  school: SchoolAnswer | null;
  degree: DegreeAnswer | null;
  gpa: GpaAnswer | null;
  past: PastAnswer[];
  years: number | null;
  place: PlaceAnswer | null;
};

export type Source = "company" | "role" | "school" | "degree";

export type ChoiceOf = { company: CompanyAnswer; role: RoleAnswer; school: SchoolAnswer; degree: DegreeAnswer };

export type View = "landing" | "form" | "processing" | "result";

export type ScoreState =
  | { status: "idle" }
  | { status: "pending"; request: ScoreRequest }
  | { status: "ok"; request: ScoreRequest; data: ScoreResponse }
  | { status: "error"; request: ScoreRequest };

export type Channel = "sms" | "email";

export type UncookedRequest = {
  channel: Channel;
  contact: string;
  position: { company: string; role: string; score: number };
};

export type UncookedResult = { ok: true; channel: Channel; contact: string };
