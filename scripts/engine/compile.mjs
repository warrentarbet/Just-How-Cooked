import path from "node:path";
import "./ts.mjs";

const root = path.resolve(import.meta.dirname, "../..");
const argv = process.argv.slice(2);
const value = (flag) => {
  const i = argv.indexOf(flag);
  return i >= 0 ? argv[i + 1] : undefined;
};
const { compile, report } = await import("../../src/engine/compiler/main.ts");
const result = compile({ root, stage: value("--stage"), out: value("--out"), asOf: value("--as-of"), publish: !argv.includes("--no-publish") });
if (!argv.includes("--quiet")) console.log(report(result));
if (result.problems.some((p) => p.level === "error")) {
  console.error("compile: errors in the staged tables, nothing written");
  process.exit(1);
}
