import { createUniqueId, onCleanup, onMount } from "solid-js";
import type { JSX } from "solid-js";
import { tenure } from "../lib/labels";
import { processing } from "../lib/processing";
import { finishProcessing, request } from "../lib/store";
import { canFill, fill, rng, seedOf, shuffle } from "../lib/template";
import type { ScoreRequest, Vars } from "../lib/types";
import "./processing.css";

export const LINE_MS = 640;
export const LINES = 7;

const SLOTS = "GGFGFGF";
const PERSONAL = ["company", "role", "school", "degree"] as const;

type Picked = { text: string; at: number };

function varsOf(req: ScoreRequest): Vars {
  const v: Vars = { company: req.company.name, role: req.role.name, school: req.school.name, degree: req.degree.name };
  if (typeof req.gpa === "number") v.gpa = req.gpa.toFixed(2);
  return v;
}

function draw(pool: readonly string[], order: ReadonlyMap<string, number>, used: Set<string>, v: Vars, open: Set<string>): Picked | undefined {
  let first: string | undefined;
  for (const line of pool) {
    if (used.has(line) || !canFill(line, v)) continue;
    first ??= line;
    if (PERSONAL.some((k) => open.has(k) && line.includes(`{${k}}`))) {
      first = line;
      break;
    }
  }
  if (first === undefined) return undefined;
  used.add(first);
  for (const k of PERSONAL) if (first.includes(`{${k}}`)) open.delete(k);
  return { text: first, at: order.get(first) ?? 0 };
}

function indexOf(list: readonly string[]): Map<string, number> {
  const m = new Map<string, number>();
  list.forEach((line, i) => m.set(line, i));
  return m;
}

function choose(req: ScoreRequest): string[] {
  const rand = rng(seedOf(req));
  const v = varsOf(req);
  const have = req.mode === "have";
  const general = have ? processing.have : processing.lines;
  const family = (!have && req.role.family && processing.byFamily[req.role.family]) || [];
  const gOrder = indexOf(general);
  const fOrder = indexOf(family);
  const gPool = shuffle(general, rand);
  const fPool = shuffle(family, rand);
  const used = new Set<string>();
  const open = new Set<string>(PERSONAL);
  const g: Picked[] = [];
  const f: Picked[] = [];
  const kinds: ("G" | "F")[] = [];
  for (const slot of SLOTS) {
    const fromFamily = slot === "F" ? draw(fPool, fOrder, used, v, open) : undefined;
    if (fromFamily) {
      f.push(fromFamily);
      kinds.push("F");
      continue;
    }
    const fromGeneral = draw(gPool, gOrder, used, v, open) ?? draw(fPool, fOrder, used, v, open);
    if (!fromGeneral) break;
    if (gOrder.has(fromGeneral.text)) {
      g.push(fromGeneral);
      kinds.push("G");
    } else {
      f.push(fromGeneral);
      kinds.push("F");
    }
  }
  g.sort((a, b) => a.at - b.at);
  f.sort((a, b) => a.at - b.at);
  let gi = 0;
  let fi = 0;
  return kinds.map((k) => fill(k === "G" ? g[gi++].text : f[fi++].text, v, rand));
}

function subOf(req: ScoreRequest): [string, string] {
  return req.mode === "have" ? [tenure(req.years ?? 0), req.location ?? ""] : [req.degree.name, req.school.name];
}

function stamp(i: number): string {
  return ((i * LINE_MS) / 1000).toFixed(2).padStart(5, "0");
}

export default function ProcessingView(): JSX.Element {
  const id = createUniqueId();
  const req = request();
  const lines = req ? choose(req) : [];
  const sub = req ? subOf(req) : ["", ""];
  let heading: HTMLHeadingElement | undefined;

  onMount(() => {
    const ms = matchMedia("(prefers-reduced-motion: reduce)").matches ? LINE_MS / 2 : LINE_MS;
    const t = setTimeout(finishProcessing, LINES * ms);
    onCleanup(() => clearTimeout(t));
    heading?.focus({ preventScroll: true });
  });

  return (
    <section class="rs-proc" aria-busy="true" aria-labelledby={id}>
      <h1 class="rs-proc-q" id={id} tabindex="-1" ref={heading}>
        <span>{req?.role.name}</span>
        <i> · </i>
        <span>{req?.company.name}</span>
      </h1>
      <p class="rs-proc-sub">
        {sub[0]}
        {sub[1] ? <i> · </i> : null}
        {sub[1]}
      </p>
      <div class="rs-proc-bar">
        <i />
      </div>
      <ol class="rs-lines" aria-hidden="true">
        {lines.map((text, i) => (
          <li class="rs-line" style={{ "--i": String(i) }}>
            <time>{stamp(i)}</time>
            <span>{text}</span>
            <i class="rs-st" />
          </li>
        ))}
      </ol>
    </section>
  );
}
