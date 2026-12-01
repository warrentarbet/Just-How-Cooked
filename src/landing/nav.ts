import { createEffect, on, onCleanup, onMount } from "solid-js";
import { back, goTo, step, steps, toLanding, view } from "../lib/store";

type Marked = { jhc?: number } | null;

export function trackHistory(): void {
  let armed = false;

  const arm = () => {
    if (armed) return;
    history.pushState({ jhc: 1 }, "");
    armed = true;
  };

  const onPop = () => {
    armed = false;
    const v = view();
    if (v === "landing") return;
    if (v === "form" && step() === 0) {
      toLanding();
      return;
    }
    if (v === "form") back();
    else if (v === "result") {
      const list = steps();
      goTo(list[list.length - 1]);
    }
    arm();
  };

  onMount(() => {
    armed = !!(history.state as Marked)?.jhc;
    addEventListener("popstate", onPop);
    onCleanup(() => removeEventListener("popstate", onPop));
  });

  createEffect(
    on(
      view,
      (v) => {
        if (v !== "landing") arm();
        else if (armed) {
          armed = false;
          history.back();
        }
      },
      { defer: true },
    ),
  );
}
