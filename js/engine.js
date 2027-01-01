// Talky — engine bridge: boots the upstream TinyASR WebAssembly workers (recognition + tinylid)
// from the byte-identical script blocks embedded in index.html, loads models into them and routes
// their JSON events to the app. All engine logic (streaming, re-decodes, VAD, end of turn, timestamps)
// lives in the upstream library; this file only moves bytes and messages.

export class Engine {
  // hooks: onReady({threads}), onEvents(evArray, info), onProgress(done), onFileDone({rtf, lang}),
  //        onStatus(text), onError(text), onModelState(file, loaded)
  constructor({ store, hooks = {} }) {
    this.store = store;
    this.hooks = hooks;
    this.worker = null; this.lid = null;
    this.ready = false; this.threads = 1;
    this.loaded = {}; this.loading = {};
    this.lidLangs = null; this.lidSeq = 0; this.lidWait = {};
    this.session = null;  // { file, lang } while a live session is open
    this.booting = false;  // the main worker is being started (the UI shows it)
    this._wasm = {};       // fetched engine bytes, shared by the workers: every transfer hands over a copy
    this._wasmP = {};      // fetches in flight
    this._relaxed = null;  // relaxed-SIMD support of this browser, detected once
    this._lidPromise = null;
  }
  get crossOriginIsolated() { return self.crossOriginIsolated && typeof SharedArrayBuffer === "function"; }
  // every core but one (at most four): the page itself needs a core, or the final pass makes it unusable while it runs
  get maxThreads() { return this.crossOriginIsolated ? Math.min(4, Math.max(1, (navigator.hardwareConcurrency || 2) - 1)) : 1; }

  _worker(id) {
    const src = URL.createObjectURL(new Blob([document.getElementById("threads-src").textContent, document.getElementById(id).textContent], { type: "text/javascript" }));
    const w = new Worker(src);
    const release = () => URL.revokeObjectURL(src);
    w.addEventListener("message", release, { once: true });
    w.addEventListener("error", release, { once: true });
    return w;
  }
  // the engine bytes are fetched once and reused by every worker (each transfer gets a copy)
  _get(f) {
    if (!this._wasmP[f]) {
      this._wasmP[f] = fetch(f).then(r => { if (!r.ok) throw new Error(`${f}: ${r.status}`); return r.arrayBuffer(); })
        .then(b => { this._wasm[f] = b; return b; })
        .catch(err => { delete this._wasmP[f]; throw err; });
    }
    return this._wasmP[f].then(b => b.slice(0));
  }
  // relaxed SIMD: validated with a module that contains one relaxed instruction, so only that build is fetched
  // where the browser has it (same results, faster), and only the plain one everywhere else
  static RELAXED_PROBE = new Uint8Array([0, 0x61, 0x73, 0x6d, 1, 0, 0, 0, 1, 8, 1, 0x60, 2, 0x7b, 0x7b, 1, 0x7b, 3, 2, 1, 0, 7, 5, 1, 1, 0x70, 0, 0, 0x0a, 0x0b, 1, 9, 0, 0x20, 0, 0x20, 1, 0xfd, 0x80, 2, 0x0b]);
  _pick(name) {
    if (this._relaxed === null) { try { this._relaxed = WebAssembly.validate(Engine.RELAXED_PROBE); } catch { this._relaxed = false; } }
    return this._relaxed ? this._get(`wasm/${name}-relaxed.wasm`) : this._get(`wasm/${name}.wasm`);
  }
  _init(w, m) {
    w.postMessage({ type: "init", wasm: m.wasm, vad: m.vad, para: m.para, model: m.model, mt: m.mt, threads: m.threads, helper: document.getElementById("helper-src").textContent },
      [m.wasm, m.vad, m.para, m.model, m.mt].filter(Boolean));
  }
  // Starts the recognition worker. The threaded build is fetched when the page can use threads; the
  // single-threaded build is fetched only if the threaded one fails in the worker.
  async boot() {
    if (this.worker || this.booting) return;
    this.booting = true;
    try {
      const threads = this.maxThreads, useMt = threads > 1;
      const [wasm, vad, para, mt] = await Promise.all([
        useMt ? Promise.resolve(null) : this._pick("tinyasr"),
        this.store.getBytes("silero_vad.onnx"),
        this.store.getBytes("tinypar.tpar").catch(() => null),
        useMt ? this._pick("tinyasr-mt").catch(() => null) : null,
      ]);
      this._mt = !!mt;
      this._parts = { vad: vad.slice(0), para: para ? para.slice(0) : null };  // for a second start, should the threaded one fail
      this.worker = this._worker("worker-src");
      this.worker.onmessage = ev => this._onWorker(ev.data);
      this.worker.onerror = e => { this.hooks.onError?.("worker: " + (e.message || "error")); this.hooks.onCrash?.(); };
      this._init(this.worker, { wasm, vad, para, mt, threads });
      // language identification has its own instance of the same engine; it starts once the recognizer is up
      // (it is not on the critical path to the first recording)
      // language identification has its own instance of the same engine and starts on demand (ensureLid)
    } catch (err) {
      this.booting = false;
      throw err;
    }
  }
  // tinylid: started on first use (or in the background after boot); resolves once it answers
  ensureLid() {
    if (this.lidLangs) return Promise.resolve();
    if (this._lidPromise) return this._lidPromise;
    this._lidPromise = (async () => {
      const threads = this.maxThreads, useMt = threads > 1;
      const [wasm, model, mt] = await Promise.all([
        useMt ? Promise.resolve(null) : this._pick("tinyasr"),
        this.store.getBytes("tinylid.bin"),
        useMt ? this._pick("tinyasr-mt").catch(() => null) : null,
      ]);
      const modelCopy = model.slice(0);  // for a second start, should the threaded one fail
      this.lid = this._worker("lid-src");
      this.lid.onmessage = ev => {
        const m = ev.data;
        if (m.type === "ready") this.lidLangs = m.langs;
        else if (m.type === "error" && m.text && !this.lidLangs && !this._lidRetried && mt) { this._lidRetried = true; this._pick("tinyasr").then(w => this._init(this.lid, { wasm: w, model: modelCopy, threads: 1 })).catch(() => {}); }
        else if (m.type === "error") console.warn("tinylid:", m.text);
        else if (m.type === "probs") { this.lidWait[m.id]?.(m.probs); delete this.lidWait[m.id]; }
      };
      this._init(this.lid, { wasm, model, mt, threads });
    })().catch(err => { this._lidPromise = null; console.warn("tinylid:", err); });
    return this._lidPromise;
  }

