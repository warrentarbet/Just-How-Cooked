import path from "node:path";
import "./ts.mjs";

const root = path.resolve(import.meta.dirname, "../..");
const { sensitivity } = await import("../../src/engine/tools/sensitivity.ts");
console.log(sensitivity(process.env.JHC_STORE || path.join(root, "data/engine/store")));
