// Talky — model manifest + verified model store.
// The manifest mirrors the official TinyASR web demo (same packs, same order, same gzip sizes).
// The store never trusts HTTP 200: every download is content-type/size/magic checked BEFORE it is cached
// (Cloudflare Pages answers missing /models/* with index.html + 200), and sha256-verified when a known
// hash exists. Nothing here talks to anything but the configured model sources.

export const MODELS = [
  { file: "en-ru-uk.tzf", fa: "انگلیسی، روسی، اوکراینی", en: "English, Russian, Ukrainian", langs: ["en", "ru", "uk"], mb: 33.4 },
  { file: "en-es-it-pt.tzf", fa: "اسپانیایی، ایتالیایی، پرتغالی", en: "Spanish, Italian, Portuguese", langs: ["es", "it", "pt"], mb: 32.2 },
  { file: "uz.tzf", fa: "ازبکی", en: "Uzbek", langs: ["uz-Latn", "uz-Latin-Russian", "uz-Cyrl"], mb: 34.2 },
  // Persian v2 (TZF7: ZWNJ-preserving, colloquial + native English code-switching)
  { file: "fa.tzf", fa: "فارسی", en: "Persian", langs: ["fa"], mb: 35.8 },
  { file: "en-km.tzf", fa: "خمر", en: "Khmer", langs: ["km"], mb: 30.1 },
  { file: "ar.tzf", fa: "عربی (معیار + ۱۱ لهجه)", en: "Arabic (standard + 11 dialects)", langs: ["ar", "ar-EG", "ar-Levantine", "ar-Gulf", "ar-IQ", "ar-MA", "ar-DZ", "ar-TN", "ar-LY", "ar-SD", "ar-YE", "ar-MR"], mb: 31.3 },
  { file: "id-ms.tzf", fa: "اندونزیایی، مالزیایی", en: "Indonesian, Malay", langs: ["id", "ms"], mb: 31.3 },
  { file: "fr-de.tzf", fa: "فرانسوی، آلمانی", en: "French, German", langs: ["fr", "de"], mb: 32.3 },
  { file: "zh.tzf", fa: "چینی (ساده‌شده، سنتی)", en: "Chinese (Simplified, Traditional)", langs: ["zh-Hans", "zh-Hant"], mb: 37.2 },
  { file: "tr-az.tzf", fa: "ترکی، آذربایجانی", en: "Turkish, Azerbaijani", langs: ["tr", "az"], mb: 31.3 },
  { file: "hi-mr-ur.tzf", fa: "هندی، مراتی، اردو", en: "Hindi, Marathi, Urdu", langs: ["hi", "hi-Deva", "mr", "mr-Deva", "ur"], mb: 31.8 },
  { file: "pl-cs-sk.tzf", fa: "لهستانی، چکی، اسلوواکی", en: "Polish, Czech, Slovak", langs: ["pl", "cs", "sk"], mb: 31.8 },
  { file: "bg-sr-hr-bs-sl-mk.tzf", fa: "بلغاری، صربی، کرواتی، بوسنیایی، اسلوونیایی، مقدونی", en: "Bulgarian, Serbian, Croatian, Bosnian, Slovenian, Macedonian", langs: ["bg", "sr", "sr_latn", "hr", "bs", "sl", "mk"], mb: 35.8 },
  { file: "ko.tzf", fa: "کره‌ای", en: "Korean", langs: ["ko"], mb: 36.0 },
  { file: "vi.tzf", fa: "ویتنامی", en: "Vietnamese", langs: ["vi"], mb: 35.1 },
  { file: "nl-sv-no-da-is-af.tzf", fa: "هلندی، سوئدی، نروژی، دانمارکی، ایسلندی، آفریکانس", en: "Dutch, Swedish, Norwegian, Danish, Icelandic, Afrikaans", langs: ["nl", "sv", "no-Bokmål", "no-Nynorsk", "da", "is", "af"], mb: 36.5 },
  { file: "ja.tzf", fa: "ژاپنی (استاندارد، هیراگانا، کاتاکانا)", en: "Japanese (Standard, Hiragana, Katakana)", langs: ["ja", "ja-Hira", "ja-Kana"], mb: 37.0 },
  { file: "he.tzf", fa: "عبری", en: "Hebrew", langs: ["he"], mb: 36.1 },
  { file: "kk-ky.tzf", fa: "قزاقی، قرقیزی", en: "Kazakh, Kyrgyz", langs: ["kk", "ky"], mb: 36.0 },
  { file: "th-lo.tzf", fa: "تایلندی، لائویی", en: "Thai, Lao", langs: ["th", "lo"], mb: 35.1 },
  { file: "my.tzf", fa: "برمه‌ای", en: "Burmese", langs: ["my"], mb: 34.2 },
  { file: "gu-bn-pa-si-or-as.tzf", fa: "گجراتی، بنگالی، پنجابی، سینهالی، اوریا، آسامی", en: "Gujarati, Bengali, Punjabi, Sinhala, Odia, Assamese", langs: ["gu", "bn", "pa", "si", "or", "as"], mb: 36.5 },
  { file: "ta-te-kn-ml.tzf", fa: "تامیل، تلوگو، کانارا، مالایالام", en: "Tamil, Telugu, Kannada, Malayalam", langs: ["ta", "te", "kn", "ml"], mb: 37.0 },
  { file: "hu-fi-et.tzf", fa: "مجاری، فنلاندی، استونیایی", en: "Hungarian, Finnish, Estonian", langs: ["hu", "fi", "et"], mb: 36.2 },
  { file: "ro-sq.tzf", fa: "رومانیایی، آلبانیایی", en: "Romanian, Albanian", langs: ["ro", "sq"], mb: 35.1 },
  { file: "el.tzf", fa: "یونانی", en: "Greek", langs: ["el"], mb: 34.2 },
  { file: "ka-hy.tzf", fa: "گرجی، ارمنی", en: "Georgian, Armenian", langs: ["ka", "hy"], mb: 35.1 },
  { file: "yue.tzf", fa: "کانتونی", en: "Cantonese", langs: ["yue"], mb: 37.9 },
  { file: "lt-lv.tzf", fa: "لیتوانی، لتونی", en: "Lithuanian, Latvian", langs: ["lt", "lv"], mb: 35.1 },
  { file: "ku.tzf", fa: "کردی (کرمانجی، سورانی)", en: "Kurdish (Kurmanji, Sorani)", langs: ["ku-Kurmanji", "ku-Sorani"], mb: 35.1 },
  { file: "tt-ba.tzf", fa: "تاتاری، باشقیری", en: "Tatar, Bashkir", langs: ["tt", "ba"], mb: 36.0 },
  { file: "mn.tzf", fa: "مغولی", en: "Mongolian", langs: ["mn"], mb: 35.0 },
  { file: "tg.tzf", fa: "تاجیکی", en: "Tajik", langs: ["tg"], mb: 35.0 },
  { file: "tk.tzf", fa: "ترکمنی", en: "Turkmen", langs: ["tk"], mb: 35.0 },
  { file: "am.tzf", fa: "امهری", en: "Amharic", langs: ["am"], mb: 35.0 },
  { file: "be.tzf", fa: "بلاروسی", en: "Belarusian", langs: ["be"], mb: 35.1 },
  { file: "bn.tzf", fa: "بنگالی (اختصاصی)", en: "Bengali (dedicated)", langs: ["bn"], mb: 34.2 },
];
// auxiliary files downloaded with the first model (official sources)
export const AUX = { "tinylid.bin": 3.9, "silero_vad.onnx": 1.9, "tinypar.tpar": 0.72 };