  _onWorker(m) {
    switch (m.type) {
      case "ready":
        this.ready = true; this.booting = false; this.threads = m.threads; this._parts = null;
        this._readyRes?.();
        this.hooks.onReady?.({ threads: m.threads, crossOriginIsolated: this.crossOriginIsolated });
        break;
      case "loaded":
        this.loaded[m.file] = true;
        this.loading[m.file]?.done.res(m.ms); delete this.loading[m.file];
        this.hooks.onModelState?.(m.file, true, m.ms);
        break;
      case "unloaded":
        m.files.forEach(f => { delete this.loaded[f]; this.hooks.onModelState?.(f, false); });
        break;
      case "error":
        // the threaded build did not start in this browser: start again with the single-threaded one
        if (!this.ready && this._mt && !this._mtRetried) {
          this._mtRetried = true; console.warn("threaded engine failed, using one thread:", m.text);
          this._pick("tinyasr").then(wasm => this._init(this.worker, { wasm, vad: this._parts?.vad, para: this._parts?.para, threads: 1 })).catch(err => this.hooks.onError?.(String(err)));
          break;
        }
        this.hooks.onError?.(m.text);
        break;
      case "events":
        this.hooks.onEvents?.(m.ev, { reset: !!m.reset });
        break;
      case "progress":
        this.hooks.onProgress?.(m.done, m.lang);
        break;
      case "filedone":
        this.hooks.onFileDone?.({ rtf: m.rtf, lang: m.lang });
        break;
      case "stopped":
        this.session = null;
        this._stoppedRes?.(); this._stoppedRes = null;
        this.hooks.onStopped?.();
        break;
    }
  }

  // download (store) + load into the worker; resolves when the worker reports it loaded
  ensureModel(file) {
    if (this.loaded[file]) return Promise.resolve();
    if (this.loading[file]) return this.loading[file].p;
    if (!this.worker) return Promise.reject(new Error("engine not booted"));
    let done; const p = new Promise((res, rej) => done = { res, rej }); this.loading[file] = { p, done };
    (async () => {
      try {
        const bytes = await this.store.getBytes(file);
        this.store.set(file, "loading");
        this.worker.postMessage({ type: "model", file, buf: bytes }, [bytes]);
      } catch (err) {
        delete this.loading[file];
        done.rej(err);
      }
    })();
    return p;
  }
  // ---- live session (microphone) ----
  startSession(file, lang) {
    this.session = { file, lang };
    this.worker.postMessage({ type: "start", file, lang });
  }
  pushAudio(x) { if (this.session) this.worker.postMessage({ type: "audio", x }, [x.buffer]); }
  replay(file, lang, chunks, finish) {
    this.session = finish ? null : { file, lang };
    this.worker.postMessage({ type: "replay", file, lang, chunks, finish }, chunks.map(c => c.buffer));
  }
  stopSession() {
    if (!this.session) return;
    // the worker answers "stopped" after the session's last events; `whenStopped` lets what must come
    // after them (the final pass) wait for them
    this._stopped = new Promise(res => { this._stoppedRes = res; });
    this.worker.postMessage({ type: "stop" });
  }
  whenStopped() {
    // never a hang: if the worker stays silent, the wait ends by itself
    return Promise.race([this._stopped || Promise.resolve(), new Promise(res => setTimeout(res, 3000))]);
  }
  // ---- whole-file / final pass ----
  // whole-file pass; beam undefined -> the worker's default (BEAM = 1, the official demo default)
  transcribe(file, lang, x, beam) {
    const msg = { type: "file", file, lang, x };
    if (beam != null) msg.beam = beam;
    this.worker.postMessage(msg, [x.buffer]);
  }
  unloadOthers(keep) { this.worker?.postMessage({ type: "unload", keep: keep || "" }); }
  unloadAll() { this.unloadOthers(""); }

  // ---- spoken language identification (tinylid) ----
  async detect(x) {
    await this.ensureLid();
    if (!this.lid || !this.lidLangs) return Promise.resolve(null);
    const id = ++this.lidSeq;
    return new Promise(res => {
      this.lidWait[id] = probs => {
        if (!probs) return res(null);
        const top = [...probs].map((p, i) => ({ lang: this.lidLangs[i], p })).sort((a, b) => b.p - a.p).slice(0, 5);
        res({ lang: top[0].lang, p: top[0].p, top });
      };
      this.lid.postMessage({ type: "predict", id, x }, [x.buffer]);
    });
  }
  dispose() {
    this.worker?.terminate(); this.lid?.terminate();
    this.worker = this.lid = null; this.ready = false; this.loaded = {}; this.lidLangs = null; this._lidPromise = null; this.booting = false;
  }
}
