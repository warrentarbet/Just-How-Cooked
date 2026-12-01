import { For, createComputed, createMemo, createSignal, onMount, untrack } from "solid-js";
import type { JSX } from "solid-js";
import { stepCopy } from "../lib/copy";
import { A11Y } from "../lib/labels";
import { MAX_PAST, addPast, answered, answers, commit, dir, mode, next, removePast, submit, vars } from "../lib/store";
import { fill, rng } from "../lib/template";
import type { ChoiceOf, CompanyAnswer, StepId } from "../lib/types";
import { Combobox, loadIndex, normalize, prefetch } from "../search";
import type { ComboboxHandle, Listed } from "../search";
import { hold, wantsFocus } from "./ctx";
import type { StepCtx } from "./ctx";
import { cleanGpa, parseGpa } from "./gpa";
import { ClearGlyph, MarkGlyph } from "./icons";

export type SearchId = "company" | "role" | "school" | "degree";

const AHEAD: Partial<Record<StepId, Listed>> = { company: "role", role: "school" };

function texts(id: StepId): { q: string; hint: string; placeholder: string } {
  const c = stepCopy(id);
  const v = untrack(() => vars());
  return { q: fill(c.prompt, v, rng(0)), hint: fill(c.hint, v, rng(0)), placeholder: c.placeholder };
}

function isFree(choice: object): boolean {
  return Object.keys(choice).length === 1;
}

function focuser() {
  let handle: ComboboxHandle | undefined;
  let pending = false;
  return {
    take(h: ComboboxHandle) {
      handle = h;
      if (pending) {
        pending = false;
        h.focus();
      }
    },
    focus() {
      if (handle) handle.focus();
      else pending = true;
    },
    get(): ComboboxHandle | undefined {
      return handle;
    },
  };
}

export function SearchStep(props: { id: SearchId; ctx: StepCtx }): JSX.Element {
  const id = props.id;
  const ctx = props.ctx;
  const t = texts(id);
  const initial = untrack(() => answers[id]?.name ?? "");
  const schoolId = id === "degree" ? untrack(() => answers.school?.id) : undefined;
  const [filled, setFilled] = createSignal(initial.trim() !== "");
  createComputed(() => ctx.setCan(filled() || answered(id)));
  const f = focuser();

  const pick = (choice: ChoiceOf[SearchId]) => {
    const prev = answers[id];
    if (prev && isFree(choice) && normalize(prev.name) === normalize(choice.name)) {
      next();
      return;
    }
    if ("id" in choice && id === "school" && choice.id !== undefined) prefetch("degree", choice.id);
    commit(id, choice);
  };

  ctx.bind(() => {
    if (!f.get()?.commit()) next();
  });

  const view = (
    <>
      <h1 class="fm-q" id={ctx.qid}>
        {t.q}
      </h1>
      <div class="fm-ctl">
        <Combobox
          source={id}
          schoolId={schoolId}
          initial={initial}
          placeholder={t.placeholder}
          labelledBy={ctx.qid}
          describedBy={ctx.hid}
          suggestOnEmpty={schoolId !== undefined}
          enterKeyHint="next"
          onPick={pick}
          onInput={(text) => setFilled(text.trim() !== "")}
          onIdleEnter={() => next()}
          handle={f.take}
        />
      </div>
      <div class="fm-body">
        <p class="fm-hint" id={ctx.hid}>
          {t.hint}
        </p>
      </div>
    </>
  );

  onMount(() => {
    const h = f.get();
    if (h) setFilled(h.value().trim() !== "");
    if (wantsFocus(dir())) f.focus();
    if (id === "degree") {
      if (schoolId !== undefined) prefetch("degree", schoolId);
      return;
    }
    const ahead = mode() === "have" && id === "role" ? undefined : AHEAD[id];
    const next = () => {
      if (ahead) prefetch(ahead);
    };
    loadIndex(id).then(next, next);
  });

  return view;
}

