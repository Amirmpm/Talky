#!/usr/bin/env python3
"""Desktop window (desktop/ui) against a mocked Rust backend, in headless Chromium.

The window's logic — the shell with its own title bar, the four views, first run, the model manager and its
downloads, the interface languages, the "model not installed" offer, the recording deck and its shortcuts,
files dropped on the window, updates — runs exactly as in the app; only the Tauri bridge is replaced:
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


def check(name, ok, info=""):
    results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + name + (f" — {info}" if info else ""), flush=True)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Quiet, directory=UI))
threading.Thread(target=server.serve_forever, daemon=True).start()

# the backend's messages are delivered through the callback the window registers with listen()
MOCK = r"""
window.__mock = { ls: {}, state: null, calls: [], win: [], dialog: [], max: false };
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
                     "closeToTray": True, "autoInsert": False, "keepAudio": True, "threads": 0, "theme": "system", "lastLang": "en", "flowBar": True, "onboarded": False, "updatesAuto": True},
        "packs": [{"file": p["file"], "fa": p["fa"], "en": p["en"], "langs": p["langs"], "mb": p["mb"], "stored": False, "bytes": 0, "pinned": True, "ok": False, "problem": None} for p in m["models"]],
        "aux": [{"name": k, "mb": v, "stored": False, "bytes": 0, "sha256": None, "pinned": True, "ok": False, "problem": None} for k, v in m["aux"].items()],
        "recording": False, "starting": False, "last": {"text": "", "lang": "en", "wav": None, "dur": 0},
        "version": "1.0.1", "platform": "linux", "engineVersion": 1, "dataDir": "/tmp/Talky", "modelsDir": "/tmp/Talky/models", "recordingsDir": "/tmp/Talky/recordings",
        "modelSrc": [m["src"]["hf"], m["src"]["gh"]],
        "langs": sorted([{"code": c, "name": n} for c, n in m["names"].items()], key=lambda l: l["name"].lower()),
        "downloads": [],
    }


def open_window(browser, state, ui=None):
    ctx = browser.new_context(viewport={"width": 1100, "height": 760})
    ctx.add_init_script(MOCK + "\nwindow.__mock.state = JSON.parse(" + json.dumps(json.dumps(state, ensure_ascii=False)) + ");")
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


