import { Show, createSignal, createUniqueId } from "solid-js";
import type { JSX } from "solid-js";
import { copy, cta } from "../lib/copy";
import { back, commit, dir, step, stepId, steps } from "../lib/store";
import { hold } from "./ctx";
import type { StepCtx } from "./ctx";
import { PlaceStep, YearsStep } from "./HaveSteps";
import { ReturnKey } from "./icons";
import { GpaStep, PastStep, SearchStep } from "./Steps";
import "./form.css";

export function FormView(): JSX.Element {
  const qid = createUniqueId();
  const hid = createUniqueId();
  const [can, setCan] = createSignal(false);
  let go: () => void = () => {};
  let submitEl: HTMLButtonElement | undefined;
  const ctx: StepCtx = {
    qid,
    hid,
    setCan,
    bind: (fn) => {
      go = fn;
    },
    submitEl: () => submitEl,
  };

  return (
    <div class="fm" data-dir={dir()}>
      <section class="fm-step" data-step={stepId()}>
        <Show when={stepId()} keyed>
          {(id) => (id === "gpa" ? <GpaStep ctx={ctx} /> : id === "past" ? <PastStep ctx={ctx} /> : id === "years" ? <YearsStep ctx={ctx} /> : id === "place" ? <PlaceStep ctx={ctx} /> : <SearchStep id={id} ctx={ctx} />)}
        </Show>
        <div class="fm-foot">
          <button class="ui-btn ui-btn-ghost fm-back" type="button" onPointerDown={hold} onMouseDown={hold} onClick={() => back()}>
            {copy.cta.back}
          </button>
          <Show when={stepId() === "gpa"}>
            <button class="ui-btn ui-btn-ghost" type="button" onPointerDown={hold} onMouseDown={hold} onClick={() => commit("gpa", "skip")}>
              {copy.cta.skip}
            </button>
          </Show>
          <Show
            when={step() === steps().length - 1}
            fallback={
              <button class="ui-btn ui-btn-line fm-go" type="button" disabled={!can()} onPointerDown={hold} onMouseDown={hold} onClick={() => go()}>
                {copy.cta.next}
                <ReturnKey />
              </button>
            }
          >
            <button ref={submitEl} class="ui-btn ui-btn-red fm-go" type="button" onPointerDown={hold} onMouseDown={hold} onClick={() => go()}>
              {cta().submit}
              <ReturnKey />
            </button>
          </Show>
        </div>
      </section>
    </div>
  );
}
