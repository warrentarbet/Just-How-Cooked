import path from "node:path";
import "./ts.mjs";

const root = path.resolve(import.meta.dirname, "../..");
const argv = process.argv.slice(2);
const value = (flag) => {
  const i = argv.indexOf(flag);
  return i >= 0 ? argv[i + 1] : undefined;
};
const { gate } = await import("../../src/engine/tools/gate.ts");
const result = gate(root, { force: argv.includes("--force"), asOf: value("--as-of"), stage: value("--stage"), out: value("--out"), quiet: argv.includes("--quiet") });
console.log(result.text);
process.exit(result.published ? 0 : result.failures[0] === "the staged tables have errors" ? 1 : 2);
