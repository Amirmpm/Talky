// Talky — microphone controller. One owner for the MediaStream, AudioContext, resampling worklet and
// level analyser of a recording; every exit path (stop, error, track ended, device gone) goes through
// release(), so the microphone is never left open and no second stream is ever created.
//
// Audio path (same as the official demo): the device's own sample rate, resampled to 16 kHz in an
// AudioWorklet (3-tap average + linear interpolation), 40 ms pieces. raw = without the browser's echo
// cancellation / noise suppression / gain control (the model was trained on raw audio).

const RESAMPLER = `class P extends AudioWorkletProcessor{constructor(){super();this.r=sampleRate/16000;this.t=0;this.p=0;this.q=0;this.o=[]}
process(i){const c=i[0][0];if(!c)return true;const r=this.r,n=c.length,x=new Float32Array(n);
for(let j=0;j<n;j++){const a=j>0?c[j-1]:this.p,b=c[j],d=j+1<n?c[j+1]:c[j];x[j]=r>=2?(a+b+d)/3:b}
let t=this.t;while(t<n-1){const k=Math.floor(t),f=t-k,a=k<0?this.q:x[k];this.o.push(a+(x[k+1]-a)*f);t+=r}
this.t=t-n;this.p=c[n-1];this.q=x[n-1];
if(this.o.length>=640){const o=Float32Array.from(this.o);this.o=[];this.port.postMessage(o,[o.buffer])}return true}}
registerProcessor("p",P)`;

export class Recorder extends EventTarget {
  constructor() {
    super();
    this.state = "idle";  // idle | requesting | recording | paused | stopping
    this.stream = null; this.ctx = null; this.node = null; this.source = null; this.analyser = null;
    this.track = null; this._handlers = []; this._watch = null; this._lastChunkAt = 0; this._pausedAt = 0;
    this.sampleRate = 0; this.deviceLabel = ""; this.samples = 0; this.peak = 0;
    this.raw = true;
  }
  _set(state) { if (this.state === state) return; this.state = state; this.dispatchEvent(new CustomEvent("statechange", { detail: state })); }
  _on(target, type, fn, opts) { target.addEventListener(type, fn, opts); this._handlers.push(() => target.removeEventListener(type, fn, opts)); }