export function GpaStep(props: { ctx: StepCtx }): JSX.Element {
  const ctx = props.ctx;
  const t = texts("gpa");
  const stored = untrack(() => answers.gpa);
  const initial = typeof stored === "number" ? stored.toFixed(2) : "";
  const [raw, setRaw] = createSignal(initial);
  const value = createMemo(() => parseGpa(raw()));
  const invalid = createMemo(() => raw() !== "" && value() === null);
  createComputed(() => ctx.setCan(value() !== null || (raw() === "" && answers.gpa === "skip")));
  let input!: HTMLInputElement;

  const go = () => {
    const n = value();
    if (n !== null) commit("gpa", n);
    else if (raw() === "" && answers.gpa === "skip") next();
    else input.focus({ preventScroll: true });
  };
  ctx.bind(go);

  const view = (
    <>
      <h1 class="fm-q" id={ctx.qid}>
        {t.q}
      </h1>
      <div class="fm-ctl fm-gpa">
        <div class="ui-field" data-invalid={invalid() ? "" : undefined} onClick={() => input.focus({ preventScroll: true })}>
          <MarkGlyph />
          <input
            ref={input}
            type="text"
            inputmode="decimal"
            enterkeyhint="next"
            autocomplete="off"
            spellcheck={false}
            maxLength={4}
            placeholder={t.placeholder}
            value={initial}
            aria-labelledby={ctx.qid}
            aria-describedby={ctx.hid}
            aria-invalid={invalid() ? "true" : undefined}
            onInput={(e) => {
              const el = e.currentTarget;
              const typed = !e.inputType || e.inputType.startsWith("insert");
              const clean = cleanGpa(el.value, typed);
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
          {t.hint}
        </p>
      </div>
    </>
  );

  onMount(() => {
    if (input.value !== raw()) setRaw(cleanGpa(input.value, false));
    if (wantsFocus(dir())) input.focus({ preventScroll: true });
    prefetch("company");
  });

  return view;
}

export function PastStep(props: { ctx: StepCtx }): JSX.Element {
  const ctx = props.ctx;
  const t = texts("past");
  const full = createMemo(() => answers.past.length >= MAX_PAST);
  const taken = createMemo(() => answers.past.map((p) => p.name));
  createComputed(() => ctx.setCan(true));
  const f = focuser();
  let live = false;
  let list!: HTMLUListElement;

  const pick = (choice: CompanyAnswer) => {
    addPast(choice);
    f.get()?.clear();
    if (answers.past.length >= MAX_PAST) ctx.submitEl()?.focus({ preventScroll: true });
  };

  ctx.bind(() => {
    const h = f.get();
    if (h && !full() && h.value().trim()) h.commit();
    submit();
  });

  const remove = (i: number, btn: HTMLButtonElement) => {
    const had = document.activeElement === btn;
    removePast(i);
    if (!had) return;
    const rest = list.querySelectorAll<HTMLButtonElement>("button");
    const to = rest[Math.min(i, rest.length - 1)];
    if (to) to.focus({ preventScroll: true });
    else f.focus();
  };

  const view = (
    <>
      <h1 class="fm-q" id={ctx.qid}>
        {t.q}
      </h1>
      <div class="fm-ctl">
        <Combobox
          source="company"
          placeholder={t.placeholder}
          labelledBy={ctx.qid}
          describedBy={ctx.hid}
          exclude={taken()}
          enterKeyHint="done"
          disabled={full()}
          onPick={pick}
          onIdleEnter={() => submit()}
          handle={f.take}
        />
      </div>
      <div class="fm-body">
        <p class="fm-hint" id={ctx.hid}>
          {t.hint}
        </p>
        <ul class="fm-chips" ref={list}>
          <For each={answers.past}>
            {(entry, i) => {
              const fresh = live;
              return (
                <li class="fm-chip" data-in={fresh ? "" : undefined}>
                  <span title={entry.name}>{entry.name}</span>
                  <button type="button" aria-label={`${A11Y.remove} ${entry.name}`} onPointerDown={hold} onMouseDown={hold} onClick={(e) => remove(i(), e.currentTarget)}>
                    <ClearGlyph />
                  </button>
                </li>
              );
            }}
          </For>
        </ul>
      </div>
    </>
  );

  onMount(() => {
    live = true;
    prefetch("company");
    if (!wantsFocus(dir())) return;
    if (full()) ctx.submitEl()?.focus({ preventScroll: true });
    else f.focus();
  });

  return view;
}
