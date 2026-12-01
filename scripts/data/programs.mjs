import fs from "node:fs";
import path from "node:path";

const dir = path.resolve(import.meta.dirname, "../../data/work/ipeds");
const id = process.argv[2];
if (!id) {
  console.error("usage: node scripts/data/programs.mjs <unitid>");
  process.exit(1);
}
const titles = JSON.parse(fs.readFileSync(path.join(dir, "cip-titles.json"), "utf8"));
const programs = JSON.parse(fs.readFileSync(path.join(dir, "programs.json"), "utf8"))[id] || [];
const inst = JSON.parse(fs.readFileSync(path.join(dir, "institutions.json"), "utf8")).find((i) => String(i.id) === id);
console.log(inst ? `${inst.name} (${inst.city}, ${inst.state})` : "unknown unitid");
const NAMES = { A: "Associate", B: "Bachelor", M: "Master", D: "Doctorate" };
for (const [c, lv, n] of programs.sort((a, b) => a[0].localeCompare(b[0]) || a[1].localeCompare(b[1]))) console.log(`${c}\t${NAMES[lv]}\t${n}\t${titles[c]}`);