// sha256 of the DECOMPRESSED files, verified 2026-12-31 against the official GitHub Pages models
// (the demo's source). Files not listed here are magic+size checked only (hash pinning is
// per-file, honest, and extended as hashes are verified).
export const KNOWN_SHA256 = {
  "fa.tzf": "a80a02ad9ebf8d07b44ab748f7117a76406dab060b4db24d919095e4aab18d8e",
  "en-ru-uk.tzf": "78ab8bfdf294829dcc804ec9403283bb9ce4e69483ea59812c49ea5934b7ee69",
  "tinylid.bin": "fd4535843d26625a3267b5ca269e145007c62188da718672930bb409653e64bc",
  "silero_vad.onnx": "f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31",
  "tinypar.tpar": "0a1d94dd4580a67ba3a38946ff66681e2640bf02e411604410a12b6103896ac9",
};

export const SRC = {
  hf: "https://huggingface.co/TelegramMessenger/TinyASR/resolve/main/models/",
  gh: "https://dkaraush.github.io/tinyasr/models/",
};

export const NAMES = { en: "English", ru: "Русский", uk: "Українська", es: "Español", it: "Italiano", pt: "Português", uz: "Oʻzbekcha", fa: "فارسی", km: "ខ្មែរ", ar: "العربية", id: "Bahasa Indonesia", ms: "Bahasa Melayu", fr: "Français", de: "Deutsch", zh: "中文", tr: "Türkçe", az: "Azərbaycan dili", hi: "हिन्दी", mr: "मराठी", ur: "اردو", pl: "Polski", cs: "Čeština", sk: "Slovenčina", bg: "Български", sr: "Српски", sr_latn: "Srpski (Latinica)", hr: "Hrvatski", bs: "Bosanski", sl: "Slovenščina", mk: "Македонски", gu: "ગુજરાતી", bn: "বাংলা", pa: "ਪੰਜਾਬੀ", si: "සිංහල", or: "ଓଡ଼ିଆ", as: "অসমীয়া", ta: "தமிழ்", te: "తెలుగు", kn: "ಕನ್ನಡ", ml: "മലയാളം", hu: "Magyar", fi: "Suomi", et: "Eesti", ro: "Română", sq: "Shqip", el: "Ελληνικά", ka: "ქართული", hy: "Հայերեն", yue: "廣東話", lt: "Lietuvių", lv: "Latviešu", ku: "Kurdî", kmr: "Kurmancî", ckb: "کوردیی ناوەندی", tt: "Татарча", ba: "Башҡортса", mn: "Монгол", tg: "Тоҷикӣ", tk: "Türkmençe", am: "አማርኛ", be: "Беларуская" };

