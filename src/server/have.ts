import haveJson from "../../content/have.json";
import { canFill, fill, hash, rng, seedOf, shuffle } from "../lib/template";
import type { HaveContent, ScoreRequest, ScoreResponse, Vars } from "../lib/types";

const MIN_LOCKED = 5;
const MAX_LOCKED = 8;

const content: HaveContent = haveJson;
const LINES = new Map(content.verdicts.map((t) => [t.label, t.lines]));

export function haveView(req: ScoreRequest, res: ScoreResponse): ScoreResponse {
  const seed = seedOf(req);
  const vars: Vars = { company: req.company.name, role: req.role.name };
  const pick = rng(hash(`${seed}:have:pick`));
  const rand = rng(hash(`${seed}:have:fill`));
  const lines = (LINES.get(res.verdict.label) ?? []).filter((l) => canFill(l, vars));
  const line = lines.length ? fill(lines[Math.floor(pick() * lines.length)], vars, rand) : res.verdict.line;
  const pool = shuffle(content.locked.filter((l) => canFill(l, vars)), pick);
  const count = Math.min(pool.length, MIN_LOCKED + Math.floor(pick() * (MAX_LOCKED - MIN_LOCKED + 1)));
  const locked = count ? pool.slice(0, count).map((l) => ({ label: fill(l, vars, rand) })) : res.locked;
  return { ...res, verdict: { label: res.verdict.label, line }, locked };
}
