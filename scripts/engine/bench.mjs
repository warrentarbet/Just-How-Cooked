import { spawnSync } from "node:child_process";
import path from "node:path";

const root = path.resolve(import.meta.dirname, "../..");
if (!globalThis.gc) {
  const r = spawnSync(process.execPath, ["--expose-gc", import.meta.filename, ...process.argv.slice(2)], { stdio: "inherit" });
  process.exit(r.status ?? 1);
}
await import("./ts.mjs");
const { bench } = await import("../../src/engine/tools/bench.ts");
console.log(await bench(root, Number(process.argv[2]) || 100_000));
