import { batch, createMemo, createRenderEffect, createSignal, createUniqueId, onCleanup, onMount, untrack } from "solid-js";
import type { JSX } from "solid-js";
import { isServer } from "solid-js/web";
import { A11Y } from "../lib/labels";
import type { ChoiceOf, Source } from "../lib/types";
import { type Engine, LIMIT, loadEngine, normalize, peekEngine, validSchool } from "./data";
import { createMarker, spans } from "./marks";
import "./combobox.css";

export type ComboboxHandle = {
  focus(): void;
  commit(): boolean;
  clear(): void;
  value(): string;
};

export type ComboboxProps<S extends Source> = {
  source: S;
  schoolId?: number;
  initial?: string;
  placeholder: string;
  labelledBy: string;
  describedBy?: string;
  exclude?: readonly string[];
  suggestOnEmpty?: boolean;
  enterKeyHint?: "next" | "go" | "done";
  disabled?: boolean;
  onPick: (choice: ChoiceOf[S]) => void;
  onInput?: (text: string) => void;
  onIdleEnter?: () => void;
  handle?: (h: ComboboxHandle) => void;
};

const SLOTS = [0, 1, 2, 3, 4, 5, 6, 7] as const;
const NO_TOKENS: readonly string[] = [];

const tidy = (s: string) => s.replace(/\s+/g, " ").trim();
const prevent = (e: Event) => e.preventDefault();

function textNode(el: HTMLElement): Text {
  const f = el.firstChild;
  if (f && f.nodeType === 3 && !f.nextSibling) return f as Text;
  el.textContent = "";
  const t = document.createTextNode("");
  el.appendChild(t);
  return t;
}

