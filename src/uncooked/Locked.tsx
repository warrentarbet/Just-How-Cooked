import { createSignal, createUniqueId, onCleanup } from "solid-js";
import type { JSX } from "solid-js";
import { uncooked } from "../lib/uncooked";
import { request, result } from "../lib/store";
import { seedOf } from "../lib/template";
import type { Channel } from "../lib/types";
import { subscribe } from "./api";
import { displayContact, editPhone, normalizeContact } from "./contact";
import { blurred } from "./feed";
import "./uncooked.css";

type Status = "idle" | "sending" | "done";

const CHECK = "m3.5 8.5 3 3 6-7";

export default function Locked(): JSX.Element {
  const res = result();
  const req = request();
  if (!res || !req) return null;

  const u = uncooked();
  const f = u.form;
  const tid = createUniqueId();
  const fid = createUniqueId();
  const doneId = createUniqueId();
  const t = 1700 + res.reasons.length * 90;
  const lay = blurred(seedOf(req), res.locked.length);
  const position = { company: req.company.name, role: req.role.name, score: res.score };

  const [mode, setMode] = createSignal<Channel>("sms");
  const [phone, setPhone] = createSignal("");
  const [email, setEmail] = createSignal("");
  const [invalid, setInvalid] = createSignal(false);
  const [status, setStatus] = createSignal<Status>("idle");
  const [sent, setSent] = createSignal("");
  const sms = () => mode() === "sms";

  let field!: HTMLInputElement;
  let doneTitle!: HTMLHeadingElement;
  let live = true;
  onCleanup(() => {
    live = false;
  });

  const onInput: JSX.EventHandler<HTMLInputElement, InputEvent> = (e) => {
    const el = e.currentTarget;
    if (!sms()) {
      setEmail(el.value);
      if (invalid() && normalizeContact("email", el.value)) setInvalid(false);
      return;
    }
    const next = editPhone(el.value, el.selectionStart ?? el.value.length, phone(), e.inputType ?? "");
    if (el.value !== next.value) el.value = next.value;
    if (document.activeElement === el) el.setSelectionRange(next.caret, next.caret);
    setPhone(next.value);
    if (invalid() && normalizeContact("sms", next.value)) setInvalid(false);
  };

  const toggle = () => {
    if (status() !== "idle") return;
    setInvalid(false);
    setMode(sms() ? "email" : "sms");
    field.focus();
  };

  const onSubmit: JSX.EventHandler<HTMLFormElement, SubmitEvent> = async (e) => {
    e.preventDefault();
    if (status() !== "idle") return;
    const channel = mode();
    const raw = channel === "sms" ? phone() : email();
    if (!normalizeContact(channel, raw)) {
      setInvalid(true);
      field.focus();
      return;
    }
    setInvalid(false);
    setStatus("sending");
    try {
      const out = await subscribe({ channel, contact: raw, position });
      if (!live) return;
      setSent(displayContact(out.channel, out.contact));
      setStatus("done");
      doneTitle.focus({ preventScroll: true });
    } catch {
      if (!live) return;
      setStatus("idle");
      setInvalid(true);
      field.focus();
    }
  };

  return (
    <section class="uc" aria-labelledby={tid} style={{ "--t": `${t}ms` }}>
      <div class="uc-edge">
        <span class="uc-cap">
          <i class="ui-dot" />
          <span class="ui-eyebrow ui-eyebrow-red">{u.eyebrow}</span>
        </span>
      </div>
      <div class="uc-body">
        <div class="uc-rows" aria-hidden="true">
          <div class="uc-lk">
            {res.locked.map((l, i) => (
              <div class="uc-row">
                <span class="uc-sk uc-sk-v" />
                <div>
                  <b>{l.label}</b>
                  <span class="uc-sk" style={{ "--w": `${lay.bars[i][0]}%` }} />
                  <span class="uc-sk" style={{ "--w": `${lay.bars[i][1]}%` }} />
                </div>
              </div>
            ))}
          </div>
          <div class="uc-more">
            <div class="uc-top">
              <p class="uc-k">
                <i class="ui-dot" />
                <span>{u.features[2]?.title}</span>
                <time>{lay.top.at}</time>
              </p>
              <div class="uc-top-r">
                <span class="uc-top-v">
                  {lay.top.value}
                  <i>%</i>
                </span>
                <div>
                  <b>{lay.top.jobs}</b>
                  <span class="uc-sk" style={{ "--w": `${lay.top.bar}%` }} />
                </div>
              </div>
            </div>
            <div class="uc-feed">
              <p class="uc-k">
                <span>{u.features[3]?.title}</span>
              </p>
              {lay.cuts.map((c) => (
                <div class="uc-cut">
                  <time>{c.at}</time>
                  <div>
                    <span class="uc-sk" style={{ "--w": `${c.bar}%` }} />
                    <b>{c.jobs}</b>
                  </div>
                  <span class="uc-cut-n">{c.count}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
        <div class="uc-card ui-panel ui-panel-red">
          <h2 class="uc-title" id={tid}>
            {u.title}
          </h2>
          <p class="uc-pitch">{u.pitch}</p>
          <ol class="uc-feats">
            {u.features.map((x, i) => (
              <li class="uc-feat">
                <i aria-hidden="true">{String(i + 1).padStart(2, "0")}</i>
                <div>
                  <b>{x.title}</b>
                  <span>{x.body}</span>
                </div>
              </li>
            ))}
          </ol>
          <p class="uc-price">
            <b>{u.price.intro}</b>
            <span>{u.price.introLabel}</span>
            <i>{u.price.then}</i>
          </p>
          <div class="uc-slot">
            <form class="uc-form" novalidate data-gone={status() === "done" ? "" : undefined} onSubmit={onSubmit}>
              <div class="ui-field uc-field" data-invalid={invalid() ? "" : undefined} data-mode={mode()}>
                <span class="uc-pre" aria-hidden="true" hidden={!sms()}>
                  +1
                </span>
                <input
                  ref={field}
                  type={sms() ? "tel" : "email"}
                  inputmode={sms() ? "tel" : "email"}
                  autocomplete={sms() ? "tel-national" : "email"}
                  enterkeyhint="go"
                  autocapitalize="off"
                  spellcheck={false}
                  maxlength={sms() ? 20 : 120}
                  placeholder={sms() ? f.phonePlaceholder : f.emailPlaceholder}
                  aria-label={sms() ? f.phonePlaceholder : f.emailPlaceholder}
                  aria-describedby={fid}
                  aria-invalid={invalid() ? "true" : undefined}
                  value={sms() ? phone() : email()}
                  readOnly={status() !== "idle"}
                  onInput={onInput}
                />
                <i class="ui-scan" hidden={status() !== "sending"} />
              </div>
              <button class="ui-btn ui-btn-ghost ui-btn-sm uc-switch" type="button" disabled={status() !== "idle"} onClick={toggle}>
                {sms() ? f.useEmail : f.usePhone}
              </button>
              <button
                class="ui-btn ui-btn-red ui-btn-wide uc-go"
                type="submit"
                disabled={status() !== "idle"}
                aria-busy={status() === "sending" ? "true" : undefined}
              >
                {f.submit}
              </button>
              <p class="uc-fine" id={fid}>
                {f.fineprint}
              </p>
            </form>
            <div
              class="uc-done"
              role="status"
              data-on={status() === "done" ? "" : undefined}
              aria-hidden={status() === "done" ? undefined : "true"}
              aria-labelledby={doneId}
            >
              <span class="uc-ring" aria-hidden="true">
                <svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
                  <path d={CHECK} />
                </svg>
              </span>
              <h3 class="uc-done-t" id={doneId} tabindex="-1" ref={doneTitle}>
                {u.done.title}
              </h3>
              <p class="uc-done-b">{u.done.body}</p>
              <p class="uc-done-to">{sent()}</p>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
