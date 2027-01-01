// Talky — application wiring: recording flow, language detection, file transcription, rendering,
// word playback, exports, settings, library, model manager, onboarding, shortcuts.
import { MODELS, MODEL_OF, AUX, code, langName, base, ModelStore, LANG_COUNT, SRC } from "./models.js";
import { Engine } from "./engine.js";
import { Recorder, listMicrophones, wavBlob, f32FromI16, i16FromF32 } from "./recorder.js";
import { Transcript, TranscriptView, WordPlayer, plain } from "./transcript.js";
import { I18N, t, nf, nfi, pct, getUI, setUI, nextUI, shortName, isRTL, $, esc } from "./i18n.js";
import { Settings, Notes, AudioStore } from "./store.js";

// ---------------------------------------------------------------- state
const transcript = new Transcript();
const notes = new Notes();
const view = new TranscriptView($("transcript"), { onWordClick: (pi, w) => player.play(pi, w) });
const player = new WordPlayer($("player"), view, { onState: () => updatePlayButton() });
const recorder = new Recorder();
const store = new ModelStore({
  onProgress: (name, got, total) => dlBarShow(name, got, total),
  onState: () => syncModelUI(),
});
const engine = new Engine({ store, hooks: {
  // (the damaged-notes warning, if any, follows the ready message, which it outranks)
  onReady: () => { updateUI(); toast(t("statusReady", nfi(engine.threads))); if (notes.recovered) toast(t("notesDamaged"), "err"); if (queuedFile) { const f = queuedFile; queuedFile = null; transcribeFile(f); } if (engine.threads === 1 && navigator.hardwareConcurrency > 1) toast(t("statusReadyST")); setTimeout(preloadModel, 800); if (auto()) setTimeout(() => engine.ensureLid().catch(() => {}), 1500); },
  onEvents: (ev, info) => onEvents(ev, info),
  onProgress: (done) => setPill("", `${t("transcribing")} ${nfi(Math.round(done * 100))}${pct()}`),
  onFileDone: (r) => onFileDone(r),
  onError: (text) => {
    toast(t("errModel", text), "err"); setPill("err", String(text).slice(0, 80));
    if (fileBusy) { fileBusy = false; pendingFile = null; updateUI(); }  // a failed transcription must not leave the app busy
    if (starting) { starting = false; updateUI(); }
  },
  onCrash: () => { toast(t("workerCrash"), "err"); if (recording) stopRecording(true); },
} });

let modelSel = "auto";  // "auto" | pack index (string)
let recording = null;   // live recording record
let starting = false;
let fileBusy = false;
let pendingFile = null; // { pi, words, final, rtf }
let dirty = false, saveTimer = 0;
let audioUrls = new Map();  // note id -> object URL of its recording
const $set = (k, d) => Settings.get(k, d);

// ---------------------------------------------------------------- helpers
// kind: "" | "err"; undoFn: shown as an Undo button; onExpire: called when the message goes away without undo
function toast(msg, kind = "", undoFn = null, onExpire = null) {
  $("toastText").textContent = msg;
  $("toast").className = "toast show " + kind;
  const ub = $("toastUndo");
  if (undoFn) { ub.hidden = false; ub.onclick = () => { clearTimeout(toast._t); toast._expire = null; undoFn(); $("toast").classList.remove("show"); }; }
  else { ub.hidden = true; ub.onclick = null; }
  clearTimeout(toast._t);
  const expire = toast._expire; toast._expire = onExpire || null;
  if (expire) expire();
  toast._t = setTimeout(() => { $("toast").classList.remove("show"); toast._expire = null; if (onExpire) onExpire(); }, undoFn ? 5000 : 2800);
}
function setPill(kind, text) {
  const p = $("livePill");
  p.className = "live-pill" + (kind ? " " + kind : "");
  p.hidden = !text && kind !== "live";
  if (text) $("livePillText").textContent = text;
  p.classList.toggle("live", !!recording);
}
const auto = () => modelSel === "auto";
const theLang = () => auto() ? lastLang() : ($("subLangSelect").value || MODELS[+modelSel]?.langs[0] || "");
function savedLang() { let l = null; try { l = localStorage.getItem("tinyasr.lang"); } catch {} return l in MODEL_OF ? l : null; }
function lastLang() { const l = savedLang(), ui = (navigator.language || "en").slice(0, 2); return l || (ui in MODEL_OF ? ui : "en"); }
function saveLang(l) { try { localStorage.setItem("tinyasr.lang", l); } catch {} }
const packTitle = M => getUI() === "fa" ? M.fa : M.en;
const stateOf = f => store.get(f).state;

function ensureNote() {
  let n = notes.active;
  if (!n) n = notes.create();
  return n;
}
function scheduleSave() { dirty = true; clearTimeout(saveTimer); saveTimer = setTimeout(saveNow, 800); }
function saveNow() {
  clearTimeout(saveTimer);
  if (!dirty) return;  // also while a recording runs: an unexpected shutdown keeps the text so far
  dirty = false;
  const n = notes.active; if (!n) return;
  notes.write(n, transcript, { text: transcript.text(), lang: transcript.live?.lang || n.lang, durSec: transcript.paras.reduce((a, p) => a + (p.durSec || 0), 0), hasAudio: transcript.paras.some(p => p.audio) });
  renderLibrary();
}
function updateStats() {
  const wc = transcript.wordCount(), txt = transcript.text();
  const n0 = notes.active; if (n0 && n0.text !== txt && !recording) { n0.text = txt; }
  $("wordCount").textContent = t("words", nfi(wc), nfi(txt.length));
  const has = !!txt.trim();
  ["copyBtn", "shareBtn", "expBtn", "clearBtn", "editBtn"].forEach(id => $(id).disabled = !has);
  $("emptyState").classList.toggle("hidden", has || recording || fileBusy || transcript.paras.some(p => p.open.length || p.tail.length));
  $("docInner").classList.toggle("hidden", !(has || recording || fileBusy));
}

// ---------------------------------------------------------------- engine events
function onEvents(ev, { reset } = {}) {
  if (pendingFile) {
    for (const e of ev) if (e.type === "commit") pendingFile.words.push(...e.words);
    if (pendingFile.final) { dirty = true; return; }
    // a dropped file streams its commits into the live paragraph as they are decoded
    transcript.apply(ev.filter(e => e.type === "commit"));
    view.sync(); updateStats(); scheduleSave();
    return;
  }
  transcript.apply(ev, { reset });
  view.sync(); updateStats(); scheduleSave();
}
function onFileDone({ rtf, lang }) {
  const pf = pendingFile; pendingFile = null;
  if (!pf) return;
  const p = transcript.paras[pf.pi];
  if (p) {
    p.lang = lang || p.lang;
    if (pf.final) {
      p.words = pf.words; p.rev = (p.rev || 0) + 1; p.open = []; p.tail = [];
      p.refined = true;
      toast(t("refined"));
    } else {
      p.durSec = pf.durSec || p.durSec;
      p.audio = pf.audio;
      if (pf.wav) { const blob = pf.wav(); AudioStore.put(pf.audio.key, blob).then(ok => { const n = notes.list.find(n => n.id === pf.noteId); if (ok && n) { n.hasAudio = true; notes.save(); renderLibrary(); } else if (!ok) toast(t("audioNotStored"), "err"); }); }
      setPill("done", t("doneRtf", langName(lang || p.lang), (1 / rtf).toFixed(1)));
    }
  }
  fileBusy = false;
  view.sync(); updateStats(); updateUI(); scheduleSave();
}

// ---------------------------------------------------------------- recording
async function startRecording() {
  if (!engine.ready || fileBusy || starting || recording) return;
  if (view.editing) view.setEditing(false);
  starting = true; updateUI();
  const startLang = auto() ? lastLang() : theLang();
  const mi = auto() ? MODEL_OF[startLang] : +modelSel;
  const file = MODELS[mi].file;
  try {
    await engine.ensureModel(file);  // the model is ready before the microphone is touched
  } catch (err) {
    starting = false; updateUI();
    if (err.message === "sha256-mismatch") promptShaMismatch(err, file, () => startRecording());
    else toast(t("errModel", err.message || "?"), "err");
    return;
  }
  const note = ensureNote();
  note.modelFile = file;
  transcript.newParagraph({ lang: startLang, modelFile: file });
  const rec = { lang: startLang, file, step: 0, busy: false, done: false, confirmed: false, para: transcript.live, pi: transcript.paras.length - 1, noteId: note.id };
  scheduleSave(); rec.saver = setInterval(() => { dirty = true; saveNow(); }, 3000);  // written straight away: the debounced save is reset by every live event
  rec.chunks = [];
  let peak = 0, heard = 0, rawTried = false;
  const handleChunk = x => {
    for (let i = 0; i < x.length; i += 7) { const v = Math.abs(x[i]); if (v > peak) peak = v; }
    heard += x.length;
    // 2 s of (near) zeros from the raw microphone: some setups only deliver sound with the browser's
    // own processing; reopen it that way and keep recording (as the official demo does)
    if (recorder.state === "recording" && heard >= 2 * 16000 && peak < 0.001 && recording === rec) {
      if (!rawTried) {
        rawTried = true; heard = 0;
        reopenProcessed(rec, handleChunk);
      } else if (heard < 2 * 16000 + x.length) {
        const st = recorder.track?.getSettings?.() || {};
        setPill("err", t("noSoundMic", recorder.deviceLabel || "default", nfi(st.sampleRate || recorder.sampleRate), peak ? (20 * Math.log10(peak)).toFixed(0) + " dBFS" : "0"));
      }
    }
    rec.chunks.push(i16FromF32(x));
    engine.pushAudio(x);
    if (auto()) autoStep(rec);
  };
  try {
    await recorder.start({ deviceId: $("micSel").value || "", raw: true, onChunk: handleChunk });
  } catch (err) {
    starting = false; updateUI();
    toast(err.code === "NotAllowedError" ? t("micDenied") : t("micFail", err.message || "?"), "err");
    setPill("err", err.code === "NotAllowedError" ? t("micDenied") : t("micErr"));
    return;
  }
  recording = rec;
  engine.startSession(file, code(file, startLang || theLang()));
  if ($set("autoUnload", true)) engine.unloadOthers(file);
  starting = false;
  view.sync();
  setPill("", auto() ? t("listeningDetect", langName(startLang)) : t("listeningLang", langName(theLang())));
  updateUI(); updateStats();
  document.title = isRTL() ? "● در حال ضبط — تاکی" : "● Recording — Talky";
  startWave();
}
// raw input gave digital silence: reopen with the browser's processing and continue the same recording
async function reopenProcessed(rec, handleChunk) {
  const wasPaused = recorder.paused;
  await recorder.stop(true);
  try {
    await recorder.start({ deviceId: $("micSel").value || "", processed: true, onChunk: handleChunk });
    if (wasPaused) recorder.pause();
  } catch (err) {
    toast(t("micFail", err.message), "err");
    if (recording === rec) await stopRecording(true);
  }
}
async function stopRecording(silent = false) {
  const rec = recording;
  if (!rec) { if (recorder.state !== "idle") await recorder.stop(); updateUI(); return; }
  recording = null; rec.done = true;
  clearInterval(rec.saver);
  const dur = await recorder.stop();
  engine.stopSession();
  stopWave();
  const p = rec.para;
  p.durSec = dur || rec.chunks.reduce((a, c) => a + c.length, 0) / 16000;
  p.open = []; p.tail = [];
  const note = notes.list.find(n => n.id === rec.noteId) || notes.active;
  if ($set("keepAudio", true) && rec.chunks.length) {
    const blob = wavBlob(rec.chunks);
    const url = URL.createObjectURL(blob);
    const key = rec.noteId + ":" + rec.pi;
    audioUrls.set(key, url);
    p.audio = { src: url, durSec: p.durSec, key };
    if (note) { AudioStore.put(key, blob).then(ok => { if (ok) { note.hasAudio = true; notes.save(); renderLibrary(); } else toast(t("audioNotStored"), "err"); }); }
  }
  if (auto() && !rec.cleared) await finalCheck(rec);
  document.title = isRTL() ? "تاکی Talky — گفتار به نوشتار خصوصی" : "Talky — Private Speech to Text";
  if (!silent) setPill("done", t("done"));
  view.sync(); updateStats(); updateUI(); scheduleSave();
  obTryEnded();
  if ($set("finalPass", false) && rec.chunks.length && p.lang) runFinalPass(rec);
}
// optional higher-accuracy final pass: the whole recording through the file API (worker's beam),
// replacing the paragraph's words once; worker messages are ordered, so it runs after any replay
function runFinalPass(rec) {
  const p = rec.para, mi = MODEL_OF[p.lang];
  if (mi == null) return;
  const file = MODELS[mi].file;
  if (!engine.loaded[file]) { engine.ensureModel(file).catch(() => {}); return; }
  let n = 0; for (const c of rec.chunks) n += c.length;
  const x = new Float32Array(n); let k = 0;
  for (const c of rec.chunks) { x.set(f32FromI16(c), k); k += c.length; }
  fileBusy = true; pendingFile = { pi: rec.pi, words: [], final: true };
  setPill("", t("finalizing"));
  engine.transcribe(file, code(file, p.lang), x, 4);
}
function recFloat(rec) {
  const n = rec.chunks.reduce((a, c) => a + c.length, 0), x = new Float32Array(n);
  let k = 0; for (const c of rec.chunks) { x.set(f32FromI16(c), k); k += c.length; }
  return x;
}

