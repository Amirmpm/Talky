// Talky — local storage: settings (localStorage), notes (localStorage, compact word tuples),
// recorded audio (IndexedDB). Nothing here ever leaves the device.

export const Settings = {
  get(key, def) { try { const v = localStorage.getItem("talky.set." + key); return v == null ? def : JSON.parse(v); } catch { return def; } },
  set(key, val) { try { localStorage.setItem("talky.set." + key, JSON.stringify(val)); } catch {} },
};

const NKEY = "talky.notes.v3";
const MAX_AUDIO = 24;  // recordings kept in IndexedDB, oldest first
const packW = w => w.text === "\n" || w.text === "\n\n" ? [w.text, 0, 0, 1] : [w.text, w.start ?? null, w.end ?? null, w.join ? 1 : 0];
const unpackW = a => a[0] === "\n" || a[0] === "\n\n" ? { text: a[0], start: 0, end: 0, join: true } : { text: a[0], start: a[1] ?? undefined, end: a[2] ?? undefined, join: !!a[3] };

export class Notes {
  // recovered: the stored notes could not be read (damaged JSON); the raw data is kept under another key
  // before anything overwrites it, so nothing is silently thrown away
  constructor() {
    this.recovered = false;
    try { this.list = JSON.parse(localStorage.getItem(NKEY)) || []; }
    catch { this.list = []; this.recovered = true; try { const raw = localStorage.getItem(NKEY); if (raw) localStorage.setItem(NKEY + ".damaged." + Date.now(), raw); } catch {} }
    if (!Array.isArray(this.list)) { this.list = []; this.recovered = true; }
    this.activeId = this.list[0]?.id || null;
  }
  // a note from an imported file: only known fields, defaults for the rest (recordings are not part of an export)
  static normalize(n) {
    const o = { id: String(n.id), title: typeof n.title === "string" ? n.title : "", text: typeof n.text === "string" ? n.text : "", lang: typeof n.lang === "string" ? n.lang : null, modelFile: null,
      date: typeof n.date === "string" && !isNaN(Date.parse(n.date)) ? n.date : new Date().toISOString(), durSec: +n.durSec || 0, hasAudio: false, paras: [] };
    if (Array.isArray(n.paras)) o.paras = n.paras.filter(p => p && typeof p === "object").map(p => ({ w: Array.isArray(p.w) ? p.w : null, t: typeof p.t === "string" ? p.t : null, d: +p.d || 0, l: typeof p.l === "string" ? p.l : null, m: null }));
    return o;
  }
  get active() { return this.list.find(n => n.id === this.activeId) || null; }
  save() {
    try { localStorage.setItem(NKEY, JSON.stringify(this.list)); }
    catch {
      // out of space: drop the oldest notes' word timelines (text is kept) and retry once
      for (const n of this.list.slice(2)) n.paras = null;
      try { localStorage.setItem(NKEY, JSON.stringify(this.list)); } catch {}
    }
  }
  create(meta = {}) {
    const n = { id: "n-" + Date.now() + "-" + Math.random().toString(36).slice(2, 7), title: "", text: "", lang: null, modelFile: null, date: new Date().toISOString(), durSec: 0, paras: [], hasAudio: false, ...meta };
    this.list.unshift(n); this.activeId = n.id; this.save();
    return n;
  }
  remove(id) {
    const i = this.list.findIndex(n => n.id === id);
    if (i < 0) return null;
    const [n] = this.list.splice(i, 1);
    if (this.activeId === id) this.activeId = this.list[0]?.id || null;
    this.save();
    return n;
  }
  restore(n, i) { this.list.splice(Math.min(i, this.list.length), 0, n); this.activeId = n.id; this.save(); }
  // serialize the transcript model into the note (compact)
  write(note, model, { text, lang, durSec, hasAudio } = {}) {
    note.paras = model.paras.map(p => ({ w: p.edited ? null : p.words.map(packW), t: p.edited ? p.text : null, d: p.durSec || 0, l: p.lang || null, m: p.modelFile || null }));
    note.text = text; note.lang = lang; note.durSec = durSec; note.hasAudio = !!hasAudio;
    this.save();
  }
  static toModel(note) {
    return (note.paras || []).map(p => ({ words: p.w ? p.w.map(unpackW) : [], open: [], tail: [], audio: null, lang: p.l || null, modelFile: p.m || null, durSec: p.d || 0, edited: !p.w, text: p.t || "", rev: 0 }));
  }
}

export const AudioStore = {
  _db: null,
  open() {
    if (this._db) return Promise.resolve(this._db);
    return new Promise((res, rej) => {
      const rq = indexedDB.open("talky-audio", 2);
      rq.onupgradeneeded = () => { const db = rq.result; if (!db.objectStoreNames.contains("a")) db.createObjectStore("a"); };
      rq.onsuccess = () => { this._db = rq.result; res(this._db); };
      rq.onerror = () => rej(rq.error);
    });
  },
  // true when the recording is stored; false when it is not (quota, private mode, a blocked database): the caller tells the user
  async put(id, blob) {
    try {
      const db = await this.open();
      await new Promise((res, rej) => { const tx = db.transaction("a", "readwrite"); tx.objectStore("a").put(blob, id); tx.oncomplete = res; tx.onerror = () => rej(tx.error); tx.onabort = () => rej(tx.error || new Error("aborted")); });
      const keys = await new Promise((res, rej) => { const rq = db.transaction("a").objectStore("a").getAllKeys(); rq.onsuccess = () => res(rq.result); rq.onerror = () => rej(rq.error); });
      const order = keys.filter(k => typeof k === "string" && k.startsWith("n-")).sort().reverse();  // ids embed a timestamp: newest first
      for (const k of order.slice(MAX_AUDIO)) await this.delete(k);
      return true;
    } catch { return false; }
  },
  async get(id) {
    try { const db = await this.open(); return await new Promise((res, rej) => { const rq = db.transaction("a").objectStore("a").get(id); rq.onsuccess = () => res(rq.result || null); rq.onerror = () => rej(rq.error); }); } catch { return null; }
  },
  async delete(id) {
    try { const db = await this.open(); await new Promise((res, rej) => { const tx = db.transaction("a", "readwrite"); tx.objectStore("a").delete(id); tx.oncomplete = res; tx.onerror = () => rej(tx.error); }); } catch {}
  },
};
