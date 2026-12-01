import type { AnyStepId, Family, Level, Sector } from "./types";

export const FAMILY_LABELS: Record<Family, string> = {
  swe: "Software Engineering",
  data: "Data, Analytics & AI",
  product: "Product & Design",
  it: "IT, Security & Infrastructure",
  finance: "Finance, Banking & Investing",
  accounting: "Accounting & Audit",
  consulting: "Consulting & Strategy",
  marketing: "Marketing, Content & Communications",
  sales: "Sales & Customer Success",
  ops: "Operations, Supply Chain & Admin",
  hr: "HR & Recruiting",
  legal: "Legal & Compliance",
  healthcare: "Healthcare & Clinical",
  science: "Science & Research",
  engineering: "Engineering (non-software)",
  creative: "Media, Writing, Art & Entertainment",
  education: "Education & Academia",
  government: "Government, Policy & Nonprofit",
  trades: "Skilled Trades & Field Work",
  service: "Retail, Food & Hospitality",
};

export const SECTOR_LABELS: Record<Sector, string> = {
  tech: "Technology",
  ai: "AI",
  finance: "Finance",
  consulting: "Consulting",
  healthcare: "Healthcare",
  consumer: "Consumer",
  industrial: "Industrial",
  media: "Media",
  transport: "Transportation",
  public: "Public sector",
};

export const LEVEL_LABELS: Record<Level, string> = {
  A: "Associate",
  B: "Bachelor's",
  M: "Master's",
  D: "Doctorate",
};

export const STEP_LABELS: Record<AnyStepId, string> = {
  company: "Company",
  role: "Role",
  school: "School",
  degree: "Degree",
  gpa: "GPA",
  past: "Past",
  years: "Years",
  place: "Location",
};

export function tenure(years: number): string {
  return years === 1 ? "1 year" : `${years} years`;
}

export function place(city?: string, state?: string): string {
  return city && state ? `${city}, ${state}` : city || state || "";
}

export const A11Y = {
  clear: "Clear",
  remove: "Remove",
  progress: "Progress",
};