// ---- language auto-detect (tinylid), as in the official demo ----
const LID_AT = [[1, 0.85], [2, 0.75], [5, 0.6], [10, 0.6], [20, 0.6]];
const LID_MOVE = 0.4;
function speechOnly(a) {
  const hop = 480, nfr = Math.floor(a.length / hop);
  if (!nfr) return a.subarray(0, 0);
  const db = new Float32Array(nfr);
  for (let f = 0; f < nfr; f++) { let e = 0; for (let i = f * hop; i < (f + 1) * hop; i++) e += a[i] * a[i]; db[f] = 10 * Math.log10(e / hop + 1e-12); }
  const fl = [...db].sort((x, y) => x - y)[Math.floor(nfr * 0.1)];
  const thr = Math.max(fl + 12, -55), pad = Math.round(0.2 / 0.03);
  const keep = new Uint8Array(nfr);
  for (let f = 0; f < nfr; f++) if (db[f] > thr) for (let g = Math.max(0, f - pad); g <= Math.min(nfr - 1, f + pad); g++) keep[g] = 1;
  const out = new Float32Array(keep.reduce((s, k) => s + k, 0) * hop);
  let o = 0;
  for (let f = 0; f < nfr; f++) if (keep[f]) { out.set(a.subarray(f * hop, (f + 1) * hop), o); o += hop; }
  return out;
}
async function verdict(x, sec, minP) {
  const sp = speechOnly(x);
  if (sp.length < sec * 16000) return undefined;
  const r = await engine.detect(sp.slice(0, sec * 16000));
  if (r) r.sure = r.p >= minP && r.lang !== "other";
  return r;
}
const likeliest = r => r.top.find(x => x.lang in MODEL_OF && x.p >= 0.1) || null;
function autoStep(rec) {
  if (rec.busy || rec.done || rec.step >= LID_AT.length) return;
  const [sec, minP] = LID_AT[rec.step], n = rec.chunks.reduce((a, c) => a + c.length, 0);
  if (n < sec * 16000) return;
  rec.busy = true;
  verdict(recFloat(rec), sec, minP).then(r => {
    rec.busy = false;
    if (r !== undefined) rec.step++;
    if (!r || !r.sure) return;
    if (!(r.lang in MODEL_OF)) { if (recording === rec) setPill("", t("noModelLang", langName(r.lang), nfi(Math.round(100 * r.p)), langName(rec.lang))); return; }
    if (r.lang === rec.lang) { rec.confirmed = true; saveLang(r.lang); rec.para.lang = r.lang; if (recording === rec) setPill("", t("detecting", langName(r.lang), nfi(Math.round(100 * r.p)))); return; }
    if (rec.confirmed && r.p < 0.8) return;
    saveLang(r.lang); rec.confirmed = true;
    switchTo(rec, r);
  });
}
async function finalCheck(rec) {
  if (rec.confirmed || !rec.chunks.length) return;
  const x = recFloat(rec), sec = speechOnly(x).length / 16000;
  if (sec < 0.5 || sec > 30) return;
  const r = await verdict(x, sec, 0.6);
  if (!r) return;
  if (r.sure) { if (!(r.lang in MODEL_OF)) return; saveLang(r.lang); if (r.lang !== rec.lang) { await switchTo(rec, r); return; } return; }
  const lk = likeliest(r);
  if (lk && lk.p >= LID_MOVE && lk.lang !== rec.lang) await switchTo(rec, lk, false);
}
async function switchTo(rec, r, sure = true) {
  const mi = MODEL_OF[r.lang];
  if (recording === rec) setPill("", t("switching", langName(r.lang), nfi(Math.round(100 * r.p))));
  try { await engine.ensureModel(MODELS[mi].file); } catch { return; }
  if ((recording && recording !== rec) || (rec.done && transcript.paras[rec.pi] !== rec.para)) return;
  rec.lang = r.lang; rec.file = MODELS[mi].file; rec.para.lang = r.lang; rec.para.modelFile = rec.file; rec.switched = true;
  const live = recording === rec;
  engine.replay(rec.file, code(rec.file, r.lang), rec.chunks.map(f32FromI16), !live);
  if ($set("autoUnload", true)) engine.unloadOthers(rec.file);
  if (live) setPill("", sure ? t("whatDetected", langName(r.lang), nfi(Math.round(100 * r.p))) : t("whatLikeliest", langName(r.lang), nfi(Math.round(100 * r.p))));
}

// ---------------------------------------------------------------- file transcription
let queuedFile = null;  // chosen while the engine was still starting
async function transcribeFile(f) {
  if (!engine.ready) { queuedFile = f; toast(t("engineQueued")); return; }
  if (recording || fileBusy) return;
  if (f.size > 2 * 1024 * 1024 * 1024) return toast(t("fileBig"), "err");
  if (view.editing) view.setEditing(false);
  fileBusy = true;
  const note = ensureNote();
  note.title = note.title || f.name.replace(/\.[^.]+$/, "");
  $("docTitle").value = note.title;
  note.date = new Date().toISOString();
  transcript.newParagraph({ lang: null, modelFile: null });
  const pi = transcript.paras.length - 1;
  const url = URL.createObjectURL(f);
  audioUrls.set("file:" + pi, url);
  pendingFile = { pi, words: [], final: false, audio: { src: url, durSec: 0, key: note.id + ":" + pi }, noteId: note.id };
  setPill("", t("decoding", f.name));
  updateUI(); updateStats(); view.sync();
  try {
    const tmp = new AudioContext(), dec = await tmp.decodeAudioData(await f.arrayBuffer()); tmp.close();
    const off = new OfflineAudioContext(1, Math.ceil(dec.duration * 16000), 16000);
    const s = off.createBufferSource(); s.buffer = dec; s.connect(off.destination); s.start();
    const x = (await off.startRendering()).getChannelData(0).slice();
    pendingFile.durSec = dec.duration;
    if (dec.duration <= 600) pendingFile.wav = () => wavBlob([i16FromF32(x)]);
    let L = auto() ? null : theLang(), file;
    if (auto()) {
      let r = null, first = null;
      const sp = speechOnly(x).length / 16000;
      for (const [sec, minP] of [[Math.min(30, sp), 0.6], ...[...LID_AT].reverse()]) {
        if (sec < 0.5) continue;
        r = await verdict(x, sec, minP);
        first = first || r;
        if (r?.sure) break;
      }
      let mi2;
      if (r?.sure && r.lang in MODEL_OF) { L = r.lang; mi2 = MODEL_OF[L]; saveLang(L); setPill("", t("detectedFile", langName(L), nfi(Math.round(100 * r.p)))); }
      else {
        const lk = first && !first.sure ? likeliest(first) : null;
        if (lk && (lk.p >= LID_MOVE || !savedLang())) { L = lk.lang; mi2 = MODEL_OF[L]; setPill("", t("unsureFile", langName(L), nfi(Math.round(100 * lk.p)))); }
        else { L = lastLang(); mi2 = MODEL_OF[L]; setPill("", r?.sure ? t("soundsLikeNoModel", langName(r.lang), langName(L)) : t("unsureFileCur", langName(L))); }
      }
      file = MODELS[mi2].file;
      await engine.ensureModel(file);
    } else { file = MODELS[+modelSel].file; await engine.ensureModel(file); }
    transcript.paras[pi].lang = L; transcript.paras[pi].modelFile = file;
    setPill("", t("transcribing"));
    engine.transcribe(file, code(file, L), x);
    if ($set("autoUnload", true)) engine.unloadOthers(file);
  } catch (err) {
    fileBusy = false; pendingFile = null;
    setPill("err", t("fileFail", err.message || "?"));
    updateUI();
  }
}