with sync_playwright() as p:
    browser = p.chromium.launch()

    # ---- first run: Hello → the language (everything changes at once) → the essentials and the model → ready
    ctx, page, errors = open_window(browser, fixture())
    check("first run opens on the greeting 'Hello'", page.inner_text("#obHello") == "Hello" and page.is_visible("#obPage1"))
    shot(page, "onboarding-hello")
    check("the window shows its version in the title bar and the sidebar", page.inner_text("#winTitle") == "Talky — v1.0.1 · Linux" and page.inner_text("#brandChip") == "v1.0.1 · استودیو", f"{page.inner_text('#winTitle')!r} / {page.inner_text('#brandChip')!r}")
    page.click("[data-ob-theme='dark']")
    page.wait_for_timeout(200)
    check("a theme card sets the theme", page.evaluate("() => window.__mock.state.settings.theme") == "dark" and page.evaluate("() => document.querySelector('#obModal .ob-panel').dataset.theme") == "dark"
          and page.evaluate("() => document.documentElement.dataset.theme") == "dark" and page.evaluate("() => document.getElementById('themeDark').classList.contains('active')"))
    shot(page, "onboarding-hello-dark")
    page.click("[data-ob-theme='light']")
    page.wait_for_timeout(200)
    check("the language buttons are offered", page.locator("[data-ob-ui]").count() == 3)
    page.click("[data-ob-ui='ru']")
    page.wait_for_function("() => document.documentElement.lang === 'ru'")
    page.wait_for_timeout(300)
    ru = page.inner_text("#navModelsLbl").strip()
    check("choosing a language translates the whole window at once (Russian)", ru == "Модели" and page.get_attribute("#recordBtn", "aria-label") == "Начать запись" and page.inner_text("#stageTitle") == "Голосовая студия", f"models={ru!r}")
    check("the second page offers the model and the microphone test", page.is_visible("#obPage2") and page.is_visible("#obModelSel") and page.is_visible("#obInstall") and page.is_visible("#obMicTest"))
    page.click("#obBack")
    check("Back returns to the language page", page.is_visible("#obPage1"))
    page.click("[data-ob-ui='en']")
    page.wait_for_function("() => document.documentElement.lang === 'en'")
    check("the status says no model is installed yet", "No model installed yet" in page.inner_text("#obStatus"))
    check("without a model the button offers the Models view", page.inner_text("#obStart") == "Open Models", page.inner_text("#obStart"))
    page.click("#obStart")
    page.wait_for_function("() => !document.getElementById('obModal').classList.contains('open')")
    check("it sets the wizard aside and opens the Models view", view_active(page, "models") and page.is_visible("#modelGrid"))
    shot(page, "models-empty")
    page.locator("[data-pack='en-ru-uk.tzf'] [data-dl]").click()
    page.wait_for_function("() => document.getElementById('obModal').classList.contains('open')", timeout=15000)
    page.wait_for_function("() => document.getElementById('obStatus').classList.contains('ready')", timeout=10000)
    check("once a model is installed the wizard comes back, ready", page.is_visible("#obPage2") and "Ready" in page.inner_text("#obStatus") and page.inner_text("#obInstall") == "Installed", page.inner_text("#obStatus"))
    shot(page, "onboarding-ready")
    # ---- the quick microphone test: the backend's loudness moves the equalizer, then the verdict
    page.click("#obMicTest")
    page.wait_for_timeout(300)
    check("the microphone test starts", page.inner_text("#obMicTest") == "Stop test" and page.evaluate("() => document.getElementById('obMicEq').classList.contains('on')"))
    page.wait_for_function("() => document.getElementById('obMicSub').textContent.includes('✓')", timeout=5000)
    check("the test reports that the voice is received", "received" in page.inner_text("#obMicSub"), page.inner_text("#obMicSub"))
    # ---- the remaining steps: the first recording, done, start
    page.click("#obStart")
    check("Next goes to the first-recording step", page.is_visible("#obPage3") and page.is_visible("#obTry") and "Ctrl" in page.inner_text("#obKeys"))
    page.click("#obStart")
    check("Next goes to the done step", page.is_visible("#obPage4") and "ready" in page.inner_text("#obDoneTitle").lower())
    shot(page, "onboarding-done")
    page.click("#obStart")
    page.wait_for_function("() => !document.getElementById('obModal').classList.contains('open')")
    onboarded = page.evaluate("() => window.__mock.state.settings.onboarded")
    check("Start closes the first run and remembers it", onboarded is True)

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

    # ---- the studio: the orb and the shortcut strip start and stop a recording like the global shortcuts do
    check("the deck shows the real shortcuts", page.inner_text("#holdKey") == "Ctrl + Alt + Space" and page.inner_text("#toggleKey") == "Ctrl + Alt + R", f"{page.inner_text('#holdKey')!r} / {page.inner_text('#toggleKey')!r}")
    check("the empty transcript card disables its actions", page.evaluate("() => ['insertBtn', 'copyBtn', 'saveBtn', 'editBtn', 'clearBtn'].every(id => document.getElementById(id).disabled)") and page.is_visible("#empty") and not page.evaluate("() => document.getElementById('transcriptCard').classList.contains('has-text')"))
    shot(page, "studio-idle")
    n = len(calls(page, "start_recording"))
    page.click("#toggleBtn")
    page.wait_for_function("() => document.getElementById('transcript').textContent.includes('And')", timeout=10000)
    page.wait_for_function("() => document.getElementById('pillText').textContent.includes('word')", timeout=10000)
    check("Toggle starts a recording that fills the transcript and ends with the word count", len(calls(page, "start_recording")) == n + 1 and "1 word" in page.inner_text("#pillText"), page.inner_text("#pillText"))
    check("with text the card grows and its actions are enabled", page.evaluate("() => document.getElementById('transcriptCard').classList.contains('has-text') && document.getElementById('heroDeck').classList.contains('has-text') && !document.getElementById('insertBtn').disabled && document.getElementById('count').textContent === '1'"))
    check("the meta line counts the words and names the language and length", page.inner_text("#tMeta").startswith("1 word") and "English" in page.inner_text("#tMeta") and "2.7 s" in page.inner_text("#tMeta"), page.inner_text("#tMeta"))
    shot(page, "studio-after-recording")
    # clicking a word plays that moment: the audio strip appears with the word
    page.locator("#transcript .w").first.click()
    page.wait_for_timeout(200)
    check("clicking a word opens the audio strip on that word", page.evaluate("() => document.getElementById('audioStrip').classList.contains('show')") and page.inner_text("#audioWordLbl") == "And", page.inner_text("#audioWordLbl"))
    # the recording state colours the deck and the status chip
    emit(page, "recording-state", recording=True); emit(page, "status", {"kind": "recording", "lang": "en"})
    page.wait_for_timeout(150)
    check("while recording the deck and the status chip say so", page.evaluate("() => document.getElementById('heroDeck').classList.contains('is-rec') && document.getElementById('pill').classList.contains('rec') && document.getElementById('heroTitle').textContent === 'Listening…'"), page.inner_text("#heroTitle"))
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
    page.click("#clearBtn")
    page.wait_for_timeout(150)
    check("Clear empties the card again", page.evaluate("() => document.getElementById('transcript').textContent") == "" and not page.evaluate("() => document.getElementById('transcriptCard').classList.contains('has-text')"))

    # ---- the model manager: download, pause, resume, cancel, retry; nothing downloads on its own
    page.click("#navModels")
    check("the sidebar opens the Models view", view_active(page, "models") and page.inner_text("#stageTitle") == "Speech models")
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

    # ---- settings: bento cards with the microphone picker, the switches and the shortcuts
    page.click("#navSettings")
    check("the sidebar opens the Settings view", view_active(page, "settings") and page.locator("#settingsBody .bento-card").count() == 4)
    shot(page, "settings")
    check("Settings list the audio inputs with the system default (the microphone picker)",
          page.locator("#settingsBody select[data-k='mic']").count() == 1 and page.locator("#settingsBody select[data-k='mic'] option").count() == 3
          and "Stereo Mix" in page.inner_text("#settingsBody select[data-k='mic']"))
    page.select_option("#settingsBody select[data-k='mic']", "Stereo Mix (Realtek High Definition Audio)")
    page.wait_for_timeout(200)
    saved_mic = [p for p in page.evaluate("() => window.__mock.calls.filter(c => c[0] === 'set_settings').map(c => c[1].patch)") if "mic" in p]
    check("Choosing an input device saves it", bool(saved_mic) and saved_mic[-1]["mic"] == "Stereo Mix (Realtek High Definition Audio)")
    page.select_option("#settingsBody select[data-k='mic']", "")
    page.wait_for_timeout(200)
    check("Settings offer the interface language, the spoken language and the Flow Bar switch",
          page.locator("#settingsBody select[data-k='ui']").count() == 1 and page.locator("#settingsBody select[data-k='lang']").count() == 1 and page.is_checked("#settingsBody input[data-k='flowBar']"))
    # ---- the pastel switches: a click on the switch flips the setting and saves it
    page.click("#settingsBody .ios-switch[data-k='keepAudio']")
    page.wait_for_timeout(300)
    saved_keep = [p for p in page.evaluate("() => window.__mock.calls.filter(c => c[0] === 'set_settings').map(c => c[1].patch)") if "keepAudio" in p]
    check("Clicking a pastel switch flips the setting and saves it", bool(saved_keep) and saved_keep[-1]["keepAudio"] is False and not page.is_checked("#settingsBody input[data-k='keepAudio']"), f"{len(saved_keep)} save(s)")
    page.click("#settingsBody .ios-switch[data-k='keepAudio']")
    page.wait_for_timeout(300)
    page.click("#settingsBody button[data-cap='toggleKey']")
    page.wait_for_timeout(100)
    check("a shortcut button waits for the keys", page.evaluate("() => document.querySelector(\"#settingsBody button[data-cap='toggleKey']\").classList.contains('capturing')"))
    page.keyboard.press("Control+Shift+KeyJ")
    page.wait_for_timeout(300)
    check("pressing keys saves the shortcut and shows it readably", page.evaluate("() => window.__mock.state.settings.toggleKey") == "Shift+Ctrl+KeyJ" and page.inner_text("#settingsBody button[data-cap='toggleKey']") == "⇧ + Ctrl + J" and page.inner_text("#toggleKey") == "⇧ + Ctrl + J", page.inner_text("#toggleKey"))
    page.select_option("#settingsBody select[data-k='theme']", "dark"); page.wait_for_timeout(200)
    check("the theme setting in Settings changes the theme and the sidebar's segments", page.evaluate("() => document.documentElement.dataset.theme") == "dark" and page.evaluate("() => document.getElementById('themeDark').classList.contains('active')"))
    page.click("#themeLight"); page.wait_for_timeout(200)
    check("the sidebar's theme segments save the theme", page.evaluate("() => window.__mock.state.settings.theme") == "light" and page.evaluate("() => document.documentElement.dataset.theme") == "light")

    # ---- the interface language follows the sidebar's language segments
    for expected, label, title in (("ru", "Модели", "Настройки"), ("fa", "مدل‌ها", "تنظیمات"), ("en", "Models", "Settings")):
        page.click(f"[data-set-ui='{expected}']")
        page.wait_for_function(f"() => document.documentElement.lang === '{expected}'")
        page.wait_for_timeout(150)
        check(f"the language segments switch to {expected}", page.inner_text("#navModelsLbl").strip() == label and page.evaluate("() => document.documentElement.dir") == ("rtl" if expected == "fa" else "ltr") and page.evaluate(f"() => document.querySelector('[data-set-ui=\"{expected}\"]').classList.contains('active')"), page.inner_text("#navModelsLbl"))
    page.click("[data-set-ui='en']"); page.wait_for_function("() => document.documentElement.lang === 'en'")

    # ---- a language whose model is missing is offered, never downloaded
    page.click("#navStudio")
    page.select_option("#langSel", "de")
    page.wait_for_timeout(200)
    shot(page, "notice")
    check("choosing a language without a model shows the offer", page.evaluate("() => document.getElementById('notice').classList.contains('show')") and "Deutsch" in page.inner_text("#noticeText"), page.inner_text("#noticeText"))
    check("no download was started by choosing a language", len([c for c in calls(page, "download_model") if c[1]["file"] == "fr-de.tzf"]) == 0)
    page.click("#noticeBtn")
    page.wait_for_function("() => document.querySelector(\"[data-pack='fr-de.tzf'] [data-pause]\")", timeout=10000)
    check("the offer's button downloads that model", True)
    page.wait_for_function("() => document.querySelector(\"[data-pack='fr-de.tzf'] [data-rm]\")", timeout=10000)

    # ---- a recording that needs a model that is not installed stops with an offer
    emit(page, "need-model", file="uz.tzf")
    page.wait_for_function("() => document.getElementById('view-models').classList.contains('active')")
    check("need-model opens the Models view on that pack", page.evaluate("() => document.querySelector(\"[data-pack='uz.tzf']\").classList.contains('highlight')") and "uz.tzf" in page.inner_text("#toast"))
    check("no page errors", not errors, str(errors)[:200])
    ctx.close()

    # ---- a returning user skips the first run; a failed download offers Retry; a dropped file is transcribed
    state = fixture(); state["settings"]["onboarded"] = True
    ctx, page, errors = open_window(browser, state)
    check("a returning user does not see the first run", not page.evaluate("() => document.getElementById('obModal').classList.contains('open')"))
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
    check("the sidebar opens the File view with its drop zone", view_active(page, "file") and page.is_visible("#dropzone") and "WAV" in page.inner_text("#dropTitle"))
    page.click("#dropzone"); page.wait_for_timeout(100)
    check("clicking the drop zone opens the file dialog (nothing is sent to the backend by itself)", page.evaluate("() => window.__mock.dialog") == ["open"] and not calls(page, "transcribe_file"))
    page.evaluate("() => window.__mock.ls['tauri://drag-drop'].forEach(cb => cb({ payload: { paths: ['/tmp/notes.mp3'] } }))")
    page.wait_for_timeout(100)
    check("a file that is not WAV is refused with a notice", not calls(page, "transcribe_file") and "WAV" in page.inner_text("#toast"), page.inner_text("#toast"))
    page.evaluate("() => window.__mock.ls['tauri://drag-enter'].forEach(cb => cb({ payload: { paths: [] } }))")
    page.wait_for_timeout(50)
    check("dragging a file over the window highlights the drop zone", page.evaluate("() => document.getElementById('dropzone').classList.contains('drag')"))
    page.evaluate("() => window.__mock.ls['tauri://drag-leave'].forEach(cb => cb({ payload: {} }))")
    page.evaluate("() => window.__mock.ls['tauri://drag-drop'].forEach(cb => cb({ payload: { paths: ['/tmp/talky.wav'] } }))")
    page.wait_for_timeout(150)
    check("a dropped WAV file is handed to the backend and the zone says it is busy", calls(page, "transcribe_file") == [["transcribe_file", {"path": "/tmp/talky.wav"}]] and page.evaluate("() => document.getElementById('dropzone').classList.contains('busy')"), str(calls(page, "transcribe_file")))
    words = [{"text": w, "start": 0.1 * i, "end": 0.1 * i + 0.3} for i, w in enumerate(["Dropped", "files", "work", "too"])]
    emit(page, "file-done", lang="en", dur=1.6, path=None, words=words)
    page.wait_for_function("() => document.getElementById('transcript').textContent.includes('Dropped')")
    check("the file's text appears in the Studio view and the zone is free again", view_active(page, "studio") and page.inner_text("#count") == "۴" and not page.evaluate("() => document.getElementById('dropzone').classList.contains('busy')") and "۴ کلمه" in page.inner_text("#pillText"), page.inner_text("#pillText"))
    shot(page, "studio-file-done")
    # ---- updates: the settings card, a check by hand, and the update messages driving the notice bar
    page.click("#navSettings"); page.wait_for_timeout(200)
    row = page.evaluate("() => { const i = document.querySelector(\"#settingsBody input[data-k='updatesAuto']\"); return [!!i, i && i.checked, !!document.getElementById('updNow'), document.getElementById('updStatus').textContent]; }")
    check("settings offer the automatic update check (on) and a check by hand", row[0] and row[1] and row[2], f"{row}")
    page.click("#updNow"); page.wait_for_timeout(100)
    check("'Check now' asks the backend", len(calls(page, "update_check")) == 1)
    emit(page, "update", state="checking"); page.wait_for_timeout(50)
    check("the result line says checking", page.inner_text("#updStatus").strip() != "", page.inner_text("#updStatus"))
    emit(page, "update", state="downloading", text="1.1.0", bytes=500, total=1000); page.wait_for_timeout(50)
    check("the download's progress shows in settings", "50%" in page.inner_text("#updStatus"), page.inner_text("#updStatus"))
    shot(page, "update-downloading")
    emit(page, "update", state="ready", text="1.1.0"); page.wait_for_timeout(100)
    check("a downloaded update is offered in the notice bar", page.evaluate("() => document.getElementById('notice').classList.contains('show')") and "1.1.0" in page.inner_text("#noticeText"), page.inner_text("#noticeText"))
    shot(page, "update-ready")
    page.click("#noticeBtn"); page.wait_for_timeout(100)
    check("the notice installs the update (on Linux it opens the release page)", page.evaluate("() => ['update_install', 'update_open'].filter(c => window.__mock.calls.some(x => x[0] === c)).length") == 1)
    emit(page, "update", state="none"); page.wait_for_timeout(50)
    check("'no update' closes the offer", not page.evaluate("() => document.getElementById('notice').classList.contains('show')"))
    check("no page errors in the second session", not errors, str(errors)[:200])
    ctx.close()
    browser.close()

server.shutdown()
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
