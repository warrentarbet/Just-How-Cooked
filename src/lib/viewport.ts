export function trackKeyboard(): () => void {
  const vv = window.visualViewport;
  if (!vv) return () => {};
  const root = document.documentElement;
  let last = -1;
  const set = () => {
    if (vv.scale > 1.01) return;
    const kb = Math.max(0, Math.round(window.innerHeight - vv.height - vv.offsetTop));
    if (kb === last) return;
    last = kb;
    root.style.setProperty("--kb", `${kb}px`);
  };
  vv.addEventListener("resize", set);
  set();
  return () => {
    vv.removeEventListener("resize", set);
    root.style.removeProperty("--kb");
  };
}
