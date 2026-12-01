import { batch, createSignal } from "solid-js";
import { createStore, reconcile } from "solid-js/store";
import { postScore } from "./api";
import type { Answers, AnyStepId, HaveStepId, Mode, PastAnswer, ScoreRequest, ScoreResponse, ScoreState, StepId, Vars, View } from "./types";

export const STEPS: readonly StepId[] = ["company", "role", "school", "degree", "gpa", "past"];
export const HAVE_STEPS: readonly HaveStepId[] = ["company", "role", "years", "place"];
export const MAX_PAST = 6;
export const MAX_GPA = 5;
export const MAX_NAME = 120;
export const MAX_YEARS = 60;

const ATTEMPTS = 3;
const TIMEOUT_MS = 9000;
const RETRY_MS = 700;

const blank = (): Answers => ({ company: null, role: null, school: null, degree: null, gpa: null, past: [], years: null, place: null });

const [answers, setAnswers] = createStore<Answers>(blank());
const [step, setStep] = createSignal(0);
const [dir, setDir] = createSignal<-1 | 0 | 1>(0);
const [view, setView] = createSignal<View>("landing");
const [mode, setMode] = createSignal<Mode>("want");
const [score, setScore] = createSignal<ScoreState>({ status: "idle" });

let sequenceDone = false;
let run = 0;

export { answers, step, dir, view, score, mode };

export function steps(): readonly AnyStepId[] {
  return mode() === "have" ? HAVE_STEPS : STEPS;
}

export function stepId(): AnyStepId {
  return steps()[step()];
}

export function answered(id: AnyStepId): boolean {
  return id === "past" ? answers.past.length > 0 : answers[id] !== null;
}

export function reachable(id: AnyStepId): boolean {
  const list = steps();
  const i = list.indexOf(id);
  for (let k = 0; k < i; k++) {
    const s = list[k];
    if (s !== "past" && answers[s] === null) return false;
  }
  return true;
}

export function answer<K extends AnyStepId>(id: K, value: Answers[K]): void {
  batch(() => {
    if (id === "school") {
      const prev = answers.school;
      const next = value as Answers["school"];
      if (!prev || !next || prev.id !== next.id || prev.name !== next.name) setAnswers("degree", null);
    }
    setAnswers({ [id]: value } as Partial<Answers>);
  });
}

export function commit<K extends Exclude<AnyStepId, "past">>(id: K, value: NonNullable<Answers[K]>): void {
  batch(() => {
    answer(id, value);
    const list = steps();
    const i = list.indexOf(id);
    if (view() === "form" && i === step() && i < list.length - 1) {
      setDir(1);
      setStep(i + 1);
    }
  });
}

export function next(): void {
  const i = step();
  const list = steps();
  if (i === list.length - 1) {
    submit();
    return;
  }
  if (!answered(list[i])) return;
  batch(() => {
    setDir(1);
    setStep(i + 1);
  });
}

export function back(): void {
  const i = step();
  if (view() !== "form") return;
  if (i === 0) {
    toLanding();
    return;
  }
  batch(() => {
    setDir(-1);
    setStep(i - 1);
  });
}

export function goTo(id: AnyStepId): void {
  if (view() === "processing" || view() === "landing" || !reachable(id)) return;
  const i = steps().indexOf(id);
  if (i < 0) return;
  batch(() => {
    if (view() === "result") {
      run++;
      sequenceDone = false;
      setScore({ status: "idle" });
      setDir(-1);
      setView("form");
    } else {
      setDir(i < step() ? -1 : i > step() ? 1 : 0);
    }
    setStep(i);
  });
}

export function addPast(entry: PastAnswer): boolean {
  const name = entry.name.trim().slice(0, MAX_NAME);
  if (!name || answers.past.length >= MAX_PAST) return false;
  const key = name.toLowerCase();
  if (answers.past.some((p) => p.name.toLowerCase() === key)) return false;
  setAnswers("past", answers.past.length, { ...entry, name });
  return true;
}

export function removePast(index: number): void {
  setAnswers("past", (list) => list.filter((_, k) => k !== index));
}

function clip(s: string): string {
  return s.trim().slice(0, MAX_NAME);
}

