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
PORT = int(os.environ.get("UI_CHECK_PORT", "8768"))  # UI_CHECK_PORT=<n>: another checkout's run of this test may hold the default
results = []


def shot(page, name):
    """UI_CHECK_SHOTS=<dir>: a screenshot of the window at this point (for looking at a design)"""
    if os.environ.get("UI_CHECK_SHOTS"):
        page.wait_for_timeout(450)  # let the step's entrance animation finish
        os.makedirs(os.environ["UI_CHECK_SHOTS"], exist_ok=True)
        page.screenshot(path=os.path.join(os.environ["UI_CHECK_SHOTS"], f"{name}.png"))


def badge_inside(page):
    """the word and recordings counters lie inside their sidebar row (the shared sheet's absolute badge pulled them over the brand); a counter with nothing to count is hidden"""
    return page.evaluate("""() => { const shown = ['count', 'voiceCount'].map(id => document.getElementById(id)).filter(e => !e.classList.contains('hidden'));
      return shown.length >= 1 && shown.every(e => { const r = e.getBoundingClientRect(), p = e.parentElement.getBoundingClientRect();
        return r.width > 0 && r.left >= p.left - 1 && r.right <= p.right + 1 && r.top >= p.top - 1 && r.bottom <= p.bottom + 1; }); }""")


