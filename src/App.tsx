import { Match, Show, Suspense, Switch, createEffect, lazy, on, onCleanup, onMount } from "solid-js";
import { FormView, Progress, Summary } from "./form";
import { Landing, trackHistory } from "./landing";
import { copy, cta } from "./lib/copy";
import { restart, step, steps, view } from "./lib/store";
import { trackKeyboard } from "./lib/viewport";
import "./styles/app.css";

const ProcessingView = lazy(() => import("./result/ProcessingView"));
const ResultView = lazy(() => import("./result/ResultView"));
const Locked = lazy(() => import("./uncooked/Locked"));

const pad = (n: number) => String(n).padStart(2, "0");

export default function App() {
  onMount(() => onCleanup(trackKeyboard()));
  trackHistory();

  createEffect(
    on(
      step,
      (s) => {
        if (s < 2) return;
        void ProcessingView.preload();
        void ResultView.preload();
        void Locked.preload();
      },
      { defer: true },
    ),
  );

  createEffect(
    on(
      view,
      (v) => {
        if (v === "result") window.scrollTo(0, 0);
      },
      { defer: true },
    ),
  );

  return (
    <div class="app" data-view={view()}>
      <header class="app-top">
        <a class="app-brand" href="/">
          <i class="app-dot" aria-hidden="true" />
          <span class="app-name">{copy.brand.name}</span>
        </a>
        <Switch>
          <Match when={view() === "form"}>
            <div class="app-mid">
              <Progress />
            </div>
            <div class="app-end">
              <span class="app-count" aria-hidden="true">
                <b>{pad(step() + 1)}</b>/{pad(steps().length)}
              </span>
            </div>
          </Match>
          <Match when={view() === "result"}>
            <div class="app-end">
              <button class="ui-btn ui-btn-ghost ui-btn-sm app-again" type="button" onClick={restart}>
                {cta().again}
              </button>
            </div>
          </Match>
        </Switch>
      </header>
      <aside class="app-side">
        <Show when={view() !== "landing"}>
          <Summary />
        </Show>
      </aside>
      <main class="app-main">
        <Switch>
          <Match when={view() === "landing"}>
            <Landing />
          </Match>
          <Match when={view() === "form"}>
            <FormView />
          </Match>
          <Match when={view() === "processing"}>
            <Suspense>
              <ProcessingView />
            </Suspense>
          </Match>
          <Match when={view() === "result"}>
            <Suspense>
              <ResultView />
              <Locked />
            </Suspense>
          </Match>
        </Switch>
      </main>
    </div>
  );
}
