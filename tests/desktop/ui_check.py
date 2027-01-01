#!/usr/bin/env python3
"""Desktop window (desktop/ui) against a mocked Rust backend, in headless Chromium.

The window's logic — the shell with its own title bar and the foldable rail, the five views, the 3-step
first-run wizard, the model manager and its downloads, the interface languages, the "model not installed"
offer, the recording deck and its shortcuts, the Voices view, files dropped on the window, updates — runs
exactly as in the app; only the Tauri bridge is replaced:
`invoke` answers from a fixture, `listen` hands out the callback the real backend would call (so the test
can deliver the app's messages) and the window object records what the title bar asks of it.

    python3 tests/desktop/ui_check.py
"""
import functools
import http.server
import json
import os
import sys
import threading

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UI = os.path.join(ROOT, "desktop", "ui")
PORT = 8768
results = []


def shot(page, name):
    """UI_CHECK_SHOTS=<dir>: a screenshot of the window at this point (for looking at a design)"""
    if os.environ.get("UI_CHECK_SHOTS"):
        page.wait_for_timeout(450)  # let the step's entrance animation finish
        os.makedirs(os.environ["UI_CHECK_SHOTS"], exist_ok=True)
        page.screenshot(path=os.path.join(os.environ["UI_CHECK_SHOTS"], f"{name}.png"))


def badge_inside(page):
    """the word and recordings counters lie inside their sidebar row (the shared sheet's absolute badge pulled them over the brand)"""
    return page.evaluate("""() => ['count', 'voiceCount'].every(id => { const e = document.getElementById(id), r = e.getBoundingClientRect(), p = e.parentElement.getBoundingClientRect();
      return r.width > 0 && r.left >= p.left - 1 && r.right <= p.right + 1 && r.top >= p.top - 1 && r.bottom <= p.bottom + 1; })""")


def check(name, ok, info=""):
    results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + name + (f" — {info}" if info else ""), flush=True)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Quiet, directory=UI))
threading.Thread(target=server.serve_forever, daemon=True).start()

# the backend's messages are delivered through the callback the window registers with listen()
MOCK = r"""
window.__mock = { ls: {}, state: null, calls: [], win: [], dialog: [], max: false, recordings: null, upd: [] };
window.__TAURI__ = {
  core: { invoke: async (cmd, args) => {
    window.__mock.calls.push([cmd, args]);
    const m = window.__mock, s = m.state;
    const emit = (kind, extra) => setTimeout(() => (m.ls.talky || []).forEach(cb => cb({ payload: Object.assign({ kind }, extra) })), 0);
    switch (cmd) {
      case "get_state": return JSON.parse(JSON.stringify(s));
      case "set_settings": Object.assign(s.settings, args.patch); return JSON.parse(JSON.stringify(s.settings));
      case "mic_devices": return ["Fake Microphone", "Stereo Mix (Realtek High Definition Audio)"];
      case "mic_test_start": setTimeout(() => emit("mic-level", { level: 0.5 }), 100); setTimeout(() => emit("mic-level", { level: -1 }), 600); return null;
      case "mic_test_stop": return null;
      case "list_recordings": { let r = JSON.parse(JSON.stringify(m.recordings || [])); if (args.q) r = r.filter(v => (v.name + " " + (v.label || "")).toLowerCase().includes(args.q.toLowerCase())); return r; }
      case "list_texts": { let t = JSON.parse(JSON.stringify(m.texts || [])); if (args.q) t = t.filter(x => (x.name + " " + (x.label || "") + " " + (x.preview || "")).toLowerCase().includes(args.q.toLowerCase())); return t; }
      case "save_text_into": { const ext = args.ext || "txt", name = args.stem + "." + ext, path = "/tmp/Talky/texts/" + name; m.texts = m.texts || []; m.texts.unshift({ name, path, bytes: args.text.length, modified: Date.now(), star: false, label: "", kind: ext, preview: args.text.slice(0, 60), full: args.text }); return path; }
      case "read_text": { const t = (m.texts || []).find(x => x.path === args.path); return t ? t.full : null; }
      case "delete_texts": m.texts = (m.texts || []).filter(t => !args.paths.includes(t.path)); return null;
      case "lib_set": { m.lib = m.lib || []; m.lib.push([args.path, args.patch]); for (const list of [m.recordings || [], m.texts || []]) { const it = list.find(x => x.path === args.path); if (it) Object.assign(it, args.patch); } return null; }
      case "open_texts": case "open_text": m.opened = (m.opened || 0) + 1; return null;
      case "lock_state": return !!m.locked;
      case "unlock": if (args.pin === "1234") { m.locked = false; return true; } return false;
      case "set_pin": { if (args.current && args.current !== "1234") throw new Error("the current PIN is not right"); if ((args.newPin || "").length < 4) throw new Error("a PIN has at least four digits"); m.state.hasPin = true; m.locked = false; return null; }
      case "remove_pin": { if (args.current !== "1234") throw new Error("the current PIN is not right"); m.state.hasPin = false; m.locked = false; return null; }
      case "usage_stats": return { days: [{ day: "2026-12-26", sec: 0, words: 0 }, { day: "2026-12-27", sec: 0, words: 0 }, { day: "2026-12-28", sec: 0, words: 0 }, { day: "2026-12-29", sec: 0, words: 0 }, { day: "2026-12-30", sec: 125, words: 300 }, { day: "2026-12-31", sec: 0, words: 0 }, { day: "2027-01-01", sec: 40, words: 90 }], daysUsed: 2, totalSec: 165, totalWords: 390 };
      case "captions_toggle": m.captions = !m.captions; return !!m.captions;
      case "import_file": { m.imports = m.imports || []; m.imports.push(args.path); const name = args.path.split("/").pop().replace(/\.[^.]+$/, "") + ".wav", path = "/tmp/Talky/recordings/" + name; m.recordings.push({ name, path, bytes: 960044, secs: 3.0, modified: Date.now() }); return path; }
      case "delete_recordings": m.recordings = (m.recordings || []).filter(v => !args.paths.includes(v.path)); return null;
      case "open_recordings": m.opened = (m.opened || 0) + 1; return null;
      case "update_download": m.upd.push("download"); return null;
      case "update_install": m.upd.push("install"); return null;
      case "update_open": m.upd.push("open"); return null;
      case "read_wav": {  // three seconds of silence, 16 kHz mono PCM: a valid WAV the page can play
        const n = 48000, b = new Uint8Array(44 + n * 2), v = new DataView(b.buffer), w = (o, s) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
        w(0, "RIFF"); v.setUint32(4, 36 + n * 2, true); w(8, "WAVE"); w(12, "fmt "); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
        v.setUint32(24, 16000, true); v.setUint32(28, 32000, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); w(36, "data"); v.setUint32(40, n * 2, true);
        return Array.from(b);
      }
      case "download_model": {
        const file = args.file; s.downloads = s.downloads.filter(d => d.file !== file);
        if (m.failNext) {  // the test asks for a failing download
          m.failNext = false; const tr = { file, state: "failed", current: "", bytes: 0, total: 0, error: "HTTP 503" }; s.downloads.push(tr);
          emit("download-state", { file, state: "failed", text: "HTTP 503" }); return null;
        }
        const tr = { file, state: "queued", current: "", bytes: 0, total: 0, error: "", pct: 0, timers: [] }; s.downloads.push(tr);
        emit("download-state", { file, state: "queued" });
        // the transfer runs step by step (10 % every 350 ms, then verification and done); pause stops its
        // timers and resume continues from where it was — slow enough for a person to click Pause
        const later = (ms, fn) => tr.timers.push(setTimeout(fn, ms));
        const finish = () => {
          tr.state = "done"; emit("download-state", { file, state: "done" });
          const pack = s.packs.find(p => p.file === file); pack.stored = true; pack.ok = true; pack.bytes = 38257705;
          s.aux.forEach(a => { a.stored = true; a.ok = true; a.bytes = a.mb * 1e6; });
          s.downloads = []; emit("models", {});
        };
        const step = () => {
          if (tr.pct === 0) { tr.state = "downloading"; emit("download-state", { file, state: "downloading" }); }
          tr.pct = Math.min(tr.pct + 10, 90); tr.current = file; tr.bytes = Math.round(38e6 * tr.pct / 100); tr.total = 38e6;
          emit("progress", { file, bytes: tr.bytes, total: tr.total });
          if (tr.pct < 90) later(350, step);
          else later(350, () => { tr.state = "verifying"; emit("download-state", { file, state: "verifying" }); later(400, finish); });
        };
        later(30, step);
        return null;
      }
      case "pause_download": {
        const tr = s.downloads.find(d => d.file === args.file);
        if (tr) { tr.timers.forEach(clearTimeout); tr.timers = []; tr.state = "paused"; emit("download-state", { file: args.file, state: "paused" }); }
        return null;
      }
      case "cancel_download": {
        const tr = s.downloads.find(d => d.file === args.file); if (tr && tr.timers) { tr.timers.forEach(clearTimeout); tr.timers = []; } s.downloads = s.downloads.filter(d => d.file !== args.file);
        emit("download-state", { file: args.file, state: "cancelled" }); return null;
      }
      case "start_recording": {
        emit("status", { kind: "loading", lang: "en" }); emit("recording-state", { recording: true });
        emit("status", { kind: "recording", lang: "en" });
        emit("events", { id: 1, reset: false, lang: "en", events: [{ type: "commit", words: [{ text: "And", start: 0, end: 0.3 }] }] });
        setTimeout(() => { emit("recording-state", { recording: false }); emit("stopped", { id: 1, text: "And so my fellow Americans", lang: "en", dur: 2.7, path: "/tmp/Talky/recordings/one.wav" }); }, 300);
        return 1;
      }
      default: return null;
    }
  } },
  event: { listen: async (name, cb) => { (window.__mock.ls[name] ||= []).push(cb); return 0; } },
  dialog: { open: async () => { window.__mock.dialog.push("open"); return null; }, save: async () => null },
  // the window object of the title bar: every call is recorded; the resize callback lets the test change the maximized state
  window: { getCurrentWindow: () => { const m = window.__mock; return {
    minimize: async () => { m.win.push("minimize"); }, toggleMaximize: async () => { m.win.push("toggleMaximize"); m.max = !m.max; },
    close: async () => { m.win.push("close"); }, startDragging: async () => { m.win.push("startDragging"); },
    isMaximized: async () => m.max, onResized: async cb => { m.resized = cb; return () => {}; } }; } },
};
"""


def fixture():
    m = json.load(open(os.path.join(ROOT, "desktop", "models.json"), encoding="utf-8"))
    return {
        "settings": {"lang": "auto", "ui": "fa", "finalPass": False, "holdKey": "Ctrl+Alt+Space", "toggleKey": "Ctrl+Alt+R", "insertMode": "paste",
                     "mic": "", "closeToTray": True, "autoInsert": False, "keepAudio": True, "threads": 0, "theme": "system", "lastLang": "en", "flowBar": True, "onboarded": False, "updatesAuto": True,
                     "keepAudioMinSec": 60, "keepAudioUnit": "min", "autoDeleteDays": 0, "textsDir": "", "voiceCmds": True, "voiceCmdPhrases": {},
                     "captions": False, "captionSize": 22, "skipSilence": False, "timeMarks": False, "highContrast": False, "uiScale": 100, "lockHash": "", "lockSalt": "",
                     "recordingsDir": "", "font": "", "sound": True, "autostart": False, "autostartHidden": True, "railCollapsed": False},
        "packs": [{"file": p["file"], "fa": p["fa"], "en": p["en"], "langs": p["langs"], "mb": p["mb"], "stored": False, "bytes": 0, "pinned": True, "ok": False, "problem": None} for p in m["models"]],
        "aux": [{"name": k, "mb": v, "stored": False, "bytes": 0, "sha256": None, "pinned": True, "ok": False, "problem": None} for k, v in m["aux"].items()],
        "recording": False, "starting": False, "last": {"text": "", "lang": "en", "wav": None, "dur": 0},
        "version": "1.0.2", "platform": "linux", "engineVersion": 1, "dataDir": "/tmp/Talky", "modelsDir": "/tmp/Talky/models", "recordingsDir": "/tmp/Talky/recordings", "textsDir": "/tmp/Talky/texts", "hasPin": False, "autostartOn": False,
        "modelSrc": [m["src"]["hf"], m["src"]["gh"]],
        "langs": sorted([{"code": c, "name": n} for c, n in m["names"].items()], key=lambda l: l["name"].lower()),
        "downloads": [],
    }