def ink_pixels(png):
    """The spots where a PNG screenshot (8-bit grey, RGB or RGBA, not interlaced) differs from the colour of
    its top-left corner: what the wizard's calligraphy drew on its card. [(x, y)] in pixels of the image.
    Plain Python (zlib and the PNG filters), so that the test needs no image library."""
    import struct, zlib
    pos, idat, w, h, ct = 8, b"", 0, 0, 0
    while pos < len(png):
        ln, kind = struct.unpack(">I4s", png[pos:pos + 8]); data = png[pos + 8:pos + 8 + ln]
        if kind == b"IHDR": w, h, _depth, ct = struct.unpack(">IIBB", data[:10])
        elif kind == b"IDAT": idat += data
        pos += 12 + ln
    bpp = {0: 1, 2: 3, 4: 2, 6: 4}[ct]
    ch = bpp - 1 if ct in (4, 6) else bpp  # the colour without the alpha
    raw = zlib.decompress(idat); stride = w * bpp; prev = bytearray(stride); i = 0; px = []
    for _ in range(h):
        f = raw[i]; line = bytearray(raw[i + 1:i + 1 + stride]); i += 1 + stride
        for x in range(stride):
            a = line[x - bpp] if x >= bpp else 0; b = prev[x]; c = prev[x - bpp] if x >= bpp else 0
            if f == 1: line[x] = (line[x] + a) & 255
            elif f == 2: line[x] = (line[x] + b) & 255
            elif f == 3: line[x] = (line[x] + ((a + b) >> 1)) & 255
            elif f == 4:
                p = a + b - c; pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        px.extend(tuple(line[k:k + ch]) for k in range(0, stride, bpp)); prev = line
    bg = px[0]
    spots = [(n % w, n // w) for n, p in enumerate(px) if sum(abs(p[c] - bg[c]) for c in range(ch)) > 60]
    return spots, w, h


def boxes_hit(a, b):
    """whether two [left, top, right, bottom] boxes overlap"""
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def box_inside(a, b):
    return a[0] >= b[0] - 0.6 and a[1] >= b[1] - 0.6 and a[2] <= b[2] + 0.6 and a[3] <= b[3] + 0.6


RAIL_GEOMETRY = """() => { const r = el => { const b = el.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom]; };
  const items = [...document.querySelectorAll('.nav-stack .nav-item')];
  const active = document.querySelector('.nav-item.active'), mark = getComputedStyle(active, '::before');
  return { rtl: document.documentElement.dir === 'rtl',
    items: items.map(it => ({ box: r(it), glyph: r(it.querySelector('svg')), title: it.title, label: it.getAttribute('aria-label'), view: it.dataset.view })),
    toggle: r(document.getElementById('railToggle')), gaps: items.slice(1).map((it, i) => Math.round((r(it)[1] - r(items[i])[3]) * 10) / 10),
    badges: ['count', 'voiceCount', 'textCount'].map(id => { const e = document.getElementById(id); return { id, shown: !e.classList.contains('hidden'), box: r(e), text: e.textContent, glyph: r(e.parentElement.querySelector('svg')) }; }),
    sidebar: r(document.getElementById('sidebar')), mark: [mark.content, mark.width, mark.backgroundColor, mark.left, mark.right],
    activeBg: getComputedStyle(active).backgroundColor, idleBg: getComputedStyle(document.querySelector('.nav-item:not(.active)')).backgroundColor }; }"""

# what the sidebar's icons are called (the tooltips of the folded rail)
SECTION_NAMES = {"en": {"studio": "Studio", "file": "Open audio", "voices": "Voices", "texts": "Texts", "subs": "Subtitles", "models": "Models", "settings": "Settings"},
                 "fa": {"studio": "استودیو", "file": "باز کردن صوت", "voices": "ویس‌ها", "texts": "متن‌ها", "subs": "زیرنویس", "models": "مدل‌ها", "settings": "تنظیمات"}}

MIC_ROW = """([prefix, ids]) => { const r = el => { const b = el.getBoundingClientRect(); return { l: b.left, t: b.top, r: b.right, b: b.bottom, w: b.width, h: b.height, cy: b.top + b.height / 2 }; };
  const g = id => document.getElementById(id), boxEl = document.querySelector(ids.box), pick = document.querySelector(prefix + ' .psel[data-psel="' + ids.pick + '"]'), btn = pick.querySelector(':scope > button'), lbl = btn.querySelector('.psel-lbl') || btn, refresh = g(ids.refresh);
  return { rtl: document.documentElement.dir === 'rtl', pick: r(pick), trunc: lbl.scrollWidth > lbl.clientWidth + 1, title: btn.title, text: lbl.textContent, refresh: refresh ? r(refresh) : null, refreshIcon: !!refresh?.querySelector('svg'), refreshText: refresh ? refresh.textContent.trim() : '?',
    test: r(g(ids.test)), meter: r(g(ids.meter)), meterOn: g(ids.meter).classList.contains('on'), verdict: g('micVerdict') ? [g('micVerdict').textContent, g('micVerdict').className] : null,
    box: boxEl ? r(boxEl) : null, pad: boxEl ? ['paddingLeft', 'paddingRight'].map(k => parseFloat(getComputedStyle(boxEl)[k]) || 0) : [0, 0] }; }"""
SETTINGS_MIC = ["#settingsBody", {"pick": "micPick", "refresh": "micRefresh", "test": "micTestBtn", "meter": "micLevel", "box": "#settingsBody .mic-box"}]
WIZARD_MIC = ["#wizardOverlay", {"pick": "wzMicPick", "refresh": "wzMicRefresh", "test": "obMicTest", "meter": "obMicEq", "box": "#wizardOverlay .wz-mic-box"}]


def mic_row_checks(page, where, scope):
    """report 114: the picker on its own full-width line with the refresh action as an icon button at its end, then the test button and the level meter on one line"""
    g = page.evaluate(MIC_ROW, scope)
    p, rf, t, m, box = g["pick"], g["refresh"], g["test"], g["meter"], g["box"] or {"l": 0, "t": 0, "r": 0, "b": 0, "w": 0, "h": 0}
    box["l"] += g["pad"][0]; box["r"] -= g["pad"][1]  # the box's inner edges (the wizard's has a padding)
    check(f"{where}: the input picker has a line of its own and fills it", g["box"] is not None and p["w"] >= box["w"] * 0.8, f"picker {p['w']:.0f}px of {box['w']:.0f}px")
    after = (lambda a, b: a["l"] >= b["r"] - 0.6) if not g["rtl"] else (lambda a, b: a["r"] <= b["l"] + 0.6)  # "after" in the reading direction
    edge = (lambda e: e["r"] >= box["r"] - 0.6) if not g["rtl"] else (lambda e: e["l"] <= box["l"] + 0.6)
    check(f"{where}: the refresh action is an icon button at the picker's end, on the same line",
          bool(rf) and abs(rf["cy"] - p["cy"]) < 1 and after(rf, p) and edge(rf) and g["refreshIcon"] and not g["refreshText"],
          f"rtl {g['rtl']}, picker centre y {p['cy']:.0f}, refresh y {rf and round(rf['cy'])}, picker box {[round(p['l']), round(p['r'])]}, refresh box {rf and [round(rf['l']), round(rf['r'])]}, icon {g['refreshIcon']} text {g['refreshText']!r}")
    check(f"{where}: the test button and the level meter share one line under the picker, the meter after the button", abs(m["cy"] - t["cy"]) < 1.5 and t["t"] >= p["b"] - 0.6 and after(m, t) and m["w"] >= 50,
          f"test y {t['cy']:.0f} meter y {m['cy']:.0f}, meter {m['w']:.0f}px wide, test box {[round(t['l']), round(t['r'])]} meter box {[round(m['l']), round(m['r'])]}")
    return g


POP_STATE = """sel => { const pop = document.querySelector(sel), b = pop.getBoundingClientRect(), trigger = pop._trigger || pop.previousElementSibling, t = trigger.getBoundingClientRect(), c = getComputedStyle(pop);
  const hit = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2), dir = document.documentElement.dir;
  return { open: pop.classList.contains('open'), pos: c.position, layer: pop.matches(':popover-open'), root: pop.parentElement === document.body,
    inside: b.width > 0 && b.height > 0 && b.left >= -0.6 && b.top >= -0.6 && b.right <= innerWidth + 0.6 && b.bottom <= innerHeight + 0.6, top: hit === pop || pop.contains(hit),
    below: b.top >= t.bottom - 0.6, above: b.bottom <= t.top + 0.6, flush: dir === 'rtl' ? Math.abs(b.left - t.left) < 1.5 || b.left < 8.6 : Math.abs(b.right - t.right) < 1.5 || b.right > innerWidth - 8.6,
    expanded: trigger.getAttribute('aria-expanded') }; }"""


def list_open_well(page, sel, name, beside=True):
    """report 109: an open list lies inside the window, is drawn on top, flush with its trigger's end edge — and,
    unless the window is too short for it anywhere (`beside`), under its trigger or above it (never cut)"""
    s = page.evaluate(POP_STATE, sel)
    check(name, s["open"] and s["pos"] == "fixed" and s["inside"] and s["top"] and s["flush"] and s["expanded"] == "true" and (s["layer"] or s["root"]) and (not beside or s["below"] or s["above"]), f"{s}")
    return s


def shot_clip(page, name, selector, pad=6):
    """UI_CHECK_SHOTS=<dir>: a close-up of one element (for looking at a design)"""
    if os.environ.get("UI_CHECK_SHOTS"):
        page.wait_for_timeout(450)
        b = page.locator(selector).bounding_box()
        os.makedirs(os.environ["UI_CHECK_SHOTS"], exist_ok=True)
        page.screenshot(path=os.path.join(os.environ["UI_CHECK_SHOTS"], f"{name}.png"), clip={"x": max(0, b["x"] - pad), "y": max(0, b["y"] - pad), "width": b["width"] + 2 * pad, "height": b["height"] + 2 * pad})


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
      case "mic_devices": return JSON.parse(JSON.stringify(m.mics || ["Microphone Array (Realtek(R) Audio)", "Stereo Mix (Realtek High Definition Audio)"]));
      case "mic_test_start": setTimeout(() => emit("mic-level", { level: 0.5 }), 100); setTimeout(() => emit("mic-level", { level: -1 }), 600); return null;
      case "mic_test_stop": return null;
      case "list_recordings": { let r = JSON.parse(JSON.stringify(m.recordings || [])); if (args.q) r = r.filter(v => (v.name + " " + (v.label || "")).toLowerCase().includes(args.q.toLowerCase())); return r; }
      case "list_texts": { let t = JSON.parse(JSON.stringify(m.texts || [])); if (args.q) t = t.filter(x => (x.name + " " + (x.label || "") + " " + (x.preview || "")).toLowerCase().includes(args.q.toLowerCase())); return t; }
      case "save_text_into": { const ext = args.ext || "txt", name = args.stem + "." + ext, path = "/tmp/Talky/texts/" + name; m.texts = m.texts || []; m.texts.unshift({ name, path, bytes: args.text.length, modified: Date.now(), star: false, label: "", lang: args.lang || "", kind: ext, preview: args.text.slice(0, 60), full: args.text }); return path; }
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


def open_window(browser, state, ui=None, reduced_motion=None, init=""):
    ctx = browser.new_context(viewport={"width": 1100, "height": 760}, **({"reduced_motion": reduced_motion} if reduced_motion else {}))
    if init:
        ctx.add_init_script(init)  # a change of the engine itself (for example: no Popover API)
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
    check("the microphone test starts: the level meter follows the loudness", page.inner_text("#obMicTest") == "Stop test" and page.evaluate("() => document.getElementById('obMicEq').classList.contains('on') && document.querySelector('#obMicEq span').style.getPropertyValue('--lv') !== ''"))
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
    # the folded rail's whole design (counters, tooltips, the active mark, in both directions) is checked
    # further below with counts to show; here the counters must at least stay inside the rail
    check("folded, the counters stay inside the rail (nothing spills out of the window)", page.evaluate("""() => [...document.querySelectorAll('.nav-badge:not(.hidden)')].every(e => { const r = e.getBoundingClientRect(), s = document.getElementById('sidebar').getBoundingClientRect();
      return r.left >= s.left - 1 && r.right <= s.right + 1 && r.top >= s.top - 1 && r.bottom <= s.bottom + 1; })""") and page.evaluate("() => [...document.querySelectorAll('.nav-badge.hidden')].every(e => e.getBoundingClientRect().width === 0)"))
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
    # words heard while the recording runs (not committed yet) take the empty state's place
    emit(page, "recording-state", recording=True); emit(page, "status", {"kind": "recording", "lang": "en"})
    page.wait_for_timeout(100)
    check("a recording with nothing heard yet still shows the empty state", not page.evaluate("() => document.getElementById('empty').classList.contains('hidden')"))
    emit(page, "events", id=9, reset=False, lang="en", events=[{"type": "partial", "open": [{"text": "live", "start": 0, "end": 0.2}, {"text": "words", "start": 0.2, "end": 0.4}], "tail": []}])
    page.wait_for_timeout(150)
    check("words heard while recording hide the empty state and the placeholder (nothing sits above the live text)", page.evaluate("() => document.getElementById('empty').classList.contains('hidden') && getComputedStyle(document.getElementById('transcript'), '::before').content === 'none'") and page.inner_text("#transcript").strip() != "", page.evaluate("() => document.getElementById('empty').className + ' / ' + getComputedStyle(document.getElementById('transcript'), '::before').content"))
    check("while recording the meta line only counts the words heard (nothing can be played yet)", page.inner_text("#tMeta") == "2 words", page.inner_text("#tMeta"))
    check("the actions wait for text the recording has committed", page.evaluate("() => document.getElementById('insertBtn').disabled && document.getElementById('copyBtn').disabled"))
    emit(page, "events", id=9, reset=False, lang="en", events=[{"type": "replace", "words": [{"text": "done", "start": 0, "end": 0.3}]}])
    page.wait_for_timeout(150)
    check("committed words enable the actions while the recording still runs", page.evaluate("() => !document.getElementById('insertBtn').disabled"))
    emit(page, "recording-state", recording=False); emit(page, "events", id=9, reset=True, lang="en", events=[])
    page.wait_for_timeout(150)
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
    check("need-model opens the Models view on that pack", page.evaluate("() => document.querySelector(\"[data-pack='uz.tzf']\").classList.contains('highlight')") and "Uzbek" in page.inner_text("#toast"), page.inner_text("#toast"))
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
    # 'To Studio' takes the place of a transcript that is already there, after a question; Cancel keeps it
    page.click("#navStudio"); page.wait_for_timeout(200)
    emit(page, "events", id=31, reset=True, lang="en", events=[{"type": "commit", "words": [{"text": "Old", "start": 0, "end": 0.2}, {"text": "words", "start": 0.2, "end": 0.4}]}])
    page.wait_for_timeout(150)
    before = page.evaluate("() => document.getElementById('transcript').textContent")
    page.click("#navTexts"); page.wait_for_timeout(200)
    page.locator("#textList [data-tload]").last.click(); page.wait_for_timeout(200)
    check("'To Studio' asks before it replaces a transcript that is already in the Studio", page.evaluate("() => document.getElementById('confirmDlg').classList.contains('open')") and page.inner_text("#confirmYes") == "Replace" and page.inner_text("#confirmText").startswith("The Studio already has a text"), page.inner_text("#confirmText") + " / " + page.inner_text("#confirmYes"))
    page.click("#confirmNo"); page.wait_for_timeout(150)
    check("Cancel keeps the transcript as it was", not page.evaluate("() => document.getElementById('confirmDlg').classList.contains('open')") and page.evaluate("() => document.getElementById('transcript').textContent") == before)
    page.locator("#textList [data-tload]").last.click(); page.wait_for_timeout(200)
    page.click("#confirmYes"); page.wait_for_timeout(250)
    saved = page.evaluate("() => window.__mock.texts.slice(-1)[0].full").strip()
    check("'To Studio' puts the saved text in the Studio in place of the old one", view_active(page, "studio") and page.evaluate("() => document.getElementById('transcript').textContent").strip() == saved and len(calls(page, "read_text")) == 2, page.evaluate("() => document.getElementById('transcript').textContent"))
    check("the replacement can be undone from its notice", page.evaluate("() => !document.getElementById('toastUndo').hidden && document.getElementById('toastUndo').textContent") == "Undo")
    page.click("#toastUndo"); page.wait_for_timeout(200)
    check("Undo brings the old transcript back", page.evaluate("() => document.getElementById('transcript').textContent") == before and "Old words" in before)
    page.click("#navTexts"); page.wait_for_timeout(200)
    page.click("#textAllBtn"); page.click("#textDelBtn"); page.wait_for_timeout(150)
    check("Delete asks first", page.evaluate("() => document.getElementById('confirmDlg').classList.contains('open')") and not calls(page, "delete_texts"))
    page.click("#confirmYes"); page.wait_for_timeout(200)
    check("and removes the selected texts through the backend", len(calls(page, "delete_texts")) == 1 and len(calls(page, "delete_texts")[0][1]["paths"]) == 3 and page.locator("#textList .text-item").count() == 0 and "No text has been saved" in page.inner_text("#textList"))

    page.click("#navStudio"); page.wait_for_timeout(200)
    # ---- export: TXT, Markdown, Word, JSON with the words' times, SRT, VTT, or a copy with time stamps
    page.click("#exportPsel > button"); page.wait_for_timeout(100)
    export_labels = [o.strip() for o in page.locator("#exportPsel .pop-item").all_inner_texts()]
    check("Save as… offers TXT, Markdown, Word, JSON, SRT, VTT and a copy with time stamps", export_labels == ["Plain text (TXT)", "Markdown", "Word (DOCX)", "JSON with word timings", "SRT subtitles", "VTT subtitles", "Copy with time stamps"], str(export_labels))
    shot(page, "export-menu")
    page.click("#exportPsel [data-v='docx']"); page.wait_for_timeout(200)
    dx = calls(page, "save_docx")
    check("Word export sends the paragraphs with their direction and a time-stamped name", len(dx) == 1 and ["Dropped files work too", False] in dx[0][1]["paras"] and dx[0][1]["stem"][:2] == "20", str(dx)[:200])
    for fmt, ext, start in (("json", "json", "{"), ("vtt", "vtt", "WEBVTT"), ("srt", "srt", "1")):
        page.click("#exportPsel > button"); page.wait_for_timeout(100); page.click(f"#exportPsel [data-v='{fmt}']"); page.wait_for_timeout(200)
        ex = calls(page, "save_text_into")[-1]
        check(f"{ext.upper()} export writes a {ext} file with the timings", ex[1]["ext"] == ext and ex[1]["text"].startswith(start) and "Dropped" in ex[1]["text"], ex[1]["text"][:80])
    page.click("#exportPsel > button"); page.wait_for_timeout(100); page.click("#exportPsel [data-v='md']"); page.wait_for_timeout(200)
    md = calls(page, "save_text_into")[-1][1]
    check("Markdown export writes a document (.md: a title, then the paragraphs)", md["ext"] == "md" and md["text"].startswith("# Dropped files work too") and "\n\nDropped files work too" in md["text"] and md["text"].endswith("\n"), md["text"][:80])
    # an edit reaches the timed exports too: the edited text, spread over the paragraph's time
    original = page.evaluate("() => document.getElementById('transcript').textContent")
    page.click("#editBtn"); page.wait_for_timeout(150)
    page.focus("#transcript"); page.keyboard.press("Control+End"); page.keyboard.type(" and more"); page.wait_for_timeout(100)
    page.click("#editBtn"); page.wait_for_timeout(250)
    check("Edit changes the text of the transcript", "and more" in page.inner_text("#transcript") and page.evaluate("() => window.__mock.state") is not None, page.inner_text("#transcript")[-60:])
    for fmt, ext, start in (("json", "json", "{"), ("vtt", "vtt", "WEBVTT"), ("srt", "srt", "1")):
        page.click("#exportPsel > button"); page.wait_for_timeout(100); page.click(f"#exportPsel [data-v='{fmt}']"); page.wait_for_timeout(200)
        ex = calls(page, "save_text_into")[-1]
        check(f"{ext.upper()} export carries the edited text with times", ex[1]["ext"] == ext and ex[1]["text"].startswith(start) and "and more" in ex[1]["text"], ex[1]["text"][-120:])
    page.click("#editBtn"); page.wait_for_timeout(150)
    page.evaluate("t => { const el = document.getElementById('transcript'); el.textContent = t; }", original); page.wait_for_timeout(100)
    page.click("#editBtn"); page.wait_for_timeout(250)
    check("the edit can be undone by editing back", page.evaluate("() => document.getElementById('transcript').textContent") == original)

    page.evaluate("() => { const t = window.__mock.texts; if (t[0]) t[0].lang = 'fa'; }")
    page.click("#navTexts"); page.wait_for_timeout(300)
    page.click("#textLangBox .psel > button"); page.wait_for_timeout(100)
    lang_opts = [o.strip() for o in page.locator("#textLangBox .pop-item").all_inner_texts()]
    check("texts in more than one language get a language filter", page.locator("#textLangBox .psel").count() == 1 and "English" in lang_opts and "فارسی" in lang_opts and lang_opts[0] == "All languages", str(lang_opts))
    page.click("#textLangBox .psel > button"); page.wait_for_timeout(100)
    n_all = page.locator("#textList .text-item").count()
    page.click("#textLangBox .psel > button"); page.wait_for_timeout(100); page.click("#textLangBox [data-v='fa']"); page.wait_for_timeout(300)
    check("choosing a language keeps only that language's texts", n_all > 1 and page.locator("#textList .text-item").count() == 1)
    page.click("#textLangBox .psel > button"); page.wait_for_timeout(100); page.click("#textLangBox [data-v='']"); page.wait_for_timeout(300)
    check("and \"all languages\" brings the rest back", page.locator("#textList .text-item").count() == n_all)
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
    check("on Linux the Windows-only music pause is not offered", page.locator("#settingsBody input[data-k='pauseMusic']").count() == 0)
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
    check("the VTT subtitles button speaks the window's language", page.inner_text("#subVttBtn") == "VTT subtitles", page.inner_text("#subVttBtn"))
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
    check("'no update' is said as: You have the latest version", page.inner_text("#updStatus").strip() == "You have the latest version" and "latest version" in page.inner_text("#toast"), f"{page.inner_text('#updStatus')!r} / {page.inner_text('#toast')!r}")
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
    check("on Windows Settings offer pausing the music while a recording runs", page.locator("#settingsBody input[data-k='pauseMusic']").count() == 1 and not page.is_checked("#settingsBody input[data-k='pauseMusic']"))
    page.click("#settingsBody .ios-switch[data-k='pauseMusic']"); page.wait_for_timeout(300)
    check("turning the music pause on saves the setting", page.evaluate("() => window.__mock.state.settings.pauseMusic") is True)
    emit(page, "update", state="found", text="1.1.0"); page.wait_for_timeout(100)
    check("the Update button is offered", page.inner_text("#noticeBtn") == "Update")
    check("in Settings 'Check now' has become 'Update now'", page.inner_text("#updNow") == "Update now" and page.is_enabled("#updNow"), page.inner_text("#updNow"))
    page.click("#updNow"); page.wait_for_timeout(150)
    check("'Update now' downloads the installer", page.evaluate("() => window.__mock.upd") == ["download"], str(page.evaluate("() => window.__mock.upd")))
    emit(page, "update", state="ready", text="1.1.0"); page.wait_for_timeout(150)
    check("the downloaded installer is installed without asking (silent install and restart)", page.evaluate("() => window.__mock.upd") == ["download", "install"] and "being installed" in page.inner_text("#toast"), page.inner_text("#toast"))
    check("no page errors in the Windows session", not errors, str(errors)[:200])
    ctx.close()

    # ---- the owner's five reports (109, 112, 113, 114, 119): their checks, and screenshots in fa and en,
    #      light and dark (UI_CHECK_SHOTS=<dir>) ----

    def rail_checks(page, lang, label=None):
        """report 119: the folded rail (in the interface language `lang`, shown as `label` in the check's name)"""
        g = page.evaluate(RAIL_GEOMETRY); name = label or lang
        boxes = [i["box"] for i in g["items"]]; names = SECTION_NAMES[lang]; tog = g["toggle"]
        sq = all(abs(b[2] - b[0] - 42) < 0.6 and abs(b[3] - b[1] - 42) < 0.6 for b in boxes)
        even = all(abs(x - g["gaps"][0]) < 0.6 and x >= 4 for x in g["gaps"])
        column = all(abs(b[0] - boxes[0][0]) < 0.6 for b in boxes)
        check(f"folded ({name}), the rail is one even column of square icon buttons, the header's button among them",
              sq and even and column and abs(tog[2] - tog[0] - 42) < 0.6 and abs(tog[3] - tog[1] - 42) < 0.6 and abs(tog[0] - boxes[0][0]) < 0.6,
              f"sizes {[round(b[2] - b[0]) for b in boxes]}, gaps {g['gaps']}, toggle {round(tog[2] - tog[0])}x{round(tog[3] - tog[1])}")
        shown = [b for b in g["badges"] if b["shown"]]
        check(f"folded ({name}), each count is a small bubble at its button's corner: inside the rail, never over the glyph",
              len(shown) == 3 and [b["text"] for b in shown] == ["152", "2", "2"] and all(box_inside(b["box"], g["sidebar"]) and not boxes_hit(b["box"], b["glyph"]) and b["box"][2] - b["box"][0] >= 14 for b in shown),
              f"{[(b['id'], b['text'], [round(v) for v in b['box']], [round(v) for v in b['glyph']]) for b in shown]}")
        check(f"folded ({name}), every icon names its section on hover and to screen readers, in the interface language", all(i["title"] == i["label"] == names[i["view"]] for i in g["items"]), f"{[(i['view'], i['title'], i['label']) for i in g['items'] if not i['title'] == i['label'] == names[i['view']]]}")
        mark = g["mark"]; side = mark[4] == "-7px" and mark[3] != "-7px" if g["rtl"] else mark[3] == "-7px" and mark[4] != "-7px"
        check(f"folded ({name}), the active section is marked: a lavender bar at the start edge and a background of its own",
              mark[0] != "none" and mark[1] == "3px" and mark[2].startswith("rgb(") and side and g["activeBg"] != g["idleBg"], f"mark {mark}, active {g['activeBg']} / other {g['idleBg']}")

    state = fixture(); state["settings"]["onboarded"] = True; state["settings"]["ui"] = "en"
    ctx, page, errors = open_window(browser, state, ui="en")
    page.click("#railToggle"); page.wait_for_timeout(300)
    g = page.evaluate(RAIL_GEOMETRY)
    check("folded, a section with nothing to count shows no bubble at all (never an empty one or a zero)", not g["badges"][0]["shown"] and g["badges"][0]["box"][2] == 0 and g["badges"][0]["box"][3] == 0 and page.evaluate("() => [...document.querySelectorAll('.nav-badge.hidden')].every(e => getComputedStyle(e).display === 'none')"), f"{g['badges'][0]}")
    emit(page, "events", id=3, reset=False, lang="en", events=[{"type": "commit", "words": [{"text": "word", "start": 0, "end": 0.2}] * 152}])
    page.wait_for_timeout(200)
    rail_checks(page, "en")
    shot(page, "rail-folded-en-light")
    page.emulate_media(color_scheme="dark"); page.wait_for_timeout(150)
    rail_checks(page, "en", "en-dark")
    shot(page, "rail-folded-en-dark")
    page.emulate_media(color_scheme="light"); page.wait_for_timeout(150)
    page.click("#navSettings"); page.wait_for_timeout(200)
    page.locator("#settingsBody .psel[data-psel='ui'] > button").click(); page.wait_for_timeout(80)
    page.locator("#settingsBody .psel[data-psel='ui'] [data-v='fa']").click()
    page.wait_for_function("() => document.documentElement.lang === 'fa'"); page.wait_for_timeout(250)
    rail_checks(page, "fa")
    shot(page, "rail-folded-fa-light")
    page.emulate_media(color_scheme="dark"); page.wait_for_timeout(150)
    rail_checks(page, "fa", "fa-dark")
    shot(page, "rail-folded-fa-dark")
    page.emulate_media(color_scheme="light"); page.wait_for_timeout(150)
    page.click("#railToggle"); page.wait_for_timeout(300)
    shot(page, "rail-open-fa")

    # 114 — the microphone row of Settings: its two lines, the long name, the refresh, the verdict
    mic_row_checks(page, "Settings (fa)", SETTINGS_MIC)
    shot_clip(page, "mic-row-fa-light", "#settingsBody .s-row:has(.mic-box)", pad=14)
    page.emulate_media(color_scheme="dark"); page.wait_for_timeout(150)
    shot_clip(page, "mic-row-fa-dark", "#settingsBody .s-row:has(.mic-box)", pad=14)
    page.emulate_media(color_scheme="light"); page.wait_for_timeout(150)
    page.locator("#settingsBody .psel[data-psel='ui'] > button").click(); page.wait_for_timeout(80)
    page.locator("#settingsBody .psel[data-psel='ui'] [data-v='en']").click()
    page.wait_for_function("() => document.documentElement.lang === 'en'"); page.wait_for_timeout(250)
    g = mic_row_checks(page, "Settings (en)", SETTINGS_MIC)
    check("the microphone row shows the system default by default, in full", g["text"] == "System default" and not g["trunc"] and g["title"] == "System default", f"{g['text']!r} trunc {g['trunc']} title {g['title']!r}")
    shot_clip(page, "mic-row-en-light", "#settingsBody .s-row:has(.mic-box)", pad=14)
    page.locator("#settingsBody .psel[data-psel='micPick'] > button").click(); page.wait_for_timeout(120)
    check("a long device name is offered in full in its list", page.locator("#settingsBody .popover.open [data-v='Microphone Array (Realtek(R) Audio)']").inner_text() == "Microphone Array (Realtek(R) Audio)")
    page.locator("#settingsBody .popover.open [data-v='Microphone Array (Realtek(R) Audio)']").click(); page.wait_for_timeout(300)
    g = page.evaluate(MIC_ROW, SETTINGS_MIC)
    check("the chosen long name is the picker's name and its tooltip (it fits a wide card, so nothing is cut)", page.evaluate("() => window.__mock.state.settings.mic") == "Microphone Array (Realtek(R) Audio)" and g["text"] == "Microphone Array (Realtek(R) Audio)" and g["title"] == "Microphone Array (Realtek(R) Audio)" and not g["trunc"], f"text {g['text']!r}, title {g['title']!r}")
    page.set_viewport_size({"width": 880, "height": 760}); page.wait_for_timeout(200)
    g = page.evaluate(MIC_ROW, SETTINGS_MIC)
    check("in a narrow card the long name is shortened with an ellipsis, and named in full in the tooltip", g["trunc"] and g["title"] == "Microphone Array (Realtek(R) Audio)" and g["text"] == "Microphone Array (Realtek(R) Audio)" and page.evaluate("() => getComputedStyle(document.querySelector('#micPick .psel-lbl')).textOverflow") == "ellipsis" and page.evaluate("() => document.querySelector('#micPick .psel-lbl').getBoundingClientRect().right") <= page.evaluate("() => document.querySelector('#micPick > button').getBoundingClientRect().right"), f"trunc {g['trunc']}, title {g['title']!r}")
    shot_clip(page, "mic-row-en-light-narrow-card", "#settingsBody .s-row:has(.mic-box)", pad=14)
    page.set_viewport_size({"width": 1100, "height": 760}); page.wait_for_timeout(200)
    shot_clip(page, "mic-row-en-light-long-name", "#settingsBody .s-row:has(.mic-box)", pad=14)
    page.emulate_media(color_scheme="dark"); page.wait_for_timeout(150)
    shot_clip(page, "mic-row-en-dark-long-name", "#settingsBody .s-row:has(.mic-box)", pad=14)
    page.emulate_media(color_scheme="light"); page.wait_for_timeout(150)
    n_mics = len(calls(page, "mic_devices"))
    page.click("#micRefresh"); page.wait_for_timeout(250)
    check("the refresh button asks the backend for the input devices again and rebuilds the picker", len(calls(page, "mic_devices")) == n_mics + 1 and page.locator("#settingsBody .psel[data-psel='micPick'] [data-v]").count() == 3 and page.locator("#micPick.psel-wide").count() == 1)
    page.click("#micTestBtn"); page.wait_for_timeout(150)
    verdict = page.evaluate("() => [document.getElementById('micVerdict').textContent, document.getElementById('micVerdict').className]")
    check("the microphone test says in words that it is listening", verdict[0] == "Listening… say a few words" and verdict[1] == "mic-verdict" and page.evaluate("() => document.getElementById('micLevel').classList.contains('on')"), f"{verdict}")
    page.wait_for_function("() => document.getElementById('micVerdict').classList.contains('ok') || document.getElementById('micVerdict').classList.contains('bad')", timeout=5000)
    verdict = page.evaluate("""() => { const v = document.getElementById('micVerdict'), m = document.getElementById('micLevel'), probe = document.createElement('span'); probe.style.color = 'var(--mint-deep)'; document.body.appendChild(probe);
      const mint = getComputedStyle(probe).color, back = v.textContent; probe.remove(); return [back, v.className, getComputedStyle(v).color, mint, m.className, getComputedStyle(m.querySelector('span')).backgroundColor]; }""")
    check("and ends with its verdict in mint words beside a mint meter", verdict[0] == "Your voice is received ✓" and verdict[1] == "mic-verdict ok" and verdict[2] == verdict[3] and verdict[4] == "mic-level good", f"{verdict}")
    shot_clip(page, "mic-row-en-light-verdict", "#settingsBody .s-row:has(.mic-box)", pad=14)

    # 112 — the result of an update check: 'checking' neutral, the latest version in mint, a real error in peach
    def upd_line():
        return page.evaluate("""() => { const el = document.getElementById('updStatus'), probe = document.createElement('span'); document.body.appendChild(probe);
          const tone = v => { probe.style.color = v; return getComputedStyle(probe).color; }; const r = [el.textContent, el.className, getComputedStyle(el).color, tone('var(--mint-deep)'), tone('var(--err)'), tone('var(--text-2)')]; probe.remove(); return r; }""")
    def upd_toast():
        return page.evaluate("() => [document.getElementById('toast').classList.contains('show'), document.getElementById('toast').classList.contains('err'), document.getElementById('toastText').textContent]")
    page.evaluate("() => { document.getElementById('updNow').scrollIntoView({ block: 'center' }); }"); page.wait_for_timeout(100)
    page.click("#updNow"); page.wait_for_timeout(100)
    emit(page, "update", state="checking"); page.wait_for_timeout(100)
    u = upd_line()
    check("while the check runs, the line is neutral: Checking… (neither mint nor peach)", u[0] == "Checking…" and u[1] == "" and u[2] == u[5] and u[2] != u[3] and u[2] != u[4], f"{u}")
    shot_clip(page, "update-checking", "#settingsBody .s-row:has(#updNow)", pad=14)
    emit(page, "update", state="none"); page.wait_for_timeout(100)
    u, tc = upd_line(), upd_toast()
    check("'no update' (a check by hand or the daily one) is said in mint: You have the latest version", u[0] == "You have the latest version" and u[1] == "ok" and u[2] == u[3] and tc[0] and not tc[1] and tc[2] == "You have the latest version", f"{u} toast {tc}")
    shot_clip(page, "update-latest", "#settingsBody .s-row:has(#updNow)", pad=14)
    emit(page, "update", state="error", text="HTTP status client error (404 Not Found) for url (https://github.com/Amirmpm/Talky/releases/latest/download/latest.json)"); page.wait_for_timeout(100)
    u, tc = upd_line(), upd_toast()
    check("a missing release manifest (404) is the latest version too: mint, You have the latest version, no error notice", u[0] == "You have the latest version" and u[1] == "ok" and u[2] == u[3] and tc[0] and not tc[1] and tc[2] == "You have the latest version", f"{u} toast {tc}")
    emit(page, "update", state="error", text="error sending request for url (https://github.com/Amirmpm/Talky/releases/latest/download/latest.json): error trying to connect: dns error: failed to lookup address information: Name or service not known"); page.wait_for_timeout(100)
    u, tc = upd_line(), upd_toast()
    check("a failed request stays an error: peach, The update check failed, and an error notice with the detail", u[0] == "The update check failed" and u[1] == "err" and u[2] == u[4] and tc[0] and tc[1] and u[2] != u[3], f"{u} toast {tc}")
    shot_clip(page, "update-error", "#settingsBody .s-row:has(#updNow)", pad=14)
    # 109 — every list above everything, inside the window, wherever its picker is
    pick = "#settingsBody .psel[data-psel='autoDel']"
    page.evaluate("sel => document.querySelector(sel + ' > button').scrollIntoView({ block: 'end' })", pick); page.wait_for_timeout(100)
    page.locator(pick + " > button").click(); page.wait_for_timeout(150)
    s = list_open_well(page, pick + " .popover", "a list beside the window's bottom edge turns upwards and lies whole inside the window, above the cards")
    check("that list really had no room below its picker", s["above"] and not s["below"])
    shot(page, "list-turned-up")
    page.keyboard.press("Escape"); page.wait_for_timeout(100)
    check("Escape closes the list, and the keyboard focus returns to its picker", not page.evaluate("sel => document.querySelector(sel + ' .popover').classList.contains('open')", pick) and page.evaluate("sel => document.activeElement === document.querySelector(sel + ' > button')", pick) and page.get_attribute(pick + " > button", "aria-expanded") == "false")
    def list_is_open():
        return page.evaluate("sel => document.querySelector(sel + ' .popover').classList.contains('open')", pick)
    page.locator(pick + " > button").click(); page.wait_for_timeout(150); was = list_is_open()
    page.evaluate("() => document.querySelector('.stage').scrollBy(0, 24)"); page.wait_for_timeout(200)
    check("scrolling the page behind a list closes it (it would no longer sit under its picker)", was and not list_is_open())
    page.evaluate("sel => document.querySelector(sel + ' > button').scrollIntoView({ block: 'end' })", pick); page.wait_for_timeout(100)
    page.locator(pick + " > button").click(); page.wait_for_timeout(150); was = list_is_open()
    page.set_viewport_size({"width": 900, "height": 700}); page.wait_for_timeout(200)
    check("resizing the window closes it", was and not list_is_open())
    page.set_viewport_size({"width": 1100, "height": 760}); page.wait_for_timeout(200)
    page.locator(pick + " > button").click(); page.wait_for_timeout(150); was = list_is_open()
    page.click("#stageTitle"); page.wait_for_timeout(100)
    check("a click elsewhere closes it", was and not list_is_open() and page.get_attribute(pick + " > button", "aria-expanded") == "false")
    page.evaluate("() => { document.querySelector('.psel[data-psel=\"uiScale\"] > button').scrollIntoView({ block: 'center' }); }"); page.wait_for_timeout(100)
    page.locator("#settingsBody .psel[data-psel='uiScale'] > button").click(); page.wait_for_timeout(100)
    page.locator("#settingsBody .popover.open [data-v='125']").click(); page.wait_for_timeout(300)
    check("the interface size is 125 %", page.evaluate("() => document.documentElement.style.zoom") == "1.25")
    page.evaluate("() => { document.querySelector('.psel[data-psel=\"uiScale\"] > button').scrollIntoView({ block: 'center' }); }"); page.wait_for_timeout(100)
    page.locator("#settingsBody .psel[data-psel='uiScale'] > button").click(); page.wait_for_timeout(150)
    s = list_open_well(page, "#settingsBody .psel[data-psel='uiScale'] .popover", "at 125 % the list still lies inside the window, under its picker, on top")
    check("at 125 % the list opens downwards under its picker (the zoom is accounted for)", s["below"] and not s["above"])
    shot(page, "list-at-125")
    page.locator("#settingsBody .popover.open [data-v='100']").click(); page.wait_for_timeout(300)
    page.evaluate("() => document.querySelector('.stage').scrollTop = 0"); page.wait_for_timeout(100)
    page.click("#langBtn"); page.wait_for_timeout(150)
    list_open_well(page, "#langPop", "the language list lies whole inside the window, on top of the stage, under its button")
    page.click("#langSearch"); page.wait_for_timeout(100)
    check("a click inside the open language list (its search box) keeps it open and typing works", page.evaluate("() => document.getElementById('langPop').classList.contains('open')"))
    page.fill("#langSearch", "engl"); page.wait_for_timeout(100)
    list_open_well(page, "#langPop", "the shortened language list is placed again: inside the window, under its button")
    shot(page, "list-language")
    page.keyboard.press("Escape"); page.wait_for_timeout(100)
    check("Escape closes the language list and the focus returns to its button", not page.evaluate("() => document.getElementById('langPop').classList.contains('open')") and page.evaluate("() => document.activeElement === document.getElementById('langBtn')") and page.evaluate("() => document.getElementById('langPop').parentElement.id") == "langWrap")
    check("no list stayed at the window's root", page.evaluate("() => document.querySelectorAll('body > .popover').length") == 0)
    # the same on an engine without the Popover API (an older WebKitGTK, say): while it is open the list then
    # lives at the window's root, above every layer, placed the same way — and goes back beside its button after
    ctx3, page3, errors3 = open_window(browser, state, ui="en", init="delete HTMLElement.prototype.showPopover; delete HTMLElement.prototype.hidePopover;")
    page3.click("#navSettings"); page3.wait_for_timeout(200)
    page3.locator("#settingsBody .psel[data-psel='font'] > button").click(); page3.wait_for_timeout(150)
    s = list_open_well(page3, ".psel-pop.open", "without the Popover API the list lies whole inside the window, under its picker, on top, at the window's root")
    check("without the Popover API the list is at the window's root while it is open, and above the wizard's layer by z-index", s["root"] and not s["layer"] and page3.evaluate("() => +getComputedStyle(document.querySelector('.psel-pop.open')).zIndex") > 130)
    shot(page3, "list-without-popover-api")
    page3.locator(".psel-pop.open [data-v='system']").click(); page3.wait_for_timeout(300)
    check("choosing from it saves the choice, and the list is back beside its button", page3.evaluate("() => window.__mock.state.settings.font") == "system" and page3.locator("#settingsBody .psel[data-psel='font'] .popover").count() == 1 and page3.evaluate("() => document.querySelectorAll('body > .popover').length") == 0)
    check("no page errors in the window without the Popover API", not errors3, str(errors3)[:200])
    ctx3.close()

    check("no page errors in the reports session", not errors, str(errors)[:200])
    ctx.close()

    # 113 — the calligraphy; 114 and 109 in the wizard's microphone step
    state = fixture(); state["settings"]["onboarded"] = False; state["settings"]["ui"] = "en"
    ctx, page, errors = open_window(browser, state, ui="en")
    page.wait_for_selector("#wizardOverlay.open")
    title = page.locator("#wzHelloSvg")
    def ink_at(t):
        page.evaluate("t => document.getAnimations().forEach(a => { a.pause(); a.currentTime = t; })", t); page.wait_for_timeout(80)
        return ink_pixels(page.screenshot(clip=title.bounding_box()))
    spots, w, h = ink_at(0)
    check("the calligraphy shows nothing before its first stroke (no specks ahead of the writing)", len(spots) == 0, f"{len(spots)} ink pixels at 0 ms")
    margins = page.evaluate("""() => [...document.querySelectorAll('#wzHelloSvg .hw-pen')].map(p => { const c = getComputedStyle(p), [on, off] = c.strokeDasharray.split(/[, ]+/).map(parseFloat), period = on + off, s = ((parseFloat(c.strokeDashoffset) % period) + period) % period;
      return Math.min(s - on, period - (s + 100)); })""")
    check("every stroke that has not started keeps a margin from both ends of its path (no dash boundary on an end)", len(margins) >= 30 and min(margins) >= 1, f"{len(margins)} strokes, smallest margin {min(margins) if margins else '—'}")
    spots, w, h = ink_at(650)
    ahead = [1 for x, y in spots if x > 0.4 * w]
    check("mid-writing (650 ms), nothing shows ahead of the pen: the right 60 % of the title is still blank", len(spots) > 100 and not ahead, f"{len(spots)} ink pixels, {len(ahead)} ahead of 40 %")
    page.screenshot(path=os.path.join(os.environ["UI_CHECK_SHOTS"], "calligraphy-650ms.png")) if os.environ.get("UI_CHECK_SHOTS") else None
    full, w, h = ink_at(5000)
    check("written to the end, the whole title is there (the fix changes nothing of the finished writing)", len(full) > 0.18 * w * h, f"{len(full)} ink pixels of {w * h}")
    page.screenshot(path=os.path.join(os.environ["UI_CHECK_SHOTS"], "calligraphy-done.png")) if os.environ.get("UI_CHECK_SHOTS") else None
    page.evaluate("() => document.getAnimations().forEach(a => a.play())")
    # reduced motion is a preference the user brings to the window: a window opened with it shows the title at once
    ctx2, page2, errors2 = open_window(browser, state, ui="en", reduced_motion="reduce")
    page2.wait_for_timeout(300)
    calm = page2.evaluate("() => [getComputedStyle(document.querySelector('#wzHelloSvg .hw-pen')).animationName, getComputedStyle(document.querySelector('#wzHelloSvg .hw-pen')).strokeDashoffset, document.getAnimations().filter(a => a.animationName === 'hwPenStroke').length]")
    still = len(ink_pixels(page2.screenshot(clip=page2.locator('#wzHelloSvg').bounding_box()))[0])
    check("with reduced motion the title is shown in full at once, without animation", calm == ["none", "0px", 0] and still >= 0.97 * len(full), f"{calm}, {still} of {len(full)} ink pixels")
    check("no page errors in the reduced-motion window", not errors2, str(errors2)[:200])
    ctx2.close()

    page.click("#wzNext"); page.wait_for_timeout(200)
    mic_row_checks(page, "the wizard's microphone step (en)", WIZARD_MIC)
    shot(page, "wizard-mic-en-light")
    page.emulate_media(color_scheme="dark"); page.wait_for_timeout(150)
    shot(page, "wizard-mic-en-dark")
    page.emulate_media(color_scheme="light"); page.wait_for_timeout(150)
    page.click("#wzBack"); page.wait_for_timeout(100)
    page.click("[data-wz-lang='fa']"); page.wait_for_function("() => document.documentElement.lang === 'fa'"); page.wait_for_timeout(200)
    page.click("#wzNext"); page.wait_for_timeout(200)
    mic_row_checks(page, "the wizard's microphone step (fa)", WIZARD_MIC)
    check("the wizard's refresh button is named in the interface language", page.get_attribute("#wzMicRefresh", "title") == "تازه‌سازی" and page.get_attribute("#wzMicRefresh", "aria-label") == "تازه‌سازی")
    shot(page, "wizard-mic-fa-light")
    page.emulate_media(color_scheme="dark"); page.wait_for_timeout(150)
    shot(page, "wizard-mic-fa-dark")
    page.emulate_media(color_scheme="light"); page.wait_for_timeout(150)
    page.click("#wzBack"); page.wait_for_timeout(100)
    page.click("[data-wz-lang='en']"); page.wait_for_function("() => document.documentElement.lang === 'en'"); page.wait_for_timeout(200)
    page.click("#wzNext"); page.wait_for_timeout(200)
    page.evaluate("() => { window.__mock.mics = ['Microphone Array (Realtek(R) Audio)', 'Headset (Jabra)', 'Stereo Mix (Realtek High Definition Audio)', 'Line In', 'Microphone (USB Audio Device)', 'External Microphone', 'Digital Audio S/PDIF', 'Front panel microphone', 'Rear panel microphone', 'Virtual Audio Cable']; }")
    n_mics = len(calls(page, "mic_devices"))
    page.click("#wzMicRefresh"); page.wait_for_timeout(250)
    check("the wizard's refresh button asks for the devices again and offers them", len(calls(page, "mic_devices")) == n_mics + 1 and page.locator("#wzMicPick [data-v]").count() == 11)
    page.set_viewport_size({"width": 1100, "height": 480}); page.wait_for_timeout(200)
    page.locator("#wzMicPick > button").click(); page.wait_for_timeout(150)
    s = list_open_well(page, "#wzMicPick .popover", "in a window too short for it anywhere, the wizard's long list still lies whole inside the window, above the wizard", beside=False)
    shot(page, "wizard-list-short-window")
    page.keyboard.press("Escape"); page.wait_for_timeout(150)
    check("Escape closes the wizard's list and leaves the wizard open, the focus back on the picker", not page.evaluate("() => document.querySelector('#wzMicPick .popover').classList.contains('open')") and page.evaluate("() => document.getElementById('wizardOverlay').classList.contains('open')") and page.evaluate("() => document.activeElement === document.querySelector('#wzMicPick > button')"))
    page.locator("#wzMicPick > button").focus(); page.keyboard.press("Enter"); page.wait_for_timeout(150)
    check("the picker opens from the keyboard too, and the focus moves to the chosen item", page.evaluate("() => document.querySelector('#wzMicPick .popover').classList.contains('open') && document.activeElement.classList.contains('pop-item') && document.activeElement.classList.contains('sel')"))
    page.keyboard.press("Escape"); page.wait_for_timeout(100)
    page.set_viewport_size({"width": 1100, "height": 760}); page.wait_for_timeout(150)
    check("the window's document has no id twice (the lock screen was in it twice)", page.evaluate("() => { const seen = new Set(); return [...document.querySelectorAll('[id]')].filter(e => seen.has(e.id) || !seen.add(e.id)).map(e => e.id); }") == [])
    check("no page errors in the wizard session", not errors, str(errors)[:200])
    ctx.close()
    # ---- Persian (right to left): the same player, menu, editor and mini player in the other direction
    state = fixture(); state["settings"]["onboarded"] = True; state["settings"]["ui"] = "fa"
    ctx, page, errors = open_window(browser, state, ui="fa")
    page.evaluate("() => { window.talkyDrop(['/tmp/holiday.mp4']); }"); page.wait_for_timeout(150)
    page.locator("#dropActs input[value='text']").uncheck(); page.locator("#dropActs input[value='subs']").check(); page.click("#dropOk"); page.wait_for_timeout(300)
    fwords = [{"text": w, "start": 0.6 * i, "end": 0.6 * i + 0.5} for i, w in enumerate(["سلام", "دنیا", "این", "یک", "تست", "زیرنویس", "فارسی", "برای", "ویدیوی", "تعطیلات", "است"])]
    emit(page, "file-done", lang="fa", dur=6.6, path="/tmp/holiday.mp4", words=fwords); page.wait_for_timeout(200)
    check("in Persian the window is right to left and the player's controls speak Persian", page.evaluate("() => document.documentElement.dir") == "rtl" and page.get_attribute("#subPlayBtn", "aria-label") == "پخش" and page.get_attribute("#subFullBtn", "title") == "تمام‌صفحه" and page.get_attribute("#subMuteBtn", "title") == "بی‌صدا" and page.inner_text("#subMiniBackBtn") == "بازگشت به زیرنویس" and page.inner_text("#subVttBtn") == "زیرنویس VTT" and page.evaluate("() => window.talkySubs.cues().length") == 2, f"{page.get_attribute('#subPlayBtn', 'aria-label')} / {page.get_attribute('#subFullBtn', 'title')}")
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
