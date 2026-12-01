import path from "node:path";
import "./ts.mjs";

const root = path.resolve(import.meta.dirname, "../..");
const { calibrate } = await import("../../src/engine/tools/calibrate.ts");
const result = calibrate(root, { verbose: process.argv.includes("--all") });
console.log(result.text);
