export type StepCtx = {
  qid: string;
  hid: string;
  setCan: (v: boolean) => void;
  bind: (go: () => void) => void;
  submitEl: () => HTMLButtonElement | undefined;
};

export function wantsFocus(dir: number): boolean {
  return dir !== 0 || window.matchMedia("(pointer: fine)").matches;
}

export function hold(e: Event): void {
  e.preventDefault();
}
