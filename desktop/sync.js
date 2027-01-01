#!/usr/bin/env node
// Keep the desktop app's copies of the shared web modules and the model manifest in sync.
//   node desktop/sync.js          regenerate desktop/models.json and desktop/ui/shared/*
//   node desktop/sync.js --check  exit 1 if anything is out of date (CI)
// The web app (app/js/models.js, app/js/transcript.js, app/js/i18n.js, app/css/app.css) is the single source of truth.
const fs = require("fs"), path = require("path");
const root = path.resolve(__dirname, "..");
const check = process.argv.includes("--check");
let stale = 0;
function write(rel, data) {
  const p = path.join(root, rel), old = fs.existsSync(p) ? fs.readFileSync(p) : null;
  const same = Buffer.isBuffer(data) ? (Buffer.isBuffer(old) && old.equals(data)) : old?.toString("utf8") === data;
  if (same) { console.log("ok      " + rel); return; }
  if (check) { console.log("STALE   " + rel); stale++; return; }
  fs.mkdirSync(path.dirname(p), { recursive: true }); fs.writeFileSync(p, data); console.log("updated " + rel);
}
// ---- model manifest from js/models.js (evaluated as data, never executed in the app) ----
const src = fs.readFileSync(path.join(root, "app/js/models.js"), "utf8");
const cut = (a, b) => src.slice(src.indexOf(a), src.indexOf(b));
const val = (a, b, name) => new Function("return " + cut(a, b).replace(name, "").replace(/;\s*$/, ""))();
const MODELS = val("export const MODELS = [", "// auxiliary files", "export const MODELS = ");
const AUX = val("export const AUX = {", "// sha256 of the DECOMPRESSED", "export const AUX = ");
const KNOWN = val("export const KNOWN_SHA256 = {", "export const SRC", "export const KNOWN_SHA256 = ");
const MODEL_OF = new Function("MODELS", "const IX=f=>MODELS.findIndex(m=>m.file===f); return " +
  cut("export const MODEL_OF = {", "export const LANG_COUNT").replace("export const MODEL_OF = ", "").replace(/;\s*$/, "") + ";")(MODELS);
const SRC = val("export const SRC = {", "export const NAMES", "export const SRC = ");
const CODES = val("const CODES = {", "export function code", "const CODES = ");
const NAMES = val("export const NAMES = {", "// tinylid language", "export const NAMES = ");
if (!Array.isArray(MODELS) || MODELS.length < 30 || !Object.keys(MODEL_OF).length) throw new Error("manifest parse failed");
write("desktop/models.json", JSON.stringify({ models: MODELS, aux: AUX, known_sha256: KNOWN, model_of: MODEL_OF, src: SRC, codes: CODES, names: NAMES }, null, 1) + "\n");
// ---- shared UI modules (byte-identical copies) ----
for (const [from, to] of [["app/js/transcript.js", "desktop/ui/shared/transcript.js"], ["app/js/i18n.js", "desktop/ui/shared/i18n.js"], ["app/css/app.css", "desktop/ui/shared/app.css"], ["desktop/src-tauri/icons/icon.png", "desktop/ui/icons/icon.png"]])
  write(to, fs.readFileSync(path.join(root, from)));
if (stale) { console.error(`\n${stale} file(s) out of date: run \`node desktop/sync.js\` and commit.`); process.exit(1); }
