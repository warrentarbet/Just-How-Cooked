import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..", "content");

const FAMILIES = ["swe", "data", "product", "it", "finance", "accounting", "consulting", "marketing", "sales", "ops", "hr", "legal", "healthcare", "science", "engineering", "creative", "education", "government", "trades", "service"];
const TIERS = ["Raw", "Rare", "Medium Rare", "Medium", "Medium Well", "Well Done", "Charred"];
const STEPS = ["company", "role", "school", "degree", "gpa", "past"];
const HAVE_STEPS = ["company", "role", "years", "place"];
const MODES = ["have", "want"];
const RUNWAY = ["range", "single", "under", "out", "month", "months", "years"];
const HAVE_PATH = /^(copy\.have\.|have\.|processing\.have\[)/;
const NAMED = ["company", "role", "school", "degree", "gpa"];
const TOKEN_WIDTH = { company: 20, role: 20, school: 20, degree: 20, gpa: 4 };

const BANNED = [
  ["meta copy", /\b(coming soon|demo|demos|beta|placeholder|backend pending|sample|samples|sample data|lorem|ipsum|todo|tbd|under construction)\b/i],
  ["color", /\b(green|blue|purple|pink|yellow|orange|violet|indigo|teal|cyan|magenta|turquoise|lavender|colou?r|colou?rs)\b/i],
  ["self-harm", /\b(suicid\w*|self-harm|unalive\w*|kill (yourself|myself|themselves)|end it all)\b/i],
  ["politics", /\b(democrat\w*|republican\w*|election\w*|politician\w*|senator\w*)\b/i],
  ["kitchen word", /\b(toast\w*|fried|grilled|roasted|baked|burnt|stew|stews|simmer\w*|recipe\w*|menu\w*|chef\w*|kitchen\w*|heat|sizzl\w*|half-baked|back burner|frying pan|well-seasoned|spice\w*)\b/i],
  ["slang or hedge", /\b(lol|bestie|it's giving|skill issue|maybe|kind of|basically|honestly|arguably|it seems)\b/i],
  ["headline-speak", /\b(rapidly evolving|disruption|game-changer|future of work|in this economy|let that sink in|synergy|leverage|unlock\w*|journey|overlord\w*)\b/i],
  ["fake source", /\b(according to|survey\w*|studies show|researchers found)\b/i],
  ["named brand", /\b(Google|Alphabet|Microsoft|OpenAI|ChatGPT|GPT|Copilot|Claude|Anthropic|Gemini|Excel|Figma|Salesforce|Workday|Amazon|Meta|Apple|LinkedIn|Indeed|Handshake|Bloomberg|McKinsey|Bain|BCG|Deloitte|KPMG|PwC|EY|Goldman|JPMorgan|Morgan Stanley|Tableau|AutoCAD|Revit|SolidWorks|Adobe|Photoshop|Canva|Midjourney|Uber|DoorDash|TaskRabbit|Upwork|Fiverr|LeetCode|HackerRank|GitHub|Jira|Slack|Zoom|CompTIA|CFA|PHR|SHRM|HRCI|BLS|Coursera|Six Sigma|Harvard|Stanford|MIT|Tesla|Nvidia)\b/],
  ["emoji", /[\p{Extended_Pictographic}\u{FE0F}\u{200D}]/u],
  ["exclamation mark", /!/],
  ["dash or ellipsis", /[\u2014\u2013\u2026]|\.\.\./],
];

const errors = [];
const strings = [];

function load(name) {
  try {
    return JSON.parse(readFileSync(join(root, name), "utf8"));
  } catch (e) {
    errors.push(`${name}: cannot parse (${e.message})`);
    return null;
  }
}

function fail(path, msg) {
  errors.push(`${path}: ${msg}`);
}

function isObj(v) {
  return v !== null && typeof v === "object" && !Array.isArray(v);
}

function str(v, path, kind) {
  if (typeof v !== "string" || v.trim() === "") {
    fail(path, "must be a non-empty string");
    return false;
  }
  strings.push({ path, text: v, kind });
  return true;
}

function keys(obj, path, required) {
  if (!isObj(obj)) {
    fail(path, "must be an object");
    return false;
  }
  for (const k of required) if (!(k in obj)) fail(path, `missing key "${k}"`);
  for (const k of Object.keys(obj)) if (!required.includes(k)) fail(path, `unknown key "${k}"`);
  return true;
}

function list(v, path, min) {
  if (!Array.isArray(v)) {
    fail(path, "must be an array");
    return [];
  }
  if (v.length < min) fail(path, `has ${v.length}, needs at least ${min}`);
  return v;
}

function render(text) {
  return text.replace(/\{(company|role|school|degree|gpa)\}/g, (_, k) => "x".repeat(TOKEN_WIDTH[k])).replace(/\{n:(\d+)-(\d+)\}/g, (_, a, b) => "9".repeat(Math.max(a.length, b.length)));
}

function words(text) {
  return text.trim().split(/\s+/).filter(Boolean).length;
}

function sentences(text) {
  return text.replace(/\b([ap])\.m\./g, "$1m").split(/(?<=\.)\s+/).filter((s) => s.trim() !== "");
}

function checkTokens(s) {
  const { path } = s;
  const text = s.kind === "runway" ? s.text.replace(/\{(low|high|unit)\}/g, "") : s.text;
  if (HAVE_PATH.test(path) && /\{(school|degree|gpa)\}/.test(text)) fail(path, "school, degree or GPA token in the current-job flow");
  for (const m of text.matchAll(/\{([^{}]*)\}/g)) {
    const t = m[1];
    if (NAMED.includes(t)) continue;
    const n = /^n:(\d+)-(\d+)$/.exec(t);
    if (!n) {
      fail(path, `unknown token {${t}}`);
      continue;
    }
    const lo = Number(n[1]);
    const hi = Number(n[2]);
    if (!(lo < hi)) fail(path, `range {${t}} needs lo below hi`);
  }
  const stripped = text.replace(/\{(company|role|school|degree|gpa|n:\d+-\d+)\}/g, "");
  if (/[{}]/.test(stripped)) fail(path, "stray or malformed brace");
  if ((text.match(/\{company\}/g) || []).length > 1) fail(path, "more than one {company}");
  if ((text.match(/\{school\}/g) || []).length > 1) fail(path, "more than one {school}");
  if (/\b(a|an)\s+\{(role|degree)\}/i.test(text)) fail(path, "article before {role} or {degree}");
  if (/\{(role|company|school|degree)\}(s\b|'s|\u2019s)/.test(text)) fail(path, "plural or possessive built on a token");
  if (/\{degree\}\s+degree/i.test(text)) fail(path, "\"{degree} degree\"");
  if (/\{company\}\s+(cut|cuts|replaced|replaces|uses|used|announced|announces|is hiring|hires|hired|pays|paid|laid|fired|fires|plans|planned)\b/i.test(text)) fail(path, "{company} as the subject of a factual verb");
  if (text.includes("{gpa}") && !/^reasons\.general\.gpa\.(low|mid|high)\[/.test(path)) fail(path, "{gpa} outside general.gpa.low, mid or high");
}

function checkText(s) {
  const { path, text, kind } = s;
  for (const [what, re] of BANNED) {
    const m = text.match(re);
    if (m) fail(path, `banned ${what}: "${m[0]}"`);
  }
  if (text.includes("?") && kind !== "prompt") fail(path, "question mark outside a form prompt");
  if (text !== text.trim() || /\s{2,}/.test(text)) fail(path, "stray whitespace");
}

function checkStat(stat, path, gpaPool) {
  if (!keys(stat, path, ["value", "label", "detail"])) return;
  const okV = str(stat.value, `${path}.value`, "value");
  const okL = str(stat.label, `${path}.label`, "label");
  const okD = str(stat.detail, `${path}.detail`, "detail");
  const own = okV && stat.value === "{gpa}";
  if (okV) {
    if (own && !gpaPool) fail(`${path}.value`, "{gpa} value outside the GPA pools");
    if (!own && !/\{n:\d+-\d+\}/.test(stat.value)) fail(`${path}.value`, "must be built on {n:lo-hi}");
    if (render(stat.value).length > 7) fail(`${path}.value`, `renders longer than 7 characters`);
    const pct = stat.value.includes("%");
    for (const m of stat.value.matchAll(/(\.)?\{n:(\d+)-(\d+)\}/g)) {
      if (m[1]) continue;
      const lo = Number(m[2]);
      const hi = Number(m[3]);
      if (pct && hi - lo > 20) fail(`${path}.value`, `percent range spans more than 20 points`);
      if (!pct && !(lo >= 1900 && hi <= 2100) && lo > 0 && hi > lo * 3) fail(`${path}.value`, `count range spans more than 3x`);
    }
  }
  if (okL) {
    if (!own && !/^(Est\.|Modeled|Projected) /.test(stat.label)) fail(`${path}.label`, "must start with Est., Modeled or Projected");
    if (render(stat.label).length > 60) fail(`${path}.label`, `renders longer than 60 characters (${render(stat.label).length})`);
    if (/\.$/.test(stat.label)) fail(`${path}.label`, "closing period");
  }
  if (okD) {
    if (words(stat.detail) > 35) fail(`${path}.detail`, `${words(stat.detail)} words, limit 35`);
    if (sentences(stat.detail).length > 2) fail(`${path}.detail`, "more than two sentences");
    if (!/\.$/.test(stat.detail)) fail(`${path}.detail`, "must end with a period");
  }
}

function checkStep(st, path) {
  if (!isObj(st)) {
    fail(path, "must be an object");
    return;
  }
  for (const k of ["prompt", "placeholder", "hint"]) str(st[k], `${path}.${k}`, k === "prompt" ? "prompt" : "copy");
  for (const k of Object.keys(st)) if (!["prompt", "placeholder", "hint", "label"].includes(k)) fail(path, `unknown key "${k}"`);
  if ("label" in st) str(st.label, `${path}.label`, "copy");
}

function checkLine(v, path, kind, max) {
  if (!str(v, path, kind)) return;
  if (render(v).length > max) fail(path, `renders longer than ${max} characters (${render(v).length})`);
  if (/\.$/.test(v)) fail(path, "closing period");
  if (/^[a-z]/.test(v)) fail(path, "must start in sentence case");
}

const copy = load("copy.json");
if (copy && keys(copy, "copy", ["brand", "steps", "cta", "uncooked", "landing", "have"])) {
  if (keys(copy.brand, "copy.brand", ["name", "tagline"])) {
    str(copy.brand.name, "copy.brand.name", "copy");
    str(copy.brand.tagline, "copy.brand.tagline", "copy");
  }
  if (keys(copy.steps, "copy.steps", STEPS)) {
    for (const id of STEPS) checkStep(copy.steps[id], `copy.steps.${id}`);
  }
  if (keys(copy.cta, "copy.cta", ["next", "back", "skip", "submit", "again"])) for (const k of Object.keys(copy.cta)) str(copy.cta[k], `copy.cta.${k}`, "copy");
  const u = copy.uncooked;
  if (keys(u, "copy.uncooked", ["eyebrow", "title", "pitch", "price", "features", "form", "done"])) {
    if (u.eyebrow !== "Uncooked") fail("copy.uncooked.eyebrow", 'must be "Uncooked"');
    if (u.title !== "Instant SMS") fail("copy.uncooked.title", 'must be "Instant SMS"');
    str(u.eyebrow, "copy.uncooked.eyebrow", "copy");
    str(u.title, "copy.uncooked.title", "copy");
    str(u.pitch, "copy.uncooked.pitch", "copy");
    if (keys(u.price, "copy.uncooked.price", ["intro", "introLabel", "then"])) for (const k of Object.keys(u.price)) str(u.price[k], `copy.uncooked.price.${k}`, "copy");
    if (!Array.isArray(u.features) || u.features.length !== 4) fail("copy.uncooked.features", "must have exactly four entries");
    (Array.isArray(u.features) ? u.features : []).forEach((f, i) => {
      if (keys(f, `copy.uncooked.features[${i}]`, ["title", "body"])) {
        str(f.title, `copy.uncooked.features[${i}].title`, "copy");
        str(f.body, `copy.uncooked.features[${i}].body`, "copy");
      }
    });
    if (keys(u.form, "copy.uncooked.form", ["phonePlaceholder", "emailPlaceholder", "usePhone", "useEmail", "submit", "fineprint"])) for (const k of Object.keys(u.form)) str(u.form[k], `copy.uncooked.form.${k}`, "copy");
    if (keys(u.done, "copy.uncooked.done", ["title", "body"])) for (const k of Object.keys(u.done)) str(u.done[k], `copy.uncooked.done.${k}`, "copy");
  }
  const l = copy.landing;
  if (keys(l, "copy.landing", ["prompt", "hint", "count", ...MODES])) {
    str(l.prompt, "copy.landing.prompt", "prompt");
    str(l.hint, "copy.landing.hint", "copy");
    str(l.count, "copy.landing.count", "copy");
    for (const m of MODES) if (keys(l[m], `copy.landing.${m}`, ["label", "title", "body", "turn", "cta"])) for (const k of Object.keys(l[m])) str(l[m][k], `copy.landing.${m}.${k}`, "copy");
  }
  const h = copy.have;
  if (keys(h, "copy.have", ["tagline", "steps", "cta", "runway"])) {
    str(h.tagline, "copy.have.tagline", "copy");
    if (keys(h.steps, "copy.have.steps", HAVE_STEPS)) for (const id of HAVE_STEPS) checkStep(h.steps[id], `copy.have.steps.${id}`);
    if (keys(h.cta, "copy.have.cta", ["submit", "again"])) for (const k of Object.keys(h.cta)) str(h.cta[k], `copy.have.cta.${k}`, "copy");
    if (keys(h.runway, "copy.have.runway", RUNWAY)) {
      for (const k of RUNWAY) str(h.runway[k], `copy.have.runway.${k}`, "runway");
      for (const k of ["range", "single", "under"]) {
        const line = String(h.runway[k]);
        if (!line.includes("{high}") || !line.includes("{unit}")) fail(`copy.have.runway.${k}`, "needs {high} and {unit}");
        if (/\d/.test(line)) fail(`copy.have.runway.${k}`, "a duration may only come from the response");
      }
      if (!String(h.runway.range).includes("{low}")) fail("copy.have.runway.range", "needs {low}");
    }
  }
}

const processing = load("processing.json");
let procCount = 0;
let procFamily = 0;
let procHave = 0;
if (processing && keys(processing, "processing", ["lines", "byFamily", "have"])) {
  list(processing.lines, "processing.lines", 30).forEach((l, i) => checkLine(l, `processing.lines[${i}]`, "processing", 60));
  list(processing.have, "processing.have", 30).forEach((l, i) => checkLine(l, `processing.have[${i}]`, "processing", 60));
  procHave = Array.isArray(processing.have) ? processing.have.length : 0;
  procCount = Array.isArray(processing.lines) ? processing.lines.length : 0;
  if (keys(processing.byFamily, "processing.byFamily", FAMILIES)) {
    for (const f of FAMILIES) {
      const ls = list(processing.byFamily[f], `processing.byFamily.${f}`, 6);
      ls.forEach((l, i) => checkLine(l, `processing.byFamily.${f}[${i}]`, "processing", 60));
      procFamily += ls.length;
    }
  }
}

const verdicts = load("verdicts.json");
let verdictLines = 0;
if (verdicts) {
  if (!Array.isArray(verdicts) || verdicts.length !== 7) fail("verdicts", "must be an array of seven tiers");
  else {
    verdicts.forEach((t, i) => {
      const p = `verdicts[${i}]`;
      if (!keys(t, p, ["min", "max", "label", "lines"])) return;
      if (t.label !== TIERS[i]) fail(`${p}.label`, `expected "${TIERS[i]}", found "${t.label}"`);
      if (!Number.isInteger(t.min) || !Number.isInteger(t.max)) fail(p, "min and max must be integers");
      if (t.min > t.max) fail(p, "min above max");
      if (i === 0 && t.min !== 0) fail(p, "first tier must start at 0");
      if (i === 6 && t.max !== 100) fail(p, "last tier must end at 100");
      if (i > 0 && isObj(verdicts[i - 1]) && t.min !== verdicts[i - 1].max + 1) fail(p, `gap or overlap after ${verdicts[i - 1].max}`);
      list(t.lines, `${p}.lines`, 6).forEach((l, j) => {
        if (str(l, `${p}.lines[${j}]`, "verdict") && !/\.$|[\u201D"]\.?$/.test(l)) fail(`${p}.lines[${j}]`, "must end with a period");
      });
      verdictLines += Array.isArray(t.lines) ? t.lines.length : 0;
    });
  }
}

const have = load("have.json");
let haveLines = 0;
let haveLocked = 0;
if (have && keys(have, "have", ["verdicts", "locked", "uncooked"])) {
  if (!Array.isArray(have.verdicts) || have.verdicts.length !== 7) fail("have.verdicts", "must be an array of seven tiers");
  else {
    have.verdicts.forEach((t, i) => {
      const p = `have.verdicts[${i}]`;
      if (!keys(t, p, ["label", "lines"])) return;
      if (t.label !== TIERS[i]) fail(`${p}.label`, `expected "${TIERS[i]}", found "${t.label}"`);
      list(t.lines, `${p}.lines`, 6).forEach((l, j) => {
        if (!str(l, `${p}.lines[${j}]`, "verdict")) return;
        if (!/\.$/.test(l)) fail(`${p}.lines[${j}]`, "must end with a period");
        if (/\d/.test(l)) fail(`${p}.lines[${j}]`, "no figures: a duration may only come from the response");
      });
      haveLines += Array.isArray(t.lines) ? t.lines.length : 0;
    });
  }
  list(have.locked, "have.locked", 8).forEach((l, i) => checkLine(l, `have.locked[${i}]`, "locked", 55));
  haveLocked = Array.isArray(have.locked) ? have.locked.length : 0;
  const hu = have.uncooked;
  if (keys(hu, "have.uncooked", ["pitch", "features", "done"])) {
    str(hu.pitch, "have.uncooked.pitch", "copy");
    str(hu.done, "have.uncooked.done", "copy");
    if (!Array.isArray(hu.features) || hu.features.length !== 4) fail("have.uncooked.features", "must have exactly four entries");
    (Array.isArray(hu.features) ? hu.features : []).forEach((f, i) => str(f, `have.uncooked.features[${i}]`, "copy"));
  }
}

const reasons = load("reasons.json");
let statCount = 0;
let lockedCount = 0;
const generalCounts = {};
if (reasons && keys(reasons, "reasons", ["families", "general"])) {
  if (keys(reasons.families, "reasons.families", FAMILIES)) {
    for (const f of FAMILIES) {
      const fam = reasons.families[f];
      const p = `reasons.families.${f}`;
      if (!keys(fam, p, ["base", "stats", "locked"])) continue;
      if (!Number.isInteger(fam.base) || fam.base < 0 || fam.base > 100) fail(`${p}.base`, "must be an integer from 0 to 100");
      list(fam.stats, `${p}.stats`, 14).forEach((s, i) => checkStat(s, `${p}.stats[${i}]`, false));
      list(fam.locked, `${p}.locked`, 8).forEach((l, i) => {
        checkLine(l, `${p}.locked[${i}]`, "locked", 55);
      });
      statCount += Array.isArray(fam.stats) ? fam.stats.length : 0;
      lockedCount += Array.isArray(fam.locked) ? fam.locked.length : 0;
    }
  }
  const g = reasons.general;
  if (keys(g, "reasons.general", ["gpa", "school", "company", "past"])) {
    if (keys(g.gpa, "reasons.general.gpa", ["none", "low", "mid", "high"])) {
      for (const k of ["none", "low", "mid", "high"]) {
        const ls = list(g.gpa[k], `reasons.general.gpa.${k}`, 6);
        ls.forEach((s, i) => checkStat(s, `reasons.general.gpa.${k}[${i}]`, k !== "none"));
        generalCounts[`gpa.${k}`] = ls.length;
      }
    }
    for (const k of ["school", "company", "past"]) {
      const ls = list(g[k], `reasons.general.${k}`, 6);
      ls.forEach((s, i) => checkStat(s, `reasons.general.${k}[${i}]`, false));
      generalCounts[k] = ls.length;
    }
  }
}

for (const s of strings) {
  checkTokens(s);
  checkText(s);
}

const seenSentence = new Map();
const seenString = new Map();
for (const s of strings) {
  if (s.kind === "value") continue;
  if (["copy", "prompt"].includes(s.kind) && words(s.text) < 4) continue;
  const whole = s.text.toLowerCase().replace(/[^a-z0-9{}: ]/g, "").replace(/\s+/g, " ").trim();
  if (seenString.has(whole)) fail(s.path, `repeats ${seenString.get(whole)}`);
  else seenString.set(whole, s.path);
  if (!["detail", "verdict", "copy"].includes(s.kind)) continue;
  for (const sen of sentences(s.text)) {
    const norm = sen.toLowerCase().replace(/[^a-z0-9{}: ]/g, "").replace(/\s+/g, " ").trim();
    if (norm.split(" ").length < 4) continue;
    if (seenSentence.has(norm) && seenSentence.get(norm) !== s.path) fail(s.path, `sentence repeats ${seenSentence.get(norm)}: "${sen}"`);
    else seenSentence.set(norm, s.path);
  }
}

if (errors.length) {
  for (const e of errors) console.error(e);
  console.error(`\n${errors.length} problem${errors.length === 1 ? "" : "s"} in content/`);
  process.exit(1);
}

const general = Object.entries(generalCounts).map(([k, v]) => `${k} ${v}`).join(", ");
console.log(`content ok: ${FAMILIES.length} families, ${statCount} stats, ${lockedCount} locked headings, ${procCount} general + ${procFamily} family processing lines, ${verdictLines} verdict lines in 7 tiers, general pools: ${general}, current-job flow: ${procHave} processing lines, ${haveLines} verdict lines, ${haveLocked} locked headings, ${strings.length} strings checked`);
