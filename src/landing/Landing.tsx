import { createUniqueId, onMount } from "solid-js";
import type { JSX } from "solid-js";
import { copy } from "../lib/copy";
import { HAVE_STEPS, STEPS, choose, dir } from "../lib/store";
import type { Mode } from "../lib/types";
import { loadIndex, prefetch } from "../search";
import "./landing.css";

const ORDER: readonly Mode[] = ["have", "want"];
const COUNT: Record<Mode, number> = { have: HAVE_STEPS.length, want: STEPS.length };

const pad = (n: number) => String(n).padStart(2, "0");

export function Landing(): JSX.Element {
  const qid = createUniqueId();
  const l = copy.landing;

  onMount(() => {
    const next = () => prefetch("role");
    loadIndex("company").then(next, next);
  });

  return (
    <section class="ld" data-dir={dir()} aria-labelledby={qid}>
      <div class="ld-head">
        <h1 class="ld-q" id={qid}>
          {l.prompt}
        </h1>
        <p class="ld-hint">{l.hint}</p>
      </div>
      <div class="ld-opts">
        {ORDER.map((m, i) => (
          <button class="ld-opt" type="button" data-mode={m} onClick={() => choose(m)}>
            <span class="ld-k">
              <i>{pad(i + 1)}</i>
              <span class="ui-eyebrow">{l[m].label}</span>
              <span class="ld-n">
                {pad(COUNT[m])} {l.count}
              </span>
            </span>
            <span class="ld-t">{l[m].title}</span>
            <span class="ld-d">
              <span>{l[m].body}</span>
              <span>{l[m].turn}</span>
            </span>
            <span class="ld-go">
              {l[m].cta}
              <svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <path d="M5 3.5 8.5 7 5 10.5" />
              </svg>
            </span>
          </button>
        ))}
      </div>
    </section>
  );
}
