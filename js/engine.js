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
    this.engineWasm = null;  // cached wasm ArrayBuffers are transferred once; re-fetch from store cache is instant
  }
  get crossOriginIsolated() { return self.crossOriginIsolated && typeof SharedArrayBuffer === "function"; }
  get maxThreads() { return this.crossOriginIsolated ? Math.min(4, navigator.hardwareConcurrency || 1) : 1; }

  _worker(id) {
    const src = URL.createObjectURL(new Blob([document.getElementById("threads-src").textContent, document.getElementById(id).textContent], { type: "text/javascript" }));
    const w = new Worker(src);
    const release = () => URL.revokeObjectURL(src);
    w.addEventListener("message", release, { once: true });
    w.addEventListener("error", release, { once: true });
    return w;
  }
  _get(f) { return fetch(f).then(r => { if (!r.ok) throw new Error(`${f}: ${r.status}`); return r.arrayBuffer(); }); }
  // the relaxed-SIMD build where the browser has it (same results, faster), else the plain one
  _pick(name) { return this._get("wasm/" + name + "-relaxed.wasm").catch(() => null).then(b => b && WebAssembly.validate(b) ? b : this._get("wasm/" + name + ".wasm")); }

  async boot() {
    const threads = this.maxThreads;
    const [wasm, vad, para, mt] = await Promise.all([
      this._pick("tinyasr"),
      this.store.getBytes("silero_vad.onnx"),
      this.store.getBytes("tinypar.tpar").catch(() => null),
      threads > 1 ? this._pick("tinyasr-mt").catch(() => null) : null,
    ]);
    this.worker = this._worker("worker-src");
    this.worker.onmessage = ev => this._onWorker(ev.data);
    this.worker.onerror = e => { this.hooks.onError?.("worker: " + (e.message || "error")); this.hooks.onCrash?.(); };
    this.worker.postMessage({ type: "init", wasm, vad, para, mt, threads, helper: document.getElementById("helper-src").textContent }, [wasm, vad].concat(para ? [para] : []).concat(mt ? [mt] : []));
    // tinylid: its own instance of the same WebAssembly
    this._lidPromise = (async () => {
      const [w2, model, mt2] = await Promise.all([this._pick("tinyasr"), this.store.getBytes("tinylid.bin"), threads > 1 ? this._pick("tinyasr-mt").catch(() => null) : null]);
      this.lid = this._worker("lid-src");
      this.lid.onmessage = ev => {
        const m = ev.data;
        if (m.type === "ready") this.lidLangs = m.langs;
        else if (m.type === "probs") { this.lidWait[m.id]?.(m.probs); delete this.lidWait[m.id]; }
      };
      this.lid.postMessage({ type: "init", wasm: w2, model, mt: mt2, threads, helper: document.getElementById("helper-src").textContent }, [w2, model].concat(mt2 ? [mt2] : []));
    })().catch(err => console.warn("tinylid:", err));
    return this._lidPromise;
  }

  _onWorker(m) {
    switch (m.type) {
      case "ready":
        this.ready = true; this.threads = m.threads;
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
  stopSession() { if (this.session) this.worker.postMessage({ type: "stop" }); }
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
  detect(x) {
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
    this.worker = this.lid = null; this.ready = false; this.loaded = {};
  }
}