function haveRequest(a: Answers): ScoreRequest | null {
  const { company, role, years, place } = a;
  if (!company || !role || years === null) return null;
  const req: ScoreRequest = {
    company: company.id === undefined ? { name: clip(company.name) } : { id: company.id, name: clip(company.name) },
    role:
      role.id === undefined
        ? { name: clip(role.name) }
        : role.family === undefined
          ? { id: role.id, name: clip(role.name) }
          : { id: role.id, name: clip(role.name), family: role.family },
    school: { name: "" },
    degree: { name: "" },
    gpa: null,
    past: [],
    years,
    mode: "have",
  };
  const where = place && place !== "skip" ? clip(place.name) : "";
  if (where) req.location = where;
  return req;
}

export function toRequest(a: Answers = answers): ScoreRequest | null {
  if (mode() === "have") return haveRequest(a);
  const { company, role, school, degree, gpa } = a;
  if (!company || !role || !school || !degree) return null;
  return {
    company: company.id === undefined ? { name: clip(company.name) } : { id: company.id, name: clip(company.name) },
    role:
      role.id === undefined
        ? { name: clip(role.name) }
        : role.family === undefined
          ? { id: role.id, name: clip(role.name) }
          : { id: role.id, name: clip(role.name), family: role.family },
    school: school.id === undefined ? { name: clip(school.name) } : { id: school.id, name: clip(school.name) },
    degree: degree.level === undefined ? { name: clip(degree.name) } : { name: clip(degree.name), level: degree.level },
    gpa: typeof gpa === "number" ? gpa : null,
    past: a.past.map((p) => clip(p.name)),
  };
}

export function vars(a: Answers = answers): Vars {
  const v: Vars = {};
  if (a.company) v.company = a.company.name;
  if (a.role) v.role = a.role.name;
  if (a.school) v.school = a.school.name;
  if (a.degree) v.degree = a.degree.name;
  if (typeof a.gpa === "number") v.gpa = a.gpa.toFixed(2);
  return v;
}

export function result(): ScoreResponse | null {
  const s = score();
  return s.status === "ok" ? s.data : null;
}

export function request(): ScoreRequest | null {
  const s = score();
  return s.status === "idle" ? null : s.request;
}

export function submit(): void {
  if (view() !== "form") return;
  const req = toRequest();
  if (!req) {
    const missing = steps().find((s) => s !== "past" && s !== "gpa" && s !== "place" && answers[s] === null);
    if (missing) goTo(missing);
    return;
  }
  const id = ++run;
  sequenceDone = false;
  batch(() => {
    setScore({ status: "pending", request: req });
    setDir(0);
    setView("processing");
  });
  void fetchScore(req, id);
}

export function finishProcessing(): void {
  if (view() !== "processing") return;
  sequenceDone = true;
  settle();
}

export function choose(next: Mode): void {
  if (view() !== "landing") return;
  batch(() => {
    if (next !== mode()) setAnswers(reconcile(blank()));
    setMode(next);
    setDir(1);
    setStep(0);
    setView("form");
  });
}

export function toLanding(): void {
  if (view() === "landing") return;
  run++;
  sequenceDone = false;
  batch(() => {
    setScore({ status: "idle" });
    setDir(-1);
    setStep(0);
    setView("landing");
  });
}

export function restart(): void {
  run++;
  sequenceDone = false;
  batch(() => {
    setAnswers(reconcile(blank()));
    setScore({ status: "idle" });
    setDir(1);
    setStep(0);
    setView("form");
  });
}

function settle(): void {
  if (!sequenceDone || view() !== "processing") return;
  const s = score();
  if (s.status === "ok") {
    setView("result");
  } else if (s.status === "error") {
    batch(() => {
      setDir(0);
      setStep(steps().length - 1);
      setView("form");
    });
  }
}

function wait(ms: number): Promise<void> {
  return new Promise((r) => setTimeout(r, ms));
}

async function fetchScore(req: ScoreRequest, id: number): Promise<void> {
  for (let attempt = 0; attempt < ATTEMPTS; attempt++) {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), TIMEOUT_MS);
    try {
      const data = await postScore(req, ctl.signal);
      clearTimeout(timer);
      if (id !== run) return;
      setScore({ status: "ok", request: req, data });
      settle();
      return;
    } catch {
      clearTimeout(timer);
      if (id !== run) return;
      if (attempt < ATTEMPTS - 1) await wait(RETRY_MS * (attempt + 1));
    }
  }
  if (id !== run) return;
  setScore({ status: "error", request: req });
  settle();
}
