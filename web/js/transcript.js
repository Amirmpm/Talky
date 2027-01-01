// Talky — transcript model, incremental renderer and word-level playback.
//
// Model: paragraphs of engine word objects ({text, start, end, join}); the engine's objects are kept
// untouched so exports carry the exact timestamps the model produced. "\n" / "\n\n" words are
// tinypar paragraph marks (join=true).
// Renderer: one <span> per word, created once and never rebuilt for streaming updates; partial
// results only touch the small open/tail spans at the end of the live paragraph. Cost per engine
// event is proportional to the words that changed, not to the transcript length.
// Playback: clicking a word seeks the paragraph's audio (the exact 16 kHz audio the model heard)
// to the word's engine start time with a small pre-roll, highlights the word while it plays and
// stops just after its end.

export const RTL = new Set(["fa", "ar", "he", "ur", "ckb", "ps", "sd", "ug", "yi", "dv", "ku-Sorani"]);
const isBreak = w => w.text === "\n" || w.text === "\n\n";

export class Transcript {
  constructor() { this.paras = []; }
  get live() { return this.paras[this.paras.length - 1]; }
  newParagraph(meta = {}) {
    if (this.live && !this.live.words.length && !this.live.open.length && !this.live.tail.length && !this.live.edited) Object.assign(this.live, meta);
    else this.paras.push({ words: [], open: [], tail: [], audio: null, lang: null, modelFile: null, durSec: 0, edited: false, text: null, rev: 0, ...meta });
    return this.live;
  }
  clear() { this.paras = []; }
  // upstream event semantics: commit appends final words; replace rewrites the live paragraph
  // (tinypar at finish); partial replaces the not-yet-final words; reset (language switch replay)
  // empties the live paragraph first.
  apply(events, { reset } = {}) {
    if (reset) { const p = this.live || this.newParagraph(); p.words.length = 0; p.open.length = 0; p.tail.length = 0; p.rev = (p.rev || 0) + 1; }
    for (const e of events) {
      const p = this.live || this.newParagraph();
      if (e.type === "commit") { for (const w of e.words) p.words.push(w); p.open.length = 0; p.tail.length = 0; }
      else if (e.type === "replace") { p.words.length = 0; for (const w of e.words) p.words.push(w); p.open.length = 0; p.tail.length = 0; p.rev = (p.rev || 0) + 1; }
      else if (e.type === "partial") { p.open = e.open.slice(); p.tail = e.tail.slice(); }
    }
  }
  paraText(p) {
    if (p.edited) return p.text || "";
    return plain(p.words, p.open, p.tail);
  }
  text() { return this.paras.map(p => this.paraText(p).trim()).filter(Boolean).join("\n\n"); }
  wordCount() {
    let n = 0;
    for (const p of this.paras) {
      if (p.edited) { n += (p.text || "").trim() ? p.text.trim().split(/\s+/).length : 0; continue; }
      for (const w of p.words) if (!isBreak(w)) n++;
      if (p === this.live) for (const w of p.open) if (!isBreak(w)) n++;  // live partial words count too
    }
    return n;
  }
}

// words as text: a space before each unless joined (Khmer) or a break mark
export function plain(...groups) {
  let out = "", first = true;
  for (const g of groups) for (const w of g) {
    if (isBreak(w)) { out += w.text; first = true; continue; }
    if (!first && !w.join) out += " ";
    out += w.text; first = false;
  }
  return out;
}

