import fs from "node:fs";
import path from "node:path";
import type { EngineRequest } from "../engine";

type Row = [number, string, string, string[], number];
type SchoolRow = [number, string, string, string, string[], number];

function mulberry(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function weighted<T>(rows: T[], weight: (r: T) => number): (u: number) => T {
  const cum: number[] = [];
  let total = 0;
  for (const r of rows) {
    total += Math.max(1, weight(r));
    cum.push(total);
  }
  return (u) => {
    const x = u * total;
    let lo = 0;
    let hi = cum.length - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (cum[mid] < x) lo = mid + 1;
      else hi = mid;
    }
    return rows[lo];
  };
}

const FREE_ROLES = ["Junior Copywriter", "Sr. Software Engineer (Remote)", "Chief Vibes Officer", "Night Shift Warehouse Lead", "Assistant to the Regional Manager", "AI Prompt Wrangler", "Software Engineer II - Payments", "Marketing Ninja", "Entry Level Data Analyst", "Lead Barista", "Associate Attorney, Litigation", "Registered Nurse - ICU", "Staff Machine Learning Engineer", "Bookkeeper / Office Manager", "Freelance Illustrator", "Head of Growth", "Intern", "Plumber Apprentice", "VP, Global Supply Chain", "Customer Happiness Specialist"];
const FREE_COMPANIES = ["my uncle's firm", "Stealth Startup", "Self-employed", "A local dentist", "Acme Dropshipping LLC"];
const FREE_SCHOOLS = ["None", "Hard Knocks", "Online bootcamp"];
const FREE_DEGREES = ["Undeclared", "Computer Science", "Business", "Underwater Basket Weaving", "Psychology"];
const LOCATIONS = ["Austin, TX", "New York", "CA", "Seattle", "Chicago, IL", "Remote", "Boston", "Phoenix", "Miami, FL", "Denver", "Portland", "bay area", "Atlanta", "Dallas", "nyc", "Columbus, Ohio", "Raleigh", "Salt Lake City", "Minneapolis", "Nowhere in particular"];
const PAST = ["Chick-fil-A", "Amazon", "Dropshipping", "Research assistant", "Target", "Starbucks", "Google", "Family business", "Deloitte", "Lifeguard", "Teaching assistant", "Uber"];

export function workload(root: string, count: number, seed = 20261130): EngineRequest[] {
  const dist = path.join(root, "data/dist");
  const roles = (JSON.parse(fs.readFileSync(path.join(dist, "roles.json"), "utf8")) as { rows: Row[] }).rows;
  const companies = (JSON.parse(fs.readFileSync(path.join(dist, "companies.json"), "utf8")) as { rows: Row[] }).rows;
  const schools = (JSON.parse(fs.readFileSync(path.join(dist, "schools.json"), "utf8")) as { rows: SchoolRow[] }).rows;
  const rand = mulberry(seed);
  const pickRole = weighted(roles, (r) => r[4]);
  const pickCompany = weighted(companies, (r) => r[4]);
  const pickSchool = weighted(schools, (r) => r[5]);
  const programs = new Map<number, [string, string, string][]>();
  const programsOf = (id: number): [string, string, string][] => {
    let list = programs.get(id);
    if (!list) {
      try {
        list = JSON.parse(fs.readFileSync(path.join(dist, "p", `${id}.json`), "utf8")) as [string, string, string][];
      } catch {
        list = [];
      }
      programs.set(id, list);
    }
    return list;
  };
  const pick = <T>(list: readonly T[]): T => list[Math.floor(rand() * list.length)];
  const out: EngineRequest[] = [];
  for (let i = 0; i < count; i++) {
    const role = pickRole(rand());
    const company = pickCompany(rand());
    const school = pickSchool(rand());
    const freeRole = rand() < 0.15;
    const useAlias = !freeRole && role[3].length > 0 && rand() < 0.2;
    const freeCompany = rand() < 0.1;
    const freeSchool = rand() < 0.08;
    const list = freeSchool ? [] : programsOf(school[0]);
    const program = list.length ? list[Math.floor(rand() * list.length)] : null;
    const req: EngineRequest = {
      company: freeCompany ? { name: pick(FREE_COMPANIES) } : { id: company[0], name: company[1] },
      role: freeRole ? { name: pick(FREE_ROLES) } : useAlias ? { name: pick(role[3]) } : { id: role[0], name: role[1], family: role[2] as never },
      school: freeSchool ? { name: pick(FREE_SCHOOLS) } : { id: school[0], name: school[1] },
      degree: program && rand() < 0.9 ? { name: program[0], level: program[1] as never } : { name: pick(FREE_DEGREES) },
      gpa: rand() < 0.2 ? null : Math.round((2 + rand() * 2) * 100) / 100,
      past: Array.from({ length: Math.floor(rand() * 4) }, () => pick(PAST)),
    };
    if (rand() < 0.4) req.location = pick(LOCATIONS);
    if (rand() < 0.2) req.years = Math.floor(rand() * 8);
    out.push(req);
  }
  return out;
}
