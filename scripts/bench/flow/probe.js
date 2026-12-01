(() => {
  if (window.__B) return;
  const now = () => performance.now();
  const B = (window.__B = {
    on: true,
    rafOn: false,
    raf: [],
    watch: false,
    lt: [],
    cls: 0,
    mut: [0, 0, 0],
    ev: [],
    keys: [],
    anim: [],
    json: [],
    focus: [],
    attrs: [],
    hyd: 0,
    hydEnd: 0,
    lcp: 0,
    listAt: 0,
    matchAt: 0,
    t0: 0,
  });

  const after = (fn) => {
    const ch = new MessageChannel();
    ch.port1.onmessage = fn;
    ch.port2.postMessage(0);
  };

  const observe = (type, fn, extra) => {
    try {
      const o = new PerformanceObserver((l) => l.getEntries().forEach(fn));
      o.observe({ type, buffered: true, ...extra });
      return o;
    } catch {
      return null;
    }
  };
  observe("longtask", (e) => B.lt.push([e.startTime, e.duration]));
  observe("layout-shift", (e) => {
    if (!e.hadRecentInput) B.cls += e.value;
  });
  observe("largest-contentful-paint", (e) => {
    B.lcp = e.startTime;
  });
  const evObs = observe("event", (e) => B.ev.push([e.name, e.startTime, e.duration, e.processingStart, e.processingEnd, e.interactionId || 0]), { durationThreshold: 16 });

  const hydrated = () => {
    if (B.hyd) return;
    B.hyd = now();
    after(() => {
      B.hydEnd = now();
    });
  };
  for (const [proto, key] of [
    [HTMLInputElement.prototype, "$$input"],
    [HTMLElement.prototype, "$$click"],
  ]) {
    Object.defineProperty(proto, key, {
      configurable: true,
      set(v) {
        Object.defineProperty(this, key, { value: v, writable: true, configurable: true, enumerable: true });
        hydrated();
      },
    });
  }

  const startMo = () => {
    if (!document.documentElement) return setTimeout(startMo, 4);
    new MutationObserver((list) => {
      const t = now();
      for (const m of list) {
        if (m.type === "attributes" && (m.attributeName === "data-view" || m.attributeName === "data-step")) B.attrs.push([t, m.attributeName, m.target.getAttribute(m.attributeName)]);
        if (!B.on) continue;
        if (m.type === "childList") B.mut[0] += m.addedNodes.length + m.removedNodes.length;
        else if (m.type === "attributes") B.mut[1]++;
        else B.mut[2]++;
      }
    }).observe(document.documentElement, { childList: true, subtree: true, attributes: true, characterData: true });
  };
  startMo();

  let last = 0;
  let looping = false;
  const tick = (t) => {
    if (!B.on || !B.rafOn) {
      looping = false;
      last = 0;
      return;
    }
    if (last) B.raf.push(t - last);
    last = t;
    if (B.watch && !(B.listAt && B.matchAt)) {
      const list = document.querySelector(".sx-list");
      if (list && !list.hidden) {
        if (!B.listAt) B.listAt = now();
        if (!B.matchAt && list.querySelector(".sx-row:not([hidden]):not([data-free])")) B.matchAt = now();
      }
    }
    requestAnimationFrame(tick);
  };

  const arm = (rec) =>
    requestAnimationFrame(() =>
      after(() => {
        rec[3] = now();
      }),
    );
  let cur = null;
  addEventListener(
    "keydown",
    (e) => {
      cur = [e.key.length === 1 ? "char" : e.key, e.timeStamp, now(), 0];
      B.keys.push(cur);
      arm(cur);
    },
    true,
  );
  addEventListener(
    "input",
    () => {
      if (cur) arm(cur);
    },
    true,
  );
  addEventListener(
    "click",
    (e) => {
      const rec = ["click", e.timeStamp, now(), 0];
      B.keys.push(rec);
      arm(rec);
    },
    true,
  );
  addEventListener("focusin", (e) => B.focus.push([now(), e.target.tagName]), true);

  for (const type of ["animationstart", "animationend"]) {
    document.addEventListener(
      type,
      (e) => {
        const t = e.target;
        const c = typeof t.className === "string" && t.className ? t.className.split(" ")[0] : t.tagName;
        B.anim.push([now(), type === "animationstart" ? "s" : "e", e.animationName, c + (e.pseudoElement || ""), t.style ? t.style.getPropertyValue("--i") : ""]);
      },
      true,
    );
  }

  const json = Response.prototype.json;
  Response.prototype.json = function () {
    const url = this.url;
    const t0 = now();
    return json.call(this).then((v) => {
      const rec = [url, t0, now(), 0];
      B.json.push(rec);
      after(() => {
        rec[3] = now();
      });
      return v;
    });
  };

  B.reset = (opts) => {
    B.raf = [];
    B.lt = [];
    B.ev = [];
    B.keys = [];
    B.anim = [];
    B.focus = [];
    B.attrs = [];
    B.mut = [0, 0, 0];
    B.listAt = 0;
    B.matchAt = 0;
    B.watch = !!(opts && opts.watch);
    B.on = true;
    B.rafOn = !!(opts && opts.raf);
    cur = null;
    if (B.rafOn && !looping) {
      looping = true;
      last = 0;
      requestAnimationFrame(tick);
    }
    B.t0 = now();
    performance.mark("bench:w");
    return B.t0;
  };

  B.stop = () => {
    if (evObs) for (const e of evObs.takeRecords()) B.ev.push([e.name, e.startTime, e.duration, e.processingStart, e.processingEnd, e.interactionId || 0]);
    B.on = false;
    B.rafOn = false;
    B.watch = false;
    return {
      t0: B.t0,
      t1: now(),
      raf: B.raf,
      lt: B.lt,
      ev: B.ev,
      keys: B.keys,
      anim: B.anim,
      focus: B.focus,
      attrs: B.attrs,
      mut: B.mut,
      listAt: B.listAt,
      matchAt: B.matchAt,
      json: B.json,
      cls: B.cls,
      running: document.getAnimations().filter((a) => a.playState === "running").length,
      animations: document.getAnimations().length,
      elements: document.getElementsByTagName("*").length,
    };
  };
})();