// ---------------------------------------------------------------- exports / clipboard
function cuesOf(model) {
  const cues = [];
  model.paras.forEach((p, pi) => {
    if (p.edited) return;
    let cur = null;
    for (const w of p.words) {
      if (w.text === "\n" || w.text === "\n\n") continue;
      const st = w.start ?? 0, en = w.end ?? st + 0.3;
      if (!cur) cur = { start: st, end: en, words: [w.text] };
      else if (cur.words.length >= 8 || st - cur.end > 0.9 || st - cur.start > 5) { cues.push(cur); cur = { start: st, end: en, words: [w.text] }; }
      else { cur.words.push(w.text); cur.end = en; }
    }
    if (cur) cues.push(cur);
  });
  return cues.filter(c => c.words.length);
}
const pad2 = n => String(Math.floor(n)).padStart(2, "0");
const subT = (s, sep) => { const ms = Math.round((s % 1) * 1000), tot = Math.floor(s); return `${pad2(tot / 3600)}:${pad2(tot % 3600 / 60)}:${pad2(tot % 60)}${sep}${String(ms).padStart(3, "0")}`; };
const buildSrt = cues => cues.map((c, i) => `${i + 1}\n${subT(c.start, ",")} --> ${subT(Math.max(c.end, c.start + 0.4), ",")}\n${c.words.join(" ")}\n`).join("\n");
const buildVtt = cues => "WEBVTT\n\n" + cues.map(c => `${subT(c.start, ".")} --> ${subT(Math.max(c.end, c.start + 0.4), ".")}\n${c.words.join(" ")}\n`).join("\n");
const stamp = () => new Date().toISOString().slice(0, 16).replace(/[T:]/g, "-");
function dlText(name, text, mime) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type: mime }));
  a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
$("expMenu").addEventListener("click", ev => {
  const b = ev.target.closest("[data-fmt]"); if (!b) return;
  $("expMenu").classList.remove("open");
  const fmt = b.dataset.fmt, note = notes.active;
  if (fmt === "txt") { const tx = transcript.text(); if (tx) dlText(`talky-${stamp()}.txt`, tx, "text/plain;charset=utf-8"); return; }
  if (transcript.paras.some(p => p.edited)) { const ok = transcript.paras.filter(p => !p.edited).length; if (!ok) return toast(t("exportedNoTs"), "err"); }
  const cues = cuesOf(transcript);
  if (!cues.length) return toast(t("exportedNoTs"), "err");
  if (fmt === "srt") dlText(`talky-${stamp()}.srt`, buildSrt(cues), "application/x-subrip");
  if (fmt === "vtt") dlText(`talky-${stamp()}.vtt`, buildVtt(cues), "text/vtt");
  if (fmt === "json") dlText(`talky-${stamp()}.json`, JSON.stringify({
    app: "Talky", version: 3, date: new Date().toISOString(), title: note?.title || "", language: note?.lang || null,
    model: note?.modelFile || null, durationSec: Math.round(note?.durSec || 0), text: transcript.text(),
    paragraphs: transcript.paras.map((p, i) => ({ language: p.lang, durationSec: p.durSec || null, edited: !!p.edited, text: p.edited ? p.text : undefined, words: p.edited ? undefined : p.words.map(w => ({ text: w.text, start: w.start, end: w.end ?? null, join: !!w.join })) })),
  }, null, 1), "application/json");
});
$("copyBtn").addEventListener("click", async () => {
  const tx = transcript.text(); if (!tx) return;
  try { await navigator.clipboard.writeText(tx); toast(t("copied")); }
  catch { const ta = document.createElement("textarea"); ta.value = tx; document.body.append(ta); ta.select(); document.execCommand("copy"); ta.remove(); toast(t("copied")); }
});
$("shareBtn").addEventListener("click", async () => {
  const tx = transcript.text(); if (!tx) return;
  try { if (navigator.share && navigator.canShare?.({ text: tx })) await navigator.share({ title: $("docTitle").value || "Talky", text: tx }); else { await navigator.clipboard.writeText(tx); toast(t("copied")); } } catch {}
});
$("clearBtn").addEventListener("click", () => {
  const prevParas = transcript.paras;
  if (recording) { recording.cleared = true; }
  transcript.paras = recording ? [recording.para] : [];
  if (recording) { recording.para.words.length = 0; recording.para.rev++; }
  view.sync(); updateStats(); scheduleSave();
  toast(t("cleared"), "", () => { transcript.paras = prevParas; view.rebuild(); updateStats(); scheduleSave(); });
});
$("editBtn").addEventListener("click", () => {
  view.setEditing(!view.editing);
  $("editBtn").classList.toggle("active", view.editing);
  $("editHint").hidden = !view.editing;
  updateUI();
});
$("transcript").addEventListener("input", () => { if (view.editing) { updateStats(); scheduleSave(); } });
$("player").addEventListener("play", updatePlayButton);
$("player").addEventListener("pause", updatePlayButton);
$("player").addEventListener("timeupdate", () => {
  const a = $("player");
  $("apSeek").value = a.duration ? Math.round(a.currentTime / a.duration * 1000) : 0;
  $("apTime").textContent = fmtDur(a.currentTime) + (a.duration ? " / " + fmtDur(a.duration) : "");
});
$("apSeek").addEventListener("input", () => { const a = $("player"); if (a.duration) { a.currentTime = +$("apSeek").value / 1000 * a.duration; } });
const _sync = view.sync.bind(view);
view.sync = () => { _sync(); $("audioStrip").classList.toggle("hidden", !transcript.paras.some(p => p.audio && !p.edited)); };
const _rebuild = view.rebuild.bind(view);
view.rebuild = () => { _rebuild(); $("audioStrip").classList.toggle("hidden", !transcript.paras.some(p => p.audio && !p.edited)); };
function updatePlayButton() {
  const playing = !$("player").paused;
  $("playAllBtn").classList.toggle("playing", playing);
}
$("playAllBtn").addEventListener("click", () => {
  const a = $("player");
  if (!a.paused) { a.pause(); return; }
  const p = [...transcript.paras].reverse().find(p => p.audio);
  if (p) { const pi = transcript.paras.indexOf(p); if (a.src !== p.audio.src) a.src = p.audio.src; a.currentTime = 0; a.play().catch(() => {}); }
});

// ---------------------------------------------------------------- dialogs
/** The focus moves into a dialog when it opens and returns to the control that opened it when it closes;
 * inside an open dialog Tab stays within it. */
const modalOpener = new Map();
function openModal(id) {
  const m = $(id);
  if (!m.classList.contains("open")) modalOpener.set(id, document.activeElement);
  m.classList.add("open");
  const first = m.querySelector("button:not([disabled]):not([hidden]), select:not([disabled]), input:not([disabled]), [tabindex='0']");
  if (first) requestAnimationFrame(() => { if (m.classList.contains("open") && !m.contains(document.activeElement)) first.focus(); });
}
function closeModal(id) {
  const m = $(id);
  m.classList.remove("open");
  const back = modalOpener.get(id);
  modalOpener.delete(id);
  if (back && back.isConnected && typeof back.focus === "function" && back !== document.body) back.focus();
}
document.addEventListener("keydown", ev => {
  if (ev.key !== "Tab") return;
  const m = document.querySelector(".modal-backdrop.open");
  if (!m) return;
  const items = [...m.querySelectorAll("button:not([disabled]), select:not([disabled]), input:not([disabled]), [tabindex='0']")].filter(el => !el.hidden && el.offsetParent !== null);
  if (!items.length) return;
  const first = items[0], last = items[items.length - 1];
  if (!m.contains(document.activeElement)) { ev.preventDefault(); first.focus(); }
  else if (ev.shiftKey && document.activeElement === first) { ev.preventDefault(); last.focus(); }
  else if (!ev.shiftKey && document.activeElement === last) { ev.preventDefault(); first.focus(); }
});

// ---------------------------------------------------------------- UI state
/** A control that had the focus and is disabled for a moment (the record button while the model loads, the
 * tools while a recording runs) would lose the focus to the page; it gets it back as soon as it is enabled
 * again, so the keyboard can carry on where it was (Enter on "Stop recording", for example). */
let focusReturn = null;
const FOCUS_CONTROLS = new Set(["recordBtn", "pauseBtn", "comboBtn", "subLangSelect", "filebtn", "micSel", "editBtn", "copyBtn", "clearBtn"]);
function updateUI() {
  const busy = !!recording || fileBusy || starting;
  const active = document.activeElement;
  if (active && FOCUS_CONTROLS.has(active.id)) focusReturn = { el: active, t: performance.now() };
  $("recordBtn").disabled = !engine.ready || fileBusy || starting;
  $("recordBtn").classList.toggle("is-recording", !!recording);
  $("recordBtn").classList.toggle("is-loading", !engine.ready);
  $("recLoading").classList.toggle("hidden", engine.ready);
  $("recordBtnLabel").textContent = recordLabel();
  $("pauseBtn").disabled = !recording;
  $("pauseBtn").classList.toggle("is-paused", !!recording && recorder.paused);
  $("comboBtn").disabled = !engine.ready || busy;
  $("subLangSelect").disabled = !engine.ready || busy;
  $("filebtn").disabled = !engine.ready || busy;
  $("micSel").disabled = busy;
  $("updBtn").disabled = busy;  // an update reloads the page: not while something is running
  $("editBtn").disabled = !!recording || fileBusy || !transcript.text().trim();
  $("livePill").classList.toggle("live", !!recording);
  if (focusReturn && !focusReturn.el.disabled && focusReturn.el.isConnected && document.activeElement === document.body && performance.now() - focusReturn.t < 15000) focusReturn.el.focus();
}
// ---- waveform (real amplitude; rAF only while recording) ----
let waveRaf = 0;
const waveBars = new Float32Array(48);
function startWave() {
  cancelAnimationFrame(waveRaf);
  const c = $("wave"), ctx = c.getContext("2d");
  const dpr = Math.min(2, devicePixelRatio || 1);
  const resize = () => { const r = c.getBoundingClientRect(); c.width = Math.max(1, r.width * dpr); c.height = Math.max(1, r.height * dpr); };
  resize();
  // Cache computed color outside the 60fps loop to avoid forced style recalcs every frame
  const liveColor = getComputedStyle(document.documentElement).getPropertyValue("--live").trim() || "#ef4444";
  const step = () => {
    if (!recording) { ctx.clearRect(0, 0, c.width, c.height); waveRaf = 0; return; }
    const lv = recorder.level();
    waveBars.copyWithin(0, 1); waveBars[waveBars.length - 1] = lv;
    ctx.clearRect(0, 0, c.width, c.height);
    const w = c.width / waveBars.length, h = c.height;
    ctx.fillStyle = liveColor;
    // beginPath() once per frame prevents unbounded path accumulation (massive CPU leak!)
    ctx.beginPath();
    for (let i = 0; i < waveBars.length; i++) {
      const bh = Math.max(2 * dpr, waveBars[i] * h);
      ctx.roundRect(i * w + w * 0.2, (h - bh) / 2, w * 0.6, bh, w * 0.3);
    }
    ctx.fill();
    waveRaf = requestAnimationFrame(step);
  };
  waveRaf = requestAnimationFrame(step);
}
function stopWave() { cancelAnimationFrame(waveRaf); waveRaf = 0; drawIdleWave(); }
function drawIdleWave() {
  const c = $("wave"), ctx = c.getContext("2d"), dpr = Math.min(2, devicePixelRatio || 1);
  const r = c.getBoundingClientRect(); c.width = Math.max(1, r.width * dpr); c.height = Math.max(1, r.height * dpr);
  ctx.clearRect(0, 0, c.width, c.height);
  ctx.fillStyle = getComputedStyle(document.documentElement).getPropertyValue("--border-strong").trim() || "#cfd4e2";
  const n = 24, w = c.width / n, h = c.height;
  ctx.beginPath();
  for (let i = 0; i < n; i++) { const bh = (2 + 1.5 * Math.abs(Math.sin(i * 0.9))) * dpr; ctx.roundRect(i * w + w * 0.25, (h - bh) / 2, w * 0.5, bh, w * 0.25); }
  ctx.fill();
}