def open_window(browser, state, ui=None):
    ctx = browser.new_context(viewport={"width": 1100, "height": 760})
    ctx.add_init_script(MOCK + "\nwindow.__mock.state = JSON.parse(" + json.dumps(json.dumps(state, ensure_ascii=False)) + ");\nwindow.__mock.recordings = " + json.dumps([
        {"name": "1735736400000.wav", "path": "/tmp/Talky/recordings/1735736400000.wav", "bytes": 960044, "secs": 30.0, "modified": 1735736400000, "star": False, "label": ""},
        {"name": "1735736700000.wav", "path": "/tmp/Talky/recordings/1735736700000.wav", "bytes": 1920044, "secs": 60.0, "modified": 1735736700000, "star": False, "label": ""}]) + ";\nwindow.__mock.texts = " + json.dumps([
        {"name": "2026-12-30_10-00-00.txt", "path": "/tmp/Talky/texts/2026-12-30_10-00-00.txt", "bytes": 420, "modified": 1735539600000, "star": True, "label": "meeting notes", "kind": "txt", "preview": "Notes of the weekly meeting", "full": "Notes of the weekly meeting: the release ships on Friday."},
        {"name": "holiday.mp4.srt", "path": "/tmp/Talky/texts/holiday.srt", "bytes": 210, "modified": 1735453200000, "star": False, "label": "", "kind": "srt", "preview": "1", "full": "1\n00:00:00,000 --> 00:00:02,000\nHello\n"}]) + ";")
    if ui:
        ctx.add_init_script(f"try {{ localStorage.setItem('talky.ui', {json.dumps(ui)}); }} catch {{}}")
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"http://127.0.0.1:{PORT}/index.html")
    page.wait_for_function("() => window.__mock && (window.__mock.ls.talky || []).length === 1 && (document.getElementById('brandChip')?.textContent.length > 3)", timeout=30000)
    return ctx, page, errors


def emit(page, kind, payload=None, **extra):
    page.evaluate("([kind, extra]) => (window.__mock.ls.talky || []).forEach(cb => cb({ payload: Object.assign({ kind }, extra) }))", [kind, {**(payload or {}), **extra}])


def calls(page, cmd):
    return page.evaluate("c => window.__mock.calls.filter(x => x[0] === c)", cmd)


def view_active(page, name):
    return page.evaluate("n => document.getElementById('view-' + n).classList.contains('active')", name)


# ---- the Subtitles player: headless Chromium has no H.264, so the video element is given a "playing" state
#      the controls can drive: play () / pause () change it and fire the media events, currentTime and duration
#      answer from the fixture, and fullscreen asks are recorded (the wrapper, never the <video>)
FAKE_VIDEO = r"""() => {
  const v = document.getElementById('subVideo'), m = window.__mock;
  Object.assign(m, { fs: [], fse: 0, fsEl: null, playing: false, t: 0, plays: 0, pauses: 0, cmPrevented: null });
  Object.defineProperty(document, 'fullscreenElement', { configurable: true, get: () => m.fsEl });
  Element.prototype.requestFullscreen = function () { m.fs.push(this.id || this.tagName); m.fsEl = this; setTimeout(() => document.dispatchEvent(new Event('fullscreenchange')), 0); return Promise.resolve(); };
  Document.prototype.exitFullscreen = function () { m.fse++; m.fsEl = null; setTimeout(() => document.dispatchEvent(new Event('fullscreenchange')), 0); return Promise.resolve(); };
  Object.defineProperty(v, 'paused', { configurable: true, get: () => !m.playing });
  Object.defineProperty(v, 'ended', { configurable: true, get: () => false });
  Object.defineProperty(v, 'duration', { configurable: true, get: () => 8.5 });
  Object.defineProperty(v, 'currentTime', { configurable: true, get: () => m.t, set: x => { m.t = x; } });
  Object.defineProperty(v, 'buffered', { configurable: true, get: () => ({ length: 1, start: () => 0, end: () => 5 }) });
  v.play = () => { m.playing = true; m.plays++; v.dispatchEvent(new Event('play')); v.dispatchEvent(new Event('playing')); return Promise.resolve(); };
  v.pause = () => { m.playing = false; m.pauses++; v.dispatchEvent(new Event('pause')); };
  // a poster picture, so the screenshots show the subtitles and the controls over an image
  v.poster = 'data:image/svg+xml;utf8,' + encodeURIComponent("<svg xmlns='http://www.w3.org/2000/svg' width='960' height='540'><defs><linearGradient id='s' x1='0' y1='0' x2='0' y2='1'><stop offset='0' stop-color='#7fb4e8'/><stop offset='1' stop-color='#e8d7b5'/></linearGradient></defs><rect width='960' height='540' fill='url(#s)'/><circle cx='760' cy='150' r='60' fill='#fff3c4'/><path d='M0 400 L220 250 L420 380 L600 300 L780 420 L960 340 L960 540 L0 540 Z' fill='#5f8a5a'/><path d='M0 470 L300 380 L520 450 L760 390 L960 460 L960 540 L0 540 Z' fill='#3f6b3d'/></svg>");
  // the app's own listener runs first: a later one sees whether the WebView's menu was switched off
  document.getElementById('subCues').addEventListener('contextmenu', e => { m.cmPrevented = e.defaultPrevented; });
  v.dispatchEvent(new Event('durationchange')); v.dispatchEvent(new Event('progress'));
}"""
def qclick(page, selector):
    """a click on an element the window may not have yet: nothing happens then (so a check made before a
    change fails on its own, instead of waiting for the element)"""
    page.evaluate("s => { const el = document.querySelector(s); if (el) el.click(); }", selector)


def cue_at(page, i):
    """the place of a cue's row: [x, y] of its main button's middle"""
    return page.evaluate("i => { const r = document.querySelector(`#subCues .sub-cue[data-i='${i}'] .sub-cue-main`).getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }", i)


def video_state(page):
    return page.evaluate("() => ({ playing: window.__mock.playing, t: window.__mock.t, plays: window.__mock.plays, pauses: window.__mock.pauses, rate: document.getElementById('subVideo').playbackRate, muted: document.getElementById('subVideo').muted, volume: document.getElementById('subVideo').volume })")


