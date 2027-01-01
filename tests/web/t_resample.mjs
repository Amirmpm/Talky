// Talky — the microphone resampler (app/js/resampler-worklet.js) run in Node with the worklet globals stubbed.
// Checks that nothing from above the 8 kHz limit folds back into the voice, that the voice band keeps its
// level, that the result does not depend on how the input is cut, and the 16 kHz pass-through.
// Run: node tests/web/t_resample.mjs
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const src = readFileSync(join(here, "..", "..", "app", "js", "resampler-worklet.js"), "utf8");

function load(rate) {
  let cls = null;
  const scope = { sampleRate: rate, AudioWorkletProcessor: class { constructor() { this.port = null; } }, registerProcessor: (name, c) => { if (name === "p") cls = c; } };
  new Function("sampleRate", "AudioWorkletProcessor", "registerProcessor", src)(scope.sampleRate, scope.AudioWorkletProcessor, scope.registerProcessor);
  if (!cls) throw new Error("the worklet did not register its processor");
  const p = new cls();
  const got = [];
  p.port = { postMessage: (x) => got.push(Float32Array.from(x)) };
  return { p, got, run: (x, quantum) => { for (let i = 0; i < x.length; i += quantum) p.process([[x.subarray(i, i + quantum)]]); return Float32Array.from(got.flatMap(c => [...c]).concat(p.fill ? [...p.out.subarray(0, p.fill)] : [])); } };
}

// the official demo's method, for comparison: 3-tap average + linear interpolation
function old(rate, x, quantum = 128) {
  const r = rate / 16000; let t = 0, prev = 0, q = 0; const out = [];
  for (let i = 0; i < x.length; i += quantum) {
    const c = x.subarray(i, i + quantum), n = c.length, y = new Float32Array(n);
    for (let j = 0; j < n; j++) { const a = j > 0 ? c[j - 1] : prev, b = c[j], d = j + 1 < n ? c[j + 1] : c[j]; y[j] = r >= 2 ? (a + b + d) / 3 : b; }
    while (t < n - 1) { const k = Math.floor(t), f = t - k, a = k < 0 ? q : y[k]; out.push(a + (y[k + 1] - a) * f); t += r; }
    t -= n; prev = c[n - 1]; q = y[n - 1];
  }
  return Float32Array.from(out);
}

// amplitude of a tone in a signal (least squares on the middle part, skipping the filter's start)
function tone(x, f, fs = 16000) {
  const from = Math.floor(x.length / 8), n = x.length - 2 * from;
  let re = 0, im = 0;
  for (let i = 0; i < n; i++) { const ph = 2 * Math.PI * f * i / fs; re += x[from + i] * Math.cos(ph); im -= x[from + i] * Math.sin(ph); }
  return 2 * Math.hypot(re, im) / n;
}
const db = v => 20 * Math.log10(v + 1e-12);
const signal = (rate, seconds, parts) => {
  const x = new Float32Array(Math.round(rate * seconds));
  for (let i = 0; i < x.length; i++) for (const [f, a] of parts) x[i] += a * Math.sin(2 * Math.PI * f * i / rate);
  return x;
};

let failed = 0;
function check(name, ok, detail = "") { console.log(`${ok ? "ok  " : "FAIL"} ${name}${detail ? " — " + detail : ""}`); if (!ok) failed++; }