// ---- recorder events ----
recorder.addEventListener("statechange", () => updateUI());
recorder.addEventListener("lost", () => { toast(t("micLost"), "err"); if (recording) stopRecording(true); });
recorder.addEventListener("error", ev => { toast(ev.detail?.code === "stalled" ? t("micStalled") : t("micFail", ev.detail?.message || ""), "err"); if (recording) stopRecording(true); });
recorder.addEventListener("mute", ev => { if (!recording) return; if (ev.detail) { setPill("", t("micSysMuted")); } else setPill("", auto() ? t("listeningDetect", langName(recording.lang)) : t("listeningLang", langName(theLang()))); });

$("recordBtn").addEventListener("click", () => recording ? stopRecording() : startRecording());
$("pauseBtn").addEventListener("click", () => { if (recording) { recorder.togglePause(); updateUI(); if (!recorder.paused) setPill("", auto() ? t("listeningDetect", langName(recording.lang)) : t("listeningLang", langName(theLang()))); } });
$("audioInput").addEventListener("change", () => { const f = $("audioInput").files[0]; $("audioInput").value = ""; if (f) transcribeFile(f); });
$("filebtn").addEventListener("click", () => $("audioInput").click());
$("emptyState").addEventListener("click", () => $("audioInput").click());
$("emptyState").addEventListener("keydown", ev => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); $("audioInput").click(); } });
let dragDepth = 0;
document.addEventListener("dragover", ev => ev.preventDefault());
document.addEventListener("dragenter", ev => { ev.preventDefault(); if (++dragDepth === 1) document.body.classList.add("dragover"); });
document.addEventListener("dragleave", ev => { ev.preventDefault(); if (--dragDepth <= 0) { dragDepth = 0; document.body.classList.remove("dragover"); } });
document.addEventListener("drop", ev => { ev.preventDefault(); dragDepth = 0; document.body.classList.remove("dragover"); if (ev.dataTransfer.files[0]) transcribeFile(ev.dataTransfer.files[0]); });

// ---- microphone picker ----
async function refreshMicList() {
  const devs = await listMicrophones();
  const sel = $("micSel");
  sel.setAttribute("aria-label", t("micLabel"));
  if (!devs.length) { sel.hidden = true; return; }  // shown as soon as there is one input to choose (the owner asked for a visible source picker)
  const saved = $set("mic", "");
  sel.innerHTML = `<option value="">${esc(t("micDefault"))}</option>` + devs.map((d, i) => `<option value="${esc(d.deviceId)}">${esc(d.label || t("micN", nfi(i + 1)))}</option>`).join("");
  sel.hidden = false;
  if (saved && [...sel.options].some(o => o.value === saved)) sel.value = saved;
}
$("micSel").addEventListener("change", () => Settings.set("mic", $("micSel").value));

// ---- language picker ----
function renderComboLabel() {
  $("comboSelectedLabel").textContent = auto() ? t("autoModel") : packTitle(MODELS[+modelSel]);
  $("comboStatusDot").className = "lang-pill-dot " + comboDotClass();
  fillSubLang();
}
function comboDotClass() {
  const f = auto() ? MODELS[MODEL_OF[lastLang()]]?.file : MODELS[+modelSel]?.file;
  const s = stateOf(f);
  return s === "verified" || s === "ready" || s === "loading" ? "saved" : s === "downloading" ? "busy" : (s === "failed" ? "err" : "");
}
function fillSubLang() {
  const sel = $("subLangSelect");
  if (auto() || MODELS[+modelSel]?.langs.length <= 1) { sel.hidden = true; sel.innerHTML = ""; return; }
  const M = MODELS[+modelSel], keep = sel.value;
  sel.innerHTML = M.langs.map(l => `<option value="${l}">${esc(langName(l))}</option>`).join("");
  const ui = (navigator.language || "en").slice(0, 2);
  const v = M.langs.find(l => l === ui) || M.langs[0];
  sel.value = M.langs.includes(keep) ? keep : v;
  sel.hidden = false;
}
$("subLangSelect").addEventListener("change", () => { const tv = $("subLangSelect").value; if (tv.includes("-")) try { localStorage.setItem("tinyasr.variant." + base(tv), tv); } catch {} });
function dlBtnFor(file) {
  const s = stateOf(file);
  if (s === "downloading") { const st = store.get(file); return `<button class="combo-dl-btn" disabled>${nfi(st.total ? Math.round(st.got / st.total * 100) : 0)}${pct()}</button>`; }
  if (s === "verified" || s === "ready" || s === "loading") return `<button class="combo-dl-btn saved" disabled>✓ ${esc(t("saved"))}</button>`;
  if (s === "interrupted") return `<button class="combo-dl-btn" data-dl="${esc(file)}">${esc(t("cont"))}</button>`;
  return `<button class="combo-dl-btn" data-dl="${esc(file)}">${esc(t("retry"))}</button>`;
}
function renderComboList() {
  const q = $("langSearch").value.trim().toLowerCase(), list = $("comboList");
  const autoItem = `<div class="combo-item${modelSel === "auto" ? " selected" : ""}" data-v="auto">
    <div class="combo-item-info"><span class="combo-item-name">${esc(t("autoModel"))}</span>
    <span class="combo-item-sub">${esc(isRTL() ? "زبان گفتار به‌طور خودکار تشخیص داده می‌شود (tinylid)" : "the spoken language is detected automatically (tinylid)")}</span></div></div>`;
  let html = (!q || t("autoModel").toLowerCase().includes(q) || "auto".includes(q)) ? autoItem : "";
  for (const [i, M] of MODELS.entries()) {
    const subs = M.langs.slice(0, 6).map(langName).join(" · ") + (M.langs.length > 6 ? " …" : "");
    if (q && !(packTitle(M) + " " + M.en + " " + M.langs.map(langName).join(" ") + " " + M.file).toLowerCase().includes(q)) continue;
    const st = stateOf(M.file);
    const dl = st === "not_downloaded" || st === "failed" || st === "interrupted" ? `<button class="combo-dl-btn" data-dl="${esc(M.file)}">${esc(st === "not_downloaded" ? t("download") : t("retry"))}</button>` : "";
    html += `<div class="combo-item${String(i) === modelSel ? " selected" : ""}" data-v="${i}">
    <div class="combo-item-info"><span class="combo-item-name">${esc(packTitle(M))}</span>
    <span class="combo-item-sub"><bdi dir="ltr">~${M.mb.toFixed(1)} MB</bdi> • ${esc(subs)}</span></div>${dl}</div>`;
  }
  list.innerHTML = html;
}
$("comboBtn").addEventListener("click", ev => { ev.stopPropagation(); const open = $("comboPopover").classList.toggle("open"); $("comboBtn").setAttribute("aria-expanded", String(open)); if (open) { renderComboList(); $("langSearch").focus(); $("langSearch").select(); } });
$("langSearch").addEventListener("input", renderComboList);
$("langSearch").addEventListener("keydown", ev => {
  const items = [...$("comboList").querySelectorAll(".combo-item")];
  const at = items.findIndex(x => x.classList.contains("active"));
  if (ev.key === "ArrowDown" || ev.key === "ArrowUp") { ev.preventDefault(); const n2 = ev.key === "ArrowDown" ? Math.min(items.length - 1, at + 1) : Math.max(0, at - 1); items.forEach(x => x.classList.remove("active")); items[n2]?.classList.add("active"); items[n2]?.scrollIntoView({ block: "nearest" }); }
  else if (ev.key === "Enter") { ev.preventDefault(); (items[at >= 0 ? at : 0])?.click(); }
  else if (ev.key === "Escape") $("comboPopover").classList.remove("open");
});
$("comboList").addEventListener("click", ev => {
  const dl = ev.target.closest("[data-dl]");
  if (dl) { ev.stopPropagation(); queuePreload(dl.dataset.dl); return; }
  const it = ev.target.closest(".combo-item"); if (!it) return;
  modelSel = it.dataset.v;
  Settings.set("modelSel", modelSel);
  renderComboLabel();
  $("comboPopover").classList.remove("open");
  $("comboBtn").setAttribute("aria-expanded", "false");
});
async function queuePreload(file) {
  const M = MODELS.find(m => m.file === file); if (!M) return;
  if (stateOf(file) === "downloading") return;
  try { await store.getBytes(file); toast(t("dlDone", packTitle(M))); }
  catch (e) {
    if (e.message === "sha256-mismatch") promptShaMismatch(e, file, () => queuePreload(file));
    else if (e.message !== "interrupted") toast(t("errModel", e.message || "?"), "err");
  }
  syncModelUI();
}
async function promptShaMismatch(err, file, retry) {
  const useIt = window.confirm(t("shaMismatch") + `\n\n${file}\nsha256 ${err.digest.slice(0, 16)}… ≠ ${err.known.slice(0, 16)}…`);
  if (useIt) { await store.acceptUnverified(file, err); retry(); }
}
// ---- global download bar ----
let dlT0 = 0;
function dlBarShow(name, got, total) {
  const bar = $("dlBar");
  if (!name) { bar.classList.remove("show"); return; }
  bar.classList.add("show");
  $("dlBarFill").style.width = (total ? Math.min(100, got / total * 100) : 5) + "%";
  const spd = performance.now() - dlT0 > 800 ? (got / 1e6 / ((performance.now() - dlT0) / 1000)).toFixed(1) : "";
  const M = MODELS.find(m => m.file === name);
  const st = { name, got, total };
  $("dlBarText").textContent = `${M ? packTitle(M) : name} — ${t("dlMB", nf(got / 1e6), nf(total / 1e6), spd)}` + (spd && total > got ? ` • ${t("dlLeft", Math.ceil((total - got) / (parseFloat(spd) * 1e6)))}` : "");
}
store.hooks.onProgress = (name, got, total) => { if (!dlBarShow.on) { dlT0 = performance.now(); dlBarShow.on = true; } dlBarShow(name, got, total); };
$("dlCancel").addEventListener("click", () => store.cancel());
function syncModelUI() { renderComboLabel(); if ($("comboPopover").classList.contains("open")) renderComboList(); if ($("modelsModal").classList.contains("open")) renderManager(); }
setInterval(() => { if ($("modelsModal").classList.contains("open") && MODELS.some(m => store.get(m.file).state === "downloading")) renderManager(); }, 700);

