import { createHash } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const CACHE = path.join(os.tmpdir(), `jhc-ts-${process.getuid?.() ?? 0}`);
const TRY = [".ts", ".tsx", "/index.ts", ".json", ".mjs", ".js"];
let compiler = null;

async function transpile(source, file) {
  const key = createHash("sha1").update(file).update("\0").update(source).digest("hex");
  const cached = path.join(CACHE, `${key}.js`);
  try {
    return fs.readFileSync(cached, "utf8");
  } catch {}
  if (!compiler) compiler = (await import("typescript")).default;
  const out = compiler.transpileModule(source, {
    fileName: file,
    compilerOptions: {
      module: compiler.ModuleKind.ESNext,
      target: compiler.ScriptTarget.ES2022,
      verbatimModuleSyntax: false,
      isolatedModules: true,
      sourceMap: false,
      inlineSourceMap: true,
      inlineSources: true,
    },
  }).outputText;
  try {
    fs.mkdirSync(CACHE, { recursive: true });
    const tmp = `${cached}.${process.pid}.tmp`;
    fs.writeFileSync(tmp, out);
    fs.renameSync(tmp, cached);
  } catch {}
  return out;
}

export async function resolve(specifier, context, next) {
  const relative = (specifier.startsWith("./") || specifier.startsWith("../")) && context.parentURL?.startsWith("file:");
  if (relative || specifier.startsWith("/")) {
    const base = relative ? fileURLToPath(new URL(specifier, context.parentURL)) : specifier;
    if (!fs.existsSync(base) || fs.statSync(base).isDirectory()) {
      for (const ext of TRY) {
        const file = base + ext;
        if (fs.existsSync(file) && fs.statSync(file).isFile()) return { url: pathToFileURL(file).href, shortCircuit: true };
      }
    }
  }
  return next(specifier, context);
}

export async function load(url, context, next) {
  if (url.startsWith("file:")) {
    const file = fileURLToPath(url);
    if (file.endsWith(".ts") && !file.includes(`${path.sep}node_modules${path.sep}`)) {
      const source = fs.readFileSync(file, "utf8");
      return { format: "module", source: await transpile(source, file), shortCircuit: true };
    }
    if (file.endsWith(".json") && context.importAttributes?.type !== "json") {
      return { format: "module", source: `export default ${fs.readFileSync(file, "utf8")};`, shortCircuit: true };
    }
  }
  return next(url, context);
}