with sync_playwright() as p:
    browser = p.chromium.launch()

    # ---- first run: the 3-step wizard — welcome and language, the microphone test, ready
    ctx, page, errors = open_window(browser, fixture())
    page.wait_for_selector("#wizardOverlay.open")
    first = page.evaluate("""() => [document.querySelector('[data-wz="0"]').classList.contains('active'), document.querySelectorAll('#wizardOverlay .wz-pane').length,
        document.getElementById('wz1Title').textContent, document.getElementById('wzNext').textContent, document.getElementById('wzSkip').textContent,
        document.getElementById('wzBack').classList.contains('hidden'), document.getElementById('wzFooter').classList.contains('solo'), document.getElementById('wzHelloSvg').classList.contains('is-playing'),
        document.getElementById('wzHelloReplay').dir, document.querySelectorAll('[data-wz-lang]').length, document.querySelector('[data-wz-lang="fa"]').classList.contains('sel')]""")
    check("first run opens the wizard on step 1: welcome, three steps, Next alone in the footer, Skip on top, the calligraphy writing left to right",
          first[0] and first[1] == 3 and first[2] == "به تاکی خوش آمدی" and first[3] == "ادامه" and first[4] == "رد کردن" and first[5] and first[6] and first[7] and first[8] == "ltr" and first[9] == 3 and first[10], f"{first}")
    check("the window shows its version in the title bar and the rail", page.inner_text("#winTitle") == "Talky — v1.0.2 · Linux" and page.inner_text("#brandChip") == "v1.0.2 · استودیو", f"{page.inner_text('#winTitle')!r} / {page.inner_text('#brandChip')!r}")
    shot(page, "wizard-1")
    check("the window has no frame of its own: the shell fills it", page.evaluate("() => { const b = getComputedStyle(document.body), s = document.getElementById('shell').getBoundingClientRect(); return parseFloat(b.paddingLeft) === 0 && Math.round(s.width) === innerWidth && Math.round(s.height) === innerHeight; }"))
    page.click("[data-wz-lang='ru']")
    page.wait_for_function("() => document.documentElement.lang === 'ru'")
    page.wait_for_timeout(300)
    check("choosing a language translates the whole window at once (Russian)", page.inner_text("#navModelsLbl").strip() == "Модели" and page.get_attribute("#recordBtn", "aria-label") == "Начать запись" and page.inner_text("#stageTitle") == "Голосовая студия" and page.evaluate("() => window.__mock.state.settings.ui") == "ru", f"{page.inner_text('#navModelsLbl')!r} / {page.get_attribute('#recordBtn', 'aria-label')!r}")
    page.click("[data-wz-lang='en']")
    page.wait_for_function("() => document.documentElement.lang === 'en'")
    page.wait_for_timeout(200)
    page.click("#wzNext"); page.wait_for_timeout(200)
    two = page.evaluate("""() => [document.querySelector('[data-wz="1"]').classList.contains('active'), document.getElementById('wz2Title').textContent, document.getElementById('wzBack').classList.contains('hidden'),
        document.querySelectorAll('#wzDots .dot-pill.done').length, document.querySelectorAll('#wzDots .dot-pill.active').length, document.querySelectorAll('#wzMicPick [data-v]').length, document.getElementById('obMicTest').textContent, document.getElementById('obMicSub').textContent]""")
    check("step 2: the microphone picker is the app's own list, not a native menu", page.evaluate("() => !!document.querySelector('#wzMicPick.psel > button[aria-haspopup=\"listbox\"]') && !document.querySelector('#wizardOverlay select')"))
    check("step 2: the microphone test with the real inputs, Back instead of nothing, the first step marked done", two[0] and two[1] == "Quick microphone test" and not two[2] and two[3] == 1 and two[4] == 1 and two[5] == 3 and two[6] == "Test" and two[7] == "Press Test and say a few words.", f"{two}")
    shot(page, "wizard-2")
    page.click("#obMicTest")
    page.wait_for_timeout(150)
    check("the microphone test starts: the equalizer follows the loudness", page.inner_text("#obMicTest") == "Stop test" and page.evaluate("() => document.getElementById('obMicEq').classList.contains('active')"))
    page.wait_for_function("() => document.getElementById('obMicSub').textContent.includes('✓')", timeout=5000)
    check("the test reports that the voice is received", page.evaluate("() => document.getElementById('obMicSub').classList.contains('ok')"), page.inner_text("#obMicSub"))
    page.click("#wzBack"); page.wait_for_timeout(100)
    check("Back returns to the welcome, which writes again", page.evaluate("() => document.querySelector('[data-wz=\"0\"]').classList.contains('active') && document.getElementById('wzHelloSvg').classList.contains('is-playing')"))
    page.click("#wzNext"); page.click("#wzNext"); page.wait_for_timeout(200)
    check("step 3: ready, the button says Open Talky", page.evaluate("() => document.querySelector('[data-wz=\"2\"]').classList.contains('active') && document.getElementById('wz3Title').textContent === 'You’re all set!' && document.getElementById('wzNext').textContent === 'Open Talky'"))
    shot(page, "wizard-3")
    page.click("#wzNext")
    page.wait_for_function("() => !document.getElementById('wizardOverlay').classList.contains('open')")
    check("Open Talky closes the first run and remembers it", page.evaluate("() => window.__mock.state.settings.onboarded") is True)
    check("with no model installed the window offers one", page.evaluate("() => document.getElementById('notice').classList.contains('show')"), page.inner_text("#noticeText"))

    # ---- the title bar: the caption buttons and dragging ask the window; the maximize icon follows the state
    page.click("#winMin"); page.click("#winMax"); page.click("#winClose")
    page.evaluate("() => window.__mock.resized()")  # the window reports its resize (maximized)
    page.wait_for_timeout(100)
    check("the caption buttons minimize, maximize and close the window", page.evaluate("() => window.__mock.win.slice(0, 3)") == ["minimize", "toggleMaximize", "close"], str(page.evaluate("() => window.__mock.win")))
    page.wait_for_timeout(100)
    check("the maximize button shows Restore while the window is maximized", page.evaluate("() => document.getElementById('icoRestore').style.display") != "none" and page.get_attribute("#winMax", "title") == "Restore")
    page.evaluate("() => { window.__mock.max = false; window.__mock.resized(); }")
    page.wait_for_timeout(100)
    check("it shows Maximize again after a resize back", page.evaluate("() => document.getElementById('icoMax').style.display") != "none" and page.get_attribute("#winMax", "title") == "Maximize")
    box = page.locator("#titlebar").bounding_box()
    page.mouse.move(box["x"] + 60, box["y"] + box["height"] / 2)
    page.mouse.down(); page.mouse.up()
    page.wait_for_timeout(100)
    check("a press on the title bar starts dragging the window", page.evaluate("() => window.__mock.win.at(-1)") == "startDragging", str(page.evaluate("() => window.__mock.win")))
    win_before = page.evaluate("() => window.__mock.win.length")
    page.mouse.dblclick(box["x"] + 60, box["y"] + box["height"] / 2)
    page.wait_for_timeout(100)
    check("a double click on the title bar toggles maximizing", page.evaluate("() => window.__mock.win.slice(%d).includes('toggleMaximize')" % win_before), str(page.evaluate("() => window.__mock.win")))

    # ---- Clear keeps an Undo: the text (and its recording) comes back; the auto-scroll switch
    # ---- the rail folds down to the icons of its sections and comes back
    page.click("#railToggle"); page.wait_for_timeout(250)
    check("the rail button folds the rail down to its icons and saves it", page.evaluate("() => document.getElementById('shell').classList.contains('rail-collapsed') && window.__mock.state.settings.railCollapsed === true && document.getElementById('navModelsLbl').offsetParent === null && document.getElementById('navModels').offsetParent !== null"))
    check("folded, the counters sit on the icons' corner (inside their own row)", badge_inside(page))
    shot(page, "rail-folded")
    page.click("#railToggle"); page.wait_for_timeout(250)
    check("and unfolds it again", not page.evaluate("() => document.getElementById('shell').classList.contains('rail-collapsed')") and page.evaluate("() => document.getElementById('navModelsLbl').offsetParent !== null"))
    check("unfolded, the counters sit at the end of their own row (never over the brand)", badge_inside(page) and page.evaluate("() => getComputedStyle(document.getElementById('voiceCount')).position === 'static'"))

    # ---- the studio: the orb and the shortcut strip start and stop a recording like the global shortcuts do
    check("the deck shows the real shortcuts", page.inner_text("#holdKey") == "Ctrl + Alt + Space" and page.inner_text("#toggleKey") == "Ctrl + Alt + R", f"{page.inner_text('#holdKey')!r} / {page.inner_text('#toggleKey')!r}")
    check("the empty transcript card disables its actions", page.evaluate("() => ['insertBtn', 'copyBtn', 'saveBtn', 'editBtn', 'clearBtn'].every(id => document.getElementById(id).disabled)") and page.is_visible("#empty") and not page.evaluate("() => document.getElementById('transcriptCard').classList.contains('has-text')"))
    shot(page, "studio-idle")
    n = len(calls(page, "start_recording"))
    page.click("#toggleBtn")
    page.wait_for_function("() => document.getElementById('transcript').textContent.includes('And')", timeout=10000)
    page.wait_for_function("() => document.getElementById('pillText').textContent.includes('word')", timeout=10000)
    check("Toggle starts a recording that fills the transcript and ends with the word count", len(calls(page, "start_recording")) == n + 1 and "1 word" in page.inner_text("#pillText"), page.inner_text("#pillText"))
    check("with text the card grows and its actions are enabled", page.evaluate("() => document.getElementById('transcriptCard').classList.contains('has-text') && document.getElementById('heroDeck').classList.contains('has-text') && !document.getElementById('copyBtn').disabled"))
    check("the meta line counts the words and names the language and length", page.inner_text("#tMeta").startswith("1 word") and "English" in page.inner_text("#tMeta") and "2.7 s" in page.inner_text("#tMeta"), page.inner_text("#tMeta"))
    check("an English paragraph is marked as English and set in the Latin typeface", page.evaluate("() => { const p = document.querySelector('#transcript .para'); return !!p && p.lang === 'en' && getComputedStyle(p).fontFamily.includes('Inter'); }"), page.evaluate("() => { const p = document.querySelector('#transcript .para'); return p ? p.lang + ' / ' + getComputedStyle(p).fontFamily : 'no paragraph'; }"))
    shot(page, "studio-after-recording")
    # clicking a word plays that moment: the audio strip appears with the word
    page.locator("#transcript .w").first.click()
    page.wait_for_timeout(200)
    check("clicking a word opens the audio strip on that word", page.evaluate("() => document.getElementById('audioStrip').classList.contains('show')") and page.inner_text("#audioWordLbl") == "And", page.inner_text("#audioWordLbl"))
    # the recording state colours the deck and the status chip
    emit(page, "recording-state", recording=True); emit(page, "status", {"kind": "recording", "lang": "en"})
    page.wait_for_timeout(150)
    check("while recording the deck and the status chip say so", page.evaluate("() => document.getElementById('heroDeck').classList.contains('is-rec') && document.getElementById('pill').classList.contains('rec')"))
    shot(page, "studio-recording")
    hb = page.locator("#holdBtn").bounding_box()
    page.mouse.move(hb["x"] + hb["width"] / 2, hb["y"] + hb["height"] / 2)
    page.mouse.down()
    page.wait_for_timeout(150)
    held = page.evaluate("() => document.getElementById('holdBtn').classList.contains('holding')")
    page.mouse.up()
    page.wait_for_timeout(150)
    check("Hold records while pressed and stops when released", held and len(calls(page, "start_recording")) == n + 2 and len(calls(page, "stop_recording")) >= 1)
    emit(page, "recording-state", recording=False)
    page.wait_for_timeout(100)
    text_before_clear = page.inner_text("#transcript")
    page.click("#clearBtn")
    page.wait_for_timeout(150)
    check("Clear empties the card again", page.evaluate("() => document.getElementById('transcript').textContent") == "" and not page.evaluate("() => document.getElementById('transcriptCard').classList.contains('has-text')"))
    check("Clear offers Undo in its notice", page.evaluate("() => !document.getElementById('toastUndo').hidden && document.getElementById('toastUndo').textContent === 'Undo' && document.getElementById('toast').classList.contains('show')"))
    page.click("#toastUndo"); page.wait_for_timeout(150)
    check("Undo brings the cleared text back", page.inner_text("#transcript") == text_before_clear and text_before_clear.strip() != "" and page.evaluate("() => document.getElementById('transcriptCard').classList.contains('has-text')"), page.inner_text("#transcript"))
    page.locator("#transcript .w").first.click(); page.wait_for_timeout(150)
    check("and its recording with it (the word plays its moment again)", page.evaluate("() => document.getElementById('audioStrip').classList.contains('show')") and page.inner_text("#audioWordLbl") == "And")
    page.click("#clearBtn"); page.wait_for_timeout(100)
    # the auto-scroll switch: on by default, remembers its state, and the newest line is kept in view
    check("the auto-scroll switch is on by default", page.evaluate("() => document.getElementById('followBtn').getAttribute('aria-pressed') === 'true' && localStorage.getItem('talky.follow') === null"))
    emit(page, "events", id=7, reset=False, lang="en", events=[{"type": "commit", "words": [{"text": "word", "start": 0, "end": 0.2}] * 400}])
    page.wait_for_timeout(150)
    check("with the switch on, the newest line is scrolled into view", page.evaluate("() => { const b = document.querySelector('#transcriptCard .t-body'); return b.scrollHeight > b.clientHeight && b.scrollHeight - b.scrollTop - b.clientHeight < 4; }"))
    page.click("#followBtn"); page.wait_for_timeout(50)
    check("the switch turns following off and remembers it", page.evaluate("() => document.getElementById('followBtn').getAttribute('aria-pressed') === 'false' && localStorage.getItem('talky.follow') === '0' && document.getElementById('followBtn').title === 'Auto-scroll is off'"))
    page.evaluate("() => { document.querySelector('#transcriptCard .t-body').scrollTop = 0; }")
    emit(page, "events", id=7, reset=False, lang="en", events=[{"type": "commit", "words": [{"text": "more", "start": 1, "end": 1.2}]}])
    page.wait_for_timeout(150)
    check("with the switch off, the view stays where the user left it", page.evaluate("() => document.querySelector('#transcriptCard .t-body').scrollTop === 0"))
    page.click("#followBtn"); page.wait_for_timeout(50)
    page.click("#clearBtn"); page.wait_for_timeout(100)

    # ---- the model manager: download, pause, resume, cancel, retry; nothing downloads on its own
    page.click("#navModels")
    check("the sidebar opens the Models view", view_active(page, "models") and page.inner_text("#stageTitle") == "Speech models")
    page.locator("[data-pack='en-ru-uk.tzf'] [data-dl]").click()  # the first pack, started by hand
    page.wait_for_function("() => document.querySelector(\"[data-pack='en-ru-uk.tzf'] [data-rm]\")", timeout=15000)
    first = page.locator("[data-pack='en-ru-uk.tzf']")
    check("an installed pack shows as verified with a Remove button", "Verified" in first.inner_text() and first.locator("[data-rm]").count() == 1, first.inner_text()[:80])
    check("a pack that is not installed offers Download", page.locator("[data-pack='fa.tzf'] [data-dl]").count() == 1 and "Available" in page.locator("[data-pack='fa.tzf']").inner_text())
    dl_calls = len(calls(page, "download_model"))
    fa_card = page.locator("[data-pack='fa.tzf']")
    fa_card.locator("[data-dl]").click()
    page.wait_for_function("() => document.querySelector(\"[data-pack='fa.tzf'] [data-pause]\")", timeout=10000)
    page.wait_for_function("() => document.querySelector(\"[data-pack='fa.tzf']\").textContent.includes('/s')", timeout=10000)
    card_text = fa_card.inner_text()
    check("a download shows percent, amount and speed", "%" in card_text and "MB" in card_text and "/s" in card_text, card_text.replace("\n", " | ")[:120])
    bar = page.evaluate("() => { const t = document.querySelector(\"[data-pack='fa.tzf'] .m-track\"), f = document.querySelector(\"[data-pack='fa.tzf'] .m-fill\"); return [!!t, f && parseFloat(f.style.width)]; }")
    check("the download's progress bar is inside the pack's own card", bar[0] and bar[1] > 0, f"{bar}")
    shot(page, "models-downloading")
    fa_card.locator("[data-pause]").click()
    page.wait_for_function("() => document.querySelector(\"[data-pack='fa.tzf'] [data-resume]\")", timeout=5000)
    check("Pause turns the download into a paused one with Resume", "Paused" in fa_card.inner_text())
    fa_card.locator("[data-resume]").click()
    page.wait_for_function("() => document.querySelector(\"[data-pack='fa.tzf'] [data-pause]\") || !document.querySelector(\"[data-pack='fa.tzf'] [data-resume]\")", timeout=5000)
    check("Resume continues the download", len(calls(page, "download_model")) == dl_calls + 2)
    page.wait_for_function("() => document.querySelector(\"[data-pack='fa.tzf'] [data-rm]\")", timeout=10000)
    check("the finished download turns into an installed pack", "Verified" in fa_card.inner_text(), fa_card.inner_text()[:60])
    check("the first pack did not download anything on its own", len([c for c in calls(page, "download_model") if c[1]["file"] == "en-ru-uk.tzf"]) == 1)
    check("the storage card and the auxiliary files are listed", "MB" in page.inner_text("#storageUsed") and page.locator("#auxGrid .m-card").count() >= 2)

    # ---- the spoken language: the installed languages in the app's own list, then "download a language"
    page.click("#navStudio")
    page.click("#langBtn"); page.wait_for_timeout(150)
    lst = page.evaluate("""() => [document.getElementById('langPop').classList.contains('open'), [...document.querySelectorAll('#langList [data-lang]')].map(b => b.dataset.lang), document.getElementById('langList').querySelector('[data-lang="__dl"]').textContent]""")
    check("the language list shows the installed languages only, then 'Download a language'", lst[0] and lst[1] == ["auto", "en", "ru", "uk", "fa", "__dl"] and lst[2] == "Download a language…", f"{lst}")
    shot(page, "language-list")
    page.fill("#langSearch", "engl"); page.wait_for_timeout(100)
    check("typing filters the list (and hides the download entry while searching)", page.evaluate("() => [...document.querySelectorAll('#langList [data-lang]')].map(b => b.dataset.lang)") == ["en"], str(page.evaluate("() => [...document.querySelectorAll('#langList [data-lang]')].map(b => b.dataset.lang)")))
    page.fill("#langSearch", ""); page.wait_for_timeout(100)
    page.click("#langList [data-lang='ru']"); page.wait_for_timeout(200)
    check("choosing a language saves it and the button names it", page.evaluate("() => window.__mock.state.settings.lang") == "ru" and page.inner_text("#langBtn") == "Русский" and not page.evaluate("() => document.getElementById('langPop').classList.contains('open')"), page.inner_text("#langBtn"))
    page.click("#langBtn"); page.wait_for_timeout(100); page.click("#langList [data-lang='__dl']"); page.wait_for_timeout(150)
    check("'Download a language' leads to the Models view", view_active(page, "models"))
    # a language whose model is missing is offered, never downloaded (set behind the list's back)
    page.evaluate("() => window.__mock.state.settings.lang = 'de'")
    page.click("#navStudio"); page.wait_for_timeout(150)
    emit(page, "models", {})
    page.wait_for_timeout(400)
    shot(page, "notice")
    check("a language without a model shows the offer", page.evaluate("() => document.getElementById('notice').classList.contains('show')") and "Deutsch" in page.inner_text("#noticeText"), page.inner_text("#noticeText"))
    check("no download was started by choosing a language", len([c for c in calls(page, "download_model") if c[1]["file"] == "fr-de.tzf"]) == 0)
    page.click("#noticeBtn")
    page.wait_for_function("() => document.querySelector(\"[data-pack='fr-de.tzf'] [data-pause]\")", timeout=10000)
    check("the offer's button downloads that model", True)
    page.wait_for_function("() => document.querySelector(\"[data-pack='fr-de.tzf'] [data-rm]\")", timeout=10000)

    # ---- the Voices view: the recordings of the folder, select all, delete, play, to text
    page.click("#navVoices"); page.wait_for_timeout(300)
    check("the Voices view lists the recordings with their length and size", view_active(page, "voices") and page.locator("#voiceList .voice-item").count() == 2 and "1:00" in page.inner_text("#voiceList") and "MB" in page.inner_text("#voiceList") and page.inner_text("#voiceCount") == "2")
    shot(page, "voices")
    check("nothing is selected at first", page.is_disabled("#voiceDelBtn") and page.inner_text("#voiceAllBtn") == "Select all")
    page.click("#voiceAllBtn"); page.wait_for_timeout(100)
    check("Select all marks every recording and arms Delete", page.evaluate("() => [...document.querySelectorAll('#voiceList [data-sel]')].every(c => c.checked)") and not page.is_disabled("#voiceDelBtn") and "(2)" in page.inner_text("#voiceDelBtn"))
    page.click("#voiceAllBtn"); page.wait_for_timeout(100)
    check("Select all again clears the selection", page.is_disabled("#voiceDelBtn"))
    page.locator("#voiceList [data-play]").first.click(); page.wait_for_timeout(300)
    check("Play reads the recording and shows the player", calls(page, "read_wav") and page.evaluate("() => document.getElementById('voicePlayer').classList.contains('show')") and page.evaluate("() => document.getElementById('voiceAudio').src.length > 0") and page.evaluate("() => document.querySelector('#voiceList .voice-item').classList.contains('playing')"))
    page.locator("#voiceList [data-txt]").first.click(); page.wait_for_timeout(150)
    check("To text hands the recording to the backend and returns to the Studio", calls(page, "transcribe_file") == [["transcribe_file", {"path": "/tmp/Talky/recordings/1735736400000.wav", "keep": None}]] and view_active(page, "studio"))
    native_dialogs = []
    page.on("dialog", lambda d: (native_dialogs.append(d.message), d.accept()))
    page.click("#navVoices"); page.wait_for_timeout(200); page.click("#voiceAllBtn"); page.click("#voiceDelBtn"); page.wait_for_timeout(150)
    check("Delete asks first, in the app's own dialog (never the system's)", page.evaluate("() => document.getElementById('confirmDlg').classList.contains('open') && document.getElementById('confirmText').textContent.includes('2') && document.getElementById('confirmYes').textContent === 'Confirm'"))
    shot(page, "confirm")
    page.click("#confirmNo"); page.wait_for_timeout(100)
    check("Cancel keeps the recordings", not page.evaluate("() => document.getElementById('confirmDlg').classList.contains('open')") and page.locator("#voiceList [data-sel]").count() == 2)
    page.click("#voiceDelBtn"); page.wait_for_timeout(100); page.click("#confirmYes"); page.wait_for_timeout(400)
    check("Delete removes the selected recordings through the backend and lists what is left", calls(page, "delete_recordings") and len(calls(page, "delete_recordings")[-1][1]["paths"]) == 2 and page.locator("#voiceList .voice-item").count() == 0 and page.evaluate("() => document.getElementById('voiceCount').classList.contains('hidden')"))
    page.click("#voiceOpenBtn"); page.wait_for_timeout(100)
    check("Open folder asks the backend", page.evaluate("() => window.__mock.opened") == 1)

    # ---- settings: bento cards with the microphone picker and its test, the new switches, the shortcuts, the wizard again
    page.click("#navSettings"); page.wait_for_timeout(200)
    check("the sidebar opens the Settings view with its twelve cards", view_active(page, "settings") and page.locator("#settingsBody .bento-card").count() == 12)
    shot(page, "settings")
    page.locator("#settingsBody .psel[data-psel='micPick'] > button").click(); page.wait_for_timeout(100)
    check("Settings list the audio inputs with the system default (the microphone picker)", page.locator("#settingsBody .psel[data-psel='micPick'] [data-v]").count() == 3 and "Stereo Mix" in page.inner_text("#settingsBody .psel[data-psel='micPick']"))
    page.locator("#settingsBody .psel[data-psel='micPick'] [data-v='Stereo Mix (Realtek High Definition Audio)']").click(); page.wait_for_timeout(300)
    check("Choosing an input device saves it", page.evaluate("() => window.__mock.state.settings.mic") == "Stereo Mix (Realtek High Definition Audio)")
    page.click("#micTestBtn"); page.wait_for_timeout(150)
    check("the microphone test in Settings runs with its level meter", page.evaluate("() => document.getElementById('micLevel').classList.contains('on')"))
    page.wait_for_function("() => document.getElementById('micLevel').classList.contains('good') || document.getElementById('micLevel').classList.contains('bad')", timeout=5000)
    check("and ends with its verdict", page.evaluate("() => document.getElementById('micLevel').classList.contains('good')"))
    check("Settings offer the theme, the interface language, the font, the spoken language and the Flow Bar switch",
          page.locator("#settingsBody .seg-3 button[data-seg='theme']").count() == 3 and page.locator("#settingsBody .psel[data-psel='ui']").count() == 1 and page.locator("#settingsBody .psel[data-psel='font']").count() == 1 and page.locator("#settingsBody .psel[data-psel='lang']").count() == 1 and page.is_checked("#settingsBody input[data-k='flowBar']"))
    check("the English interface uses the Latin font by default (not the Persian one)", page.evaluate("() => document.documentElement.dataset.font") == "inter", page.evaluate("() => document.documentElement.dataset.font"))
    page.locator("#settingsBody .psel[data-psel='font'] > button").click(); page.wait_for_timeout(100)
    font_opts = [o.strip() for o in page.locator("#settingsBody .psel[data-psel='font'] .pop-item").all_inner_texts()]
    check("for English the interface font offers Inter (default), the system font and Vazirmatn — no Persian-only typefaces", font_opts and font_opts[0].startswith("Inter") and "System font" in font_opts and not any(("Estedad" in o) or ("Shabnam" in o) for o in font_opts), str(font_opts))
    page.locator("#settingsBody .psel[data-psel='font'] [data-v='system']").click(); page.wait_for_timeout(300)
    check("the font setting changes the interface font", page.evaluate("() => window.__mock.state.settings.font") == "system" and page.evaluate("() => document.documentElement.dataset.font") == "system")
    page.locator("#settingsBody .psel[data-psel='ui'] > button").click(); page.wait_for_timeout(100)
    page.locator("#settingsBody .psel[data-psel='ui'] [data-v='fa']").click(); page.wait_for_timeout(400)
    page.locator("#settingsBody .psel[data-psel='font'] > button").click(); page.wait_for_timeout(100)
    fa_opts = [o.strip() for o in page.locator("#settingsBody .psel[data-psel='font'] .pop-item").all_inner_texts()]
    check("for Persian the interface font offers the Persian typefaces (Vazirmatn as the default) and the system font — no Latin-only choice", len(fa_opts) == 4 and fa_opts[0].endswith(")") and fa_opts[1:] != font_opts[1:] and "Inter" not in " ".join(fa_opts), str(fa_opts))
    page.locator("#settingsBody .psel[data-psel='font'] [data-v='']").click(); page.wait_for_timeout(300)
    check("the Persian interface's default font is Vazirmatn", page.evaluate("() => document.documentElement.dataset.font") == "vazirmatn", page.evaluate("() => document.documentElement.dataset.font"))
    page.locator("#settingsBody .psel[data-psel='ui'] > button").click(); page.wait_for_timeout(100)
    page.locator("#settingsBody .psel[data-psel='ui'] [data-v='en']").click(); page.wait_for_timeout(400)
    check("the Voices card keeps the recording on with a one-minute minimum by default", page.is_checked("#settingsBody input[data-k='keepAudio']") and page.input_value("#minLenIn") == "1" and page.locator("#settingsBody .psel[data-psel='minUnit'] > button").inner_text() == "minutes", f"{page.is_checked('#settingsBody input[data-k=\'keepAudio\']')} / {page.input_value('#minLenIn')!r} / {page.locator('#settingsBody .psel[data-psel=\'minUnit\'] > button').inner_text()!r}")
    page.fill("#minLenIn", "2"); page.locator("#minLenIn").press("Enter"); page.locator("#minLenIn").blur(); page.wait_for_timeout(300)
    check("two minutes is kept as 120 seconds", page.evaluate("() => window.__mock.state.settings.keepAudioMinSec") == 120)
    page.locator("#settingsBody .psel[data-psel='minUnit'] > button").click(); page.wait_for_timeout(100)
    page.locator("#settingsBody .psel[data-psel='minUnit'] [data-v='sec']").click(); page.wait_for_timeout(300)
    check("the unit switches to seconds (two minutes become 120 seconds)", page.evaluate("() => window.__mock.state.settings.keepAudioMinSec") == 120 and page.evaluate("() => window.__mock.state.settings.keepAudioUnit") == "sec" and page.input_value("#minLenIn") == "120")
    page.locator("#settingsBody .psel[data-psel='autoDel'] > button").click(); page.wait_for_timeout(100)
    page.locator("#settingsBody .psel[data-psel='autoDel'] [data-v='30']").click(); page.wait_for_timeout(300)
    check("recordings older than 30 days are deleted automatically", page.evaluate("() => window.__mock.state.settings.autoDeleteDays") == 30)
    page.click("#settingsBody input[data-k='keepAudio']"); page.wait_for_timeout(300)
    check("'keep the recording' off stops keeping audio", page.evaluate("() => window.__mock.state.settings.keepAudio") is False)
    # ---- the pastel switches: a click on the switch flips the setting and saves it
    page.click("#settingsBody .ios-switch[data-k='sound']"); page.wait_for_timeout(300)
    saved_sound = [p for p in page.evaluate("() => window.__mock.calls.filter(c => c[0] === 'set_settings').map(c => c[1].patch)") if "sound" in p]
    check("Clicking a pastel switch flips the setting and saves it", bool(saved_sound) and saved_sound[-1]["sound"] is False and not page.is_checked("#settingsBody input[data-k='sound']"), f"{len(saved_sound)} save(s)")
    page.click("#settingsBody .ios-switch[data-k='sound']")
    page.wait_for_timeout(300)
    page.click("#settingsBody button[data-cap='toggleKey']")
    page.wait_for_timeout(100)
    check("a shortcut button waits for the keys", page.evaluate("() => document.querySelector(\"#settingsBody button[data-cap='toggleKey']\").classList.contains('capturing')"))
    page.keyboard.press("Control+Shift+KeyJ")
    page.wait_for_timeout(300)
    check("pressing keys saves the shortcut and shows it readably", page.evaluate("() => window.__mock.state.settings.toggleKey") == "Shift+Ctrl+KeyJ" and page.inner_text("#settingsBody button[data-cap='toggleKey']") == "⇧ + Ctrl + J" and page.inner_text("#toggleKey") == "⇧ + Ctrl + J", page.inner_text("#toggleKey"))
    page.locator("#settingsBody .seg-3 button[data-seg='theme'][data-v='dark']").click(); page.wait_for_timeout(200)
    check("the theme setting in Settings changes the theme", page.evaluate("() => window.__mock.state.settings.theme") == "dark" and page.evaluate("() => document.documentElement.dataset.theme") == "dark")
    page.locator("#settingsBody .seg-3 button[data-seg='theme'][data-v='light']").click(); page.wait_for_timeout(200)
    check("and back to light", page.evaluate("() => document.documentElement.dataset.theme") == "light")
    # ---- the interface language follows the Settings list
    for expected, label, title in (("ru", "Модели", "Настройки"), ("fa", "مدل‌ها", "تنظیمات"), ("en", "Models", "Settings")):
        page.locator("#settingsBody .psel[data-psel='ui'] > button").click(); page.wait_for_timeout(80)
        page.locator(f"#settingsBody .psel[data-psel='ui'] [data-v='{expected}']").click()
        page.wait_for_function(f"() => document.documentElement.lang === '{expected}'")
        page.wait_for_timeout(200)
        check(f"the Settings list switches the window to {expected}", page.inner_text("#navModelsLbl").strip() == label and page.evaluate("() => document.documentElement.dir") == ("rtl" if expected == "fa" else "ltr") and page.inner_text("#stageTitle") == title, f"{page.inner_text('#navModelsLbl')!r} / {page.inner_text('#stageTitle')!r}")
    # ---- Settings run the wizard again
    page.click("#openWizardBtn"); page.wait_for_timeout(200)
    check("Settings run the wizard again from the first step", page.evaluate("() => document.getElementById('wizardOverlay').classList.contains('open') && document.querySelector('[data-wz=\"0\"]').classList.contains('active')"))
    page.click("#wzSkip"); page.wait_for_timeout(150)
    check("Skip closes it", not page.evaluate("() => document.getElementById('wizardOverlay').classList.contains('open')"))
    page.click("#openWizardBtn"); page.wait_for_timeout(150)
    page.keyboard.press("Escape"); page.wait_for_timeout(150)
    check("so does Escape", not page.evaluate("() => document.getElementById('wizardOverlay').classList.contains('open')"))
    # ---- a recording that needs a model that is not installed stops with an offer
    emit(page, "need-model", file="uz.tzf")
    page.wait_for_function("() => document.getElementById('view-models').classList.contains('active')")
    check("need-model opens the Models view on that pack", page.evaluate("() => document.querySelector(\"[data-pack='uz.tzf']\").classList.contains('highlight')") and "uz.tzf" in page.inner_text("#toast"))
    check("no page errors", not errors, str(errors)[:200])
    ctx.close()

    # ---- a returning user skips the first run; a failed download offers Retry; a dropped file is transcribed
    state = fixture(); state["settings"]["onboarded"] = True; state["settings"]["ui"] = "en"
    ctx, page, errors = open_window(browser, state)
    check("a returning user does not see the first run", not page.evaluate("() => document.getElementById('wizardOverlay').classList.contains('open')"))
    check("without any model the window offers one", page.evaluate("() => document.getElementById('notice').classList.contains('show')"), page.inner_text("#noticeText"))
    # a failing download: the mock reports a failure
    page.evaluate("() => { window.__mock.failNext = true; }")
    page.click("#noticeBtn")  # with no model at all, the offer opens the Models view
    page.wait_for_function("() => document.getElementById('view-models').classList.contains('active')")
    page.locator("[data-pack='en-ru-uk.tzf'] [data-dl]").click()
    page.wait_for_function("() => document.querySelector(\"[data-pack='en-ru-uk.tzf'] [data-retry]\")", timeout=5000)
    check("a failed download shows the error with Retry and Cancel", "HTTP 503" in page.locator("[data-pack='en-ru-uk.tzf']").inner_text() and page.locator("[data-pack='en-ru-uk.tzf'] [data-cancel]").count() == 1)
    shot(page, "models-failed")
    page.locator("[data-pack='en-ru-uk.tzf'] [data-cancel]").click()
    page.wait_for_function("() => document.querySelector(\"[data-pack='en-ru-uk.tzf'] [data-dl]\")", timeout=5000)
    check("Cancel returns the pack to 'not installed'", True)
    # ---- a WAV file dropped on the window goes to the backend; its result fills the transcript in the Studio view
    page.click("#navFile")
    check("the sidebar opens the Open audio view with its drop zone", view_active(page, "file") and page.is_visible("#dropzone") and page.inner_text("#navFileLbl") == "Open audio")
    page.click("#dropzone"); page.wait_for_timeout(100)
    check("clicking the drop zone opens the file dialog (nothing is sent to the backend by itself)", page.evaluate("() => window.__mock.dialog") == ["open"] and not calls(page, "transcribe_file"))
    page.evaluate("() => window.__mock.ls['tauri://drag-drop'].forEach(cb => cb({ payload: { paths: ['/tmp/notes.txt'] } }))")
    page.wait_for_timeout(100)
    check("a file that is neither audio nor video is refused with a notice", not page.evaluate("() => document.getElementById('dropDlg').classList.contains('open')") and "audio and video" in page.inner_text("#toast"), page.inner_text("#toast"))
    page.evaluate("() => window.__mock.ls['tauri://drag-enter'].forEach(cb => cb({ payload: { paths: [] } }))")
    page.wait_for_timeout(50)
    check("dragging a file over the window highlights the drop zone", page.evaluate("() => document.getElementById('dropzone').classList.contains('drag')"))
    page.evaluate("() => window.__mock.ls['tauri://drag-leave'].forEach(cb => cb({ payload: {} }))")
    page.evaluate("() => window.__mock.ls['tauri://drag-drop'].forEach(cb => cb({ payload: { paths: ['/tmp/talky.wav'] } }))")
    page.wait_for_timeout(150)
    check("a dropped audio file is asked what should happen to it (to text is suggested)", page.evaluate("() => document.getElementById('dropDlg').classList.contains('open')") and page.locator("#dropFiles li").count() == 1 and page.locator("#dropActs input").count() == 2 and page.is_checked("#dropActs input[value='text']") and not calls(page, "transcribe_file"))
    page.click("#dropOk"); page.wait_for_timeout(150)
    check("'Do it' hands the file to the backend and the zone says it is busy", calls(page, "transcribe_file") == [["transcribe_file", {"path": "/tmp/talky.wav", "keep": None}]] and page.evaluate("() => document.getElementById('dropzone').classList.contains('busy')") and not page.evaluate("() => document.getElementById('dropDlg').classList.contains('open')"))
    words = [{"text": w, "start": 0.1 * i, "end": 0.1 * i + 0.3} for i, w in enumerate(["Dropped", "files", "work", "too"])]
    emit(page, "file-done", lang="en", dur=1.6, path=None, words=words)
    page.wait_for_function("() => document.getElementById('transcript').textContent.includes('Dropped')")
    check("the file's text appears in the Studio view and the zone is free again", view_active(page, "studio") and page.inner_text("#count") == "4" and not page.evaluate("() => document.getElementById('dropzone').classList.contains('busy')"))
    shot(page, "studio-file-done")
    # ---- Save writes into the texts folder without a dialog and says so; its action shows the Texts view
    page.click("#saveBtn"); page.wait_for_timeout(200)
    saved = calls(page, "save_text_into")
    check("Save writes the text into the texts folder without asking for a name", len(saved) == 1 and saved[0][1]["text"] == "Dropped files work too" and saved[0][1]["ext"] == "txt" and saved[0][1]["stem"][:2] == "20" and page.evaluate("() => window.__mock.dialog") == ["open"] and "Saved to the Texts folder" in page.inner_text("#toast"), page.inner_text("#toast"))
    page.click("#toastUndo"); page.wait_for_timeout(200)
    check("the notice's action opens the Texts view with the saved text on top", view_active(page, "texts") and page.locator("#textList .text-item").count() == 3 and page.inner_text("#textCount") == "3" and "Dropped" in page.locator("#textList .text-item").first.inner_text() and page.inner_text("#toastUndo") == "View")
    shot(page, "texts")
    page.fill("#textSearch", "meeting"); page.wait_for_timeout(400)
    check("the search of the texts keeps only the matches", page.locator("#textList .text-item").count() == 1 and "meeting" in page.inner_text("#textList"))
    page.fill("#textSearch", ""); page.wait_for_timeout(400)
    page.click("#textStarred"); page.wait_for_timeout(200)
    check("the starred filter shows the starred texts only", page.locator("#textList .text-item").count() == 1 and page.evaluate("() => document.querySelector('#textList .star-btn').getAttribute('aria-pressed')") == "true")
    page.click("#textStarred"); page.wait_for_timeout(200)
    page.locator("#textList .text-item").first.locator(".star-btn").click(); page.wait_for_timeout(100)
    check("a star is stored in the library", page.evaluate("() => window.__mock.lib.some(x => x[1].star === true)") and page.evaluate("() => document.querySelector('#textList .star-btn').getAttribute('aria-pressed')") == "true")
    page.locator("#textList .text-item").first.locator(".label-in").fill("dropped"); page.locator("#textList .text-item").first.locator(".label-in").press("Enter"); page.wait_for_timeout(200)
    check("a label is stored and shown with the text", page.evaluate("() => window.__mock.lib.some(x => x[1].label === 'dropped')") and "dropped" in page.locator("#textList .text-item").first.inner_text())
    page.locator("#textList [data-tload]").last.click(); page.wait_for_timeout(200)
    check("'To Studio' loads a saved text into the Studio", view_active(page, "studio") and "Hello" in page.inner_text("#transcript") and len(calls(page, "read_text")) == 1)
    page.click("#navTexts"); page.wait_for_timeout(200)
    page.click("#textAllBtn"); page.click("#textDelBtn"); page.wait_for_timeout(150)
    check("Delete asks first", page.evaluate("() => document.getElementById('confirmDlg').classList.contains('open')") and not calls(page, "delete_texts"))
    page.click("#confirmYes"); page.wait_for_timeout(200)
    check("and removes the selected texts through the backend", len(calls(page, "delete_texts")) == 1 and len(calls(page, "delete_texts")[0][1]["paths"]) == 3 and page.locator("#textList .text-item").count() == 0 and "No text has been saved" in page.inner_text("#textList"))
    # ---- the Voices view: star, label and the search over names, labels and transcripts
    page.click("#navVoices"); page.wait_for_timeout(200)
    page.locator("#voiceList .voice-item").first.locator(".star-btn").click(); page.wait_for_timeout(100)
    page.locator("#voiceList .voice-item").first.locator(".label-in").fill("interview"); page.locator("#voiceList .voice-item").first.locator(".label-in").press("Enter"); page.wait_for_timeout(150)
    check("a recording can be starred and labelled", page.evaluate("() => window.__mock.lib.filter(x => x[0].includes('.wav')).length") == 2 and page.evaluate("() => window.__mock.recordings[0].star") is True and page.evaluate("() => window.__mock.recordings[0].label") == "interview")
    page.fill("#voiceSearch", "interview"); page.wait_for_timeout(400)
    check("the search of the voices goes through the backend and keeps the matches", calls(page, "list_recordings")[-1][1] == {"q": "interview"} and page.locator("#voiceList .voice-item").count() == 1)
    page.fill("#voiceSearch", "nothing-here"); page.wait_for_timeout(400)
    check("no match says so", page.locator("#voiceList .voice-item").count() == 0 and "Nothing found" in page.inner_text("#voiceList"))
    page.fill("#voiceSearch", ""); page.wait_for_timeout(400)
    # ---- Settings: the regrouped cards and the new rows
    page.click("#navSettings"); page.wait_for_timeout(200)
    titles = page.evaluate("() => [...document.querySelectorAll('#settingsBody .bento-card h3')].map(h => h.textContent)")
    check("settings come in cards that each cover one subject", titles == ["Appearance", "Language & Accuracy", "Microphone & recording", "Voices folder", "Texts folder", "Text insertion", "Voice commands", "Shortcuts", "System & updates", "Privacy & lock", "Usage statistics", "Help"], str(titles))
    # a row whose icon is missing from the icon table would show the word "undefined" over its text (seen in 1.1.1)
    bad_icons = page.evaluate("() => [...document.querySelectorAll('#settingsBody .s-icon')].filter(i => !i.querySelector('svg') || i.textContent.trim()).map(i => i.textContent.trim() || '(no svg)')")
    check("every settings row shows its icon and no missing icon's name", bad_icons == [], str(bad_icons))
    check("the microphone and its test live in the microphone card, the final pass in the accuracy card", page.locator("#settingsBody .bento-card").nth(2).locator(".psel[data-psel='micPick']").count() == 1 and page.locator("#settingsBody .bento-card").nth(1).locator("input[data-k='finalPass']").count() == 1)
    page.click("#settingsBody #txtOpenBtn"); page.wait_for_timeout(100)
    check("the texts folder can be opened from Settings", page.evaluate("() => window.__mock.opened") == 1)
    page.locator("#settingsBody .psel[data-psel='insertMode'] > button").click(); page.wait_for_timeout(100)
    modes = page.locator("#settingsBody .psel[data-psel='insertMode'] .pop-item").all_inner_texts()
    check("the insertion mode offers four ways: copy to clipboard, type directly, character by character, live typing", [m.strip() for m in modes] == ["Copy to clipboard", "Type directly", "Character by character", "Live typing"], str(modes))
    page.locator("#settingsBody .psel[data-psel='insertMode'] [data-v='live']").click(); page.wait_for_timeout(300)
    check("choosing it saves the mode", page.evaluate("() => window.__mock.state.settings.insertMode") == "live")
    check("the smart switch is on by default and its row explains it", page.is_checked("#settingsBody input[data-k='smartInsert']") and "other methods" in page.inner_text("#settingsBody").lower())
    page.click("#settingsBody input[data-k='smartInsert']"); page.wait_for_timeout(300)
    check("the smart switch can be turned off and that is saved", page.evaluate("() => window.__mock.state.settings.smartInsert") is False)
    page.click("#settingsBody input[data-k='smartInsert']"); page.wait_for_timeout(300)
    check("the voice commands card lists the eight commands with their built-in phrases as hints", page.locator("#settingsBody input[data-cmd]").count() == 8 and "new line | next line" in page.evaluate("() => document.querySelector('#settingsBody input[data-cmd=\"newline\"]').placeholder") and "question mark" in page.evaluate("() => document.querySelector('#settingsBody input[data-cmd=\"question\"]').placeholder"), str(page.locator("#settingsBody input[data-cmd]").count()))
    page.locator("#settingsBody .psel[data-psel='numbers'] > button").click(); page.wait_for_timeout(100)
    page.locator("#settingsBody .psel[data-psel='numbers'] [data-v='digits']").click(); page.wait_for_timeout(300)
    check("numbers can be written as digits or as words (digits saved)", page.evaluate("() => window.__mock.state.settings.numbers") == "digits")
    page.click("#settingsBody #spokenAddBtn"); page.wait_for_timeout(100)
    page.locator("#settingsBody input[data-say='0']").fill("my email"); page.locator("#settingsBody input[data-write='0']").fill("me@example.com"); page.locator("#settingsBody input[data-write='0']").press("Enter"); page.wait_for_timeout(300)
    check("a spoken phrase of the user's own and its written form are saved as a pair", page.evaluate("() => JSON.stringify(window.__mock.state.settings.spokenPhrases)") == '["my email","me@example.com"]' or page.evaluate("() => JSON.stringify(window.__mock.state.settings.spokenPhrases)") == '[["my email","me@example.com"]]', page.evaluate("() => JSON.stringify(window.__mock.state.settings.spokenPhrases)"))
    page.click("#settingsBody [data-spoken-rm='0']"); page.wait_for_timeout(300)
    check("the phrase can be removed again", page.evaluate("() => JSON.stringify(window.__mock.state.settings.spokenPhrases)") in ("[]", ""), page.evaluate("() => JSON.stringify(window.__mock.state.settings.spokenPhrases)"))
    page.locator("#settingsBody input[data-cmd='period']").fill("dot"); page.locator("#settingsBody input[data-cmd='period']").press("Enter"); page.wait_for_timeout(300)
    check("a custom phrase is saved for its command", page.evaluate("() => window.__mock.state.settings.voiceCmdPhrases.period") == "dot")
    page.click("#settingsBody #cmdResetBtn"); page.wait_for_timeout(300)
    check("Reset phrases clears the custom ones", page.evaluate("() => Object.keys(window.__mock.state.settings.voiceCmdPhrases).length") == 0)
    page.click("#settingsBody input[data-k='voiceCmds']"); page.wait_for_timeout(300)
    check("switching the commands off hides their rows", page.evaluate("() => window.__mock.state.settings.voiceCmds") is False and page.locator("#settingsBody input[data-cmd]").count() == 0)
    page.click("#settingsBody input[data-k='voiceCmds']"); page.wait_for_timeout(300)
    # ---- 1.2: silence skipping, time marks, live captions, high contrast, interface size
    page.click("#settingsBody input[data-k='skipSilence']"); page.click("#settingsBody input[data-k='timeMarks']"); page.click("#settingsBody input[data-k='highContrast']"); page.wait_for_timeout(300)
    check("silence skipping, time marks and high contrast are switches that save", page.evaluate("() => window.__mock.state.settings.skipSilence && window.__mock.state.settings.timeMarks && window.__mock.state.settings.highContrast") and page.evaluate("() => document.documentElement.dataset.contrast") == "high")
    page.locator("#settingsBody .psel[data-psel='uiScale'] > button").click(); page.wait_for_timeout(100)
    page.locator("#settingsBody .psel[data-psel='uiScale'] [data-v='125']").click(); page.wait_for_timeout(300)
    check("the interface size scales the window's page", page.evaluate("() => window.__mock.state.settings.uiScale") == 125 and page.evaluate("() => document.documentElement.style.zoom") == "1.25")
    page.locator("#settingsBody .psel[data-psel='uiScale'] > button").click(); page.wait_for_timeout(100)
    page.locator("#settingsBody .psel[data-psel='uiScale'] [data-v='100']").click(); page.wait_for_timeout(300)
    page.click("#settingsBody #captionsShowBtn"); page.wait_for_timeout(100)
    check("'Show captions' opens the captions window", page.evaluate("() => window.__mock.captions") is True)
    check("the Studio's captions button stays an icon with its name as a tooltip", page.locator("#captionsBtn svg").count() == 1 and page.get_attribute("#captionsBtn", "title") == "Live captions on screen", f"{page.locator('#captionsBtn svg').count()} / {page.get_attribute('#captionsBtn', 'title')!r}")
    page.click("#navStudio"); page.wait_for_timeout(100); page.click("#captionsBtn"); page.wait_for_timeout(300)
    check("the Studio's captions button toggles the window and saves the choice", page.evaluate("() => window.__mock.captions") is False and page.evaluate("() => window.__mock.state.settings.captions") is False)
    page.click("#navSettings"); page.wait_for_timeout(200)
    check("the usage chart shows a bar for each of the last seven days, the days with speech highlighted", page.locator("#usageDays .usage-day").count() == 7 and page.locator("#usageDays .usage-day.has").count() == 2 and "min of speech" in page.inner_text("#usageTotal"), page.inner_text("#usageTotal"))
    shot(page, "settings-usage")
    # ---- the PIN lock
    check("without a PIN the privacy card offers to set one", page.locator("#pinSetBtn").count() == 1 and not page.evaluate("() => document.getElementById('lockOverlay').classList.contains('open')"))
    page.click("#pinSetBtn"); page.wait_for_timeout(150)
    page.fill("#askInput", "1234"); page.click("#confirmYes"); page.wait_for_timeout(300)
    check("a PIN of four digits is set", calls(page, "set_pin") == [["set_pin", {"current": "", "newPin": "1234"}]] and page.evaluate("() => window.__mock.state.hasPin") is True and page.locator("#pinChangeBtn").count() == 1 and page.locator("#pinRemoveBtn").count() == 1)
    page.evaluate("() => { window.__mock.locked = true; }"); emit(page, "locked", recording=True); page.wait_for_timeout(150)
    check("the lock screen covers the window and takes the keyboard", page.evaluate("() => document.getElementById('lockOverlay').classList.contains('open') && document.getElementById('shell').inert"))
    page.fill("#lockPin", "0000"); page.press("#lockPin", "Enter"); page.wait_for_timeout(600)
    check("a wrong PIN is refused and said", page.evaluate("() => document.getElementById('lockOverlay').classList.contains('open')") and page.inner_text("#lockMsg") == "That PIN is not right")
    page.fill("#lockPin", "1234"); page.press("#lockPin", "Enter"); page.wait_for_function("() => !document.getElementById('lockOverlay').classList.contains('open')", timeout=5000)
    check("the right PIN opens the window", not page.evaluate("() => document.getElementById('shell').inert"))
    page.click("#pinRemoveBtn"); page.wait_for_timeout(150)
    page.fill("#askInput", "1234"); page.click("#confirmYes"); page.wait_for_timeout(300)
    check("the lock can be removed with the current PIN", calls(page, "remove_pin") == [["remove_pin", {"current": "1234"}]] and page.evaluate("() => window.__mock.state.hasPin") is False)
    shot(page, "settings")
    # ---- files dropped anywhere: several files, several actions
    page.evaluate("() => { window.talkyDrop(['/tmp/song.mp3', '/tmp/holiday.mp4']); }"); page.wait_for_timeout(150)
    check("two dropped files are listed and every possible action offered (subtitles for the video)", page.locator("#dropFiles li").count() == 2 and page.locator("#dropActs input").count() == 3 and page.is_checked("#dropActs input[value='text']"))
    page.locator("#dropActs input[value='text']").uncheck(); page.click("#dropOk"); page.wait_for_timeout(100)
    check("choosing nothing keeps the dialog open and says why", page.evaluate("() => document.getElementById('dropDlg').classList.contains('open')") and "at least one" in page.inner_text("#toast"))
    page.locator("#dropActs input[value='voices']").check(); page.locator("#dropActs input[value='subs']").check(); page.click("#dropOk"); page.wait_for_timeout(600)
    check("'Add to Voices' copies both files into the recordings folder", page.evaluate("() => window.__mock.imports") == ["/tmp/song.mp3", "/tmp/holiday.mp4"] and page.evaluate("() => window.__mock.recordings.length") == 4)
    check("'Make subtitles' transcribes the video's sound without keeping it and opens the Subtitles view", calls(page, "transcribe_file")[-1] == ["transcribe_file", {"path": "/tmp/holiday.mp4", "keep": False}] and view_active(page, "subs") and not page.is_visible("#subDropzone") and page.evaluate("() => document.getElementById('subVideo').getAttribute('src')") == "/tmp/holiday.mp4")
    check("until the words arrive there are no cues yet and Save is disabled", page.locator("#subCues .sub-cue").count() == 0 and page.is_disabled("#subSaveBtn"))
    vwords = [{"text": w, "start": 0.5 * i, "end": 0.5 * i + 0.4} for i, w in enumerate(["Hello", "world", "welcome", "to", "the", "holiday", "video", "with", "a", "very", "long", "list", "of", "spoken", "words", "for", "everyone"])]
    emit(page, "file-done", lang="en", dur=8.5, path="/tmp/holiday.mp4", words=vwords)
    page.wait_for_timeout(200)
    ncues = page.locator("#subCues .sub-cue").count()
    check("the words become cues in a list (none longer than 42 characters)", ncues >= 2 and ncues <= 4 and page.evaluate("() => [...document.querySelectorAll('#subCues .sub-cue span')].every(s => s.textContent.length <= 42)") and not page.is_disabled("#subSaveBtn"), f"{ncues} cues")
    shot(page, "subtitles")
    srt = page.evaluate("() => window.talkySubs.srtOf(window.talkySubs.cues())")
    check("the SRT has numbered cues with timed lines", srt.startswith("1\n00:00:00,000 --> ") and "\n\n2\n" in srt and srt.rstrip().endswith("everyone"), srt[:60])
    page.click("#subSaveBtn"); page.wait_for_timeout(200)
    check("Save SRT writes the subtitles into the texts folder as SRT", calls(page, "save_text_into")[-1][1]["ext"] == "srt" and calls(page, "save_text_into")[-1][1]["stem"] == "holiday" and "Saved to the Texts folder" in page.inner_text("#toast"))
    # ---- the player: the app's own controls over the video (the video is given a "playing" state; see FAKE_VIDEO)
    check("the player has the app's own controls: the video has no native ones, and play, seek, time, volume, speed, mini player and fullscreen are there",
          page.get_attribute("#subVideo", "controls") is None and page.evaluate("() => ['subPlayBtn', 'subSeek', 'subSeekBuffer', 'subSeekFill', 'subTime', 'subMuteBtn', 'subVolRange', 'subSpeedBtn', 'subMiniBtn', 'subFullBtn', 'subControls'].every(id => document.getElementById(id))"))
    page.evaluate(FAKE_VIDEO); page.wait_for_timeout(100)
    video_mid = page.evaluate("() => { const r = document.getElementById('subVideoWrap').getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }")
    ctl_mid = page.evaluate("() => { const r = document.getElementById('subControls').getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }")
    page.mouse.move(*video_mid); shot(page, "subs-player-idle-en")
    check("before anything plays the time says 0:00 of the video's length", page.inner_text("#subTime") == "0:00 / 0:08", page.inner_text("#subTime"))
    page.click("#subPlayBtn"); page.mouse.move(*video_mid)
    check("Play starts the video and the button turns into Pause", video_state(page)["playing"] is True and page.get_attribute("#subPlayBtn", "aria-label") == "Pause" and page.evaluate("() => document.getElementById('subVideoWrap').classList.contains('playing')"))
    page.click("#subPlayBtn"); page.mouse.move(*video_mid)
    check("Pause stops it and the button turns back into Play", video_state(page)["playing"] is False and video_state(page)["pauses"] == 1 and page.get_attribute("#subPlayBtn", "aria-label") == "Play")
    seek = page.evaluate("() => { const r = document.getElementById('subSeek').getBoundingClientRect(); return [r.left, r.width, r.top + r.height / 2]; }")
    page.mouse.click(seek[0] + seek[1] * 0.5, seek[2])
    bar = page.evaluate("() => [document.getElementById('subSeekFill').style.width, document.getElementById('subSeekBuffer').style.width, document.getElementById('subSeek').getAttribute('aria-valuenow'), document.getElementById('subTime').textContent]")
    check("a click on the seek bar sets the time; the bar shows the played and the buffered part", abs(video_state(page)["t"] - 4.25) < 0.01 and bar[0] == "50%" and abs(float(bar[1].rstrip("%")) - 5 / 8.5 * 100) < 0.1 and bar[2] == "4" and bar[3] == "0:04 / 0:08", f"{video_state(page)['t']} / {bar}")
    qclick(page, "#subSpeedBtn"); page.wait_for_timeout(50)
    check("the speed button opens the app's own list of speeds (0.5× to 2×)", page.evaluate("() => document.getElementById('subSpeedPop').classList.contains('open') && [...document.querySelectorAll('#subSpeedPop [data-speed]')].map(b => b.dataset.speed).join() === '0.5,0.75,1,1.25,1.5,2'"))
    shot(page, "subs-player-speed-en")
    qclick(page, "#subSpeedPop [data-speed='1.5']"); page.wait_for_timeout(50)
    check("choosing 1.5× changes the video's speed and the button says so", video_state(page)["rate"] == 1.5 and page.inner_text("#subSpeedBtn") == "1.5×" and not page.evaluate("() => document.getElementById('subSpeedPop').classList.contains('open')"))
    qclick(page, "#subSpeedBtn"); page.wait_for_timeout(50); was_open = page.evaluate("() => document.getElementById('subSpeedPop').classList.contains('open')")
    page.mouse.click(700, 75); page.wait_for_timeout(50)
    check("a click elsewhere closes the speed list", was_open and not page.evaluate("() => document.getElementById('subSpeedPop').classList.contains('open')"))
    qclick(page, "#subMuteBtn")
    check("the mute button silences the video and offers to unmute", video_state(page)["muted"] is True and page.get_attribute("#subMuteBtn", "aria-label") == "Unmute")
    qclick(page, "#subMuteBtn")
    check("and back", video_state(page)["muted"] is False and page.get_attribute("#subMuteBtn", "aria-label") == "Mute")
    page.locator("#subVolRange").evaluate("el => { el.value = '0.4'; el.dispatchEvent(new Event('input', { bubbles: true })); }")
    check("the volume bar sets the volume", abs(video_state(page)["volume"] - 0.4) < 0.001)
    # the keys, with the player focused: Space, the arrows, M and F
    page.evaluate("() => document.getElementById('subVideoWrap').focus()"); page.evaluate("() => { window.__mock.t = 2; }")
    page.keyboard.press("Space"); page.keyboard.press("ArrowRight"); page.wait_for_timeout(30)
    right = video_state(page)["t"]
    page.keyboard.press("ArrowLeft"); page.wait_for_timeout(30)
    page.keyboard.press("m"); page.keyboard.press("f"); page.wait_for_timeout(80)
    keys = video_state(page)
    check("the keys of the player: Space plays, the arrows seek 5 s either way, M mutes, F asks for fullscreen", keys["playing"] is True and right == 7 and keys["t"] == 2 and keys["muted"] is True and page.evaluate("() => window.__mock.fs") == ["subVideoWrap"], f"{keys} / after → {right}")
    page.keyboard.press("m")
    check("fullscreen is asked on the wrapper that holds the video and the subtitles, never on the <video> alone", page.evaluate("() => window.__mock.fs") == ["subVideoWrap"] and page.evaluate("() => document.getElementById('subVideo').parentElement.id === 'subVideoWrap' && document.getElementById('subOverlay').parentElement.id === 'subVideoWrap' && document.getElementById('subVideoWrap').contains(document.getElementById('subControls'))"))
    page.wait_for_timeout(50)
    check("in fullscreen the custom controls stay and the button offers to leave; Escape does", page.evaluate("() => document.getElementById('subVideoWrap').classList.contains('is-fs') && document.getElementById('subVideoWrap').contains(document.getElementById('subControls'))") and page.get_attribute("#subFullBtn", "aria-pressed") == "true" and page.get_attribute("#subFullBtn", "aria-label") == "Exit fullscreen")
    page.keyboard.press("Escape"); page.wait_for_timeout(80)
    check("Escape leaves fullscreen", page.evaluate("() => window.__mock.fse") == 1 and page.get_attribute("#subFullBtn", "aria-pressed") == "false")
    # the controls hide while the video plays and come back with the pointer; never while paused or under the pointer
    shot(page, "subs-player-controls-en")
    shown = page.is_visible("#subControls")
    page.wait_for_timeout(2900)
    was_hidden = page.evaluate("() => document.getElementById('subVideoWrap').classList.contains('ctl-hidden')")
    check("while the video plays the controls hide after a pause of the pointer", shown and was_hidden and page.evaluate("() => getComputedStyle(document.getElementById('subControls')).opacity") == "0")
    page.mouse.move(video_mid[0] + 3, video_mid[1]); page.wait_for_timeout(100)
    check("a movement of the pointer brings them back", was_hidden and not page.evaluate("() => document.getElementById('subVideoWrap').classList.contains('ctl-hidden')") and page.is_visible("#subControls"))
    # (the hidden controls take no clicks, as the picture is what is under the pointer then: a click goes through the page, as a key would)
    qclick(page, "#subPlayBtn"); page.mouse.move(*video_mid); page.wait_for_timeout(2900)
    check("they stay while the video is paused", not page.evaluate("() => document.getElementById('subVideoWrap').classList.contains('ctl-hidden')") and page.is_visible("#subControls"))
    qclick(page, "#subPlayBtn"); page.mouse.move(*ctl_mid); page.wait_for_timeout(2900)
    check("and while the pointer is over them, the video playing", page.evaluate("() => document.getElementById('subVideoWrap').classList.contains('playing')") and not page.evaluate("() => document.getElementById('subVideoWrap').classList.contains('ctl-hidden')") and page.is_visible("#subControls"))
    page.mouse.move(*video_mid); page.wait_for_timeout(2900)
    was_hidden = page.evaluate("() => document.getElementById('subVideoWrap').classList.contains('ctl-hidden')")
    check("once the pointer leaves them they hide again", was_hidden)
    page.mouse.move(*ctl_mid); page.wait_for_timeout(60)
    check("moving the pointer over where the hidden controls were brings them back", was_hidden and not page.evaluate("() => document.getElementById('subVideoWrap').classList.contains('ctl-hidden')"))
    qclick(page, "#subPlayBtn"); page.mouse.move(*video_mid)
    # ---- a cue's menu: right click, the "…" button, the menu key
    page.mouse.click(*cue_at(page, 1), button="right"); page.wait_for_timeout(100)
    labels = page.evaluate("() => [...document.querySelectorAll('#subCueMenu .sub-menu-item span')].map(s => s.textContent)")
    check("a right click on a cue opens the app's own menu (Edit, Delete, merge with the next and the previous, Play from here), not the WebView's",
          page.is_visible("#subCueMenu") and labels == ["Edit", "Delete", "Merge with next", "Merge with previous", "Play from here"] and page.evaluate("() => window.__mock.cmPrevented") is True and page.evaluate("() => document.querySelector('#subCues .sub-cue[data-i=\"1\"]').classList.contains('menu-target')"), f"{labels}")
    shot(page, "subs-player-menu-en")
    was_open = page.is_visible("#subCueMenu")
    page.mouse.click(700, 75); page.wait_for_timeout(50)
    check("a click elsewhere closes the menu", was_open and not page.is_visible("#subCueMenu"))
    page.click("#subCues .sub-cue[data-i='0'] .sub-cue-more"); page.wait_for_timeout(50)
    check("the '…' button of a cue opens the menu too; the first cue has nothing before it to merge with", page.is_visible("#subCueMenu") and page.evaluate("() => document.querySelector('#subCueMenu [data-act=\"merge-prev\"]').disabled && !document.querySelector('#subCueMenu [data-act=\"merge-next\"]').disabled"))
    was_open = page.is_visible("#subCueMenu")
    page.keyboard.press("Escape"); page.wait_for_timeout(50)
    check("Escape closes the menu", was_open and not page.is_visible("#subCueMenu"))
    page.mouse.click(*cue_at(page, 2), button="right"); page.wait_for_timeout(80)
    check("and the last cue has nothing after it", page.evaluate("() => document.querySelector('#subCueMenu [data-act=\"merge-next\"]').disabled && !document.querySelector('#subCueMenu [data-act=\"merge-prev\"]').disabled"))
    was_open = page.is_visible("#subCueMenu")
    page.evaluate("() => document.getElementById('subCues').dispatchEvent(new Event('scroll'))"); page.wait_for_timeout(50)
    check("a scroll of the list closes the menu", was_open and not page.is_visible("#subCueMenu"))
    page.focus("#subCues .sub-cue[data-i='1'] .sub-cue-main"); page.keyboard.press("ContextMenu"); page.wait_for_timeout(50)
    check("the menu key of a focused cue opens it, and the menu takes the keyboard", page.is_visible("#subCueMenu") and page.evaluate("() => document.activeElement?.closest('#subCueMenu') !== null"))
    page.keyboard.press("Escape")
    # ---- a click plays from the cue; the menu plays from here
    page.evaluate("() => { window.__mock.t = 0; }"); page.click("#subCues .sub-cue[data-i='2'] .sub-cue-main"); page.wait_for_timeout(50)
    check("a single click on a cue still plays it from its start, marks it in the list and shows it on the video", video_state(page)["playing"] is True and video_state(page)["t"] == 8 and page.evaluate("() => document.querySelector('#subCues .sub-cue[data-i=\"2\"]').classList.contains('now')") and page.inner_text("#subOverlay") == "everyone")
    if video_state(page)["playing"]: qclick(page, "#subPlayBtn")
    page.evaluate("() => { window.__mock.t = 0; }")
    page.mouse.click(*cue_at(page, 2), button="right"); page.wait_for_timeout(60); qclick(page, "#subCueMenu [data-act='play']"); page.wait_for_timeout(50)
    check("Play from here starts the video at the cue and closes the menu", video_state(page)["playing"] is True and video_state(page)["t"] == 8 and not page.is_visible("#subCueMenu"))
    if video_state(page)["playing"]: qclick(page, "#subPlayBtn")
    # ---- editing a cue
    qclick(page, "#subCues .sub-cue[data-i='1'] .sub-cue-more"); qclick(page, "#subCueMenu [data-act='edit']"); page.wait_for_timeout(50)
    edit0 = page.evaluate("() => [document.querySelector('.sub-cue.editing textarea')?.value, document.querySelector('.sub-cue.editing [data-f=start]')?.value, document.querySelector('.sub-cue.editing [data-f=end]')?.value]")
    check("Edit turns the cue into an editor with its text and its two times", edit0[0] == "with a very long list of spoken words for" and edit0[1] == "00:00:03,500" and edit0[2] == "00:00:07,900", f"{edit0}")
    shot(page, "subs-player-edit-en")
    page.fill(".sub-cue.editing textarea", "Edited words"); page.fill(".sub-cue.editing [data-f=start]", "0:05"); page.fill(".sub-cue.editing [data-f=end]", "00:00:06,000")
    qclick(page, ".sub-cue.editing [data-edit='save']"); page.wait_for_timeout(50)
    srt = page.evaluate("() => window.talkySubs.srtOf(window.talkySubs.cues())")
    page.evaluate("() => { const v = document.getElementById('subVideo'); v.currentTime = 5.5; v.dispatchEvent(new Event('timeupdate')); }")
    check("Save keeps the new text and times (short forms are understood): the cue, the list, the overlay and the SRT all change",
          page.evaluate("() => { const c = window.talkySubs.cues()[1]; return c.text === 'Edited words' && c.start === 5 && c.end === 6; }") and not page.locator(".sub-cue.editing").count() and page.inner_text("#subCues .sub-cue[data-i='1'] span") == "Edited words"
          and page.inner_text("#subOverlay") == "Edited words" and "2\n00:00:05,000 --> 00:00:06,000\nEdited words\n" in srt and "00:00:03,500" not in srt, srt)
    page.dblclick("#subCues .sub-cue[data-i='2'] .sub-cue-main"); page.wait_for_timeout(50)
    check("a double click on a cue opens the editor", page.locator(".sub-cue.editing").count() == 1 and page.evaluate("() => document.querySelector('.sub-cue.editing textarea').value") == "everyone")
    page.fill(".sub-cue.editing textarea", "Not kept"); was_open = page.locator(".sub-cue.editing").count() == 1
    qclick(page, ".sub-cue.editing [data-edit='cancel']"); page.wait_for_timeout(50)
    check("Cancel leaves the cue as it was", was_open and page.evaluate("() => window.talkySubs.cues()[2].text") == "everyone" and not page.locator(".sub-cue.editing").count())
    page.focus("#subCues .sub-cue[data-i='2'] .sub-cue-main"); page.keyboard.press("F2"); page.wait_for_timeout(50)
    page.fill(".sub-cue.editing textarea", "Everyone here"); page.keyboard.press("Control+Enter"); page.wait_for_timeout(50)
    check("F2 edits, Ctrl+Enter saves", page.evaluate("() => window.talkySubs.cues()[2].text") == "Everyone here" and not page.locator(".sub-cue.editing").count())
    page.focus("#subCues .sub-cue[data-i='2'] .sub-cue-main"); page.keyboard.press("F2"); page.wait_for_timeout(50)
    page.fill(".sub-cue.editing [data-f=start]", "abc"); qclick(page, ".sub-cue.editing [data-edit='save']"); page.wait_for_timeout(80)
    check("a time that is not a time is refused and said; the editor stays open", page.locator(".sub-cue.editing").count() == 1 and page.evaluate("() => document.querySelector('.sub-cue.editing [data-f=start]').classList.contains('bad')") and "Write the times as" in page.inner_text("#toastText") and page.evaluate("() => window.talkySubs.cues()[2].start") == 8)
    page.fill(".sub-cue.editing [data-f=start]", "00:00:09"); page.fill(".sub-cue.editing [data-f=end]", "00:00:01,000"); qclick(page, ".sub-cue.editing [data-edit='save']"); page.wait_for_timeout(80)
    check("an end before the start is refused too", page.locator(".sub-cue.editing").count() == 1 and page.evaluate("() => document.querySelector('.sub-cue.editing [data-f=end]').classList.contains('bad') && !document.querySelector('.sub-cue.editing [data-f=start]').classList.contains('bad')"))
    qclick(page, ".sub-cue.editing [data-edit='cancel']"); page.wait_for_timeout(50)
    page.click("#subSaveBtn"); page.wait_for_timeout(150)
    check("Save SRT writes the edited cues", "Edited words" in calls(page, "save_text_into")[-1][1]["text"] and "Everyone here" in calls(page, "save_text_into")[-1][1]["text"] and "00:00:03,500" not in calls(page, "save_text_into")[-1][1]["text"])
    # ---- delete, merge
    page.mouse.click(*cue_at(page, 2), button="right"); page.wait_for_timeout(60); qclick(page, "#subCueMenu [data-act='delete']"); page.wait_for_timeout(80)
    check("Delete removes the cue from the list and the SRT, and offers Undo", page.evaluate("() => window.talkySubs.cues().length") == 2 and page.locator("#subCues .sub-cue").count() == 2 and "Everyone here" not in page.evaluate("() => window.talkySubs.srtOf(window.talkySubs.cues())") and page.inner_text("#toastText") == "Cue deleted" and page.is_visible("#toastUndo"))
    page.click("#toastUndo"); page.wait_for_timeout(50)
    check("Undo brings the cue back", page.evaluate("() => window.talkySubs.cues().length") == 3 and page.evaluate("() => window.talkySubs.cues()[2].text") == "Everyone here")
    page.mouse.click(*cue_at(page, 0), button="right"); page.wait_for_timeout(60); qclick(page, "#subCueMenu [data-act='merge-next']"); page.wait_for_timeout(80)
    merged = page.evaluate("() => window.talkySubs.cues()")
    check("Merge with the next joins the two texts and spans both times", len(merged) == 2 and merged[0]["text"] == "Hello world welcome to the holiday video Edited words" and merged[0]["start"] == 0 and merged[0]["end"] == 6 and not page.is_visible("#subCueMenu"))
    page.mouse.click(*cue_at(page, 1), button="right"); page.wait_for_timeout(60); qclick(page, "#subCueMenu [data-act='merge-prev']"); page.wait_for_timeout(80)
    merged = page.evaluate("() => window.talkySubs.cues()")
    check("Merge with the previous does the same upwards", len(merged) == 1 and merged[0]["text"] == "Hello world welcome to the holiday video Edited words Everyone here" and merged[0]["start"] == 0 and merged[0]["end"] == 8.4)
    # ---- the mini player: the same video keeps playing on the other views
    if not video_state(page)["playing"]: qclick(page, "#subPlayBtn")
    plays0 = video_state(page)["plays"]
    page.click("#navStudio"); page.wait_for_timeout(150)
    mini = page.evaluate("() => { const r = document.getElementById('subMini').getBoundingClientRect(); return [document.getElementById('subVideo').parentElement.id, document.getElementById('subOverlay').parentElement.id, innerWidth, innerHeight, r.left, r.right, r.top, r.bottom, r.width]; }")
    check("leaving the Subtitles view shows the same video in the mini player (bottom corner away from the sidebar), still playing",
          page.is_visible("#subMini") and mini[0] == "subMiniVideo" and mini[1] == "subMiniVideo" and mini[5] > mini[2] / 2 and mini[7] > mini[3] / 2 and video_state(page)["playing"] is True and video_state(page)["plays"] == plays0 and page.inner_text("#subMiniTitle") == "holiday" and abs(mini[8] - 320) <= 2, f"{mini}")
    shot(page, "subs-player-mini-en")
    qclick(page, "#subMiniPlayBtn")
    check("the mini player's button pauses, and the player's button says so too", video_state(page)["playing"] is False and page.get_attribute("#subPlayBtn", "aria-label") == "Play")
    qclick(page, "#subMiniPlayBtn")
    page.click("#subMiniBackBtn"); page.wait_for_timeout(150)
    check("'Back to subtitles' returns to the view with the video back in the player, still playing", view_active(page, "subs") and not page.is_visible("#subMini") and page.evaluate("() => document.getElementById('subVideo').parentElement.id") == "subVideoWrap" and video_state(page)["playing"] is True)
    qclick(page, "#subMiniBtn"); page.wait_for_timeout(150)
    check("the mini player's button in the controls goes back to the view the video was opened from (Settings, where it was dropped), with the mini player", view_active(page, "settings") and page.is_visible("#subMini") and page.evaluate("() => document.getElementById('subVideo').parentElement.id") == "subMiniVideo")
    page.click("#subMiniCloseBtn"); page.wait_for_timeout(100)
    check("closing the mini player pauses the video and puts it back in the player", video_state(page)["playing"] is False and not page.is_visible("#subMini") and page.evaluate("() => document.getElementById('subVideo').parentElement.id") == "subVideoWrap")
    page.click("#navTexts"); page.wait_for_timeout(100)
    check("a closed mini player stays closed on the next view", page.locator("#subMini").count() == 1 and not page.is_visible("#subMini"))
    page.click("#navSubs"); page.wait_for_timeout(100); page.click("#navVoices"); page.wait_for_timeout(100)
    check("back in the Subtitles view once, it follows again", view_active(page, "voices") and page.is_visible("#subMini"))
    page.click("#navSubs"); page.wait_for_timeout(100)
    page.click("#subAnotherBtn"); page.wait_for_timeout(100)
    check("'Another video' returns to the drop zone", page.is_visible("#subDropzone") and page.locator("#subCues .sub-cue").count() == 0)
    check("and the mini player leaves with the video", not page.is_visible("#subMini") and page.evaluate("() => document.getElementById('subVideo').parentElement.id") == "subVideoWrap")
    page.evaluate("() => { window.talkyDrop(['/tmp/voice.ogg']); }"); page.wait_for_timeout(150)
    page.click("#dropCancel"); page.wait_for_timeout(100)
    check("Cancel does nothing to the file", not page.evaluate("() => document.getElementById('dropDlg').classList.contains('open')") and page.evaluate("() => window.__mock.imports.length") == 2)
    # ---- updates: a found release waits for the Update button; the download shows like a model download; no release is said plainly
    page.click("#navSettings"); page.wait_for_timeout(200)
    row = page.evaluate("() => { const i = document.querySelector(\"#settingsBody input[data-k='updatesAuto']\"); return [!!i, i && i.checked, !!document.getElementById('updNow'), document.getElementById('updStatus').textContent]; }")
    check("settings offer the automatic update check (on) and a check by hand", row[0] and row[1] and row[2], f"{row}")
    page.click("#updNow"); page.wait_for_timeout(100)
    check("'Check now' asks the backend", len(calls(page, "update_check")) == 1)
    emit(page, "update", state="checking"); page.wait_for_timeout(50)
    check("the result line says checking", page.inner_text("#updStatus").strip() != "", page.inner_text("#updStatus"))
    emit(page, "update", state="none"); page.wait_for_timeout(100)
    check("'no update' is said as: the latest version is installed", page.inner_text("#updStatus").strip() == "The latest version is installed" and "latest version" in page.inner_text("#toast"), f"{page.inner_text('#updStatus')!r} / {page.inner_text('#toast')!r}")
    check("with no newer version the button offers a check again", page.inner_text("#updNow") == "Check now" and page.is_enabled("#updNow"), page.inner_text("#updNow"))
    emit(page, "update", state="found", text="1.1.0"); page.wait_for_timeout(100)
    check("a found release shows the notice bar", page.evaluate("() => document.getElementById('notice').classList.contains('show')") and "1.1.0" in page.inner_text("#noticeText"), page.inner_text("#noticeText"))
    check("in Settings the button becomes the way to get the release (the release page on Linux)", page.inner_text("#updNow") == "Get it from the release page" and page.is_enabled("#updNow"), page.inner_text("#updNow"))
    shot(page, "update-found")
    emit(page, "update", state="downloading", text="1.1.0", bytes=500, total=1000); page.wait_for_timeout(100)
    check("the update's download shows in the download strip like a model download", page.evaluate("() => document.getElementById('dlbar').classList.contains('show')") and "50%" in page.inner_text("#dlPct"), page.inner_text("#dlPct"))
    check("and the button shows the download's progress while it is busy", "50%" in page.inner_text("#updNow") and page.is_disabled("#updNow"), page.inner_text("#updNow"))
    shot(page, "update-downloading")
    emit(page, "update", state="ready", text="1.1.0"); page.wait_for_timeout(100)
    page.click("#updNow"); page.wait_for_timeout(100)
    check("on Linux the downloaded update opens the release page (from the Settings button)", page.evaluate("() => window.__mock.upd") == ["open"], str(page.evaluate("() => window.__mock.upd")))
    check("no page errors in the second session", not errors, str(errors)[:200])
    ctx.close()

    # ---- Windows: a found release is downloaded by the Update button and installed silently; the start-with-Windows rows
    state = fixture(); state["settings"]["onboarded"] = True; state["settings"]["ui"] = "en"; state["platform"] = "windows"; state["autostartOn"] = False
    ctx, page, errors = open_window(browser, state, ui="en")
    page.click("#navSettings"); page.wait_for_timeout(200)
    check("on Windows Settings offer starting with Windows and the tray-only start", page.locator("#settingsBody input[data-k='autostart']").count() == 1 and page.is_checked("#settingsBody input[data-k='autostartHidden']"))
    page.click("#settingsBody .ios-switch[data-k='autostart']"); page.wait_for_timeout(300)
    check("switching it on saves the setting (the backend registers the start entry)", page.evaluate("() => window.__mock.state.settings.autostart") is True)
    emit(page, "update", state="found", text="1.1.0"); page.wait_for_timeout(100)
    check("the Update button is offered", page.inner_text("#noticeBtn") == "Update")
    check("in Settings 'Check now' has become 'Update now'", page.inner_text("#updNow") == "Update now" and page.is_enabled("#updNow"), page.inner_text("#updNow"))
    page.click("#updNow"); page.wait_for_timeout(150)
    check("'Update now' downloads the installer", page.evaluate("() => window.__mock.upd") == ["download"], str(page.evaluate("() => window.__mock.upd")))
    emit(page, "update", state="ready", text="1.1.0"); page.wait_for_timeout(150)
    check("the downloaded installer is installed without asking (silent install and restart)", page.evaluate("() => window.__mock.upd") == ["download", "install"] and "being installed" in page.inner_text("#toast"), page.inner_text("#toast"))
    check("no page errors in the Windows session", not errors, str(errors)[:200])
    ctx.close()

    # ---- Persian (right to left): the same player, menu, editor and mini player in the other direction
    state = fixture(); state["settings"]["onboarded"] = True; state["settings"]["ui"] = "fa"
    ctx, page, errors = open_window(browser, state, ui="fa")
    page.evaluate("() => { window.talkyDrop(['/tmp/holiday.mp4']); }"); page.wait_for_timeout(150)
    page.locator("#dropActs input[value='text']").uncheck(); page.locator("#dropActs input[value='subs']").check(); page.click("#dropOk"); page.wait_for_timeout(300)
    fwords = [{"text": w, "start": 0.6 * i, "end": 0.6 * i + 0.5} for i, w in enumerate(["سلام", "دنیا", "این", "یک", "تست", "زیرنویس", "فارسی", "برای", "ویدیوی", "تعطیلات", "است"])]
    emit(page, "file-done", lang="fa", dur=6.6, path="/tmp/holiday.mp4", words=fwords); page.wait_for_timeout(200)
    check("in Persian the window is right to left and the player's controls speak Persian", page.evaluate("() => document.documentElement.dir") == "rtl" and page.get_attribute("#subPlayBtn", "aria-label") == "پخش" and page.get_attribute("#subFullBtn", "title") == "تمام‌صفحه" and page.get_attribute("#subMuteBtn", "title") == "بی‌صدا" and page.inner_text("#subMiniBackBtn") == "بازگشت به زیرنویس" and page.evaluate("() => window.talkySubs.cues().length") == 2, f"{page.get_attribute('#subPlayBtn', 'aria-label')} / {page.get_attribute('#subFullBtn', 'title')}")
    page.evaluate(FAKE_VIDEO); page.wait_for_timeout(100)
    video_mid = page.evaluate("() => { const r = document.getElementById('subVideoWrap').getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }")
    page.mouse.move(*video_mid); shot(page, "subs-player-idle-fa")
    seek = page.evaluate("() => { const r = document.getElementById('subSeek').getBoundingClientRect(); return [r.left, r.width, r.top + r.height / 2]; }")
    page.mouse.click(seek[0] + seek[1] * 0.25, seek[2]); page.mouse.move(*video_mid)
    check("the seek bar runs left to right in Persian too (like the arrow keys)", abs(video_state(page)["t"] - 8.5 * 0.25) < 0.01 and page.evaluate("() => document.getElementById('subSeekFill').style.width") == "25%" and page.inner_text("#subTime") == "0:02 / 0:08")
    page.evaluate("() => { const v = document.getElementById('subVideo'); v.currentTime = 5; v.dispatchEvent(new Event('timeupdate')); }")
    check("the cue of the moment shows over the video, above the seek bar, and is marked in the list", page.inner_text("#subOverlay") == "ویدیوی تعطیلات است" and page.evaluate("() => { const o = document.getElementById('subOverlay').getBoundingClientRect(), bar = document.getElementById('subSeek').getBoundingClientRect(), p = document.getElementById('subVideo').getBoundingClientRect(); return o.bottom <= bar.top && o.top >= p.top && o.left >= p.left && o.right <= p.right && document.querySelector('#subCues .sub-cue[data-i=\"1\"]').classList.contains('now'); }"))
    page.click("#subPlayBtn"); page.mouse.move(*video_mid); shot(page, "subs-player-controls-fa")
    qclick(page, "#subPlayBtn")
    page.mouse.click(*cue_at(page, 0), button="right"); page.wait_for_timeout(100)
    labels = page.evaluate("() => [...document.querySelectorAll('#subCueMenu .sub-menu-item span')].map(s => s.textContent)")
    check("the menu of a cue speaks Persian", labels == ["ویرایش", "حذف", "ادغام با زیرنویس بعدی", "ادغام با زیرنویس قبلی", "پخش از اینجا"], f"{labels}")
    shot(page, "subs-player-menu-fa")
    qclick(page, "#subCueMenu [data-act='edit']"); page.wait_for_timeout(80)
    shot(page, "subs-player-edit-fa")
    page.fill(".sub-cue.editing textarea", "متن ویرایش‌شده"); page.fill(".sub-cue.editing [data-f=start]", "00:00:00,500"); qclick(page, ".sub-cue.editing [data-edit='save']"); page.wait_for_timeout(60)
    check("editing saves in Persian as well", page.evaluate("() => window.talkySubs.cues()[0].text") == "متن ویرایش‌شده" and page.evaluate("() => window.talkySubs.cues()[0].start") == 0.5 and "00:00:00,500 --> 00:00:04,700\nمتن ویرایش‌شده" in page.evaluate("() => window.talkySubs.srtOf(window.talkySubs.cues())"))
    qclick(page, "#subPlayBtn"); page.click("#navStudio"); page.wait_for_timeout(150)
    mini = page.evaluate("() => { const r = document.getElementById('subMini').getBoundingClientRect(); return [r.left, r.right, r.top, r.bottom, innerWidth, innerHeight, document.getElementById('subVideo').parentElement.id]; }")
    check("in the right-to-left window the mini player sits in the bottom corner away from the sidebar (the left one)", page.is_visible("#subMini") and mini[1] < mini[4] / 2 and mini[3] > mini[5] / 2 and mini[6] == "subMiniVideo" and video_state(page)["playing"] is True, f"{mini}")
    shot(page, "subs-player-mini-fa")
    check("no page errors in the Persian session", not errors, str(errors)[:200])
    ctx.close()
    browser.close()

server.shutdown()
check("the whole run never showed the system's own dialog", not native_dialogs, str(native_dialogs))
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