// ---------------------------------------------------------------- model manager
const stateKey = s => ({ not_downloaded: "stNotDownloaded", downloading: "stDownloading", interrupted: "stInterrupted", failed: "stFailed", verified: "stVerified", loading: "stLoading", ready: "stReady", corrupted: "stCorrupted" }[s] || "stNotDownloaded");
const badgeFor = s => `<span class="badge-state${["downloading", "failed", "corrupted", "interrupted", "ready"].includes(s) ? " " + s : ""}">${esc(t(stateKey(s)))}</span>`;
async function renderManager() {
  const u = await store.usage();
  $("storageText").innerHTML = `<bdi dir="ltr">${nf(u.total / 1e6)} MB</bdi> — ${esc(t("storageTotal", ""))} <bdi dir="ltr">${nfi(Math.round(u.quota / 1e6))} MB</bdi>`;
  $("storageFill").style.width = Math.min(100, Math.max(1.5, u.quota ? u.total / u.quota * 100 : 1.5)) + "%";
  $("storagePersist").textContent = u.persistent ? t("storagePersistent") : t("storageVolatile");
  $("modelGrid").innerHTML = MODELS.map(M => {
    const s = stateOf(M.file), st = store.get(M.file);
    const act = s === "verified" || s === "loading" || s === "ready"
      ? `<button class="t-btn" data-mrm="${esc(M.file)}">${esc(t("remove"))}</button>`
      : s === "downloading"
        ? `<div class="mtrack"><div class="fill" style="width:${st.total ? Math.min(100, st.got / st.total * 100) : 3}%"></div></div><span class="mprog" dir="ltr">${esc(dlStatus(st))}</span><button class="t-btn" data-mpause="${esc(M.file)}">${esc(t("pauseDl"))}</button>`
        : `<button class="t-btn" data-mdl="${esc(M.file)}">${esc(s === "not_downloaded" ? t("download") : s === "interrupted" ? t("cont") : t("retry"))}</button>`
          + (s === "interrupted" ? `<button class="t-btn" data-mrst="${esc(M.file)}">${esc(t("restartDl"))}</button>` : "");
    return `<div class="model-card" data-f="${esc(M.file)}"><div><div class="model-card-head"><span class="model-name">${esc(packTitle(M))}</span><span class="model-size"><bdi dir="ltr">~${M.mb.toFixed(1)} MB</bdi></span></div>
      <div class="model-langs">${esc(M.langs.slice(0, 8).map(langName).join(" · "))}${M.langs.length > 8 ? " …" : ""}</div></div>
      <div class="model-actions">${badgeFor(s)}${act}</div></div>`;
  }).join("");
}
// download status text: megabytes, speed and, from the speed, the time left
function dlStatus(st) {
  const spd = dlSpeed(st.name, st.got);
  const left = spd > 0 && st.total > st.got ? Math.ceil((st.total - st.got) / spd) : null;
  return t("dlMB", nf(st.got / 1e6), nf(st.total / 1e6), spd ? (spd / 1e6).toFixed(1) : "") + (left != null ? " • " + t("dlLeft", left) : "");
}
const dlSpeeds = new Map(), dlSpeedLast = new Map();  // per file: the last progress point, and the speed measured over the last interval
function dlSpeed(name, got) {
  const now = performance.now(), prev = dlSpeeds.get(name);
  if (!prev || now - prev[0] >= 400) {
    if (prev) dlSpeedLast.set(name, Math.max(0, (got - prev[1]) / ((now - prev[0]) / 1000)));
    dlSpeeds.set(name, [now, got]);
  }
  return dlSpeedLast.get(name) || 0;
}
$("modelGrid").addEventListener("click", ev => {
  const get = ev.target.closest("[data-mdl]"); if (get) { queuePreload(get.dataset.mdl); return; }
  const pause = ev.target.closest("[data-mpause]"); if (pause) { store.cancel(pause.dataset.mpause); return; }  // keeps the partial file: Resume continues it
  const rst = ev.target.closest("[data-mrst]"); if (rst) { store.remove(rst.dataset.mrst).then(() => queuePreload(rst.dataset.mrst)); return; }
  const rm = ev.target.closest("[data-mrm]"); if (!rm) return;
  const file = rm.dataset.mrm;
  (async () => {
    if (stateOf(file) === "ready" && (recording || fileBusy)) return toast(t("stopFirst"), "err");
    await store.remove(file);
    syncModelUI(); toast(t("removedModel", file));
  })();
});
$("purgeBtn").addEventListener("click", async () => {
  if (recording || fileBusy) return toast(t("stopFirst"), "err");
  await store.purge(); engine.unloadAll(); syncModelUI(); toast(t("toastPurged"));
});
$("unloadAllBtn").addEventListener("click", () => { if (recording || fileBusy) return toast(t("stopFirst"), "err"); engine.unloadAll(); syncModelUI(); toast(t("toastUnloaded")); });
$("baseMode").addEventListener("change", () => { $("baseRow").hidden = $("baseMode").value !== "custom"; });
$("baseSave").addEventListener("click", () => { let u = $("baseUrl").value.trim(); if (u && !u.endsWith("/")) u += "/"; store.setBase(u); $("baseUrl").value = u; toast(t("toastBaseSaved")); });
$("autoUnload").checked = $set("autoUnload", true);
$("autoUnload").addEventListener("change", () => Settings.set("autoUnload", $("autoUnload").checked));
$("finalPassChk").checked = $set("finalPass", false);
$("finalPassChk").addEventListener("change", () => Settings.set("finalPass", $("finalPassChk").checked));
$("keepAudioChk").checked = $set("keepAudio", true);
$("keepAudioChk").addEventListener("change", () => Settings.set("keepAudio", $("keepAudioChk").checked));
const importPicker = document.createElement("input");
importPicker.type = "file"; importPicker.accept = ".tzf,.gz,.tzf.gz"; importPicker.hidden = true;
document.body.append(importPicker);
importPicker.addEventListener("change", async () => {
  const f = importPicker.files[0]; importPicker.value = ""; if (!f) return;
  try { const name = await store.importFile(f); toast(t("importOk", name)); syncModelUI(); } catch { toast(t("importBad"), "err"); }
});
$("importModelBtn").addEventListener("click", () => importPicker.click());

