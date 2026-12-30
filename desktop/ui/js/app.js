// Talky desktop — the window's logic. Shared modules (transcript model/renderer/player, i18n helpers,
// styles) are byte-identical copies of the web app's (desktop/sync.js); everything else talks to the Rust
// backend through Tauri commands and the `talky` event channel.
import { Transcript, TranscriptView, WordPlayer } from "../shared/transcript.js";
import { setUI, getUI, isRTL, esc } from "../shared/i18n.js";

const { invoke } = window.__TAURI__.core;
const listen = window.__TAURI__.event.listen;
const dialog = window.__TAURI__.dialog;

const S = {
  fa: {
    record: "شروع ضبط", stop: "توقف ضبط", starting: "آماده‌سازی…", idle: "آماده", loading: "در حال بارگذاری مدل…",
    detected: "زبان: {lang} ({p}٪)", switching: "تعویض به {lang}…", unmodelled: "زبان {lang} ({p}٪) مدل ندارد؛ ادامه با {other}",
    finalizing: "پردازش نهایی با دقت بالاتر", done: "پایان · {n} کلمه · {t} ثانیه", recording: "در حال ضبط…",
    emptyTitle: "برای شروع صحبت، ضبط را بزنید", emptyDesc: "متن همین‌جا ظاهر می‌شود. روی هر کلمه بزنید تا همان لحظهٔ صدا پخش شود.",
    placeholder: "متن گفتار اینجا نمایش داده می‌شود…", insert: "درج در برنامهٔ دیگر", copy: "کپی", save: "ذخیره", edit: "ویرایش", doneEdit: "پایان ویرایش",
    clear: "پاک‌کردن", file: "پیاده‌سازی فایل", models: "مدل‌ها", settings: "تنظیمات",
    hint: "نگه‌داشتن {hold}: ضبط · {toggle}: شروع/توقف", copied: "کپی شد", inserted: "درج شد", cleared: "پاک شد",
    nothing: "متنی برای درج نیست", saved: "ذخیره شد", modelsTitle: "مدل‌های زبان", modelsSub: "هر بسته فقط یک‌بار دانلود و پیش از ذخیره اعتبارسنجی می‌شود.",
    storage: "فضای مصرف‌شده", download: "دانلود", remove: "حذف", downloading: "در حال دانلود…", verify: "تأییدشده",
    unverified: "بدون هش مرجع", corrupted: "ناسالم", auxTitle: "فایل‌های کمکی (تشخیص زبان، نقطه‌گذاری، VAD)", purge: "حذف همهٔ مدل‌ها",
    source: "منبع: Hugging Face، سپس GitHub Pages (رسمی TinyASR)", settingsTitle: "تنظیمات", settingsSub: "همه‌چیز فقط روی همین دستگاه ذخیره می‌شود.",
    langLabel: "زبان گفتار", langAuto: "تشخیص خودکار (tinylid)", langHint: "در هر ضبط یک زبان تشخیص داده می‌شود.",
    finalPass: "پردازش نهایی با دقت بالاتر (beam 4)", finalPassHint: "کمی کندتر؛ متن نهایی را با زمینهٔ کامل دوباره رمزگشایی می‌کند.",
    holdKey: "میان‌بر «نگه‌دار برای ضبط»", holdKeyHint: "سراسری، در همهٔ برنامه‌ها؛ رها کردن کلید ضبط را پایان می‌دهد.",
    toggleKey: "میان‌بر «شروع/توقف»", toggleKeyHint: "سراسری؛ هر بار زدن، ضبط را شروع یا متوقف می‌کند.",
    pressKeys: "کلیدها را بزنید…", disable: "خاموش: Backspace", insertMode: "روش درج متن", insertModeHint: "«چسباندن» کلیپ‌بورد را موقتاً استفاده و سپس بازیابی می‌کند.",
    paste: "چسباندن (کلیپ‌بورد، با بازیابی)", type: "تایپ مستقیم", autoInsert: "پس از توقف، متن را در برنامهٔ قبلی درج کن",
    keepAudio: "نگه‌داشتن صدای ضبط (برای پخش کلمه)", closeToTray: "بستن پنجره، برنامه را در نوار سیستم نگه دارد",
    theme: "تم", system: "سیستم", light: "روشن", dark: "تیره", threads: "رشته‌های پردازش", auto: "خودکار",
    obTitle: "به تاکی خوش آمدید", obSub: "گفتار به نوشتار کاملاً روی دستگاه شما", ob1t: "ضبط و پیاده‌سازی زنده", ob1d: "ضبط را بزنید یا میان‌بر سراسری را نگه دارید؛ متن هم‌زمان با گفتار نوشته می‌شود.",
    ob2t: "مدل‌ها را یک‌بار دانلود کنید", ob2d: "بستهٔ هر زبان حدود ۳۰ تا ۴۰ مگابایت است و از منابع رسمی TinyASR دانلود و اعتبارسنجی می‌شود؛ بعدش آفلاین کار می‌کند.",
    ob3t: "متن را هر جا بخواهید بفرستید", ob3d: "روی هر کلمه بزنید تا صدا پخش شود؛ متن را ویرایش، کپی، ذخیره یا مستقیم در برنامهٔ دیگر درج کنید.",
    obStart: "شروع", openRec: "پوشهٔ ضبط‌ها", footLocal: "۱۰۰٪ لوکال — هیچ صدا یا متنی ارسال نمی‌شود",
    errStart: "خطا در شروع ضبط", confirmPurge: "همهٔ مدل‌های دانلودشده حذف شوند؟", dlProgress: "دانلود {file}: {mb} مگابایت",
    sec: "{t} ثانیه", trayHint: "برای خروج، از منوی آیکون نوار سیستم «Quit» را بزنید.",
    files: "فایل صوتی (WAV)", fileBusy: "در حال پیاده‌سازی فایل…",
  },
  en: {
    record: "Start recording", stop: "Stop recording", starting: "Preparing…", idle: "Ready", loading: "Loading the model…",
    detected: "Language: {lang} ({p}%)", switching: "Switching to {lang}…", unmodelled: "{lang} ({p}%) has no model; staying on {other}",
    finalizing: "Final pass (beam 4)", done: "Done · {n} words · {t} s", recording: "Recording…",
    emptyTitle: "Press record and start speaking", emptyDesc: "Your words appear here. Click any word to hear that moment.",
    placeholder: "Your transcript appears here…", insert: "Insert into app", copy: "Copy", save: "Save", edit: "Edit", doneEdit: "Finish editing",
    clear: "Clear", file: "Transcribe file", models: "Models", settings: "Settings",
    hint: "Hold {hold} to record · {toggle} to start/stop", copied: "Copied", inserted: "Inserted", cleared: "Cleared",
    nothing: "Nothing to insert yet", saved: "Saved", modelsTitle: "Language models", modelsSub: "Each pack downloads once and is verified before it is stored.",
    storage: "Storage used", download: "Download", remove: "Remove", downloading: "Downloading…", verify: "Verified",
    unverified: "No reference hash", corrupted: "Damaged", auxTitle: "Auxiliary files (language ID, punctuation, VAD)", purge: "Remove all models",
    source: "Sources: Hugging Face, then GitHub Pages (official TinyASR)", settingsTitle: "Settings", settingsSub: "Everything is stored on this device only.",
    langLabel: "Spoken language", langAuto: "Auto-detect (tinylid)", langHint: "One language is recognised per recording.",
    finalPass: "Higher-accuracy final pass (beam 4)", finalPassHint: "Slightly slower; re-decodes the final text with full context.",
    holdKey: "Hold-to-record shortcut", holdKeyHint: "Global, in every app; releasing the key ends the recording.",
    toggleKey: "Start/stop toggle shortcut", toggleKeyHint: "Global; each press starts or stops a recording.",
    pressKeys: "Press keys…", disable: "Off: Backspace", insertMode: "Text insertion", insertModeHint: "\"Paste\" borrows the clipboard and restores it afterwards.",
    paste: "Paste (clipboard, restored)", type: "Type directly", autoInsert: "After stopping, insert the text into the previous app",
    keepAudio: "Keep the recording (for word playback)", closeToTray: "Closing the window keeps Talky in the tray",
    theme: "Theme", system: "System", light: "Light", dark: "Dark", threads: "Engine threads", auto: "Automatic",
    obTitle: "Welcome to Talky", obSub: "Speech to text, entirely on your device", ob1t: "Record and read live", ob1d: "Press record or hold the global shortcut; words appear as you speak.",
    ob2t: "Download models once", ob2d: "Each language pack is 30–40 MB, downloaded and verified from the official TinyASR sources; then it works offline.",
    ob3t: "Send the text anywhere", ob3d: "Click a word to hear it; edit, copy, save or insert the text straight into another app.",
    obStart: "Start", openRec: "Recordings folder", footLocal: "100% local — no audio or text ever leaves this device",
    errStart: "Could not start recording", confirmPurge: "Remove all downloaded models?", dlProgress: "Downloading {file}: {mb} MB",
    sec: "{t} s", trayHint: "To quit, use Quit in the tray icon menu.",
    files: "Audio file (WAV)", fileBusy: "Transcribing the file…",
  },
};
let T = S.fa;
const t = (k, args = {}) => (T[k] ?? k).replace(/\{(\w+)\}/g, (_, n) => args[n] ?? "");
const fmt = n => getUI() === "fa" ? String(n).replace(/\d/g, d => "۰۱۲۳۴۵۶۷۸۹"[d]) : String(n);
const mb = b => (b / 1e6).toFixed(1);