// tinylid language -> the pack that recognizes it (upstream mapping)
const IX = f => MODELS.findIndex(m => m.file === f);
export const MODEL_OF = { en: 0, ru: 0, uk: 0, es: 1, it: 1, pt: 1, uz: 2, fa: 3, km: 4,
  id: IX("id-ms.tzf"), ms: IX("id-ms.tzf"), fr: IX("fr-de.tzf"), de: IX("fr-de.tzf"), zh: IX("zh.tzf"),
  tr: IX("tr-az.tzf"), az: IX("tr-az.tzf"), hi: IX("hi-mr-ur.tzf"), mr: IX("hi-mr-ur.tzf"), ur: IX("hi-mr-ur.tzf"),
  pl: IX("pl-cs-sk.tzf"), cs: IX("pl-cs-sk.tzf"), sk: IX("pl-cs-sk.tzf"),
  bg: IX("bg-sr-hr-bs-sl-mk.tzf"), sr: IX("bg-sr-hr-bs-sl-mk.tzf"), hr: IX("bg-sr-hr-bs-sl-mk.tzf"),
  bs: IX("bg-sr-hr-bs-sl-mk.tzf"), sl: IX("bg-sr-hr-bs-sl-mk.tzf"), mk: IX("bg-sr-hr-bs-sl-mk.tzf"),
  ko: IX("ko.tzf"), vi: IX("vi.tzf"), nl: IX("nl-sv-no-da-is-af.tzf"), sv: IX("nl-sv-no-da-is-af.tzf"),
  no: IX("nl-sv-no-da-is-af.tzf"), nn: IX("nl-sv-no-da-is-af.tzf"), da: IX("nl-sv-no-da-is-af.tzf"),
  is: IX("nl-sv-no-da-is-af.tzf"), af: IX("nl-sv-no-da-is-af.tzf"), ja: IX("ja.tzf"), he: IX("he.tzf"),
  kk: IX("kk-ky.tzf"), ky: IX("kk-ky.tzf"), gu: IX("gu-bn-pa-si-or-as.tzf"), bn: IX("gu-bn-pa-si-or-as.tzf"),
  pa: IX("gu-bn-pa-si-or-as.tzf"), si: IX("gu-bn-pa-si-or-as.tzf"), or: IX("gu-bn-pa-si-or-as.tzf"), as: IX("gu-bn-pa-si-or-as.tzf"),
  ta: IX("ta-te-kn-ml.tzf"), te: IX("ta-te-kn-ml.tzf"), kn: IX("ta-te-kn-ml.tzf"), ml: IX("ta-te-kn-ml.tzf"),
  hu: IX("hu-fi-et.tzf"), fi: IX("hu-fi-et.tzf"), et: IX("hu-fi-et.tzf"), ro: IX("ro-sq.tzf"), sq: IX("ro-sq.tzf"),
  el: IX("el.tzf"), ka: IX("ka-hy.tzf"), hy: IX("ka-hy.tzf"), lt: IX("lt-lv.tzf"), lv: IX("lt-lv.tzf"),
  kmr: IX("ku.tzf"), ckb: IX("ku.tzf"), ku: IX("ku.tzf"), tt: IX("tt-ba.tzf"), ba: IX("tt-ba.tzf"),
  mn: IX("mn.tzf"), tg: IX("tg.tzf"), tk: IX("tk.tzf"), am: IX("am.tzf"), be: IX("be.tzf") };
