import path from "node:path";
import { PerformanceObserver } from "node:perf_hooks";
import { Engine, type EngineRequest } from "../engine";
import { norm } from "../text";
import { workload } from "./workload";

function quantile(sorted: Float64Array, q: number): number {
  return sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))];
}

function stats(ns: Float64Array): string {
  const s = ns.slice().sort();
  let sum = 0;
  for (const v of s) sum += v;
  const us = (v: number): string => (v / 1000).toFixed(1);
  return `mean ${us(sum / s.length)}  p50 ${us(quantile(s, 0.5))}  p90 ${us(quantile(s, 0.9))}  p99 ${us(quantile(s, 0.99))}  p99.9 ${us(quantile(s, 0.999))}  max ${us(s[s.length - 1])}`;
}

const mb = (n: number): string => (n / 1048576).toFixed(0);

export async function bench(root: string, count = 100_000): Promise<string> {
  const store = process.env.JHC_STORE || path.join(root, "data/engine/store");
  const lines: string[] = [];
  const gc = (globalThis as { gc?: () => void }).gc;
  gc?.();
  const before = process.memoryUsage();
  const t0 = performance.now();
  const engine = Engine.open(store, { live: false, watch: false });
  const first = performance.now() - t0;
  if (!engine) throw new Error("no reference snapshot; run scripts/engine/compile.mjs first");
  gc?.();
  const after = process.memoryUsage();
  lines.push(`snapshot ${engine.ref.id}, ${(engine.ref.bytes / 1048576).toFixed(1)} MB of tables`);
  lines.push(`memory: one open adds ${mb(after.rss - before.rss)} MB resident (${mb(after.arrayBuffers - before.arrayBuffers)} MB typed arrays, ${mb(after.heapUsed - before.heapUsed)} MB heap); process now ${mb(after.rss)} MB resident`);

  const boots: number[] = [first];
  for (let i = 0; i < 8; i++) {
    const t = performance.now();
    const e = Engine.open(store, { live: false, watch: false });
    boots.push(performance.now() - t);
    e?.close();
  }
  gc?.();
  const cold = boots[0];
  boots.sort((a, b) => a - b);
  lines.push(`boot: Engine.open first ${cold.toFixed(1)} ms, median ${boots[boots.length >> 1].toFixed(1)} ms, max ${boots[boots.length - 1].toFixed(1)} ms over ${boots.length} opens`);

  const requests = workload(root, count);
  const indexed = requests.map((r: EngineRequest) => engine.ref.roleByNorm.find(...keyOf(norm(r.role.name))) >= 0);
  const warm = Math.min(5000, requests.length);
  for (let i = 0; i < warm; i++) engine.detail(requests[i]);

  let pauses = 0;
  let paused = 0;
  const tally = (entries: { duration: number }[]): void => {
    for (const e of entries) {
      pauses++;
      paused += e.duration;
    }
  };
  const observer = new PerformanceObserver((list) => tally(list.getEntries()));
  observer.observe({ entryTypes: ["gc"] });

  const ns = new Float64Array(requests.length);
  let checksum = 0;
  const start = process.hrtime.bigint();
  for (let i = 0; i < requests.length; i++) {
    if (i % 5000 === 4999) await new Promise((r) => setImmediate(r));
    const a = process.hrtime.bigint();
    const r = engine.detail(requests[i]).response;
    ns[i] = Number(process.hrtime.bigint() - a);
    checksum += r.score;
  }
  const total = Number(process.hrtime.bigint() - start) / 1e9;
  lines.push(`latency in microseconds, ${requests.length} mixed requests, resolve to response object:`);
  lines.push(`  all            ${stats(ns)}`);
  lines.push(`  index titles   ${stats(ns.filter((_, i) => indexed[i]))}   (${indexed.filter(Boolean).length} requests)`);
  lines.push(`  typed titles   ${stats(ns.filter((_, i) => !indexed[i]))}   (${indexed.filter((x) => !x).length} requests)`);
  lines.push(`  ${Math.round(requests.length / total)} scores a second on one core; mean score ${(checksum / requests.length).toFixed(1)}`);

  const withJson = new Float64Array(requests.length);
  let bytes = 0;
  for (let i = 0; i < requests.length; i++) {
    if (i % 5000 === 4999) await new Promise((r) => setImmediate(r));
    const a = process.hrtime.bigint();
    const body = JSON.stringify(engine.detail(requests[i]).response);
    withJson[i] = Number(process.hrtime.bigint() - a);
    bytes += body.length;
  }
  lines.push(`  with JSON body ${stats(withJson)}   (mean body ${(bytes / requests.length).toFixed(0)} bytes)`);
  await new Promise((r) => setImmediate(r));
  tally(observer.takeRecords());
  observer.disconnect();
  lines.push(`garbage collection during the two passes: ${pauses} pauses, ${paused.toFixed(0)} ms in total, ${(paused / Math.max(1, pauses)).toFixed(2)} ms mean`);
  requests.length = 0;
  gc?.();
  const end = process.memoryUsage();
  lines.push(`memory after the run and a collection: ${mb(end.rss)} MB resident, ${mb(end.heapUsed)} MB heap, ${mb(end.arrayBuffers)} MB typed arrays`);
  engine.close();
  return lines.join("\n");
}

function keyOf(s: string): [number, number] {
  let a = 0x811c9dc5;
  let b = 0x9747b28c;
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    a = Math.imul(a ^ c, 0x01000193);
    b = Math.imul(b ^ c, 0x5bd1e995);
    b ^= b >>> 13;
  }
  return [a >>> 0 || 1, (Math.imul(b ^ (b >>> 15), 0x2c1b3c6d) >>> 0) || 1];
}
