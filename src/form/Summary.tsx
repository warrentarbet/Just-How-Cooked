import { Show, createMemo, onMount } from "solid-js";
import type { JSX } from "solid-js";
import { stepLabel, tagline } from "../lib/copy";
import { FAMILY_LABELS, LEVEL_LABELS, SECTOR_LABELS, place, tenure } from "../lib/labels";
import { MAX_PAST, answered, answers, goTo, reachable, step, steps, view } from "../lib/store";
import type { AnyStepId } from "../lib/types";
import { hold } from "./ctx";
import "./form.css";

const EMPTY = "—";

function valueOf(id: AnyStepId): string {
  switch (id) {
    case "gpa": {
      const g = answers.gpa;
      return typeof g === "number" ? g.toFixed(2) : EMPTY;
    }
    case "past":
      return answers.past.map((p) => p.name).join(", ") || EMPTY;
    case "years":
      return answers.years === null ? EMPTY : tenure(answers.years);
    case "place": {
      const p = answers.place;
      return p && p !== "skip" ? p.name : EMPTY;
    }
    default:
      return answers[id]?.name || EMPTY;
  }
}

function detailOf(id: AnyStepId): string {
  switch (id) {
    case "company": {
      const s = answers.company?.sector;
      return s ? SECTOR_LABELS[s] : "";
    }
    case "role": {
      const f = answers.role?.family;
      return f ? FAMILY_LABELS[f] : "";
    }
    case "school": {
      const s = answers.school;
      return s ? place(s.city, s.state) : "";
    }
    case "degree": {
      const l = answers.degree?.level;
      return l ? LEVEL_LABELS[l] : "";
    }
    case "past": {
      const n = answers.past.length;
      return n ? `${n}/${MAX_PAST}` : "";
    }
    default:
      return "";
  }
}

function Row(props: { id: AnyStepId; index: number; live: () => boolean }): JSX.Element {
  const id = props.id;
  const index = props.index;
  const value = createMemo(() => valueOf(id));
  const detail = createMemo(() => detailOf(id));
  const has = createMemo(() => answered(id));
  const skip = createMemo(() => (id === "gpa" && answers.gpa === "skip") || (id === "place" && answers.place === "skip"));
  const current = createMemo(() => view() === "form" && step() === index);
  const off = createMemo(() => view() === "processing" || !reachable(id));
  return (
    <button
      class="fm-sum-row"
      type="button"
      data-id={id}
      data-empty={has() ? undefined : ""}
      data-skip={skip() ? "" : undefined}
      aria-current={current() ? "step" : undefined}
      disabled={off()}
      onPointerDown={hold}
      onMouseDown={hold}
      onClick={() => goTo(id)}
    >
      <span class="fm-sum-k ui-eyebrow">{stepLabel(id)}</span>
      <Show when={value()} keyed>
        {(text) => {
          const fresh = props.live();
          return (
            <span class="fm-sum-v" data-in={fresh ? "" : undefined}>
              {text}
            </span>
          );
        }}
      </Show>
      <span class="fm-sum-s">{detail()}</span>
    </button>
  );
}

export function Summary(): JSX.Element {
  let live = false;
  onMount(() => {
    live = true;
  });
  const list = steps();
  const empty = createMemo(() => !list.some(answered));
  return (
    <div class="fm-sum" data-empty={empty() ? "" : undefined}>
      {list.map((id, i) => (
        <Row id={id} index={i} live={() => live} />
      ))}
      <p class="fm-sum-tag">{tagline()}</p>
    </div>
  );
}
