import type { JSX } from "solid-js";
import { A11Y } from "../lib/labels";
import { dir, step, steps } from "../lib/store";
import "./form.css";

export function Progress(): JSX.Element {
  return (
    <div class="fm-prog" data-dir={dir()} role="progressbar" aria-label={A11Y.progress} aria-valuemin={1} aria-valuemax={steps().length} aria-valuenow={step() + 1}>
      {steps().map((_, i) => (
        <i data-s={i < step() ? "done" : i === step() ? "now" : undefined} />
      ))}
    </div>
  );
}
