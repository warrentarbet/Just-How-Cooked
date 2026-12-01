import raw from "../../content/copy.json";
import { STEP_LABELS } from "./labels";
import { mode } from "./store";
import type { AnyStepId, Copy, StepCopy } from "./types";

export const copy: Copy = raw;

const WANT_STEPS: Partial<Record<AnyStepId, StepCopy>> = copy.steps;
const HAVE_STEPS: Partial<Record<AnyStepId, StepCopy>> = copy.have.steps;
const NO_STEP: StepCopy = { prompt: "", placeholder: "", hint: "" };

const HAVE_CTA: Copy["cta"] = { ...copy.cta, ...copy.have.cta };

export function stepCopy(id: AnyStepId): StepCopy {
  return (mode() === "have" ? HAVE_STEPS[id] : WANT_STEPS[id]) ?? NO_STEP;
}

export function stepLabel(id: AnyStepId): string {
  return stepCopy(id).label ?? STEP_LABELS[id];
}

export function cta(): Copy["cta"] {
  return mode() === "have" ? HAVE_CTA : copy.cta;
}

export function tagline(): string {
  return mode() === "have" ? copy.have.tagline : copy.brand.tagline;
}