// where a tone lands in 16 kHz output once the rate is changed without removing it first
const foldedTo = f => { const g = f % 16000; return g <= 8000 ? g : 16000 - g; };
const cases = {
  48000: { keep: [[1000, 0.25], [5000, 0.2], [6500, 0.1]], gone: [[10000, 0.3], [12000, 0.3], [14000, 0.2]] },
  44100: { keep: [[1000, 0.25], [5000, 0.2], [6500, 0.1]], gone: [[10000, 0.3], [12000, 0.3], [14000, 0.2]] },
  22050: { keep: [[1000, 0.25], [5000, 0.2], [6500, 0.1]], gone: [[9000, 0.2], [10000, 0.3]] },
  8000: { keep: [[1000, 0.25], [3000, 0.2]], gone: [] },  // an 8 kHz device: upsampling, nothing to remove
};
for (const [rate_, c] of Object.entries(cases)) {
  const rate = Number(rate_);
  const { keep, gone } = c;
  const x = signal(rate, 2, [...keep, ...gone]);
  const w = load(rate);
  const t0 = performance.now();
  const y = w.run(x, 128);
  const ms = performance.now() - t0;
  const latency = Math.ceil((w.p.half || 0) * 16000 / rate) + 1;  // the samples still inside the filter at the end
  check(`${rate} Hz: output length`, y.length <= x.length * 16000 / rate && y.length >= x.length * 16000 / rate - latency, `${y.length} samples for ${x.length} (${(y.length / 16000).toFixed(3)} s)`);
  for (const [f, a] of keep) {
    const level = tone(y, f);
    check(`${rate} Hz: ${f / 1000} kHz kept`, Math.abs(db(level) - db(a)) < 0.3, `${db(level).toFixed(2)} dBFS (input ${db(a).toFixed(2)})`);
  }
  for (const [f, a] of gone) {
    const folded = foldedTo(f);
    const level = tone(y, folded);
    check(`${rate} Hz: ${f / 1000} kHz does not fold onto ${folded / 1000} kHz`, db(level) < db(a) - 60, `${db(level).toFixed(1)} dBFS; the demo's method leaves ${db(tone(old(rate, x), folded)).toFixed(1)} dBFS (input ${db(a).toFixed(1)})`);
  }
  // cut differently: the same samples
  for (const q of [1, 7, 100, 333, 4096]) {
    const z = load(rate).run(x, q);
    let worst = 0;
    const n = Math.min(z.length, y.length);
    for (let i = 0; i < n; i++) worst = Math.max(worst, Math.abs(z[i] - y[i]));
    check(`${rate} Hz: independent of the block size (${q})`, z.length === y.length && worst < 1e-6, `largest difference ${worst.toExponential(1)}`);
  }
  // DC gain is exactly 1 (each phase row sums to 1)
  const dc = load(rate).run(new Float32Array(rate).fill(0.5), 128);
  const dcMid = dc.subarray(Math.floor(dc.length / 4), Math.floor(3 * dc.length / 4));
  check(`${rate} Hz: a constant keeps its level`, Math.max(...dcMid.map(v => Math.abs(v - 0.5))) < 1e-5);
  // a stereo input is mixed to mono
  const s = load(rate);
  const left = new Float32Array(rate).fill(0.5).map((v, i) => v + 0.25 * Math.sin(2 * Math.PI * 1000 * i / rate));
  const right = new Float32Array(rate).fill(-0.5).map((v, i) => v + 0.25 * Math.sin(2 * Math.PI * 1000 * i / rate));
  for (let i = 0; i < left.length; i += 128) s.p.process([[left.subarray(i, i + 128), right.subarray(i, i + 128)]]);
  const mixed = Float32Array.from(s.got.flatMap(c => [...c]).concat(s.p.fill ? [...s.p.out.subarray(0, s.p.fill)] : []));
  check(`${rate} Hz: stereo input is averaged`, Math.abs(db(tone(mixed, 1000)) - db(0.25)) < 0.3 && Math.max(...mixed.map(Math.abs)) < 0.3, `${db(tone(mixed, 1000)).toFixed(2)} dBFS at 1 kHz`);
  console.log(`     (${ms.toFixed(0)} ms of script time for 2 s of audio)`);
}

// a 16 kHz context: the samples pass through unchanged
{
  const x = signal(16000, 1, [[1000, 0.3], [7000, 0.2]]);
  const y = load(16000).run(x, 128);
  check("16000 Hz: pass-through", y.length === x.length && Math.max(...y.map((v, i) => Math.abs(v - x[i]))) < 1e-7);
  // a rate that is not a whole number of hertz
  const z = load(44100.5).run(signal(44100.5, 1, [[1000, 0.3], [12000, 0.3]]), 128);
  check("44100.5 Hz: kept and removed", Math.abs(db(tone(z, 1000)) - db(0.3)) < 0.5 && db(tone(z, 4000)) < db(0.3) - 55, `1 kHz ${db(tone(z, 1000)).toFixed(2)} dBFS, 12 kHz folded ${db(tone(z, 4000)).toFixed(1)} dBFS`);
}

console.log(failed ? `\n${failed} check(s) FAILED` : "\nall resampler checks passed");
process.exit(failed ? 1 : 0);