  // start(); resolves when audio flows. Throws on permission denied / no device / unsupported browser.
  async start({ deviceId = "", raw = true, onChunk, processed = false } = {}) {
    if (this.state !== "idle") throw new Error("recorder busy");
    this._set("requesting");
    let audio = raw && !processed ? { echoCancellation: false, noiseSuppression: false, autoGainControl: false } : true;
    if (deviceId) audio = audio === true ? { deviceId: { exact: deviceId } } : Object.assign(audio, { deviceId: { exact: deviceId } });
    this.raw = raw && !processed;
    let stream, ctx;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio });
    } catch (err) {
      this._set("idle");
      const e = new Error(err?.message || String(err));
      e.code = err?.name || "NotAllowedError";
      throw e;
    }
    try {
      if (typeof AudioWorkletNode === "undefined" || !window.AudioContext) throw new Error("unsupported");
      ctx = new AudioContext();
      const url = URL.createObjectURL(new Blob([RESAMPLER], { type: "text/javascript" }));
      try { await ctx.audioWorklet.addModule(url); } finally { URL.revokeObjectURL(url); }
      this.stream = stream; this.ctx = ctx;
      this.track = stream.getAudioTracks()[0] || null;
      this.deviceLabel = this.track?.label || "";
      this.sampleRate = ctx.sampleRate;
      this.source = ctx.createMediaStreamSource(stream);
      this.node = new AudioWorkletNode(ctx, "p", { numberOfInputs: 1, numberOfOutputs: 1, outputChannelCount: [1] });
      this.node.port.onmessage = ev => {
        const x = ev.data;
        if (!(x instanceof Float32Array)) return;
        this.samples += x.length; this._lastChunkAt = performance.now();
        if (this.state === "recording") for (let i = 0; i < x.length; i += 97) { const v = Math.abs(x[i]); if (v > this.peak) this.peak = v; }
        onChunk?.(x, this);
      };
      this.source.connect(this.node);
      this.analyser = ctx.createAnalyser();
      this.analyser.fftSize = 512;
      this.source.connect(this.analyser);
      this._timeData = new Uint8Array(this.analyser.fftSize);
      if (ctx.state === "suspended") await ctx.resume();
      // lifecycle: the track can die at any time (unplug, Bluetooth off, OS revoking access)
      if (this.track) {
        this._on(this.track, "ended", () => this._trackEnded("ended"));
        this._on(this.track, "mute", () => { this._mutedAt = performance.now(); this.dispatchEvent(new CustomEvent("mute", { detail: true })); });
        this._on(this.track, "unmute", () => { this._mutedAt = 0; this.dispatchEvent(new CustomEvent("mute", { detail: false })); });
      }
      this._on(ctx, "statechange", () => { if (this.state === "recording" && ctx.state !== "running") ctx.resume().catch(() => {}); });
      this._on(document, "visibilitychange", () => { if (document.visibilityState === "visible" && this.ctx && this.ctx.state !== "running") this.ctx.resume().catch(() => {}); });
      this._on(window, "pageshow", () => { if (this.ctx && this.ctx.state !== "running") this.ctx.resume().catch(() => {}); });
      this._on(navigator.mediaDevices, "devicechange", () => this._deviceChanged());
      this._lastChunkAt = performance.now();
      this._watch = setInterval(() => this._watchdog(), 1000);
      this._set("recording");
      return true;
    } catch (err) {
      this.release();
      this._set("idle");
      const e = new Error(err?.message || String(err));
      e.code = err?.name || "AudioError";
      throw e;
    }
  }
  _trackEnded(reason) {
    if (this.state === "idle") return;
    // the microphone went away: finish like a stop, but tell the app it was not the user's choice
    this.dispatchEvent(new CustomEvent("lost", { detail: reason }));
    this.stop(true);
  }
  async _deviceChanged() {
    if (!this.track || this.state === "idle") return;
    const id = this.track.getSettings?.().deviceId;
    if (!id) return;
    try {
      const devs = await navigator.mediaDevices.enumerateDevices();
      if (this.track && !devs.some(d => d.kind === "audioinput" && d.deviceId === id) && this.track.readyState === "ended") this._trackEnded("devicechange");
    } catch {}
  }
  _watchdog() {
    if (this.state !== "recording") return;
    const idle = performance.now() - this._lastChunkAt;
    if (idle < 3000) return;
    // no audio for 3 s: the context may be suspended (sleep, another app, tab freeze)
    if (this.ctx.state !== "running") this.ctx.resume().catch(() => {});
    if (idle > 6000) {
      this.dispatchEvent(new CustomEvent("error", { detail: { code: "stalled", message: "microphone stalled" } }));
      this.stop(true);
    } else if (idle > 3000) {
      this.dispatchEvent(new CustomEvent("stall", { detail: idle }));
    }
  }
  pause() { if (this.state !== "recording") return; this.track && (this.track.enabled = false); this._pausedAt = performance.now(); this._set("paused"); }
  resume() { if (this.state !== "paused") return; this.track && (this.track.enabled = true); this._pausedAt = 0; this._set("recording"); }
  togglePause() { this.state === "paused" ? this.resume() : this.pause(); }
  get paused() { return this.state === "paused"; }
  get elapsedSec() { return this.samples / 16000; }  // audio delivered to the engine (pauses included: silence)

  // level 0..1 from the real signal (RMS), for the waveform
  level() {
    if (!this.analyser || this.state !== "recording") return 0;
    this.analyser.getByteTimeDomainData(this._timeData);
    let s = 0;
    for (let i = 0; i < this._timeData.length; i++) { const v = (this._timeData[i] - 128) / 128; s += v * v; }
    return Math.min(1, Math.sqrt(s / this._timeData.length) * 3.2);
  }
  // stop and release everything; resolves once the AudioContext is closed. Returns the audio length in seconds.
  async stop(silent = false) {
    const was = this.state;
    if (was === "idle") return 0;
    this._set("stopping");
    const dur = this.elapsedSec;
    this.release();
    this._set("idle");
    return dur;
  }
  release() {
    clearInterval(this._watch); this._watch = null;
    for (const off of this._handlers) { try { off(); } catch {} }
    this._handlers = [];
    if (this.node) { try { this.node.port.onmessage = null; this.node.port.close(); this.node.disconnect(); } catch {} }
    if (this.source) { try { this.source.disconnect(); } catch {} }
    if (this.analyser) { try { this.analyser.disconnect(); } catch {} }
    if (this.stream) this.stream.getTracks().forEach(t => { try { t.stop(); } catch {} });
    if (this.ctx) { try { const p = this.ctx.close(); p?.catch?.(() => {}); } catch {} }
    this.stream = this.ctx = this.node = this.source = this.analyser = this.track = null;
  }
}

export async function listMicrophones() {
  try {
    const devs = await navigator.mediaDevices.enumerateDevices();
    return devs.filter(d => d.kind === "audioinput");
  } catch { return []; }
}

// 16 kHz mono 16-bit WAV from float chunks (the exact audio the model heard)
export function wavBlob(chunks) {
  let n = 0; for (const c of chunks) n += c.length;
  const b = new DataView(new ArrayBuffer(44 + 2 * n));
  const str = (o, t) => { for (let i = 0; i < t.length; i++) b.setUint8(o + i, t.charCodeAt(i)); };
  str(0, "RIFF"); b.setUint32(4, 36 + 2 * n, true); str(8, "WAVEfmt "); b.setUint32(16, 16, true);
  b.setUint16(20, 1, true); b.setUint16(22, 1, true); b.setUint32(24, 16000, true); b.setUint32(28, 32000, true);
  b.setUint16(32, 2, true); b.setUint16(34, 16, true); str(36, "data"); b.setUint32(40, 2 * n, true);
  let o = 44;
  for (const c of chunks) for (let i = 0; i < c.length; i++) { b.setInt16(o, Math.max(-1, Math.min(1, c[i])) * 32767, true); o += 2; }
  return new Blob([b], { type: "audio/wav" });
}
export const f32FromI16 = i16 => { const f = new Float32Array(i16.length); for (let i = 0; i < i16.length; i++) f[i] = i16[i] / 32768; return f; };
export const i16FromF32 = f => { const i16 = new Int16Array(f.length); for (let i = 0; i < f.length; i++) i16[i] = Math.max(-1, Math.min(1, f[i])) * 32767; return i16; };