export function Combobox<S extends Source>(props: ComboboxProps<S>): JSX.Element {
  const id = createUniqueId();
  const listId = `${id}-l`;
  const init = props.initial ?? "";
  const [text, setText] = createSignal(init);
  const [open, setOpen] = createSignal(false);
  const [active, setActive] = createSignal(0);
  const [loading, setLoading] = createSignal(false);
  const [index, setIndex] = createSignal<Engine<S> | undefined>(undefined);

  const excluded = createMemo(() => {
    const names = props.exclude;
    if (!names || !names.length) return null;
    const set = new Set<string>();
    for (const n of names) {
      const k = normalize(n);
      if (k) set.add(k);
    }
    return set.size ? set : null;
  });

  let root!: HTMLDivElement;
  let input!: HTMLInputElement;
  let list!: HTMLUListElement;
  let clearBtn!: HTMLButtonElement;
  const rows: HTMLLIElement[] = [];
  const prim: HTMLSpanElement[] = [];
  const sec: HTMLSpanElement[] = [];
  const pText: Text[] = [];
  const sText: Text[] = [];

  const ids = new Int32Array(LIMIT);
  const at = new Int32Array(16);
  const marker = createMarker(LIMIT);
  let count = 0;
  let free = -1;
  let lastQ: string | null = null;
  let lastIx: Engine<S> | undefined;
  let lastEx: Set<string> | null = null;
  const shownHidden = new Uint8Array(LIMIT).fill(1);
  const shownFree = new Uint8Array(LIMIT);
  const shownLit = new Uint8Array(LIMIT);
  const shownP: string[] = Array.from({ length: LIMIT }, () => "");
  const shownS: string[] = Array.from({ length: LIMIT }, () => "");
  let shownSel = -1;
  let shownVis = false;
  let shownEmpty = init === "";
  let loadKey = "";
  let alive = true;
  let drift = false;

  const wantsOpen = (t: string) => (t === "" ? !!props.suggestOnEmpty : t !== init);
  const focused = () => !isServer && document.activeElement === input;

  function ensure() {
    const source = props.source;
    const school = props.schoolId;
    const key = source === "degree" ? `degree:${validSchool(school) ? school : ""}` : source;
    if (key === loadKey) return;
    loadKey = key;
    const ready = peekEngine(source, school);
    if (ready || (source === "degree" && !validSchool(school))) {
      batch(() => {
        setIndex(() => ready);
        setLoading(false);
      });
      return;
    }
    batch(() => {
      setIndex(undefined);
      setLoading(true);
    });
    loadEngine(source, school).then(
      (ix) => {
        if (!alive || loadKey !== key) return;
        batch(() => {
          setIndex(() => ix);
          setLoading(false);
          setActive(0);
        });
      },
      () => {
        if (!alive || loadKey !== key) return;
        loadKey = "";
        setLoading(false);
      },
    );
  }

  function compute(q: string, ix: Engine<S> | undefined, ex: Set<string> | null) {
    count = 0;
    free = -1;
    const raw = tidy(q);
    const extra = ex === null ? 0 : ex.size;
    if (!raw) {
      if (!ix || !props.suggestOnEmpty) return;
      const r = ix.search("", LIMIT + extra);
      for (let k = 0; k < r.length && count < LIMIT; k++) if (ex === null || !ex.has(ix.key(r[k]))) ids[count++] = r[k];
      return;
    }
    const nq = normalize(raw);
    let exact = false;
    if (ix && nq) {
      const r = ix.search(raw, LIMIT + extra);
      for (let k = 0; k < r.length && count < LIMIT; k++) {
        const key = ix.key(r[k]);
        if (ex !== null && ex.has(key)) continue;
        ids[count++] = r[k];
        if (key === nq) exact = true;
      }
    }
    if (exact || (ex !== null && ex.has(nq))) return;
    if (count > LIMIT - 1) count = LIMIT - 1;
    free = count++;
  }

  function paint(q: string, ix: Engine<S> | undefined) {
    const toks = marker.live && count > (free >= 0 ? 1 : 0) ? normalize(q).split(" ") : NO_TOKENS;
    for (let s = 0; s < LIMIT; s++) {
      const row = rows[s];
      if (s >= count) {
        if (!shownHidden[s]) {
          row.hidden = true;
          shownHidden[s] = 1;
        }
        continue;
      }
      const fr = s === free ? 1 : 0;
      const p = fr || !ix ? `“${tidy(q)}”` : ix.primary(ids[s]);
      const sc = fr || !ix ? "" : ix.secondary(ids[s]);
      if (shownP[s] !== p) {
        pText[s].data = p;
        shownP[s] = p;
      }
      if (shownS[s] !== sc) {
        sText[s].data = sc;
        shownS[s] = sc;
      }
      if (shownFree[s] !== fr) {
        if (fr) row.setAttribute("data-free", "");
        else row.removeAttribute("data-free");
        shownFree[s] = fr;
      }
      const m = fr || toks.length === 0 ? 0 : spans(p, toks, at);
      marker.set(s, pText[s], at, m);
      const lit = m > 0 ? 1 : 0;
      if (shownLit[s] !== lit) {
        if (lit) row.setAttribute("data-m", "");
        else row.removeAttribute("data-m");
        shownLit[s] = lit;
      }
      if (shownHidden[s]) {
        row.hidden = false;
        shownHidden[s] = 0;
      }
    }
  }

  function reveal(s: number) {
    const li = rows[s];
    const top = li.offsetTop;
    const h = li.offsetHeight;
    const view = list.clientHeight;
    const st = list.scrollTop;
    const pad = 4;
    if (top - pad < st) list.scrollTop = top - pad;
    else if (top + h + pad > st + view) list.scrollTop = top + h + pad - view;
    else return;
    drift = true;
  }

  function finish(choice: ChoiceOf[S]) {
    const name = choice.name;
    input.value = name;
    batch(() => {
      setText(name);
      setOpen(false);
    });
    props.onPick(choice);
  }

  function pick(s: number): boolean {
    if (s < 0 || s >= count) return false;
    if (s === free || !lastIx) return commitText(untrack(text), false);
    finish(lastIx.choice(ids[s]));
    return true;
  }

  function commitText(raw: string, resolve: boolean): boolean {
    const name = tidy(raw);
    if (!name) return false;
    let choice = { name } as ChoiceOf[S];
    const ix = untrack(index);
    if (resolve && ix) {
      const nq = normalize(name);
      const ex = untrack(excluded);
      if (nq && (ex === null || !ex.has(nq))) {
        const r = ix.search(name, LIMIT);
        for (let k = 0; k < r.length; k++)
          if (ix.key(r[k]) === nq) {
            choice = ix.choice(r[k]);
            break;
          }
      }
    }
    finish(choice);
    return true;
  }

  function setValue(v: string) {
    input.value = v;
    batch(() => {
      setText(v);
      setActive(0);
      setOpen(focused() && wantsOpen(v));
    });
    props.onInput?.(v);
  }

  function commit(): boolean {
    const t = untrack(text);
    if (!t.trim()) return false;
    if (shownVis && shownSel >= 0) return pick(shownSel);
    if (t === init) {
      props.onIdleEnter?.();
      return true;
    }
    return commitText(t, true);
  }

  const handle: ComboboxHandle = {
    focus: () => input.focus({ preventScroll: true }),
    commit,
    clear: () => setValue(""),
    value: () => untrack(text),
  };

  const onInput: JSX.EventHandler<HTMLInputElement, InputEvent> = (e) => {
    const v = e.currentTarget.value;
    ensure();
    batch(() => {
      setText(v);
      setActive(0);
      setOpen(true);
    });
    props.onInput?.(v);
  };

  const onKeyDown: JSX.EventHandler<HTMLInputElement, KeyboardEvent> = (e) => {
    if (e.isComposing || e.keyCode === 229) return;
    switch (e.key) {
      case "ArrowDown":
      case "ArrowUp": {
        if (e.altKey || e.metaKey || e.ctrlKey) return;
        e.preventDefault();
        if (props.disabled) return;
        const down = e.key === "ArrowDown";
        if (!shownVis) {
          ensure();
          batch(() => {
            setActive(0);
            setOpen(true);
          });
          if (!down && count > 1) setActive(count - 1);
          if (shownSel > 0) reveal(shownSel);
          return;
        }
        const a = shownSel < 0 ? 0 : shownSel;
        const next = down ? (a + 1) % count : (a - 1 + count) % count;
        setActive(next);
        reveal(next);
        return;
      }
      case "Enter": {
        e.preventDefault();
        if (shownVis && shownSel >= 0) {
          pick(shownSel);
          return;
        }
        const t = untrack(text);
        if (!t.trim() || t === init) {
          props.onIdleEnter?.();
          return;
        }
        commitText(t, true);
        return;
      }
      case "Escape": {
        if (shownVis) {
          e.preventDefault();
          e.stopPropagation();
          setOpen(false);
          return;
        }
        if (untrack(text)) {
          e.preventDefault();
          e.stopPropagation();
          setValue("");
        }
        return;
      }
      case "Tab":
        setOpen(false);
        return;
    }
  };

  const onFocus = () => {
    ensure();
    if (wantsOpen(untrack(text)))
      batch(() => {
        setActive(0);
        setOpen(true);
      });
  };

  const slotOf = (t: EventTarget | null): number => {
    const li = t instanceof Element ? t.closest("li") : null;
    return li ? rows.indexOf(li as HTMLLIElement) : -1;
  };

  const el = (
    <div class="sx" ref={root} data-disabled={props.disabled ? "" : undefined}>
      <div
        class="ui-field"
        data-busy={loading() ? "" : undefined}
        onClick={(e) => {
          if (e.target !== input && !props.disabled) input.focus();
        }}
      >
        <svg class="ui-field-mark" width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M5 3.5 8.5 7 5 10.5" />
        </svg>
        <input
          ref={input}
          id={`${id}-i`}
          type="text"
          role="combobox"
          aria-expanded="false"
          aria-controls={listId}
          aria-autocomplete="list"
          aria-labelledby={props.labelledBy}
          aria-describedby={props.describedBy}
          autocomplete="off"
          autocapitalize="off"
          autocorrect="off"
          spellcheck="false"
          maxlength="120"
          enterkeyhint={props.enterKeyHint ?? "next"}
          placeholder={props.placeholder}
          disabled={props.disabled}
          attr:value={init}
          onInput={onInput}
          onKeyDown={onKeyDown}
          onFocus={onFocus}
          onBlur={() => setOpen(false)}
        />
        <button
          ref={clearBtn}
          class="ui-field-x"
          type="button"
          tabindex="-1"
          aria-label={A11Y.clear}
          aria-hidden={init === "" ? "true" : "false"}
          onPointerDown={prevent}
          onMouseDown={prevent}
          onClick={() => {
            setValue("");
            input.focus({ preventScroll: true });
            setOpen(wantsOpen(""));
          }}
        >
          <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="m3 3 6 6M9 3 3 9" />
          </svg>
        </button>
        <i class="ui-scan" hidden={!loading()} />
      </div>
      <ul
        ref={list}
        class="sx-list"
        id={listId}
        role="listbox"
        aria-labelledby={props.labelledBy}
        hidden
        on:pointerdown={(e) => {
          e.preventDefault();
          drift = true;
        }}
        on:mousedown={prevent}
        on:pointermove={(e) => {
          if (e.pointerType === "touch") return;
          drift = true;
          const s = slotOf(e.target);
          if (s >= 0 && s !== shownSel) setActive(s);
        }}
        on:click={(e) => {
          const s = slotOf(e.target);
          if (s >= 0) pick(s);
        }}
      >
        {SLOTS.map((s) => (
          <li ref={(e) => (rows[s] = e)} class="sx-row" id={`${id}-o${s}`} role="option" aria-selected="false" hidden>
            <span ref={(e) => (prim[s] = e)} class="sx-p" />
            <span ref={(e) => (sec[s] = e)} class="sx-s" />
          </li>
        ))}
      </ul>
    </div>
  );

  if (!isServer) {
    for (const s of SLOTS) {
      pText[s] = textNode(prim[s]);
      sText[s] = textNode(sec[s]);
    }

    createRenderEffect(() => {
      const q = text();
      const ix = index();
      const ex = excluded();
      const want = open() && !props.disabled;
      const a = active();
      const empty = q === "";
      if (empty !== shownEmpty) {
        clearBtn.setAttribute("aria-hidden", empty ? "true" : "false");
        shownEmpty = empty;
      }
      if (want && (q !== lastQ || ix !== lastIx || ex !== lastEx)) {
        lastQ = q;
        lastIx = ix;
        lastEx = ex;
        compute(q, ix, ex);
        paint(q, ix);
        if (drift) {
          list.scrollTop = 0;
          drift = false;
        }
      }
      const vis = want && count > 0;
      const sel = vis ? (a >= 0 && a < count ? a : 0) : -1;
      if (sel !== shownSel) {
        if (shownSel >= 0) rows[shownSel].setAttribute("aria-selected", "false");
        if (sel >= 0) {
          rows[sel].setAttribute("aria-selected", "true");
          input.setAttribute("aria-activedescendant", rows[sel].id);
        } else input.removeAttribute("aria-activedescendant");
        shownSel = sel;
      }
      if (vis !== shownVis) {
        list.hidden = !vis;
        input.setAttribute("aria-expanded", vis ? "true" : "false");
        if (vis) root.setAttribute("data-open", "");
        else root.removeAttribute("data-open");
        shownVis = vis;
      }
    });

    onMount(() => {
      const v = input.value;
      if (v !== untrack(text)) {
        setText(v);
        props.onInput?.(v);
      }
      if (focused()) onFocus();
      props.handle?.(handle);
    });

    onCleanup(() => {
      alive = false;
      marker.dispose();
    });
  }

  return el;
}