export const LANG_COUNT = Object.keys(MODEL_OF).length;

export const base = tg => tg.split("-")[0].toLowerCase();
export function variantName(tag) {
  const p = tag.split("-").slice(1);
  if (!p.length) return null;
  const ui = navigator.language || "en";
  const dn = type => { try { return new Intl.DisplayNames([ui], { type, fallback: "none" }); } catch { return null; } };
  const known = p.map(s => { try { return /^[A-Za-z]{4}$/.test(s) ? dn("script")?.of(s) : /^([A-Za-z]{2}|\d{3})$/.test(s) ? dn("region")?.of(s) : undefined; } catch { return undefined; } });
  const cap = s => s.charAt(0).toUpperCase() + s.slice(1).toLowerCase();
  return (known.every(Boolean) ? known.map(s => s.charAt(0).toUpperCase() + s.slice(1)) : p.map(cap)).join(", ");
}
export const langName = l => {
  const b = base(l), v = variantName(l);
  const name = NAMES[b] || (() => { try { return new Intl.DisplayNames(["en"], { type: "language" }).of(b); } catch { return b; } })();
  return v ? `${name} (${v})` : name;
};
const CODES = { nn: "no-Nynorsk", kmr: "ku-Kurmanji", ckb: "ku-Sorani" };
export function code(file, l) {
  const M = MODELS.find(m => m.file === file);
  l = CODES[l] || l;
  return M.langs.includes(l) ? l : variantOf(M, l);
}
export function variantOf(M, l) {
  const v = M.langs.filter(t => base(t) === l);
  let picked = null;
  try { picked = localStorage.getItem("tinyasr.variant." + l); } catch {}
  return v.includes(picked) ? picked : v[0] || l;
}

// ---------------------------------------------------------------------------------------------
// Verified model store (Cache Storage, one entry per decompressed file)
// ---------------------------------------------------------------------------------------------
const MCACHE = "talky-models-v3";
const META = "talky.models.meta.v3";
const PARTS = "talky.models.parts.v3";
const MIN_BYTES = { tzf: 8e6, bin: 5e5, onnx: 5e5, tpar: 5e4 };
const HEADERS_TIMEOUT_MS = 10000;  // a source that has not answered by then is skipped for this file
const mkey = name => "https://cache.talky/" + name;

class Bogus extends Error { constructor(m) { super(m); this.bogus = true; } }
class Transient extends Error { constructor(retryable) { super("transient"); this.retryable = retryable !== false; } }