export class TranscriptView {
  constructor(root, { onWordClick, onFollow } = {}) {
    this.root = root;
    this.onWordClick = onWordClick;
    this.follow = true;
    this.raf = 0;
    this.model = null;
    this.paraEls = [];  // parallel to model.paras: { el, wordEls: Map<word, span>, count }
    this.openEl = null; this.tailEl = null; this.caretEl = null;
    this.editing = false;
    root.addEventListener("scroll", () => { this.follow = root.scrollTop + root.clientHeight >= root.scrollHeight - 48; }, { passive: true });
    root.addEventListener("click", ev => {
      const s = ev.target.closest(".w");
      if (!s || this.editing) return;
      const pi = +s.closest(".para")?.dataset.pi;
      const w = this._wordAt(pi, s);
      if (w) this.onWordClick?.(pi, w, s);
    });
  }
  setModel(model) {
    this.model = model;
    this.rebuild();
  }
  _wordAt(pi, span) {
    const pe = this.paraEls[pi]; if (!pe) return null;
    for (const [w, s] of pe.wordEls) if (s === span) return w;
    return null;
  }
  _span(w, pi, clickable) {
    if (isBreak(w)) { const el = document.createElement("br"); if (w.text === "\n\n") { const d = document.createElement("span"); d.appendChild(el); d.appendChild(document.createElement("br")); return d; } return el; }
    const s = document.createElement("span");
    s.className = "w" + (clickable ? " click" : "") + (w.join ? " join" : "");
    s.textContent = w.text;
    return s;
  }
  _appendWords(pe, words, pi, clickable) {
    const frag = document.createDocumentFragment();
    let first = pe.count === 0;
    for (const w of words) {
      const el = this._span(w, pi, clickable && !isBreak(w));
      if (!isBreak(w)) {
        if (!first && !w.join) frag.appendChild(document.createTextNode(" "));
        pe.wordEls.set(w, el);
      }
      frag.appendChild(el);
      if (!isBreak(w)) { first = false; pe.count++; }
    }
    pe.el.appendChild(frag);
  }
  _makeParaEl(p, pi) {
    const el = document.createElement("div");
    el.className = "para";
    el.dataset.pi = pi;
    el.dir = p.lang && RTL.has(p.lang.split("-")[0]) ? "rtl" : (p.lang ? "ltr" : "auto");
    if (p.lang) el.lang = p.lang.split("-")[0];  // the paragraph takes the font of its language
    if (p.edited) { el.classList.add("edited"); el.textContent = p.text || ""; return { el, wordEls: new Map(), count: 0 }; }
    return { el, wordEls: new Map(), count: 0 };
  }
  // full rebuild: used on model set, paragraph replace/reset, or leaving edit mode
  rebuild() {
    cancelAnimationFrame(this.raf); this.raf = 0;
    const m = this.model;
    this.root.textContent = "";
    this.paraEls = []; this.openEl = this.tailEl = this.caretEl = null;
    if (!m) return;
    const frag = document.createDocumentFragment();
    m.paras.forEach((p, pi) => {
      const pe = this._makeParaEl(p, pi);
      if (!p.edited) {
        const clickable = !!p.audio;
        this._appendWords(pe, p.words, pi, clickable);
      }
      frag.appendChild(pe.el);
      this.paraEls.push(pe);
    });
    this.root.appendChild(frag);
    this._ensureLive();
    this.updateLive();
    this._scheduleScroll();
  }
  // incremental: append newly committed words, rebuild only paragraphs whose words were rewritten
  // in place (replace / reset), add/remove paragraphs, then refresh the small live spans.
  sync() {
    if (this.editing) return;
    const m = this.model;
    if (!m) return;
    while (this.paraEls.length < m.paras.length) {
      const pi = this.paraEls.length, p = m.paras[pi];
      const pe = this._makeParaEl(p, pi);
      this._appendWords(pe, p.words, pi, !!p.audio);
      pe.rev = p.rev || 0;
      this.root.appendChild(pe.el); this.paraEls.push(pe);
    }
    if (this.paraEls.length > m.paras.length) { for (const pe of this.paraEls.slice(m.paras.length)) pe.el.remove(); this.paraEls.length = m.paras.length; }
    m.paras.forEach((p, pi) => {
      let pe = this.paraEls[pi];
      if (!pe) return;
      const editedNow = !!p.edited;
      if (editedNow !== pe.el.classList.contains("edited") || (editedNow && pe.el.textContent !== (p.text || ""))) {
        const fresh = this._makeParaEl(p, pi);
        if (!editedNow) this._appendWords(fresh, p.words, pi, !!p.audio);
        fresh.rev = p.rev || 0;
        pe.el.replaceWith(fresh.el); this.paraEls[pi] = pe = fresh;
        return;
      }
      if (p.edited) return;
      if ((p.rev || 0) !== pe.rev) {  // rewritten in place: this paragraph only
        pe.el.textContent = ""; pe.wordEls = new Map(); pe.count = 0; pe.open = pe.tail = pe.caret = null; pe.rev = p.rev || 0;
        this._appendWords(pe, p.words, pi, !!p.audio);
        return;
      }
      if (p.words.length > pe.count) {
        const frag = document.createDocumentFragment();
        const holder = { el: frag, wordEls: pe.wordEls, count: pe.count };
        this._appendWords(holder, p.words.slice(pe.count), pi, !!p.audio);
        pe.count = holder.count;
        if (pe.open && pe.open.parentNode === pe.el) pe.el.insertBefore(frag, pe.open); else pe.el.appendChild(frag);
      }
      if (p.audio && !pe.el.classList.contains("has-audio")) { pe.el.classList.add("has-audio"); pe.wordEls.forEach(s => s.classList.add("click")); }
    });
    this._ensureLive();
    this.updateLive();
    this._scheduleScroll();
  }
  _ensureLive() {
    const m = this.model; if (!m || !m.paras.length) return;
    const pi = m.paras.length - 1, pe = this.paraEls[pi]; if (!pe) return;
    const p = m.paras[pi];
    if (p.edited) { this.openEl = this.tailEl = this.caretEl = null; return; }
    if (!pe.open || pe.open.parentNode !== pe.el) {
      pe.open = document.createElement("span"); pe.open.className = "live-open";
      pe.tail = document.createElement("span"); pe.tail.className = "live-tail";
      pe.caret = document.createElement("span"); pe.caret.className = "caret"; pe.caret.hidden = true;
      pe.el.append(pe.open, pe.tail, pe.caret);
    }
    this.openEl = pe.open; this.tailEl = pe.tail; this.caretEl = pe.caret;
  }
  updateLive() {
    if (this.editing || !this.openEl) return;
    const m = this.model, p = m.live;
    const live = this.paraEls[m.paras.length - 1];
    const setText = (el, words, leadSpace) => {
      let txt = "";
      if (words.length) { txt = plain(words); if (leadSpace && !words[0].join) txt = " " + txt; }
      if (el.textContent !== txt) el.textContent = txt;
    };
    const needSpace = p.words.length > 0 && p.open.length > 0 && !p.open[0].join;
    setText(this.openEl, p.open, needSpace);
    const anyTail = p.tail.length > 0;
    setText(this.tailEl, p.tail, anyTail && ((p.words.length > 0 || p.open.length > 0) && !p.tail[0].join));
    if (this.caretEl) this.caretEl.hidden = !(p.open.length || p.tail.length);
  }
  _scheduleScroll() {
    if (this.raf) return;
    this.raf = requestAnimationFrame(() => { this.raf = 0; if (this.follow && !this.editing) this.root.scrollTop = this.root.scrollHeight; });
  }
  // ---- edit mode: plain text, paragraphs separated by blank lines; leaving keeps the words of
  // unchanged paragraphs and marks edited ones (their timestamps are no longer trustworthy) ----
  setEditing(on) {
    if (on === this.editing) return;
    if (on) {
      this.editing = true;
      this.root.textContent = "";
      this.paraEls = []; this.openEl = this.tailEl = this.caretEl = null;
      this.root.dir = "auto";
      this.root.textContent = this.model ? this.model.text() : "";
      try { this.root.contentEditable = "plaintext-only"; } catch { this.root.contentEditable = "true"; }  // plain text where supported; rich editing on older browsers
      this.root.classList.add("editing");
      this.root.focus();
    } else {
      this.editing = false;
      this.root.contentEditable = "false";
      this.root.classList.remove("editing");
      const edited = this.root.textContent.split(/\n{2,}/).map(s => s.replace(/\s+/g, " ").trim());
      const m = this.model;
      if (m) {
        const paras = m.paras.slice();
        // an edited block maps to the paragraph at the same index; extra blocks become new paragraphs
        edited.forEach((txt, i) => {
          if (i < paras.length) {
            const p = paras[i];
            if (p.edited ? (p.text || "") !== txt : p.words.length && normWs(m.paraText(p)) !== normWs(txt)) { p.edited = true; p.text = txt; }
            else if (p.edited && (p.text || "") === txt) { /* stays edited */ }
          } else if (txt) m.paras.push({ words: [], open: [], tail: [], audio: null, lang: null, modelFile: null, durSec: 0, edited: true, text: txt });
        });
        for (let i = edited.length; i < paras.length; i++) if (normWs(m.paraText(paras[i]))) m.paras.splice(m.paras.indexOf(paras[i]), 1);
        m.paras = m.paras.filter(p => p.edited ? !!(p.text && p.text.trim()) : (p.words.length || p.open.length || p.tail.length || p === m.live));
      }
      this.rebuild();
    }
  }
}

