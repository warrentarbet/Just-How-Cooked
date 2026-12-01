export const LEVELS = ["intern", "entry", "mid", "senior", "lead", "executive"] as const;
export type Seniority = (typeof LEVELS)[number];

export const FAMILIES = ["swe", "data", "product", "it", "finance", "accounting", "consulting", "marketing", "sales", "ops", "hr", "legal", "healthcare", "science", "engineering", "creative", "education", "government", "trades", "service"] as const;
export const SECTORS = ["tech", "ai", "finance", "consulting", "healthcare", "consumer", "industrial", "media", "transport", "public"] as const;
export const STATES = ["AK", "AL", "AR", "AZ", "CA", "CO", "CT", "DC", "DE", "FL", "GA", "HI", "IA", "ID", "IL", "IN", "KS", "KY", "LA", "MA", "MD", "ME", "MI", "MN", "MO", "MS", "MT", "NC", "ND", "NE", "NH", "NJ", "NM", "NV", "NY", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VA", "VT", "WA", "WI", "WV", "WY"] as const;
export const DEGREE_LEVELS = ["A", "B", "M", "D"] as const;
export const TIERS = ["frontier", "mid", "cheap"] as const;
export const METHODS = ["none", "index", "exact", "suffix", "grams"] as const;
export const OWNERSHIP = ["", "public", "private", "subsidiary or privately held", "government", "education", "nonprofit", "government or nonprofit"] as const;

export const KIND_DETAILED = 0;
export const KIND_MINOR = 1;
export const KIND_MAJOR = 2;
export const KIND_ALL = 3;

export const FILL_OWN = 0;
export const FILL_BROAD = 1;
export const FILL_MINOR = 2;
export const FILL_MAJOR = 3;
export const FILL_ALL = 4;
export const FILL_NAMES = ["the occupation", "its broad occupation", "its minor group", "its major group", "all occupations"] as const;

export const SPAN_NAMES = ["a single task", "a day", "a week", "a month", "a quarter", "a year", "two years"] as const;
export const SPAN_HOURS = [0, 8, 40, 2080 / 12, 520, 2080, 4160] as const;

export const WINDOW_DAYS = 730;
export const EXPOSURE_FLOOR = 0.5;
export const OUTLOOK_CAP = 0.15;
export const BASE_JOB_ZONE = 4;

export function stateIndex(code: string): number {
  return (STATES as readonly string[]).indexOf(code);
}
