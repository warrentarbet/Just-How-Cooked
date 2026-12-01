import { onMount } from "solid-js";
import type { JSX } from "solid-js";
import { request, result } from "../lib/store";
import { caseId } from "../lib/template";
import type { Reason } from "../lib/types";
import { runwayLine } from "./runway";
import "./result.css";
import "./runway.css";

const DIGITS = "0\n1\n2\n3\n4\n5\n6\n7\n8\n9";
const ONES = `${DIGITS}\n${DIGITS}\n${DIGITS}`;
const UNIT = /^(.*\d)(\s?(?:%|[A-Za-z]{1,4}))$/;

type Column = { strip: string; to: number };

function columns(score: number): Column[] {
  const ones: Column = { strip: ONES, to: 20 + (score % 10) };
  if (score >= 100) return [{ strip: "0\n1", to: 1 }, { strip: `${DIGITS}\n0`, to: 10 }, ones];
  if (score >= 10) return [{ strip: DIGITS, to: Math.floor(score / 10) }, ones];
  return [ones];
}

function ems(s: string): number {
  let w = 0;
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    if ((c >= 48 && c <= 57) || c === 36) w += 0.65;
    else if (c === 46 || c === 44 || c === 58 || c === 39) w += 0.23;
    else if (c === 32 || c === 160) w += 0.31;
    else if (c === 47) w += 0.47;
    else if (c === 77 || c === 87 || c === 109 || c === 119 || c === 37 || c === 64) w += 1.02;
    else if (c >= 97 && c <= 122) w += 0.62;
    else w += 0.8;
  }
  return w;
}

function Figure(props: { value: string }): JSX.Element {
  const value = props.value.trim();
  const m = UNIT.exec(value);
  const main = m ? m[1] : value;
  const width = ems(main) - 0.02 * main.length + (m ? 0.04 + 0.54 * ems(m[2]) : 0);
  return (
    <span class="rs-why-v" style={{ "--w": width.toFixed(2) }}>
      {m ? m[1] : props.value}
      {m ? <small>{m[2]}</small> : null}
    </span>
  );
}

function Row(props: { reason: Reason; i: number }): JSX.Element {
  return (
    <li class="rs-why-row" style={{ "--i": String(props.i) }}>
      <Figure value={props.reason.value} />
      <div class="rs-why-t">
        <p class="rs-why-l">{props.reason.label}</p>
        <p class="rs-why-d">{props.reason.detail}</p>
      </div>
    </li>
  );
}

export default function ResultView(): JSX.Element {
  const data = result();
  const req = request();
  if (!data || !req) return <div class="rs" />;

  const raw = Number.isFinite(data.score) ? Math.round(data.score) : 0;
  const score = Math.min(100, Math.max(0, raw));
  const heat = (0.25 + (0.75 * score) / 100).toFixed(3);
  const cols = columns(score);
  const reasons = data.reasons;
  const lead = data.runway ? runwayLine(data.runway) : "";
  let heading: HTMLHeadingElement | undefined;

  onMount(() => heading?.focus({ preventScroll: true }));

  return (
    <div class="rs">
      <article class="rs-card ui-panel" data-cols={cols.length} style={{ "--score": String(score), "--heat": heat }}>
        <div class="rs-top">
          <p class="rs-target">
            {req.role.name}
            <i> · </i>
            {req.company.name}
          </p>
          <span class="rs-id">#{caseId(req)}</span>
        </div>
        <h1 class="rs-score" tabindex="-1" ref={heading}>
          <span class="ui-sr">
            {score}% {data.verdict.label}
          </span>
          <i class="rs-glow" aria-hidden="true" />
          <span class="rs-odo" aria-hidden="true">
            {cols.map((c) => (
              <span class="rs-col">
                <span class="rs-strip" style={{ transform: `translateY(-${c.to}em)` }}>
                  {c.strip}
                </span>
              </span>
            ))}
          </span>
          <span class="rs-pct" aria-hidden="true">
            %
          </span>
        </h1>
        <div class="rs-heat" aria-hidden="true">
          <i class="rs-heat-track" />
          <span class="rs-heat-fill">
            <i class="rs-heat-lit" />
            <i class="rs-heat-edge" />
          </span>
          <span class="rs-heat-scale">
            <span>0</span>
            <span>50</span>
            <span>100</span>
          </span>
        </div>
        <div class="rs-verdict">
          <p class="rs-vlabel">
            <i class="ui-dot" />
            {data.verdict.label}
          </p>
          {lead ? <p class="rs-run">{lead}</p> : null}
          <p class="rs-vline">{data.verdict.line}</p>
        </div>
      </article>
      <ol class="rs-why">
        {reasons.map((reason, i) => (
          <Row reason={reason} i={i} />
        ))}
      </ol>
    </div>
  );
}
