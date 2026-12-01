import path from "node:path";
import "./ts.mjs";

const root = path.resolve(import.meta.dirname, "../..");
const argv = process.argv.slice(2);
const value = (flag) => {
  const i = argv.indexOf(flag);
  return i >= 0 ? argv[i + 1] : undefined;
};
const live = path.join(root, "data/engine/store");
const after = value("--after") ?? process.env.JHC_STORE ?? live;
const same = argv.includes("--same");
const { moves } = await import("../../src/engine/tools/moves.ts");
console.log(moves({ store: same ? after : (value("--before") ?? live), id: same ? value("--after-id") : value("--before-id"), strip: same }, { store: after, id: value("--after-id") }, Number(value("--top")) || 20, { root, mixed: argv.includes("--mixed") ? Number(value("--mixed")) || 100000 : 0 }));
