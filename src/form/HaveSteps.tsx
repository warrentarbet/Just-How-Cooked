import { createComputed, createMemo, createSignal, onMount, untrack } from "solid-js";
import type { JSX } from "solid-js";
import { stepCopy } from "../lib/copy";
import { MAX_NAME, MAX_YEARS, answer, answers, commit, dir, submit } from "../lib/store";
import { wantsFocus } from "./ctx";
import type { StepCtx } from "./ctx";
import { MarkGlyph } from "./icons";

const WHOLE = /^\d{1,2}$/;

export function parseYears(s: string): number | null {
  if (!WHOLE.test(s)) return null;
  const n = Number(s);
  return n <= MAX_YEARS ? n : null;
}

function cleanYears(s: string): string {
  return s.replace(/\D/g, "").slice(0, 2);
}

export function YearsStep(props: { ctx: StepCtx }): JSX.Element {
  const ctx = props.ctx;
  const c = stepCopy("years");
  const stored = untrack(() => answers.years);
  const initial = stored === null ? "" : String(stored);
  const [raw, setRaw] = createSignal(initial);
  const value = createMemo(() => parseYears(raw()));
  const invalid = createMemo(() => raw() !== "" && value() === null);
  createComputed(() => ctx.setCan(value() !== null));
  let input!: HTMLInputElement;

  const go = () => {
    const n = value();
    if (n !== null) commit("years", n);
    else input.focus({ preventScroll: true });
  };
  ctx.bind(go);

  const view = (
    <>
      <h1 class="fm-q" id={ctx.qid}>
        {c.prompt}
      </h1>
      <div class="fm-ctl fm-gpa">
        <div class="ui-field" data-invalid={invalid() ? "" : undefined} onClick={() => input.focus({ preventScroll: true })}>
          <MarkGlyph />
          <input
            ref={input}
            type="text"
            inputmode="numeric"
            enterkeyhint="next"
            autocomplete="off"
            spellcheck={false}
            maxLength={2}
            placeholder={c.placeholder}
            value={initial}
            aria-labelledby={ctx.qid}
            aria-describedby={ctx.hid}
            aria-invalid={invalid() ? "true" : undefined}
            onInput={(e) => {
              const el = e.currentTarget;
              const clean = cleanYears(el.value);
              if (clean !== el.value) el.value = clean;
              setRaw(clean);
            }}
            onKeyDown={(e) => {
              if (e.key !== "Enter" || e.isComposing) return;
              e.preventDefault();
              if (!e.repeat) go();
            }}
          />
        </div>
      </div>
      <div class="fm-body">
        <p class="fm-hint" id={ctx.hid}>
          {c.hint}
        </p>
      </div>
    </>
  );

  onMount(() => {
    if (wantsFocus(dir())) input.focus({ preventScroll: true });
  });

  return view;
}

export function PlaceStep(props: { ctx: StepCtx }): JSX.Element {
  const ctx = props.ctx;
  const c = stepCopy("place");
  const stored = untrack(() => answers.place);
  const initial = stored && stored !== "skip" ? stored.name : "";
  createComputed(() => ctx.setCan(true));
  let input!: HTMLInputElement;

  const go = () => {
    const name = input.value.trim().replace(/\s+/g, " ").slice(0, MAX_NAME);
    answer("place", name ? { name } : "skip");
    submit();
  };
  ctx.bind(go);

  const view = (
    <>
      <h1 class="fm-q" id={ctx.qid}>
        {c.prompt}
      </h1>
      <div class="fm-ctl">
        <div class="ui-field" onClick={() => input.focus({ preventScroll: true })}>
          <MarkGlyph />
          <input
            ref={input}
            type="text"
            enterkeyhint="go"
            autocomplete="off"
            autocapitalize="words"
            spellcheck={false}
            maxLength={MAX_NAME}
            placeholder={c.placeholder}
            value={initial}
            aria-labelledby={ctx.qid}
            aria-describedby={ctx.hid}
            onKeyDown={(e) => {
              if (e.key !== "Enter" || e.isComposing) return;
              e.preventDefault();
              if (!e.repeat) go();
            }}
          />
        </div>
      </div>
      <div class="fm-body">
        <p class="fm-hint" id={ctx.hid}>
          {c.hint}
        </p>
      </div>
    </>
  );

  onMount(() => {
    if (wantsFocus(dir())) input.focus({ preventScroll: true });
  });

  return view;
}