const $ = id => document.getElementById(id);
const transcript = new Transcript();
const view = new TranscriptView($("transcript"), { onWordClick: (pi, w) => player.play(pi, w) });
const player = new WordPlayer($("player"), view);
view.setModel(transcript);

let st = null, recording = false, starting = false, recId = 0, editing = false, fileBusy = false;
const downloading = new Set();
const langName = code => st?.langs.find(l => l.code === code)?.name || code || "";

function toast(msg, err = false) {
  const el = $("toast"); el.textContent = msg; el.classList.toggle("err", err); el.classList.add("show");
  clearTimeout(toast.h); toast.h = setTimeout(() => el.classList.remove("show"), err ? 5000 : 2200);
}
function setPill(kind, text) {
  const p = $("pill"); p.className = "live-pill" + (kind ? " " + kind : ""); $("pillText").textContent = text;
}
const pretty = s => s ? s.split("+").join(" + ") : "—";

function applyTexts() {
  T = S[getUI()] || S.fa;
  document.documentElement.lang = getUI(); document.documentElement.dir = isRTL() ? "rtl" : "ltr";
  $("uiBtn").textContent = getUI() === "fa" ? "EN" : "فا";
  for (const [id, k] of [["fileBtn", "file"], ["modelsBtn", "models"], ["settingsBtn", "settings"], ["insertBtn", "insert"], ["copyBtn", "copy"], ["saveBtn", "save"], ["editBtn", editing ? "doneEdit" : "edit"], ["clearBtn", "clear"], ["purgeBtn", "purge"], ["obModels", "models"], ["obStart", "obStart"], ["openRecBtn", "openRec"]]) {
    const el = $(id), span = el.querySelector(".lbl"); (span || el).textContent = T[k];
  }
  $("recordLbl").textContent = recording ? T.stop : starting ? T.starting : T.record;
  $("emptyTitle").textContent = T.emptyTitle;
  $("emptyDesc").textContent = T.emptyDesc;
  $("transcript").dataset.placeholder = T.placeholder;
  $("footLeft").textContent = T.footLocal;
  $("brandSub").textContent = `v${st?.version ?? ""} · ${st?.platform ?? ""}`;
  $("modelsTitle").textContent = T.modelsTitle; $("modelsSub").textContent = T.modelsSub; $("storageLbl").textContent = T.storage;
  $("auxTitle").textContent = T.auxTitle; $("modelSrc").textContent = T.source;
  $("settingsTitle").textContent = T.settingsTitle; $("settingsSub").textContent = T.settingsSub;
  $("obTitle").textContent = T.obTitle; $("obSub").textContent = T.obSub;
  $("obSteps").innerHTML = [["1", T.ob1t, T.ob1d], ["2", T.ob2t, T.ob2d], ["3", T.ob3t, T.ob3d]].map(([n, a, b]) => `<div class="ob-step"><span class="ob-num">${n}</span><div><b>${esc(a)}</b><span>${esc(b)}</span></div></div>`).join("");
  $("langSel").title = T.langLabel;
  const h = st?.settings;
  $("shortcutHint").innerHTML = h ? esc(T.hint).replace("{hold}", `<kbd>${esc(pretty(h.holdKey))}</kbd>`).replace("{toggle}", `<kbd>${esc(pretty(h.toggleKey))}</kbd>`) : "";
  if ($("settingsBody").dataset.open === "1") renderSettings();
  if ($("modelsModal").classList.contains("open")) renderModels();
}
function applyTheme() {
  const pref = st?.settings.theme || "system";
  const dark = pref === "dark" || (pref === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", applyTheme);

function renderLangs() {
  const sel = $("langSel"); sel.innerHTML = "";
  const auto = document.createElement("option"); auto.value = "auto"; auto.textContent = T.langAuto; sel.append(auto);
  for (const l of st.langs) { const o = document.createElement("option"); o.value = l.code; o.textContent = l.name; sel.append(o); }
  sel.value = st.settings.lang;
}
$("langSel").addEventListener("change", async () => {
  st.settings = await invoke("set_settings", { patch: { lang: $("langSel").value } });
  const pack = st.packs.find(p => p.langs.includes(st.settings.lang));
  if (pack && !pack.stored) downloadPack(pack.file);
});

function updateCount() { $("count").textContent = fmt(transcript.wordCount()); }
function updateEmpty() {
  const has = transcript.paras.some(p => p.words.length || p.edited);
  $("empty").classList.toggle("hidden", has);
  $("transcript").classList.toggle("only-live", !has);
}
function updateRecordBtn() {
  const b = $("recordBtn");
  b.classList.toggle("is-recording", recording); b.classList.toggle("starting", starting && !recording);
  $("recordLbl").textContent = recording ? T.stop : starting ? T.starting : T.record;
}
async function toggleRec() {
  if (recording) { await invoke("stop_recording"); return; }
  if (starting) return;
  starting = true; updateRecordBtn();
  try { await invoke("start_recording", { lang: null }); }
  catch (e) { starting = false; toast(`${T.errStart}: ${e}`, true); updateRecordBtn(); }
}
$("recordBtn").addEventListener("click", toggleRec);

// ---- backend messages ----
function paraFor(id, lang) {
  if (recId !== id) { transcript.newParagraph({ lang, modelFile: null, audio: null, durSec: 0 }); recId = id; }
  const p = transcript.live; if (lang && p.lang !== lang) p.lang = lang;
  return p;
}
async function attachAudio(pi, path, dur) {
  if (!path) return;
  try {
    const bytes = await invoke("read_wav", { path });
    const p = transcript.paras[pi]; if (!p) return;
    if (p.audio?.src) URL.revokeObjectURL(p.audio.src);
    p.audio = { src: URL.createObjectURL(new Blob([new Uint8Array(bytes)], { type: "audio/wav" })), dur };
    p.durSec = dur;
    view.rebuild();
  } catch (e) { toast(String(e), true); }
}
function onMsg(m) {
  switch (m.kind) {
    case "recording-state":
      recording = !!m.recording; if (!m.recording) starting = false; updateRecordBtn(); break;
    case "loading": starting = false; updateRecordBtn(); setPill("", T.loading); break;
    case "recording": if (!recording) { recording = true; starting = false; updateRecordBtn(); } setPill("live", T.recording); break;
    case "detected": setPill("live", t("detected", { lang: langName(m.lang), p: fmt(Math.round(m.p * 100)) })); break;
    case "switching": setPill("live", t("switching", { lang: langName(m.lang) })); break;
    case "unmodelled": setPill("err", t("unmodelled", { lang: langName(m.lang), p: fmt(Math.round(m.p * 100)), other: langName(m.other) })); break;
    case "finalizing": setPill("", T.finalizing); break;
    case "events":
      paraFor(m.id, m.lang);
      transcript.apply(m.events || [], { reset: !!m.reset });
      view.sync(); updateCount(); updateEmpty();
      break;
    case "level": drawLevel(m.level); break;
    case "progress": {
      const pct = m.total ? Math.min(100, Math.round(100 * m.bytes / m.total)) : null;
      if (m.file === "final" || m.file === "file") { setPill("", `${m.file === "final" ? T.finalizing : T.fileBusy} ${pct ?? ""}%`); break; }
      $("dlbar").classList.add("show"); $("dlText").textContent = t("dlProgress", { file: m.file, mb: mb(m.bytes) });
      $("dlPct").textContent = pct == null ? "" : `${pct}%`; $("dlFill").style.width = `${pct ?? 5}%`;
      if (!downloading.has(m.file)) { downloading.add(m.file); renderModels(); }
      if (pct === 100) setTimeout(() => { downloading.delete(m.file); if (!downloading.size) $("dlbar").classList.remove("show"); refreshState(); }, 800);
      break;
    }
    case "stopped": {
      const pi = transcript.paras.length - 1;
      if (m.path && pi >= 0) attachAudio(pi, m.path, m.dur);
      const n = transcript.wordCount();
      setPill(m.text ? "done" : "", m.text ? t("done", { n: fmt(n), t: m.dur.toFixed(1) }) : T.idle);
      $("metaLang").textContent = langName(m.lang);
      $("metaDur").textContent = m.dur ? t("sec", { t: m.dur.toFixed(1) }) : "";
      break;
    }
    case "file-done": {
      fileBusy = false;
      transcript.newParagraph({ lang: m.lang, modelFile: null, audio: null, durSec: m.dur });
      transcript.apply([{ type: "commit", words: m.words }], {});
      view.rebuild(); updateCount(); updateEmpty();
      attachAudio(transcript.paras.length - 1, m.path, m.dur);
      setPill("done", t("done", { n: fmt(m.words.length), t: m.dur.toFixed(1) }));
      $("metaLang").textContent = langName(m.lang);
      $("metaDur").textContent = t("sec", { t: m.dur.toFixed(1) });
      break;
    }
    case "error": toast(String(m.text), true); setPill("err", String(m.text)); if (starting) { starting = false; updateRecordBtn(); } break;
  }
}
const hist = new Array(28).fill(0);
function drawLevel(level) {
  const c = $("wave"), g = c.getContext("2d"), W = c.width, H = c.height, n = hist.length, bw = W / n;
  g.clearRect(0, 0, W, H);
  hist.push(Math.min(1, (level || 0) * 6)); hist.shift();
  g.fillStyle = recording ? "#ef4444" : "#4f46e5";
  hist.forEach((v, i) => { const h = Math.max(3, v * H); g.globalAlpha = 0.3 + 0.7 * (i / n); g.fillRect(i * bw + 1, (H - h) / 2, bw - 2, h); });
  g.globalAlpha = 1;
}

async function refreshState() {
  st = await invoke("get_state");
  renderLangs(); applyTexts(); applyTheme(); renderModels();
}
async function downloadPack(file) {
  try { await invoke("download_model", { file }); } catch (e) { toast(String(e), true); }
  downloading.delete(file); if (!downloading.size) $("dlbar").classList.remove("show");
  await refreshState();
}
function renderModels() {
  if (!st) return;
  const total = st.aux.reduce((a, f) => a + f.bytes, 0) + st.packs.reduce((a, p) => a + p.bytes, 0);
  $("storageUsed").textContent = `${mb(total)} MB`;
  $("storageFill").style.width = `${Math.min(100, 100 * total / 2e9)}%`;
  $("storagePath").textContent = st.modelsDir;
  const card = (title, sub, size, state, action) => `<div class="model-card${state === "corrupted" ? " problem" : ""}">
    <div class="model-card-head"><span class="model-name">${esc(title)}</span><span class="model-size">${size}</span></div>
    <div class="model-langs">${esc(sub)}</div>
    <div class="model-actions"><span class="badge-state ${state}">${state === "ready" ? T.verify : state === "downloading" ? T.downloading : state === "corrupted" ? T.corrupted : ""}</span>${action}</div></div>`;
  $("modelGrid").innerHTML = st.packs.map(p => {
    const name = getUI() === "fa" ? p.fa : p.en;
    let state = p.stored ? "ready" : "", action = "";
    if (p.stored) action = `<button class="mini" data-rm="${esc(p.file)}">${T.remove}</button>`;
    else if (downloading.has(p.file)) state = "downloading";
    else action = `<button class="mini" data-dl="${esc(p.file)}">${T.download}</button>`;
    return card(name, `${p.langs.length} · ${p.file}`, `${p.mb} MB`, state, action);
  }).join("");
  $("auxGrid").innerHTML = st.aux.map(f => card(f.name, f.pinned ? T.verify : T.unverified, `${f.mb} MB`, f.stored ? (f.ok ? "ready" : "corrupted") : "", "")).join("");
  $("modelGrid").querySelectorAll("[data-dl]").forEach(b => b.addEventListener("click", () => downloadPack(b.dataset.dl)));
  $("modelGrid").querySelectorAll("[data-rm]").forEach(b => b.addEventListener("click", async () => {
    try { await invoke("delete_model", { file: b.dataset.rm }); await refreshState(); } catch (e) { toast(String(e), true); }
  }));
}

const row = (label, hint, control) => `<div class="setrow"><div class="lbl"><span>${esc(label)}</span>${hint ? `<small>${esc(hint)}</small>` : ""}</div>${control}</div>`;
function renderSettings() {
  const s = st.settings, body = $("settingsBody");
  const chk = (key, on) => `<input type="checkbox" data-k="${key}" ${on ? "checked" : ""}>`;
  const sel = (key, val, opts) => `<select class="styled-select" data-k="${key}">${opts.map(([v, l]) => `<option value="${esc(v)}" ${v === val ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
  const key = (k, v) => `<div class="shortcut-row"><button class="keybtn" data-cap="${k}">${esc(pretty(v))}</button><small>${esc(T.disable)}</small></div>`;
  body.innerHTML =
    row(T.langLabel, T.langHint, sel("lang", s.lang, [["auto", T.langAuto], ...st.langs.map(l => [l.code, l.name])])) +
    row(T.finalPass, T.finalPassHint, chk("finalPass", s.finalPass)) +
    row(T.holdKey, T.holdKeyHint, key("holdKey", s.holdKey)) +
    row(T.toggleKey, T.toggleKeyHint, key("toggleKey", s.toggleKey)) +
    row(T.insertMode, T.insertModeHint, sel("insertMode", s.insertMode, [["paste", T.paste], ["type", T.type]])) +
    row(T.autoInsert, "", chk("autoInsert", s.autoInsert)) +
    row(T.keepAudio, "", chk("keepAudio", s.keepAudio)) +
    row(T.closeToTray, T.trayHint, chk("closeToTray", s.closeToTray)) +
    row(T.theme, "", sel("theme", s.theme, [["system", T.system], ["light", T.light], ["dark", T.dark]])) +
    row(T.threads, "", sel("threads", String(s.threads), [["0", T.auto], ["1", "1"], ["2", "2"], ["3", "3"], ["4", "4"]]));
  body.querySelectorAll("input[data-k]").forEach(el => el.addEventListener("change", () => save({ [el.dataset.k]: el.checked })));
  body.querySelectorAll("select[data-k]").forEach(el => el.addEventListener("change", () => save({ [el.dataset.k]: el.dataset.k === "threads" ? +el.value : el.value })));
  body.querySelectorAll("button[data-cap]").forEach(b => b.addEventListener("click", () => capture(b.dataset.cap, b)));
}
function capture(key, btn) {
  btn.classList.add("capturing"); btn.textContent = T.pressKeys;
  const done = () => { window.removeEventListener("keydown", onKey, true); renderSettings(); };
  const onKey = ev => {
    ev.preventDefault(); ev.stopPropagation();
    if (ev.key === "Escape") { done(); return; }
    if (ev.key === "Backspace" || ev.key === "Delete") { save({ [key]: "" }); done(); return; }
    if (["Shift", "Control", "Alt", "Meta", "OS", "AltGraph"].includes(ev.key)) return;
    const mods = [ev.shiftKey && "Shift", ev.ctrlKey && "Ctrl", ev.altKey && "Alt", ev.metaKey && "Meta"].filter(Boolean);
    if (!mods.length) { toast("Ctrl / Alt / Shift + …", true); return; }
    const sc = [...mods, ev.code].join("+");
    save({ [key]: sc }); done();
  };
  window.addEventListener("keydown", onKey, true);
}
async function save(patch) {
  try {
    st.settings = await invoke("set_settings", { patch });
    applyTexts(); applyTheme(); renderLangs();
  } catch (e) { toast(String(e), true); }
  renderSettings();
}

// ---- toolbar ----
$("copyBtn").addEventListener("click", async () => { const text = transcript.text(); if (!text) return; try { await navigator.clipboard.writeText(text); toast(T.copied); } catch { toast("clipboard", true); } });
$("insertBtn").addEventListener("click", async () => {
  const text = transcript.text(); if (!text) { toast(T.nothing); return; }
  try { await invoke("insert_text", { text }); toast(T.inserted); } catch (e) { toast(String(e), true); }
});
$("saveBtn").addEventListener("click", async () => {
  const text = transcript.text(); if (!text) return;
  try {
    const path = await dialog.save({ defaultPath: "talky-transcript.txt", filters: [{ name: "Text", extensions: ["txt"] }] });
    if (path) { await invoke("save_text", { path, text }); toast(T.saved); }
  } catch (e) { toast(String(e), true); }
});
$("editBtn").addEventListener("click", () => { editing = !editing; view.setEditing(editing); $("editBtn").textContent = editing ? T.doneEdit : T.edit; updateCount(); updateEmpty(); });
$("clearBtn").addEventListener("click", () => { if (editing) { view.setEditing(false); editing = false; $("editBtn").textContent = T.edit; } transcript.clear(); view.rebuild(); recId = 0; player.stop(); setPill("", T.idle); $("metaLang").textContent = ""; $("metaDur").textContent = ""; updateCount(); updateEmpty(); toast(T.cleared); });
$("fileBtn").addEventListener("click", async () => {
  if (fileBusy) return;
  try {
    const path = await dialog.open({ multiple: false, filters: [{ name: T.files, extensions: ["wav"] }] });
    if (!path) return;
    fileBusy = true; setPill("", T.fileBusy);
    await invoke("transcribe_file", { path });
  } catch (e) { fileBusy = false; toast(String(e), true); }
});
$("openRecBtn").addEventListener("click", () => invoke("open_recordings").catch(e => toast(String(e), true)));
$("uiBtn").addEventListener("click", async () => { setUI(getUI() === "fa" ? "en" : "fa"); st.settings = await invoke("set_settings", { patch: { ui: getUI() } }); applyTexts(); renderLangs(); });
$("modelsBtn").addEventListener("click", () => { renderModels(); $("modelsModal").classList.add("open"); });
$("settingsBtn").addEventListener("click", () => { $("settingsBody").dataset.open = "1"; renderSettings(); $("settingsModal").classList.add("open"); });
$("purgeBtn").addEventListener("click", async () => { if (!confirm(T.confirmPurge)) return; try { await invoke("delete_all_models"); await refreshState(); } catch (e) { toast(String(e), true); } });
const close = id => { $(id).classList.remove("open"); $("settingsBody").dataset.open = "0"; };
document.querySelectorAll(".modal-close").forEach(b => b.addEventListener("click", () => close(b.dataset.close)));
document.querySelectorAll(".modal-backdrop").forEach(m => m.addEventListener("click", ev => { if (ev.target === m && m.id !== "obModal") close(m.id); }));
$("obModels").addEventListener("click", () => { $("obModal").classList.remove("open"); $("modelsBtn").click(); });
$("obStart").addEventListener("click", () => { localStorage.setItem("talky.desktop.ob", "1"); $("obModal").classList.remove("open"); });

// ---- boot ----
(async () => {
  try {
    setUI(localStorage.getItem("talky.ui") || "fa");
    await listen("talky", ev => onMsg(ev.payload));
    await refreshState();
    // the interface language saved in the settings wins over the browser-side copy
    if (st.settings.ui && st.settings.ui !== getUI()) { setUI(st.settings.ui); await refreshState(); }
    if (localStorage.getItem("talky.desktop.ob") === "1") $("obModal").classList.remove("open");
    setPill("", T.idle);
  } catch (e) {
    document.body.textContent = "Talky failed to start: " + e;
  }
})();
