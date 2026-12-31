/* The Flow Bar: the dark-glass Siri-wave pill from flow.py, painted on a canvas inside a transparent,
   click-through window the app opens above the taskbar. The app sends
     {"cmd": "state", "state": "recording"|"busy"|"done"|"info"|"warning"|"error"|"hidden", "title", "subtitle", "ui"}
     {"cmd": "level", "v": 0..1}                         the microphone loudness (the wave follows it)
   The app decides when a state has lingered long enough and sends "hidden"; the page fades with the
   same curves and slides as the original. The current state is mirrored into the window title so that a
   test outside the app can read what the bar shows. */
(() => {
  "use strict";
  const W = 388, H = 58, MARGIN = 26, SLIDE_PX = 10;      // flow.py's geometry: the pill and its glow margin
  const LINGER = {};                                     // decided by the app; kept here only for reference
  const GLASS_TOP = "rgba(24,22,38,0.933)", GLASS_BOTTOM = "rgba(12,11,22,0.965)";
  const SUBTEXT = "#b7b4d4";
  const CYAN = "#2ccbef", VIOLET = "#8b73ff", ROSE = "#ff5d8f";
  const RED = ["#ff6b86", "#ff2d55"], GREEN = ["#4be39a", "#16b368"], AMBER = ["#ffd166", "#f29e0c"];
  const FA_DIGITS = str => String(str).replace(/\d/g, d => "۰۱۲۳۴۵۶۷۸۹"[d]);

  const cv = document.getElementById("cv"), wrap = document.getElementById("wrap");
  const titleEl = document.getElementById("title"), subEl = document.getElementById("sub"), textEl = document.getElementById("text");
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  cv.width = 440 * dpr; cv.height = 110 * dpr;
  const ctx = cv.getContext("2d");

  const bar = {
    state: "hidden", title: "", subtitle: "", ui: "fa", started: 0, lastSec: -1,
    smooth: 0, waveMix: 0, phase: 0, spin: 0, lastTs: 0, level: 0, running: false,
  };

  const accent = () => ({ recording: [ROSE, RED[1]], busy: [CYAN, VIOLET], done: GREEN, warning: AMBER, error: RED, info: [CYAN, VIOLET] }[bar.state] || [VIOLET, CYAN]);
  const rgba = (hex, a) => {
    const n = parseInt(hex.slice(1), 16);
    return `rgba(${n >> 16 & 255},${n >> 8 & 255},${n & 255},${a})`;
  };
  const roundRect = (x, y, w, h, r) => { ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r); ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath(); };

  // ---- states ------------------------------------------------------------------------------------
  function apply(st, title, subtitle, ui) {
    if (ui) { bar.ui = ui; document.documentElement.lang = ui; document.documentElement.dir = ui === "fa" ? "rtl" : "ltr"; }
    if (st === "hidden") { fadeOut(); return; }
    const prev = bar.state;
    bar.state = st; bar.title = title || ""; bar.subtitle = subtitle || ""; bar.lastSec = -1;
    if (st === "recording" && prev !== "recording") { bar.started = performance.now(); bar.smooth = 0; }
    if (!bar.running) {                                      // appears: fades in and rises
      wrap.classList.remove("out"); wrap.classList.add("shown");
      bar.running = true; bar.lastTs = performance.now();
      requestAnimationFrame(frame);
    }
    renderText();
    syncTitle();
  }

  function fadeOut() {
    if (!bar.running) return;
    wrap.classList.remove("shown"); wrap.classList.add("out");
    bar.state = "hidden";
    syncTitle();
    setTimeout(() => { bar.running = false; wrap.classList.remove("out"); }, 260);
  }

  function syncTitle() {
    document.title = `talky-bar:${bar.state}:${bar.title}:${bar.subtitle}`;
  }

  function renderText() {
    const sub = currentSub();
    titleEl.textContent = bar.title;
    subEl.textContent = sub;
    textEl.classList.toggle("single", !sub);
    textEl.classList.toggle("wave", bar.waveMix > 0.03);
  }

  function currentSub() {
    if (bar.state !== "recording") return bar.subtitle;
    const secs = Math.max(0, Math.floor((performance.now() - bar.started) / 1000));
    const mm = String(Math.floor(secs / 60)), ss = String(secs % 60).padStart(2, "0");
    const clock = bar.ui === "fa" ? `${FA_DIGITS(mm)}:${FA_DIGITS(ss)}` : `${mm}:${ss}`;
    return bar.subtitle ? `${clock}  ·  ${bar.subtitle}` : clock;
  }

  // ---- the frame loop: flow.py's physics --------------------------------------------------------
  function frame() {
    if (!bar.running) return;
    const now = performance.now();
    const dt = Math.min(0.06, Math.max(0.001, (now - bar.lastTs) / 1000));
    bar.lastTs = now;
    let target;
    if (bar.state === "recording") {
      const lv = Math.min(1, Math.sqrt(Math.max(bar.level, 0)) * 2.5);
      bar.smooth += (lv - bar.smooth) * Math.min(1, dt * (lv > bar.smooth ? 18 : 7));  // fast attack, silky decay
      bar.phase += dt * (4.8 + bar.smooth * 3.8);
      target = 1;
    } else if (bar.state === "busy") {
      bar.smooth += (0.28 - bar.smooth) * Math.min(1, dt * 5);
      bar.phase += dt * 3.2;
      bar.spin = (bar.spin + dt * 260) % 360;
      target = 0.92;
    } else {
      bar.smooth += (0 - bar.smooth) * Math.min(1, dt * 8);
      bar.phase += dt * 2;
      target = 0;
    }
    const wasWavy = bar.waveMix > 0.03;
    bar.waveMix += (target - bar.waveMix) * Math.min(1, dt * 10);
    if ((bar.waveMix > 0.03) !== wasWavy) textEl.classList.toggle("wave", bar.waveMix > 0.03);
    if (bar.state === "recording") {
      const secs = Math.floor((now - bar.started) / 1000);
      if (secs !== bar.lastSec) { bar.lastSec = secs; subEl.textContent = currentSub(); }
    }
    paint();
    requestAnimationFrame(frame);
  }

  // ---- painting (flow.py's paintEvent) ---------------------------------------------------------
  function paint() {
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, 440, 110);
    const pill = { x: MARGIN, y: MARGIN, w: W, h: H, r: H / 2 };
    const right = pill.x + pill.w, bottom = pill.y + pill.h, cy = pill.y + pill.h / 2;
    const [a, b] = accent();

    // soft dark drop shadow
    ctx.save();
    ctx.shadowColor = "rgba(5,4,14,0.55)"; ctx.shadowBlur = 16; ctx.shadowOffsetY = 9;
    ctx.fillStyle = "rgba(5,4,14,1)";
    roundRect(pill.x, pill.y, pill.w, pill.h, pill.r); ctx.fill();
    ctx.restore();

    // state-tinted ambient bloom under the pill
    const bloomA = 34 + (bar.state === "recording" ? bar.smooth * 28 : 0);
    const bloom = ctx.createRadialGradient(pill.x + pill.w / 2, bottom - 4, 0, pill.x + pill.w / 2, bottom - 4, pill.w * 0.42);
    bloom.addColorStop(0, rgba(a, bloomA / 255)); bloom.addColorStop(1, rgba(a, 0));
    ctx.save(); ctx.translate(pill.x + pill.w / 2, bottom - 4); ctx.scale(1, 24 / (pill.w * 0.42)); ctx.translate(-(pill.x + pill.w / 2), -(bottom - 4));
    ctx.fillStyle = bloom; ctx.beginPath(); ctx.arc(pill.x + pill.w / 2, bottom - 4, pill.w * 0.42, 0, Math.PI * 2); ctx.fill();
    ctx.restore();

    // glass body, clipped to the pill
    ctx.save();
    roundRect(pill.x, pill.y, pill.w, pill.h, pill.r); ctx.clip();
    const bg = ctx.createLinearGradient(0, pill.y, 0, bottom);
    bg.addColorStop(0, GLASS_TOP); bg.addColorStop(1, GLASS_BOTTOM);
    ctx.fillStyle = bg; ctx.fillRect(pill.x, pill.y, pill.w, pill.h);
    const washA = Math.round(36 * Math.max(bar.waveMix, 0.25));
    const wash = ctx.createRadialGradient(pill.x + 86, cy, 0, pill.x + 86, cy, 135);
    wash.addColorStop(0, rgba(a, washA / 255)); wash.addColorStop(0.55, rgba(b, Math.floor(washA / 2) / 255)); wash.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = wash; ctx.fillRect(pill.x, pill.y, pill.w, pill.h);
    const sheen = ctx.createLinearGradient(0, pill.y, 0, pill.y + H * 0.48);   // top glass specular sheen
    sheen.addColorStop(0, "rgba(255,255,255,0.094)"); sheen.addColorStop(1, "rgba(255,255,255,0)");
    ctx.fillStyle = sheen; ctx.fillRect(pill.x, pill.y, pill.w, H * 0.48);
    ctx.restore();

    // crisp outer rim with a tinted shimmer
    const rim = ctx.createLinearGradient(pill.x, pill.y, right, bottom);
    rim.addColorStop(0, "rgba(255,255,255,0.188)"); rim.addColorStop(0.45, rgba(a, 68 / 255)); rim.addColorStop(1, "rgba(255,255,255,0.11)");
    ctx.lineWidth = 1.15; ctx.strokeStyle = rim;
    roundRect(pill.x + 0.5, pill.y + 0.5, pill.w - 1, pill.h - 1, pill.r - 0.5); ctx.stroke();

    const indCx = right - 28;
    indicator(indCx, cy, a, b);
    if (bar.waveMix > 0.03) waves({ x: pill.x + 16, y: pill.y + 8, w: 158, h: H - 16 });
  }

  function indicator(cx, cy, a, b) {
    ctx.save();
    if (bar.state === "recording") {
      const haloR = 11 + bar.smooth * 9 + Math.sin(bar.phase * 0.8) * 1.2;
      const halo = ctx.createRadialGradient(cx, cy, 0, cx, cy, haloR);
      halo.addColorStop(0, rgba(ROSE, 135 / 255)); halo.addColorStop(0.55, rgba(RED[1], 55 / 255)); halo.addColorStop(1, rgba(ROSE, 0));
      ctx.fillStyle = halo; ctx.beginPath(); ctx.arc(cx, cy, haloR, 0, Math.PI * 2); ctx.fill();
      const pulse = (bar.phase * 0.28) % 1;                                    // expanding outer pulse ring
      const ringR = 7.5 + pulse * (9 + bar.smooth * 5), ringA = (1 - pulse) * (70 + bar.smooth * 90) / 255;
      ctx.lineWidth = 1.3; ctx.strokeStyle = rgba(ROSE, ringA);
      ctx.beginPath(); ctx.arc(cx, cy, ringR, 0, Math.PI * 2); ctx.stroke();
      const dotR = 6.8 + bar.smooth * 1.2;                                     // glowing core dot
      const dot = ctx.createRadialGradient(cx - 1.5, cy - 1.8, 0, cx - 1.5, cy - 1.8, 7.5);
      dot.addColorStop(0, "#ffb3c9"); dot.addColorStop(0.45, ROSE); dot.addColorStop(1, RED[1]);
      ctx.fillStyle = dot; ctx.beginPath(); ctx.arc(cx, cy, dotR, 0, Math.PI * 2); ctx.fill();
    } else if (bar.state === "busy") {
      ctx.lineWidth = 2.4; ctx.lineCap = "round";
      if (ctx.createConicGradient) {                                           // sleek spinning conical ring
        const ring = ctx.createConicGradient(bar.spin * Math.PI / 180, cx, cy);
        ring.addColorStop(0, CYAN); ring.addColorStop(0.45, rgba(VIOLET, 190 / 255)); ring.addColorStop(0.75, rgba(VIOLET, 0)); ring.addColorStop(1, CYAN);
        ctx.strokeStyle = ring;
        ctx.beginPath(); ctx.arc(cx, cy, 11.5, 0, Math.PI * 2); ctx.stroke();
      } else {                                                                 // older engines: a plain ring with a bright arc
        ctx.strokeStyle = rgba(VIOLET, 120 / 255);
        ctx.beginPath(); ctx.arc(cx, cy, 11.5, 0, Math.PI * 2); ctx.stroke();
        const s = bar.spin * Math.PI / 180;
        ctx.strokeStyle = CYAN;
        ctx.beginPath(); ctx.arc(cx, cy, 11.5, s, s + Math.PI * 1.2); ctx.stroke();
      }
      const dotR = 3.2 + 0.9 * Math.sin(bar.phase * 1.1);                      // pulsing tiny center dot
      ctx.fillStyle = CYAN; ctx.beginPath(); ctx.arc(cx, cy, dotR, 0, Math.PI * 2); ctx.fill();
    } else {
      const glow = ctx.createRadialGradient(cx, cy, 0, cx, cy, 16);            // miniature glowing badge with a vector icon
      glow.addColorStop(0, rgba(a, 95 / 255)); glow.addColorStop(1, rgba(a, 0));
      ctx.fillStyle = glow; ctx.beginPath(); ctx.arc(cx, cy, 16, 0, Math.PI * 2); ctx.fill();
      const bg = ctx.createLinearGradient(cx - 11, cy - 11, cx + 11, cy + 11);
      bg.addColorStop(0, a); bg.addColorStop(1, b);
      ctx.fillStyle = bg; ctx.beginPath(); ctx.arc(cx, cy, 11.5, 0, Math.PI * 2); ctx.fill();
      ctx.lineWidth = bar.state === "done" ? 2.3 : 2.2; ctx.lineCap = "round"; ctx.lineJoin = "round"; ctx.strokeStyle = "#fff";
      ctx.beginPath();
      if (bar.state === "done") { ctx.moveTo(cx - 4.8, cy + 0.3); ctx.lineTo(cx - 1.3, cy + 3.8); ctx.lineTo(cx + 5, cy - 3.6); }
      else if (bar.state === "error") { ctx.moveTo(cx - 3.8, cy - 3.8); ctx.lineTo(cx + 3.8, cy + 3.8); ctx.moveTo(cx + 3.8, cy - 3.8); ctx.lineTo(cx - 3.8, cy + 3.8); }
      else if (bar.state === "warning") { ctx.moveTo(cx, cy - 4.6); ctx.lineTo(cx, cy + 1); ctx.moveTo(cx, cy + 4.3); ctx.lineTo(cx, cy + 4.6); }
      else { ctx.moveTo(cx, cy - 4.5); ctx.lineTo(cx, cy - 3.8); ctx.moveTo(cx, cy - 1); ctx.lineTo(cx, cy + 4.6); }
      ctx.stroke();
    }
    ctx.restore();
  }

  // Four layered glowing Siri-style harmonic ribbons, tapered smoothly at both ends.
  function waves(rect) {
    const midY = rect.y + rect.h / 2, maxAmp = rect.h * 0.46 * (0.28 + bar.smooth * 0.72) * bar.waveMix;
    if (maxAmp < 0.4) return;
    const ribbons = bar.state === "recording"
      ? [[CYAN, 2.2, 0.0, 1.0, 0.92, 2.1], [VIOLET, 3.0, 1.7, 1.28, 0.8, 2.0], [ROSE, 1.8, 3.1, 0.82, 0.96, 2.2], ["#ffffff", 2.6, 0.8, 1.12, 0.48, 1.2]]
      : [[CYAN, 1.9, 0.0, 0.85, 0.78, 2.0], [VIOLET, 2.5, 1.9, 1.05, 0.72, 1.9], ["#5da8ff", 1.5, 3.4, 0.7, 0.82, 1.8], ["#ffffff", 2.2, 0.9, 0.95, 0.36, 1.0]];
    const steps = 52;
    ctx.save(); ctx.lineCap = "round"; ctx.lineJoin = "round";
    const horizon = ctx.createLinearGradient(rect.x, 0, rect.x + rect.w, 0);   // subtle center horizon line fading at the edges
    horizon.addColorStop(0, "rgba(255,255,255,0)"); horizon.addColorStop(0.5, `rgba(255,255,255,${Math.round(28 * bar.waveMix) / 255})`); horizon.addColorStop(1, "rgba(255,255,255,0)");
    ctx.lineWidth = 1; ctx.strokeStyle = horizon; ctx.beginPath(); ctx.moveTo(rect.x, midY); ctx.lineTo(rect.x + rect.w, midY); ctx.stroke();
    for (const [color, freq, phOff, spd, ampScale, coreW] of ribbons) {
      ctx.beginPath();
      for (let i = 0; i <= steps; i++) {
        const u = i / steps;
        const env = Math.pow(Math.sin(u * Math.PI), 1.45);                    // bell envelope: seamless taper at both ends
        const angle = u * freq * Math.PI * 2 - bar.phase * spd + phOff;
        const y = (Math.sin(angle) + 0.25 * Math.sin(angle * 2 + 0.7)) * maxAmp * ampScale * env;
        const x = rect.x + u * rect.w;
        if (i === 0) ctx.moveTo(x, midY + y); else ctx.lineTo(x, midY + y);
      }
      ctx.lineWidth = coreW + 4.4; ctx.strokeStyle = rgba(color, Math.round(72 * bar.waveMix) / 255); ctx.stroke();   // soft outer glow
      ctx.lineWidth = coreW; ctx.strokeStyle = rgba(color, Math.round(220 * bar.waveMix) / 255); ctx.stroke();        // crisp bright core
    }
    ctx.restore();
  }

  // ---- the app's messages ------------------------------------------------------------------------
  function handle(m) {
    if (!m || typeof m !== "object") return;
    if (m.cmd === "level") { bar.level = Math.max(0, Number(m.v) || 0); return; }
    if (m.cmd === "state") apply(String(m.state || "hidden"), m.title, m.subtitle, m.ui);
  }
  if (window.__TAURI__ && window.__TAURI__.event) {
    window.__TAURI__.event.listen("talky-bar", ev => handle(ev.payload)).then(() => { document.title = "talky-bar:hidden::"; });
  }
  // a test harness can drive the page without the app
  window.__bar = handle;
  document.title = "talky-bar:hidden::";
})();