const normWs = s => (s || "").replace(/\s+/g, " ").trim();

// ---- word-level playback ------------------------------------------------------------------------
export class WordPlayer {
  // audio: HTMLAudioElement; view: TranscriptView; onState('playing'|'paused'|'idle', pi, word)
  constructor(audio, view, { pre = 0.12, onState } = {}) {
    this.audio = audio; this.view = view; this.pre = pre; this.onState = onState;
    this.pi = -1; this.word = null; this.raf = 0; this.cursor = -1; this.now = null;
    audio.addEventListener("play", () => this._loop());
    audio.addEventListener("pause", () => { this._unmark(); cancelAnimationFrame(this.raf); this.raf = 0; this.onState?.("paused", this.pi, this.word); });
    audio.addEventListener("ended", () => { this._unmark(); this.onState?.("idle", this.pi, null); });
  }
  _src(pi) { const p = this.view.model?.paras[pi]; return p?.audio?.src || null; }
  // playing starts a little before the word and goes on to the end of the recording; the word being heard stays marked
  play(pi, w) {
    const src = this._src(pi); if (!src || !w || typeof w.start !== "number") return false;
    const a = this.audio;
    const seek = () => {
      a.currentTime = Math.max(0, w.start - (w.start > this.pre ? this.pre : 0));
      this.pi = pi; this.word = w; this.cursor = -1;
      a.play().catch(() => {});
      this.onState?.("playing", pi, w);
    };
    this._unmark();
    if (a.src !== src) {
      a.src = src;
      a.addEventListener("loadedmetadata", seek, { once: true });
      a.load();
    } else seek();
    return true;
  }
  stop() { this.audio.pause(); this._unmark(); this.onState?.("idle", this.pi, null); }
  _loop() {
    cancelAnimationFrame(this.raf);
    const tick = () => {
      this._mark(this.audio.currentTime);
      if (!this.audio.paused) this.raf = requestAnimationFrame(tick);
    };
    tick();
  }
  _mark(t) {
    const p = this.view.model?.paras[this.pi]; const pe = this.view.paraEls[this.pi];
    if (!p || !pe || p.edited) return;
    const ws = p.words;
    if (this.cursor < 0 || t < (ws[this.cursor]?.start ?? 0) - 0.3) { this.cursor = 0; }
    while (this.cursor + 1 < ws.length && (ws[this.cursor + 1].start ?? 0) <= t) this.cursor++;
    const w = ws[this.cursor];
    const el = w && !isBreak(w) ? pe.wordEls.get(w) : null;
    if (el === this.now) return;
    this.now?.classList.remove("now");
    this.now = el || null;
    this.now?.classList.add("now");
  }
  _unmark() { this.now?.classList.remove("now"); this.now = null; }
}
