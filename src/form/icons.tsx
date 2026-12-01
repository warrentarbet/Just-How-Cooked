import type { JSX } from "solid-js";

export function MarkGlyph(): JSX.Element {
  return (
    <svg class="ui-field-mark" width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M5 3.5 8.5 7 5 10.5" />
    </svg>
  );
}

export function ClearGlyph(): JSX.Element {
  return (
    <svg width="10" height="10" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="m3 3 6 6M9 3 3 9" />
    </svg>
  );
}

export function ReturnKey(): JSX.Element {
  return (
    <span class="ui-kbd" aria-hidden="true">
      <svg width="10" height="10" viewBox="0 0 10 10" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round">
        <path d="M8.5 2v3.5h-6M4.5 3.5l-2 2 2 2" />
      </svg>
    </span>
  );
}