// ---------------------------------------------------------------- library
const _dtfCache = Object.create(null);
const fmtDate = ts => {
  try {
    const loc = getUI() === "fa" ? "fa-IR" : getUI() === "ru" ? "ru-RU" : "en-GB";
    let f = _dtfCache[loc];
    if (!f) { f = new Intl.DateTimeFormat(loc, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }); _dtfCache[loc] = f; }
    return f.format(new Date(ts));
  } catch { return ""; }
};
const fmtDur = sec => { sec = Math.max(0, Math.round(sec || 0)); const h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), s = sec % 60; return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(s).padStart(2, "0"); };
function renderLibrary() {
  const q = $("libSearch").value.trim().toLowerCase(), list = $("libList");
  $("libCount").textContent = String(notes.list.length);
  const filtered = notes.list.filter(n => (n.title || "").toLowerCase().includes(q) || (n.text || "").toLowerCase().includes(q));
  if (!filtered.length) { list.innerHTML = `<div class="lib-empty">${esc(t("libEmpty"))}</div>`; return; }
  const frag = document.createDocumentFragment();
  for (const n of filtered) {
    const el = document.createElement("div");
    el.className = `lib-item${n.id === notes.activeId ? " active" : ""}`;
    el.dataset.id = n.id;
    el.tabIndex = 0; el.setAttribute("role", "button");  // reachable and openable from the keyboard
    if (n.id === notes.activeId) el.setAttribute("aria-current", "true");
    const wc = n.text?.trim() ? n.text.trim().split(/\s+/).length : 0;
    el.innerHTML = `<div class="lib-item-top"><span class="lib-item-title">${esc(n.title || t("untitled"))}</span>
      <div class="lib-item-actions"><button class="lib-mini-btn danger" data-del="${n.id}" type="button" aria-label="${esc(t("remove"))}"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6"/></svg></button></div></div>
      <div class="lib-item-preview">${esc((n.text || "").slice(0, 140)) || esc(t("emptyTitle"))}</div>
      <div class="lib-item-meta"><span>${esc(fmtDate(n.date))}</span>${n.durSec ? `<span>• ${fmtDur(n.durSec)}</span>` : ""}${wc ? `<span>• ${nfi(wc)}</span>` : ""}${n.hasAudio ? `<span>• ♪</span>` : ""}</div>`;
    frag.appendChild(el);
  }
  list.replaceChildren(frag);
}
// keyboard: from the search box into the list, through the items, Enter or Space opens, Home/End jump
function focusLibItem(i) {
  const items = [...document.querySelectorAll("#libList .lib-item")];
  (items[Math.max(0, Math.min(items.length - 1, i))] || $("libSearch")).focus();
}
$("libSearch").addEventListener("keydown", ev => {
  const items = document.querySelectorAll("#libList .lib-item");
  if (ev.key === "ArrowDown") { ev.preventDefault(); focusLibItem(items.length ? 0 : 0); }
  else if (ev.key === "Enter") { ev.preventDefault(); const it = document.querySelector("#libList .lib-item.active") || document.querySelector("#libList .lib-item"); if (it) it.click(); }
});
$("libList").addEventListener("keydown", ev => {
  const items = [...document.querySelectorAll("#libList .lib-item")];
  const i = items.indexOf(document.activeElement);
  if (i < 0) return;
  if (ev.key === "ArrowDown") { ev.preventDefault(); focusLibItem(i + 1); }
  else if (ev.key === "ArrowUp") { ev.preventDefault(); focusLibItem(i - 1); }
  else if (ev.key === "Home") { ev.preventDefault(); focusLibItem(0); }
  else if (ev.key === "End") { ev.preventDefault(); focusLibItem(items.length - 1); }
  else if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); items[i].click(); }
  else if (ev.key === "Backspace" || ev.key === "Escape") { ev.preventDefault(); $("libSearch").focus(); }
});
$("libList").addEventListener("click", async ev => {
  const del = ev.target.closest("[data-del]");
  if (del) { ev.stopPropagation(); deleteNote(del.dataset.del); return; }
  const item = ev.target.closest(".lib-item"); if (!item) return;
  if (recording || fileBusy) return toast(t("stopFirst"), "err");
  await loadNote(item.dataset.id);
});
$("newNoteBtn").addEventListener("click", () => { if (recording || fileBusy) return toast(t("stopFirst"), "err"); createNewNote(); });
let _libSearchT = 0; $("libSearch").addEventListener("input", () => { clearTimeout(_libSearchT); _libSearchT = setTimeout(renderLibrary, 120); });
function createNewNote() {
  if (view.editing) view.setEditing(false);
  saveNow();  // the current note keeps its latest text
  player.stop();
  const n = notes.create();
  transcript.paras = [];
  view.rebuild(); updateStats();
  loadNoteIntoEditor(n);
  renderLibrary();
}
function loadNoteIntoEditor(n) {
  if (!n) return;
  $("docTitle").value = n.title || "";
  $("docDate").textContent = fmtDate(n.date);
  $("docLangBadge").textContent = n.lang ? langName(n.lang) : "";
  $("docLangBadge").hidden = !n.lang;
}
// ---- backup and restore: the notes as one JSON file (text, titles, dates; recordings stay on the device) ----
function exportNotes() {
  saveNow();
  const data = { app: "talky", format: 3, exported: new Date().toISOString(), notes: notes.list };
  const blob = new Blob([JSON.stringify(data, null, 1)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = "talky-notes-" + new Date().toISOString().slice(0, 10) + ".json";
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  toast(t("exported", nfi(notes.list.length)));
}
async function importNotes(file) {
  let data;
  try { data = JSON.parse(await file.text()); } catch { return toast(t("importNotesBad"), "err"); }
  const list = Array.isArray(data) ? data : data?.notes;
  if (!Array.isArray(list)) return toast(t("importNotesBad"), "err");
  let added = 0;
  for (const n of list) {
    if (!n || typeof n !== "object" || typeof n.id !== "string" || notes.list.some(x => x.id === n.id)) continue;
    notes.list.push(Notes.normalize(n)); added++;
  }
  notes.list.sort((a, b) => (b.date || "").localeCompare(a.date || ""));
  notes.save(); renderLibrary();
  toast(t("imported", nfi(added)));
}
$("exportNotesBtn").addEventListener("click", exportNotes);
$("importNotesBtn").addEventListener("click", () => $("notesInput").click());
$("notesInput").addEventListener("change", () => { const f = $("notesInput").files[0]; $("notesInput").value = ""; if (f) importNotes(f); });
let _docTitleT = 0; $("docTitle").addEventListener("input", () => { const n = notes.active; if (!n) return; n.title = $("docTitle").value.trim(); clearTimeout(_docTitleT); _docTitleT = setTimeout(() => { notes.save(); renderLibrary(); }, 250); });
async function loadNote(id) {
  const n = notes.list.find(x => x.id === id); if (!n) return;
  saveNow();  // the note being left is written before its live transcript is replaced
  if (view.editing) view.setEditing(false);
  notes.activeId = id;
  player.stop();
  transcript.paras = Notes.toModel(n);
  for (const [i, p] of transcript.paras.entries()) {
    const key = id + ":" + i;
    let url = audioUrls.get(key);
    if (!url) { const blob = await AudioStore.get(key); if (blob) { url = URL.createObjectURL(blob); audioUrls.set(key, url); } }
    if (url) p.audio = { src: url, durSec: p.durSec, key };
  }
  view.rebuild(); updateStats(); loadNoteIntoEditor(n); renderLibrary();
}
function deleteNote(id) {
  const idx = notes.list.findIndex(n => n.id === id); if (idx < 0) return;
  if (notes.activeId !== id) saveNow();  // another note is deleted: the active one keeps its latest text
  const [n] = notes.list.splice(idx, 1); notes.save();
  for (const [k, u] of audioUrls) if (k.startsWith(id + ":")) { URL.revokeObjectURL(u); audioUrls.delete(k); }
  const active = notes.activeId === id;
  notes.activeId = active ? (notes.list[0]?.id || null) : notes.activeId;
  if (active) {
    if (notes.active) loadNote(notes.activeId);  // the next note (text and audio) goes into the editor
    else { transcript.paras = []; view.rebuild(); updateStats(); loadNoteIntoEditor(null); }
  }
  renderLibrary();
  // the recording is deleted only once the undo time is over, so Undo brings the note back complete
  toast(t("deleted"), "", () => { notes.restore(n, idx); if (active) loadNote(id); else renderLibrary(); },
    () => { for (let i = 0; i < (n.paras?.length || 1); i++) AudioStore.delete(id + ":" + i); });
}
window.addEventListener("pagehide", () => { saveNow(); if (recording) stopRecording(true); });
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") saveNow(); });
function updateNet() { $("netDot").classList.toggle("off", !navigator.onLine); $("netDot").title = navigator.onLine ? t("online") : t("offline"); }
window.addEventListener("online", updateNet);
window.addEventListener("offline", updateNet);

// ---------------------------------------------------------------- settings, onboarding, theme, shortcuts, i18n
function applyI18n() {
  const d = I18N[getUI()];
  document.documentElement.lang = getUI();
  document.documentElement.dir = isRTL() ? "rtl" : "ltr";
  document.querySelectorAll("[data-i18n]").forEach(n => { const v = d[n.dataset.i18n]; if (typeof v === "string") n.textContent = v; });
  document.querySelectorAll("[data-tip-key]").forEach(n => { if (d[n.dataset.tipKey]) { n.setAttribute("aria-label", d[n.dataset.tipKey]); n.title = d[n.dataset.tipKey]; } });
  $("langBtn").textContent = shortName(nextUI());
  if ($("obModal") && $("obModal").classList.contains("open")) obTexts();
  $("langSearch").placeholder = t("searchLang"); $("langSearch").setAttribute("aria-label", t("searchLang"));
  $("libSearch").placeholder = t("searchLib"); $("libSearch").setAttribute("aria-label", t("searchLib"));
  $("q").placeholder = t("searchText"); $("q").setAttribute("aria-label", t("searchText"));
  $("docTitle").placeholder = t("docTitlePh"); $("docTitle").setAttribute("aria-label", t("docTitlePh"));
  $("transcript").setAttribute("data-placeholder", t("prosePh"));
  $("fontSel").innerHTML = `<option value="">وزیرمتن / Vazirmatn</option><option value="estedad">استعداد / Estedad</option><option value="shabnam">شبنم / Shabnam</option><option value="system">${isRTL() ? "فونت سیستم" : "System font"}</option>`;
  $("fontSel").value = $set("font", "");
  $("baseMode").options[0].textContent = t("baseAuto");
  $("baseMode").options[1].textContent = t("baseCustom");
  $("recordBtnLabel").textContent = recordLabel();
  document.title = isRTL() ? "تاکی Talky — گفتار به نوشتار خصوصی" : "Talky — Private Speech to Text";
  renderShortcuts(); renderComboLabel(); renderLibrary(); updateStats(); syncModelUI(); updateUI();
  if (notes.active) loadNoteIntoEditor(notes.active);
}
$("langBtn").addEventListener("click", () => { setUI(nextUI()); applyI18n(); });
function applyTheme() {
  const pref = $set("theme", "auto");
  const dark = pref === "dark" || (pref === "auto" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  $("themeBtn").classList.toggle("is-dark", dark);
}
$("themeBtn").addEventListener("click", () => { const dark = document.documentElement.dataset.theme === "dark"; Settings.set("theme", dark ? "light" : "dark"); applyTheme(); });
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", applyTheme);
const FONT_FILES = { estedad: "fonts/Estedad-var.woff2", shabnam: "fonts/Shabnam-Regular.woff2" };
function ensureFontFace(f) {
  if (!f || f === "system" || document.getElementById("ff-" + f)) return;
  const st = document.createElement("style"); st.id = "ff-" + f;
  st.textContent = f === "shabnam"
    ? '@font-face{font-family:"Shabnam";src:url("fonts/Shabnam-Regular.woff2") format("woff2");font-weight:400;font-display:swap}@font-face{font-family:"Shabnam";src:url("fonts/Shabnam-Bold.woff2") format("woff2");font-weight:700;font-display:swap}'
    : `@font-face{font-family:"Estedad";src:url("${FONT_FILES[f]}") format("woff2");font-weight:100 900;font-display:swap}`;
  document.head.append(st);
}
function applyFont() {
  const f = $set("font", "");
  if (f) document.documentElement.dataset.font = f; else delete document.documentElement.dataset.font;
  ensureFontFace(f);
  $("fontSel").value = f;
}
$("fontSel").addEventListener("change", () => { Settings.set("font", $("fontSel").value); applyFont(); });
function fsStep(dd) {
  const cur = parseFloat(getComputedStyle($("transcript")).fontSize) || 17;
  const v = Math.min(28, Math.max(13, cur + dd));
  document.documentElement.style.setProperty("--doc-font-size", v + "px");
  Settings.set("fs", v);
}
$("fontDownBtn").addEventListener("click", () => fsStep(-1));
$("fontUpBtn").addEventListener("click", () => fsStep(1));
$("focusBtn").addEventListener("click", () => { document.body.classList.toggle("focus-mode"); $("focusBtn").classList.toggle("active"); });
// wide screens: the library is a column the button folds away; narrow ones: a slide-in panel the button opens
$("libraryToggleBtn").addEventListener("click", () => {
  const ws = $("workspace"), narrow = matchMedia("(max-width: 860px)").matches;
  const closed = narrow ? !ws.classList.toggle("library-open") : ws.classList.toggle("library-closed");
  $("libraryToggleBtn").classList.toggle("active", !closed);
});
// the slide-in library covers the button that opened it: a tap anywhere else, or Escape, closes it
document.addEventListener("click", ev => {
  const ws = $("workspace");
  if (!ws.classList.contains("library-open") || ev.target.closest(".library") || ev.target.closest("#libraryToggleBtn")) return;
  ws.classList.remove("library-open"); $("libraryToggleBtn").classList.remove("active");
});
$("modelsBtn").addEventListener("click", () => { renderManager(); openModal("modelsModal"); });
$("openModelsMenu").addEventListener("click", () => { $("moreMenu").classList.remove("open"); renderManager(); openModal("modelsModal"); });
$("openSettingsMenu").addEventListener("click", () => { $("moreMenu").classList.remove("open"); openSettings(); });
$("settingsBtn").addEventListener("click", () => openSettings());
$("helpBtn").addEventListener("click", () => openModal("helpModal"));
$("openHelpMenu").addEventListener("click", () => { $("moreMenu").classList.remove("open"); openModal("helpModal"); });
document.querySelectorAll("[data-close]").forEach(b => b.addEventListener("click", () => closeModal(b.dataset.close)));
document.querySelectorAll(".modal-backdrop").forEach(bd => bd.addEventListener("click", e => { if (e.target === bd && bd.id !== "obModal") closeModal(bd.id); }));
$("moreBtn").addEventListener("click", e => { e.stopPropagation(); $("moreMenu").classList.toggle("open"); });
$("expBtn").addEventListener("click", e => { e.stopPropagation(); $("expMenu").classList.toggle("open"); });
document.addEventListener("click", e => {
  if (!e.target.closest("#comboWrap")) { $("comboPopover").classList.remove("open"); $("comboBtn").setAttribute("aria-expanded", "false"); }
  if (!e.target.closest(".menu-wrap")) { $("expMenu").classList.remove("open"); $("moreMenu").classList.remove("open"); }
});
// search in the transcript: count + Enter to jump
$("q").addEventListener("input", () => { const q = $("q").value.trim().toLowerCase(), txt = transcript.text().toLowerCase(); $("qCnt").textContent = q ? t("matches", nfi(txt.split(q).length - 1)) : ""; });
$("q").addEventListener("keydown", ev => {
  if (ev.key !== "Enter") return;
  const q = $("q").value.trim().toLowerCase(); if (!q) return;
  if (view.editing) { const r = document.createRange(); const sel = getSelection(); const node = $("transcript").firstChild; if (!node) return; const idx = node.textContent.toLowerCase().indexOf(q, ($("transcript")._from || 0)); const at = idx >= 0 ? idx : node.textContent.toLowerCase().indexOf(q); if (at < 0) return; $("transcript")._from = at + q.length; r.setStart(node, at); r.setEnd(node, at + q.length); sel.removeAllRanges(); sel.addRange(r); return; }
  const pe = view.paraEls; let from = $("transcript")._from || 0;
  for (const [pi, p] of transcript.paras.entries()) {
    if (p.edited) continue;
    for (const w of p.words) { const s = pe[pi]?.wordEls.get(w); if (!s) continue; if (w.text.toLowerCase().includes(q) && from <= 0) { s.scrollIntoView({ block: "center" }); s.classList.add("hit"); setTimeout(() => s.classList.remove("hit"), 1200); $("transcript")._from = -1; return; } from--; }
  }
  $("transcript")._from = 0;
});
// ---- shortcuts (configurable) ----
const DEFAULT_KEYS = { record: "r", pause: "p", search: "/" };
const keyLabel = k => ({ "/": "/", " ": "Space" }[k] || k.toUpperCase());
function renderShortcuts() {
  const k = { ...DEFAULT_KEYS, ...$set("keys", {}) };
  $("shortcuts").innerHTML = [[t("kRecord"), keyLabel(k.record)], [t("kPause"), keyLabel(k.pause)], [t("kSearch"), keyLabel(k.search)], [t("kTheme"), "T"], [t("kLang"), "L"], [t("kEsc"), "Esc"]]
    .map(([a, b]) => `<div class="shcut"><span>${esc(a)}</span><span class="k"><kbd>${esc(b)}</kbd></span></div>`).join("");
  for (const id of ["keyRecord", "keyPause", "keySearch"]) { const el = $(id); if (el) el.textContent = keyLabel(k[id.slice(3).toLowerCase()]); }
}
function captureKey(id, name) {
  const el = $(id);
  el.textContent = t("pressKey");
  const onKey = ev => {
    ev.preventDefault(); ev.stopPropagation();
    const k = ev.key.length === 1 ? ev.key.toLowerCase() : "";
    const keys = { ...DEFAULT_KEYS, ...$set("keys", {}) };
    if (k && !"abcdefghijklmnopqrstuvwxyz/".includes(k)) { el.textContent = keyLabel(keys[name]); document.removeEventListener("keydown", onKey, true); return; }
    if (k) keys[name] = k; else delete keys[name];
    Settings.set("keys", keys);
    document.removeEventListener("keydown", onKey, true);
    renderShortcuts();
  };
  document.addEventListener("keydown", onKey, true);
}
$("keyRecord").addEventListener("click", () => captureKey("keyRecord", "record"));
$("keyPause").addEventListener("click", () => captureKey("keyPause", "pause"));
$("keySearch").addEventListener("click", () => captureKey("keySearch", "search"));
document.addEventListener("keydown", ev => {
  if (ev.metaKey || ev.ctrlKey || ev.altKey) return;
  const keys = { ...DEFAULT_KEYS, ...$set("keys", {}) };
  const k = ev.key.toLowerCase();
  if (ev.target.matches?.("input, select, textarea") || ev.target.isContentEditable) {
    if (ev.key === "Escape") { if (view.editing) $("editBtn").click(); else ev.target.blur(); }
    if (ev.target === $("q") && ev.key === "Escape") $("q").blur();
    return;
  }
  if (k === keys.search) { ev.preventDefault(); $("q").focus(); $("q").select(); return; }
  if (k === keys.pause) { if (recording) $("pauseBtn").click(); return; }
  if (k === keys.record) { if (!$("recordBtn").disabled) { ev.preventDefault(); $("recordBtn").click(); } return; }
  if (k === "t") $("themeBtn").click();
  else if (k === "l") $("langBtn").click();
  else if (ev.key === "Escape") {
    const open = document.querySelector(".modal-backdrop.open");
    if (open) closeModal(open.id);
    else if ($("comboPopover").classList.contains("open")) $("comboPopover").classList.remove("open");
    else if ($("expMenu").classList.contains("open") || $("moreMenu").classList.contains("open")) { $("expMenu").classList.remove("open"); $("moreMenu").classList.remove("open"); }
    else if (document.body.classList.contains("focus-mode")) { document.body.classList.remove("focus-mode"); $("focusBtn").classList.remove("active"); }
    else if ($("workspace").classList.contains("library-open")) { $("workspace").classList.remove("library-open"); $("libraryToggleBtn").classList.remove("active"); }
  }
});
// ---- settings modal ----
function openSettings() {
  openModal("settingsModal");
  renderShortcuts();
}
// ---- onboarding (first run): the wizard — language and theme, the model and a microphone test, a first
// recording, done (the supplied design; css/wizard.css) ----
const OB_PACKS = { fa: "fa.tzf", en: "en-ru-uk.tzf", ru: "en-ru-uk.tzf" };  // the pack of the chosen language
function obModel() { return MODELS.find(m => m.file === $("obModelSel").value) || MODELS.find(m => m.file === OB_PACKS[getUI()]) || MODELS[0]; }
function obModelReady() { return store.get(obModel().file).state === "verified"; }
let obStep = 1, obMicTesting = false, obMicPeak = 0, obMicRec = null, obTryOn = false, obTryStarted = 0, obTryTimer = 0;
function obPage(n) {
  obStep = n;
  for (const i of [1, 2, 3, 4]) $(`obPage${i}`).classList.toggle("active", i === n);
  document.querySelectorAll("#obDots .dot-pill").forEach((d, i) => d.classList.toggle("active", i < n));
  // page 1 has "Skip" in the footer's left slot, the other pages "Back"
  $("obSkip").classList.toggle("hidden", n !== 1); $("obBack").classList.toggle("hidden", n === 1);
  if (n === 2) fillObModels();
  renderObStatus();
}
function renderObFooter() {
  $("obStart").textContent = obStep === 4 ? t("obStart") : obStep === 2 && !obModelReady() ? t("wzOpenModels") : t("wzNext");
}
let obModelChosen = false;  // the user picked a pack in the wizard: later language changes do not replace it
function fillObModels() {
  const cur = obModelChosen ? $("obModelSel").value : OB_PACKS[getUI()];
  const wanted = [OB_PACKS.fa, OB_PACKS.en, "ar.tzf", "fr-de.tzf", "tr-az.tzf", "zh.tzf", "es.tzf"].filter((f, i, a) => MODELS.some(m => m.file === f) && a.indexOf(f) === i);
  if (!wanted.includes(cur)) wanted.unshift(cur);
  $("obModelSel").innerHTML = wanted.map(f => { const M = MODELS.find(m => m.file === f); return `<option value="${f}">${esc(packTitle(M))} · ${M.mb.toFixed(0)} MB</option>`; }).join("");
  $("obModelSel").value = wanted.includes(cur) ? cur : wanted[0];
}
function obRefresh() {
  const M = obModel(), st = store.get(M.file);
  $("obModelName").textContent = packTitle(M);
  $("obModelSize").textContent = `~${M.mb.toFixed(0)} MB`;
  const installing = st.state === "downloading" || st.state === "loading";
  $("obInstall").disabled = installing || st.state === "verified";
  $("obInstall").textContent = t(st.state === "verified" ? "obInstalled" : installing ? "obInstalling" : "obInstall");
  $("obProgress").classList.toggle("hidden", st.state !== "downloading");
  $("obLoading").classList.toggle("hidden", st.state !== "downloading" && st.state !== "loading");
  const pctDone = st.total ? Math.min(100, st.got / st.total * 100) : st.state === "verified" ? 100 : 0;
  $("obProgressFill").style.width = pctDone + "%";
  $("obProgress").setAttribute("aria-valuenow", String(Math.round(pctDone)));
  $("obProgressText").textContent = st.state === "downloading" ? t("dlMB", nf(st.got / 1e6), nf(st.total / 1e6), "") : st.state === "loading" ? t("obInstalling") : "";
  renderObStatus();
}
function renderObStatus() {
  const status = $("obStatus");
  const off = obStep === 2 ? "" : " hidden";  // the readiness line belongs to the second page
  if (!engine.ready) { status.className = "ob-status busy" + off; status.textContent = t("engineLoading"); }
  else if (obModelReady()) { status.className = "ob-status ready" + off; status.textContent = t("obReady"); }
  else { status.className = "ob-status warn" + off; status.textContent = t("obNotReady"); }
  renderObFooter();
}
async function obInstall() {
  const M = obModel();
  try { await store.getBytes(M.file); toast(t("dlDone", packTitle(M))); }
  catch (e) { if (e.message === "sha256-mismatch") promptShaMismatch(e, M.file, () => obInstall()); else if (e.message !== "interrupted") toast(t("errModel", e.message || "?"), "err"); }
  obRefresh();
}
function obTexts() {  // the wizard's strings, in the interface language
  const d = I18N[getUI()];
  $("obHelloSub").textContent = d.wzHelloSub; $("obLight").textContent = d.wzLight; $("obDark").textContent = d.wzDark;
  $("obS2Title").textContent = d.wzS2Title; $("obS2Sub").textContent = d.wzS2Sub;
  $("obMicTitle").textContent = d.wzMicTitle; if (!obMicTesting && !$("obMicSub").className.includes("ok") && !$("obMicSub").className.includes("warn")) $("obMicSub").textContent = d.wzMicSub;
  $("obS3Title").textContent = d.wzS3Title; $("obS3Sub").textContent = d.wzS3Sub;
  $("obTryTitle").textContent = d.wzTryTitle; $("obTrySub").textContent = d.wzTrySub;
  $("obDoneTitle").textContent = d.wzDoneTitle; $("obDoneSub").textContent = d.wzDoneSub;
  $("obBack").textContent = d.obBack; $("obSkip").textContent = d.skip;
  document.querySelectorAll("[data-ob-ui]").forEach(x => x.classList.toggle("selected", x.dataset.obUi === getUI()));
  renderObMic(); renderObTry(); renderObFooter();
}
// ---- the quick microphone test: the equalizer follows the loudness of the chosen input ----
function renderObMic() {
  $("obMicTest").textContent = t(obMicTesting ? "wzMicStop" : "wzMicStart");
  $("obMicEq").classList.toggle("on", obMicTesting);
}
async function obMicToggle() {
  if (obMicTesting) { await obMicRec?.stop(); return; }  // the loop below ends with it
  obMicTesting = true; obMicPeak = 0;
  $("obMicSub").textContent = t("wzMicSub"); $("obMicSub").className = "box-sub";
  renderObMic();
  const r = new Recorder(); obMicRec = r;
  let error = "";
  try {
    await r.start({ deviceId: $("micSel").value || "", raw: true, onChunk() {} });  // nothing is kept
    const t0 = performance.now();
    while (r.state === "recording" && performance.now() - t0 < 6000) {
      await new Promise(res => setTimeout(res, 40));
      const level = r.level();
      obMicPeak = Math.max(obMicPeak, level);
      document.querySelectorAll("#obMicEq span").forEach((bar, i) => {
        const v = Math.max(0.08, Math.min(1, level * (0.55 + 0.45 * Math.abs(Math.sin(performance.now() / 130 + i * 0.9)))));
        bar.style.transform = `scaleY(${v})`;
      });
    }
  } catch (e) { error = e?.message || String(e); }
  await r.stop().catch(() => {});
  obMicRec = null; obMicTesting = false; renderObMic();
  if (error) { $("obMicSub").textContent = error; $("obMicSub").className = "box-sub warn"; return; }
  const heard = obMicPeak > 0.04;  // the level is the RMS of the last moment, scaled
  $("obMicSub").textContent = t(heard ? "wzMicOk" : "wzMicNone");
  $("obMicSub").className = `box-sub ${heard ? "ok" : "warn"}`;
}
// ---- the first recording: the real transcript, live; the wizard comes back on the done page ----
function renderObTry() {
  $("obTry").textContent = t(obTryOn ? "wzTryStop" : "wzTry");
  $("obFlowDemo").classList.toggle("hidden", !obTryOn);
  $("obFlowTxt").textContent = t("wzTryListening");
}
async function obTryToggle() {
  if (obTryOn) { await stopRecording(); return; }
  if (!engine.ready || recording) return;
  obTryOn = true; obTryStarted = performance.now(); renderObTry();
  closeModal("obModal");  // so the live transcript is visible
  await startRecording();
  if (!recording) { obTryOn = false; renderObTry(); if (!$set("onboarded", false)) return; openModal("obModal"); return; }
  obTryTimer = setInterval(() => {
    if (!obTryOn) return;
    const s = Math.floor((performance.now() - obTryStarted) / 1000);
    $("obFlowTime").textContent = `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
    if (s >= 6) stopRecording();
  }, 250);
}
function obTryEnded() {  // the recording stopped: back to the wizard, on the done page
  if (!obTryOn) return;
  obTryOn = false; clearInterval(obTryTimer); renderObTry();
  if (!$set("onboarded", false)) { openModal("obModal"); obPage(4); }
}
function maybeOnboard() {
  if ($set("onboarded", false)) return;
  // the card follows the theme in use (with "auto" it is the system's), and no card is marked unless it was chosen
  const eff = document.documentElement.dataset.theme === "dark" ? "dark" : "light", chosen = $set("theme", "auto");
  $("obModal").querySelector(".ob-panel").dataset.theme = eff;
  document.querySelectorAll("[data-ob-theme]").forEach(x => x.classList.toggle("selected", x.dataset.obTheme === chosen));
  obPage(1); obTexts();
  openModal("obModal");
  obRefresh();
}
for (const b of document.querySelectorAll("[data-ob-ui]")) b.addEventListener("click", () => {
  setUI(b.dataset.obUi); applyI18n();  // the whole interface changes at once
  document.querySelectorAll("[data-ob-ui]").forEach(x => x.classList.toggle("selected", x === b));
  obTexts();
});
for (const b of document.querySelectorAll("[data-ob-theme]")) b.addEventListener("click", () => {
  document.querySelectorAll("[data-ob-theme]").forEach(x => x.classList.toggle("selected", x === b));
  Settings.set("theme", b.dataset.obTheme);
  $("obModal").querySelector(".ob-panel").dataset.theme = b.dataset.obTheme;
  applyTheme();
});
$("obBack").addEventListener("click", () => obPage(Math.max(1, obStep - 1)));
$("obSkip").addEventListener("click", () => { Settings.set("onboarded", true); closeModal("obModal"); });
$("obModelSel").addEventListener("change", () => { obModelChosen = true; modelSel = String(MODELS.indexOf(obModel())); Settings.set("modelSel", modelSel); renderComboLabel(); obRefresh(); });
$("obInstall").addEventListener("click", obInstall);
$("obMicTest").addEventListener("click", obMicToggle);
$("obTry").addEventListener("click", obTryToggle);
$("obStart").addEventListener("click", () => {
  if (obStep === 1) { obPage(2); return; }
  if (obStep === 2 && !obModelReady()) { openModal("modelsModal"); return; }  // the model manager downloads it
  if (obStep < 4) { obPage(obStep + 1); return; }
  Settings.set("onboarded", true); closeModal("obModal");
});
store.hooks.onState = (name, st) => { if (st !== "downloading" && dlBarShow.on) { dlBarShow.on = false; dlBarShow(null); } syncModelUI(); if ($("obModal").classList.contains("open")) obRefresh(); };
setInterval(() => { if ($("obModal").classList.contains("open")) obRefresh(); }, 1000);  // the readiness line follows the engine

// ---- a newer version of the site: version.json (never cached) against this page's build stamp. When they
// differ, a bar offers the update: the service worker then fetches every cached file afresh — only the app
// shell's cache, never the downloaded models or the notes — and the page reloads ----
const currentBuild = () => document.querySelector('meta[name="talky-build"]')?.content || "";
let updCheckedAt = 0;
async function checkWebUpdate() {
  if (recording) return false;  // never in the middle of a recording
  updCheckedAt = Date.now();
  try {
    const r = await fetch("version.json", { cache: "no-store", headers: { "Accept": "application/json" } });
    if (!r.ok) return false;
    const info = await r.json();
    if (info && typeof info.build === "string" && info.build && info.build !== currentBuild()) { $("updBar").classList.add("show"); return true; }
  } catch {}
  return false;
}
async function applyWebUpdate() {
  const b = $("updBtn"); b.disabled = true;
  try {
    const reg = navigator.serviceWorker ? await navigator.serviceWorker.getRegistration().catch(() => null) : null;
    if (reg && reg.active) {
      // the worker answers when every file of the shell is in its cache afresh (at most 12 s)
      await new Promise(res => {
        const done = () => { navigator.serviceWorker.removeEventListener("message", on); clearTimeout(timer); res(); };
        const on = ev => { if (ev.data && ev.data.type === "refreshed") done(); };
        const timer = setTimeout(done, 12000);
        navigator.serviceWorker.addEventListener("message", on);
        reg.active.postMessage({ type: "refresh" });
      });
    }
  } catch {}
  location.reload();
}
$("updBtn").addEventListener("click", applyWebUpdate);
setTimeout(checkWebUpdate, 15000);
setInterval(checkWebUpdate, 10 * 60 * 1000);
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible" && Date.now() - updCheckedAt > 60000) checkWebUpdate(); });

// ---- PWA install ----
let installEvt = null;
window.addEventListener("beforeinstallprompt", e => { e.preventDefault(); installEvt = e; $("installBtn").classList.remove("hidden"); });
$("installBtn").addEventListener("click", async () => { if (!installEvt) return; installEvt.prompt(); installEvt = null; $("installBtn").classList.add("hidden"); });
window.addEventListener("appinstalled", () => { $("installBtn").classList.add("hidden"); toast(t("install") + " ✓"); });
// ---- service worker: app shell cache + COOP/COEP fallback for hosts without headers ----
if (window.isSecureContext && "serviceWorker" in navigator) {
  navigator.serviceWorker.register("sw.js").then(() => navigator.serviceWorker.ready).then(() => {
    if (self.crossOriginIsolated) return;
    let tried = false;
    try { tried = sessionStorage.getItem("talky.coi") === "1"; sessionStorage.setItem("talky.coi", "1"); } catch {}
    if (!tried) location.reload();
  }).catch(err => console.warn("sw.js:", err));
}

// ---------------------------------------------------------------- init
(async () => {
  applyTheme(); applyFont();
  drawIdleWave(); window.addEventListener("resize", () => { if (!recording) drawIdleWave(); });
  const fs = $set("fs", 0); if (fs) document.documentElement.style.setProperty("--doc-font-size", fs + "px");
  modelSel = $set("modelSel", "auto"); if (modelSel !== "auto" && !MODELS[+modelSel]) modelSel = "auto";
  $("baseMode").value = store.base ? "custom" : "auto";
  $("baseUrl").value = store.base;
  $("baseRow").hidden = !store.base;
  if (!notes.list.length) notes.create();
  transcript.paras = Notes.toModel(notes.active);
  view.setModel(transcript);
  applyI18n(); updateNet(); updateUI();
  if (notes.active?.hasAudio) loadNote(notes.active.id); else { view.setModel(transcript); }
  refreshMicList().catch(() => {});
  document.addEventListener("pointerup", () => refreshMicList().catch(() => {}), { once: true });
  navigator.mediaDevices?.addEventListener?.("devicechange", () => refreshMicList().catch(() => {}));  // a microphone plugged in or out
  maybeOnboard();
  await store.init();
  // the shell is interactive first; the engine starts in the next idle moment (or 1.2 s later at most)
  const bootEngine = () => engine.boot().catch(err => { toast(t("errModel", err.message || "?"), "err"); setPill("err", String(err.message || err)); });
  if (typeof requestIdleCallback === "function") requestIdleCallback(bootEngine, { timeout: 1200 }); else setTimeout(bootEngine, 50);
})();
function recordLabel() {
  if (!engine.ready) return t("engineLoading");
  return recording ? t("stopRec") : t("startRec");
}
// A pack that is already on the device is loaded into the engine before it is needed, so that the first
// recording does not wait for it. Nothing is downloaded here: only verified local files are used.
function preloadModel() {
  if (!engine.ready || recording || fileBusy || starting) return;
  const file = MODELS[auto() ? MODEL_OF[lastLang()] : +modelSel].file;
  if (store.get(file).state === "verified") engine.ensureModel(file).catch(() => {});
}
window.talky = { transcript, view, engine, store, recorder, notes, player, audioStore: AudioStore, checkWebUpdate, applyWebUpdate, currentBuild, get recording() { return recording; }, get fileBusy() { return fileBusy; }, get pendingFile() { return pendingFile; }, MODEL_OF, MODELS };
