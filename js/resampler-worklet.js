// Talky — AudioWorklet: the device's sample rate -> 16 kHz mono, in 40 ms pieces.
//
// A windowed-sinc polyphase filter with a Kaiser window, the same design as the desktop app's
// (core/talky-core/src/audio.rs): everything above 7.2 kHz is removed before the rate changes, so nothing from
// above the 8 kHz limit folds back into the voice. (The official demo's 3-tap average + linear interpolation
// leaves that fold-over in: it is the scratch over sibilants in the recording that is played back.)
// Each phase row of the kernel sums to 1 (DC gain exactly 1); the filter keeps its history between calls, so the
// result does not depend on how the input is cut. With a 16 kHz context the samples pass through unchanged.
// Served as a file (not a blob) so a strict Content-Security-Policy applies to it too.

const OUT_RATE = 16000;
const PIECE = 640;            // samples per message (40 ms)
const MAX_HALF = 1024;        // the longest kernel, taps per side (input samples)
const MAX_PHASES = 4096;
const ATTENUATION_DB = 80.0;  // stopband attenuation of the low-pass

function gcd(a, b) { return b === 0 ? a : gcd(b, a % b); }
// The modified Bessel function of the first kind, order 0 (the Kaiser window)
function besselI0(x) {
  let term = 1, sum = 1, k = 0;
  for (;;) {
    k += 1;
    term *= (x / 2) / k;
    const t = term * term;
    sum += t;
    if (t < sum * 1e-18) return sum;
  }
}

class P extends AudioWorkletProcessor {
  constructor() {
    super();
    this.rate = sampleRate;
    this.out = new Float32Array(PIECE);
    this.fill = 0;
    if (Math.abs(sampleRate - OUT_RATE) < 1e-6) {
      this.bypass = true;
      return;
    }
    this.bypass = false;
    // the rate ratio 16000 / sampleRate as a fraction of millihertz, reduced
    const milli = Math.round(sampleRate * 1000);
    const g = gcd(OUT_RATE * 1000, milli);
    this.up = OUT_RATE * 1000 / g;
    this.down = milli / g;
    const a = ATTENUATION_DB;
    const beta = 0.1102 * (a - 8.7);
    const nyqLow = 0.5 * Math.min(sampleRate, OUT_RATE);
    const fc = 0.9 * nyqLow / sampleRate;                        // cut-off, cycles per input sample
    const domega = 2 * Math.PI * (0.1 * nyqLow) / sampleRate;    // transition width, radians per input sample
    const n = Math.ceil((a - 7.95) / (2.285 * domega));
    this.half = Math.min(Math.ceil(n / 2), MAX_HALF);
    this.taps = 2 * this.half;
    this.phases = Math.min(this.up, MAX_PHASES);
    const i0Beta = besselI0(beta);
    this.table = new Float32Array(this.phases * this.taps);
    const row = new Float64Array(this.taps);
    for (let ph = 0; ph < this.phases; ph++) {
      const frac = ph / this.phases;
      let norm = 0;
      for (let j = 0; j < this.taps; j++) {
        const dist = (j - this.half + 1) - frac;  // input j's distance from the output's position
        const x = dist * 2 * fc;                 // sinc(2·fc·d): fc is the cut-off in cycles per input sample (its first zero is there)
        const sinc = Math.abs(x) < 1e-9 ? 1 : Math.sin(Math.PI * x) / (Math.PI * x);
        const t = Math.max(-1, Math.min(1, dist / this.half));
        const w = sinc * besselI0(beta * Math.sqrt(1 - t * t)) / i0Beta;
        row[j] = w;
        norm += w;
      }
      for (let j = 0; j < this.taps; j++) this.table[ph * this.taps + j] = row[j] / norm;
    }
    // the input samples later outputs still read: absolute sample `base` on, `used` of them
    this.hist = new Float32Array(this.taps + 1024);
    this.used = 0;
    this.base = 0;
    this.totalIn = 0;  // input samples taken so far
    this.nextO = 0;    // output samples given so far
  }

  push(v) {
    this.out[this.fill++] = v;
    if (this.fill === PIECE) {
      const o = this.out;
      this.out = new Float32Array(PIECE);
      this.fill = 0;
      this.port.postMessage(o, [o.buffer]);
    }
  }

  process(inputs) {
    const ch = inputs[0];
    if (!ch || !ch[0]) return true;
    const n = ch[0].length;
    let x = ch[0];
    if (ch.length > 1) {  // the mean of each frame's channels
      x = new Float32Array(n);
      for (let c = 0; c < ch.length; c++) { const d = ch[c]; for (let i = 0; i < n; i++) x[i] += d[i]; }
      const k = 1 / ch.length;
      for (let i = 0; i < n; i++) x[i] *= k;
    }
    if (this.bypass) {
      for (let i = 0; i < n; i++) this.push(x[i]);
      return true;
    }
    if (this.used + n > this.hist.length) {
      const bigger = new Float32Array(Math.max(this.used + n, this.hist.length * 2));
      bigger.set(this.hist.subarray(0, this.used));
      this.hist = bigger;
    }
    this.hist.set(x, this.used);
    this.used += n;
    this.totalIn += n;
    const { up, down, half, taps, phases, table, hist } = this;
    const tIn = this.totalIn, base = this.base;
    let o = this.nextO;
    for (;;) {
      const pos = o * down;
      const c = Math.floor(pos / up);
      if (c + half >= tIn) break;  // the kernel would reach into input that is not here yet
      const r = pos - c * up;
      const row = Math.floor(r * phases / up) * taps;
      const start = c + 1 - half - base;  // hist index of the first tap (negative: before the start)
      let acc = 0;
      for (let j = 0; j < taps; j++) {
        const idx = start + j;
        if (idx >= 0) acc += table[row + j] * hist[idx];
      }
      this.push(acc);
      o++;
    }
    this.nextO = o;
    // what no later output reads is forgotten
    const nextC = Math.floor(o * down / up);
    const keepFrom = Math.max(0, nextC + 1 - half - base);
    if (keepFrom > 0) {
      hist.copyWithin(0, keepFrom, this.used);
      this.used -= keepFrom;
      this.base += keepFrom;
    }
    return true;
  }
}
registerProcessor("p", P);