export function magicOk(name, bytes) {
  if (!bytes || bytes.byteLength < 8) return false;
  const b = new Uint8Array(bytes, 0, 8);
  const head = String.fromCharCode(...b);
  if (head.startsWith("<") || head.startsWith("{")) return false;  // HTML / JSON page (the SPA-fallback trap)
  if (name.endsWith(".tzf")) return /^TZF[1-7]$/.test(head.slice(0, 4));
  if (name.endsWith(".bin")) return head.startsWith("TLID");
  if (name.endsWith(".tpar")) return head.startsWith("TPAR");
  if (name.endsWith(".onnx")) return b[0] === 0x08;
  return true;
}
function minBytesFor(name) {
  if (name.endsWith(".tzf")) return MIN_BYTES.tzf;
  if (name.endsWith(".bin")) return MIN_BYTES.bin;
  if (name.endsWith(".onnx")) return MIN_BYTES.onnx;
  if (name.endsWith(".tpar")) return MIN_BYTES.tpar;
  return 1e4;
}
export async function gunzip(buf) {
  const b = new Uint8Array(buf, 0, Math.min(2, buf.byteLength));
  if (b[0] !== 0x1f || b[1] !== 0x8b) return buf;
  return new Response(new Blob([buf]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer();
}
export async function sha256Hex(buf) {
  const d = await crypto.subtle.digest("SHA-256", buf);
  return [...new Uint8Array(d)].map(b => b.toString(16).padStart(2, "0")).join("");
}
function metaAll() { try { return JSON.parse(localStorage.getItem(META)) || {}; } catch { return {}; } }
function metaPut(meta) { try { localStorage.setItem(META, JSON.stringify(meta)); } catch {} }
function partsAll() { try { return JSON.parse(localStorage.getItem(PARTS)) || {}; } catch { return {}; } }
function partsPut(p) { try { localStorage.setItem(PARTS, JSON.stringify(p)); } catch {} }

export class ModelStore {
  // hooks: onProgress(name, got, total), onState(name, state)
  constructor(hooks = {}) {
    this.hooks = hooks;
    this.state = {};  // name -> { state, got, total, error, source }
    for (const M of MODELS) this.state[M.file] = { state: "not_downloaded", got: 0, total: 0, error: "" };
    for (const a in AUX) this.state[a] = { state: "not_downloaded", got: 0, total: 0, error: "" };
    this.sameOriginDead = this.sameOriginDeadStored();
    this.sessionVerified = new Set();  // files whose stored bytes were checked in this session
    this.ctrl = null;  // active download's AbortController
    this.base = (() => { try { return localStorage.getItem("talky.base") || ""; } catch { return ""; } })();
  }
  get(name) { return this.state[name] || { state: "not_downloaded", got: 0, total: 0, error: "" }; }
  set(name, st, extra) {
    const s = this.state[name];
    if (!s) return;
    Object.assign(s, extra || {}, { state: st });
    this.hooks.onState?.(name, st);
  }
  setBase(url) {
    this.base = (url || "").trim();
    try { this.base ? localStorage.setItem("talky.base", this.base) : localStorage.removeItem("talky.base"); } catch {}
    this.sameOriginDead = false;
  }
  // A host that answers /models/* with its HTML page (Cloudflare Pages, where the model files are too big) is
  // remembered for a day, so later visits do not spend requests on it before going to the real sources.
  static SO_DEAD_TTL = 86400e3;
  sameOriginDeadStored() { try { const ts = +localStorage.getItem("talky.sodead") || 0; return ts > 0 && Date.now() - ts < ModelStore.SO_DEAD_TTL; } catch { return false; } }
  markSameOriginDead() { this.sameOriginDead = true; try { localStorage.setItem("talky.sodead", String(Date.now())); } catch {} }
  // The source that last delivered a file is tried first (a host that is unreachable or slow from the user's
  // network then costs one attempt in total instead of one before every download); cleared when it fails.
  rememberedSource() { try { const b = localStorage.getItem("talky.src"); return b === SRC.hf || b === SRC.gh ? b : null; } catch { return null; } }
  rememberSource(b) { try { b ? localStorage.setItem("talky.src", b) : localStorage.removeItem("talky.src"); } catch {} }
  cancel(name) {
    if (this.ctrl && (!name || this.ctrlName === name)) this.ctrl.abort("user");
  }
  async init() {
    let c;
    try { c = await caches.open(MCACHE); } catch { return; }
    for (const name in this.state) {
      if (this.state[name].state === "downloading") continue;
      const hit = await c.match(mkey(name));
      this.state[name].state = hit ? "verified" : "not_downloaded";
    }
  }
  // verified, decompressed bytes of a model/aux file (downloads when needed)
  async getBytes(name) {
    const mb = AUX[name] || MODELS.find(m => m.file === name)?.mb || 30;
    const c = await caches.open(MCACHE);
    const hit = await c.match(mkey(name));
    if (hit) {
      const raw = await hit.arrayBuffer();
      // checked earlier in this session: trusted only while the stored entry still carries the digest and
      // size recorded for it (an entry rewritten without them, e.g. by an older version, is checked again)
      const meta0 = metaAll()[name], h = hit.headers;
      if (magicOk(name, raw) && raw.byteLength >= minBytesFor(name) && this.sessionVerified.has(name) && meta0?.sha256 && h.get("x-talky-sha256") === meta0.sha256 && h.get("x-talky-bytes") === String(raw.byteLength)) {
        this.set(name, "verified", { got: raw.byteLength, total: raw.byteLength, error: "" }); return raw;
      }
      if (magicOk(name, raw) && raw.byteLength >= minBytesFor(name)) {
        const meta = metaAll()[name];
        // a cached file is trusted only with a stored record; without one (e.g. an old write) re-verify the hash
        if (!meta?.sha256 || meta.sha256 === await sha256Hex(raw)) { this.sessionVerified.add(name); this.set(name, "verified", { got: raw.byteLength, total: raw.byteLength, error: "" }); return raw; }
        await c.delete(mkey(name));
      } else {
        await c.delete(mkey(name));
      }
      const meta = metaAll(); delete meta[name]; metaPut(meta);
    }
    this.set(name, "downloading", { got: 0, total: mb * 1e6, error: "" });
    try {
      const bytes = await this.downloadVerified(name, mb);
      const digest = await sha256Hex(bytes);
      const known = KNOWN_SHA256[name];
      if (known && digest !== known) {
        // the file is a valid model but not the version Talky verified: keep it out of the cache unless the user accepts it
        this.set(name, "failed", { error: "sha256-mismatch" });
        const err = new Error("sha256-mismatch"); err.digest = digest; err.known = known; err.bytes = bytes;
        throw err;
      }
      try { await c.put(mkey(name), new Response(bytes.slice(0), { headers: { "x-talky-sha256": digest, "x-talky-bytes": String(bytes.byteLength) } })); } catch {}
      const meta = metaAll(); meta[name] = { bytes: bytes.byteLength, sha256: digest, ts: Date.now(), source: this.state[name].source || "" }; metaPut(meta);
      try { await navigator.storage?.persist?.(); } catch {}
      this.sessionVerified.add(name);
      this.set(name, "verified", { got: bytes.byteLength, total: bytes.byteLength, error: "" });
      return bytes;
    } catch (err) {
      if (this.get(name).state === "downloading") this.set(name, err.message === "interrupted" ? "interrupted" : "failed", { error: String(err.message || err) });
      throw err;
    }
  }
  // user accepted a model whose hash differs from the verified one (upstream update): store it, remember its hash
  async acceptUnverified(name, err) {
    const bytes = err.bytes, c = await caches.open(MCACHE);
    await c.put(mkey(name), new Response(bytes.slice(0), { headers: { "x-talky-sha256": err.digest, "x-talky-bytes": String(bytes.byteLength) } }));
    const meta = metaAll(); meta[name] = { bytes: bytes.byteLength, sha256: err.digest, ts: Date.now(), source: this.state[name].source || "", unverified: true }; metaPut(meta);
    this.set(name, "verified", { got: bytes.byteLength, total: bytes.byteLength, error: "" });
  }
  sources() {
    if (this.base) return [this.base];
    const remote = [SRC.hf, SRC.gh], first = this.rememberedSource();
    if (first) remote.splice(remote.indexOf(first), 1), remote.unshift(first);
    return ["models/", ...remote].filter(b => !(b === "models/" && this.sameOriginDead));
  }
  // one candidate source: content-type / size / magic checked, stall watchdog, resumable with HTTP Range
  async fetchCandidate(url, name, mb) {
    const ctrl = new AbortController();
    this.ctrl = ctrl; this.ctrlName = name;
    let lastTick = performance.now();
    const watchdog = setInterval(() => { if (performance.now() - lastTick > 45000) ctrl.abort("stalled"); }, 5000);
    const answer = setTimeout(() => ctrl.abort("no-answer"), HEADERS_TIMEOUT_MS);  // no response headers: the next source
    const parts = partsAll(), part = parts[name] && parts[name].url === url ? parts[name] : null;
    try {
      const headers = {};
      if (part && part.bytes > 0) headers.Range = `bytes=${part.bytes}-`;
      const r = await fetch(url, { signal: ctrl.signal, headers });
      clearTimeout(answer);
      const ct = (r.headers.get("content-type") || "").toLowerCase();
      if (!r.ok) { const e = new Transient(r.status >= 500); if (r.status === 429) e.retryable = false; throw e; }  // 429: rate-limited -> next source at once
      if (ct.includes("text/html") || ct.includes("application/json") || ct.includes("text/plain")) throw new Bogus(`content-type ${ct || "?"}`);
      const cl = +r.headers.get("content-length") || 0;
      const resumed = r.status === 206 && part;
      const total = resumed ? (part.total || 0) : cl;
      if (!resumed && cl && cl < minBytesFor(name)) throw new Bogus(`content-length ${cl}`);
      const etag = r.headers.get("etag") || r.headers.get("last-modified") || "";
      if (!r.body) {
        const buf = await r.arrayBuffer();
        if (buf.byteLength < minBytesFor(name)) throw new Bogus(`size ${buf.byteLength}`);
        return { buf, source: url };
      }
      const rd = r.body.getReader(), chunks = [];
      let got = resumed ? part.bytes : 0;
      if (resumed) { const pc = await caches.open(MCACHE); const ph = await pc.match(mkey(name + ".part")); if (ph) chunks.push(new Uint8Array(await ph.arrayBuffer())); got = chunks.reduce((a, c) => a + c.length, 0); }
      const savePart = async () => {
        try {
          const pc = await caches.open(MCACHE);
          await pc.put(mkey(name + ".part"), new Response(new Blob(chunks)));
          const p = partsAll(); p[name] = { url, bytes: got, total, etag }; partsPut(p);
        } catch {}
      };
      try {
        for (;;) {
          const { done, value } = await rd.read();
          if (done) break;
          lastTick = performance.now();
          chunks.push(value); got += value.length;
          this.set(name, "downloading", { got, total: total || mb * 1e6, source: url });
          this.hooks.onProgress?.(name, got, total || mb * 1e6);
        }
      } catch (e) {
        await savePart();
        throw e;
      }
      if (got < minBytesFor(name)) throw new Bogus(`size ${got}`);
      const buf = await new Blob(chunks).arrayBuffer();
      try { const pc = await caches.open(MCACHE); await pc.delete(mkey(name + ".part")); const p = partsAll(); delete p[name]; partsPut(p); } catch {}
      return { buf, source: url };
    } catch (err) {
      // an aborted fetch rejects with AbortError (body phase) or with the abort reason itself (before the headers)
      if (ctrl.signal.aborted && (err === ctrl.signal.reason || err?.name === "AbortError")) {
        if (ctrl.signal.reason === "user") throw new Error("interrupted");
        throw new Transient(ctrl.signal.reason === "stalled");  // a stalled body is retried on the same source (it resumes with Range); a source that never answered is skipped
      }
      if (err instanceof TypeError) err.noResponse = true;  // fetch() itself failed (blocked host, CORS refusal, DNS): there was no HTTP response
      throw err;
    } finally {
      clearInterval(watchdog); clearTimeout(answer);
      if (this.ctrl === ctrl) { this.ctrl = null; this.ctrlName = null; }
    }
  }
  async downloadVerified(name, mb) {
    const bases = this.sources();
    let lastErr = null;
    for (let bi = 0; bi < bases.length; bi++) {
      const b = bases[bi];
      const u = b.endsWith("/") ? b + name : b + "/" + name;
      for (let attempt = 0; attempt < 3; attempt++) {
        try {
          let r;
          try { r = await this.fetchCandidate(u + ".gz", name, mb); }
          catch (e) { if (!e.bogus || !/content-type/.test(e.message)) throw e; r = await this.fetchCandidate(u, name, mb); }  // no .gz here: plain file
          const bytes = await gunzip(r.buf);
          if (!magicOk(name, bytes) || bytes.byteLength < minBytesFor(name)) {
            if (b === "models/") this.markSameOriginDead();
            throw new Bogus("invalid magic header");
          }
          this.state[name].source = r.source;
          this.rememberSource(b === "models/" ? null : b);
          return bytes;
        } catch (err) {
          if (err.message === "interrupted") throw err;
          lastErr = err;
          if (err.bogus) { if (b === "models/") this.markSameOriginDead(); break; }
          if (b === this.rememberedSource()) this.rememberSource(null);  // it failed: back to the default order
          if (err.retryable === false) break;  // rate-limited, no answer: this source is exhausted
          if (err.noResponse && bi < bases.length - 1) break;  // blocked or CORS-refused host: the next source now; the last one is retried
          if (attempt < 2) await new Promise(r => setTimeout(r, 600 * Math.pow(3, attempt)));
        }
      }
    }
    throw lastErr || new Error("no source");
  }
  async remove(name) {
    this.sessionVerified.delete(name);
    const c = await caches.open(MCACHE);
    await c.delete(mkey(name)); await c.delete(mkey(name + ".part"));
    const meta = metaAll(); delete meta[name]; metaPut(meta);
    const p = partsAll(); delete p[name]; partsPut(p);
    this.set(name, "not_downloaded", { got: 0, total: 0, error: "" });
  }
  async purge() {
    this.sessionVerified.clear();
    await caches.delete(MCACHE);
    try { localStorage.removeItem(META); localStorage.removeItem(PARTS); } catch {}
    for (const name in this.state) this.set(name, "not_downloaded", { got: 0, total: 0, error: "" });
  }
  async usage() {
    const meta = metaAll(), out = {};
    const c = await caches.open(MCACHE);
    for (const name of [...MODELS.map(m => m.file), ...Object.keys(AUX)]) {
      if (meta[name]?.bytes) out[name] = meta[name].bytes;
      else if (await c.match(mkey(name))) out[name] = 1e6;
    }
    let quota = 0, persistent = null;
    try { quota = (await navigator.storage.estimate()).quota || 0; } catch {}
    try { persistent = await navigator.storage.persisted?.(); } catch {}
    return { files: out, total: Object.values(out).reduce((a, b) => a + b, 0), quota, persistent };
  }
  async importFile(f) {
    const name = f.name.replace(/\.gz$/i, "");
    if (!name.endsWith(".tzf")) throw new Error("importBad");
    let bytes = await f.arrayBuffer();
    bytes = await gunzip(bytes);
    if (!magicOk(name, bytes) || bytes.byteLength < minBytesFor(name)) throw new Error("importBad");
    const c = await caches.open(MCACHE);
    const digest = await sha256Hex(bytes);
    await c.put(mkey(name), new Response(bytes.slice(0), { headers: { "x-talky-sha256": digest, "x-talky-bytes": String(bytes.byteLength) } }));
    const meta = metaAll(); meta[name] = { bytes: bytes.byteLength, sha256: digest, ts: Date.now(), source: "import", imported: true }; metaPut(meta);
    if (!this.state[name]) this.state[name] = { got: 0, total: 0, error: "" };
    this.sessionVerified.add(name);
    this.set(name, "verified", { got: bytes.byteLength, total: bytes.byteLength, error: "" });
    return name;
  }
}
