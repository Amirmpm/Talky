#!/usr/bin/env python3
"""Desktop window (desktop/ui) against a mocked Rust backend, in headless Chromium.

The window's logic — first run, the model manager and its downloads, the interface languages, the
"model not installed" offer, keyboard access to the dialogs — runs exactly as in the app; only the Tauri
bridge is replaced: `invoke` answers from a fixture and `listen` hands out the callback the real backend
would call, so the test can deliver the app's messages.

    python3 tests/desktop/ui_check.py
"""
import functools
import http.server
import json
import os
import sys
import threading
import time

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
window.__mock = { listeners: [], state: null, calls: [] };
window.__TAURI__ = {
  core: { invoke: async (cmd, args) => {
    window.__mock.calls.push([cmd, args]);
    const m = window.__mock, s = m.state;
    const emit = (kind, extra) => setTimeout(() => m.listeners.forEach(cb => cb({ payload: Object.assign({ kind }, extra) })), 0);
    switch (cmd) {
      case "get_state": return JSON.parse(JSON.stringify(s));
      case "set_settings": Object.assign(s.settings, args.patch); return JSON.parse(JSON.stringify(s.settings));
      case "mic_devices": return ["Fake Microphone", "Stereo Mix (Realtek High Definition Audio)"];
      case "mic_test_start": setTimeout(() => emit("mic-level", { level: 0.5 }), 100); setTimeout(() => emit("mic-level", { level: -1 }), 600); return null;
      case "mic_test_stop": return null;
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
        setTimeout(() => { emit("recording-state", { recording: false }); emit("stopped", { id: 1, text: "And so my fellow Americans", lang: "en", dur: 2.7, path: null }); }, 300);
        return 1;
      }
      default: return null;
    }
  } },
  event: { listen: async (name, cb) => { window.__mock.listeners.push(cb); return 0; } },
  dialog: { open: async () => null, save: async () => null },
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
        "version": "1.0.0", "platform": "linux", "engineVersion": 1, "dataDir": "/tmp/Talky", "modelsDir": "/tmp/Talky/models", "recordingsDir": "/tmp/Talky/recordings",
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
    page.wait_for_function("() => window.__mock && window.__mock.listeners.length === 1 && (document.getElementById('brandSub')?.textContent.length > 3)", timeout=30000)
    return ctx, page, errors


def emit(page, kind, **extra):
    page.evaluate("([kind, extra]) => window.__mock.listeners.forEach(cb => cb({ payload: Object.assign({ kind }, extra) }))", [kind, extra])


with sync_playwright() as p:
    browser = p.chromium.launch()

    # ---- first run: Hello → the language (everything changes at once) → the essentials and the model → ready
    ctx, page, errors = open_window(browser, fixture())
    check("first run opens on the greeting 'Hello'", page.inner_text("#obHello") == "Hello" and page.is_visible("#obPage1"))
    shot(page, "onboarding-hello")
    page.click("[data-ob-theme='dark']")
    page.wait_for_timeout(200)
    check("a theme card sets the theme", page.evaluate("() => window.__mock.state.settings.theme") == "dark" and page.evaluate("() => document.querySelector('#obModal .ob-panel').dataset.theme") == "dark")
    shot(page, "onboarding-hello-dark")
    page.click("[data-ob-theme='light']")
    page.wait_for_timeout(200)
    check("the language buttons are offered", page.locator("[data-ob-ui]").count() == 3)
    page.click("[data-ob-ui='ru']")
    page.wait_for_function("() => document.documentElement.lang === 'ru'")
    page.wait_for_timeout(300)
    ru = page.inner_text("#modelsBtn").strip()
    check("choosing a language translates the whole window at once (Russian)", ru == "Модели" and page.inner_text("#recordBtn").strip() == "Начать запись", f"models={ru!r}")
    check("the second page offers the model and the microphone test", page.is_visible("#obPage2") and page.is_visible("#obModelSel") and page.is_visible("#obInstall") and page.is_visible("#obMicTest"))
    page.click("#obBack")
    check("Back returns to the language page", page.is_visible("#obPage1"))
    page.click("[data-ob-ui='en']")
    page.wait_for_function("() => document.documentElement.lang === 'en'")
    check("the status says no model is installed yet", "No model installed yet" in page.inner_text("#obStatus"))
    en_pack = page.evaluate("() => window.__mock.state.packs.find(p => p.file === 'en-ru-uk.tzf').file")
    page.select_option("#obModelSel", en_pack)
    shot(page, "onboarding-model")
    page.click("#obInstall")
    page.wait_for_function("() => document.getElementById('obProgressText').textContent.includes('%')", timeout=10000)
    shot(page, "onboarding-downloading")
    progress = page.inner_text("#obProgressText")
    check("the download shows its progress", "%" in progress and "MB" in progress, progress)
    page.wait_for_function("() => document.getElementById('obStatus').classList.contains('ready')", timeout=10000)
    check("the ready state is shown once the model is installed", "Ready" in page.inner_text("#obStatus") and page.inner_text("#obInstall") == "Installed", page.inner_text("#obStatus"))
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

    # ---- the model manager: download, pause, resume, cancel, retry; nothing downloads on its own
    page.click("#modelsBtn")
    page.wait_for_selector("#modelsModal.open")
    shot(page, "models")
    first = page.locator("[data-pack='en-ru-uk.tzf']")
    check("an installed pack shows as verified with a Remove button", "Verified" in first.inner_text() and first.locator("[data-rm]").count() == 1, first.inner_text()[:80])
    calls = page.evaluate("() => window.__mock.calls.filter(c => c[0] === 'download_model').length")
    fa_card = page.locator("[data-pack='fa.tzf']")
    fa_card.locator("[data-dl]").click()
    page.wait_for_function("() => document.querySelector(\"[data-pack='fa.tzf'] [data-pause]\")", timeout=10000)
    page.wait_for_function("() => document.querySelector(\"[data-pack='fa.tzf']\").textContent.includes('/s')", timeout=10000)
    card_text = fa_card.inner_text()
    check("a download shows percent, amount and speed", "%" in card_text and "MB" in card_text and "/s" in card_text, card_text.replace("\n", " | ")[:120])
    fa_card.locator("[data-pause]").click()
    page.wait_for_function("() => document.querySelector(\"[data-pack='fa.tzf'] [data-resume]\")", timeout=5000)
    check("Pause turns the download into a paused one with Resume", "Paused" in fa_card.inner_text())
    fa_card.locator("[data-resume]").click()
    page.wait_for_function("() => document.querySelector(\"[data-pack='fa.tzf'] [data-pause]\") || !document.querySelector(\"[data-pack='fa.tzf'] [data-resume]\")", timeout=5000)
    check("Resume continues the download", page.evaluate("() => window.__mock.calls.filter(c => c[0] === 'download_model').length") == calls + 2)
    page.wait_for_function("() => document.querySelector(\"[data-pack='fa.tzf'] [data-rm]\")", timeout=10000)
    check("the finished download turns into an installed pack", "Verified" in fa_card.inner_text(), fa_card.inner_text()[:60])
    check("the first pack did not download anything on its own", page.evaluate("() => window.__mock.calls.filter(c => c[0] === 'download_model' && c[1].file === 'en-ru-uk.tzf').length") == 1)

    # keyboard: Escape closes, focus returns to the button that opened the dialog
    page.keyboard.press("Escape")
    page.wait_for_timeout(200)
    check("Escape closes the models dialog", not page.evaluate("() => document.getElementById('modelsModal').classList.contains('open')"))
    page.click("#settingsBtn")
    page.wait_for_selector("#settingsModal.open")
    check("Settings list the audio inputs with the system default (the microphone picker)",
          page.locator("#settingsBody select[data-k='mic']").count() == 1 and page.locator("#settingsBody select[data-k='mic'] option").count() == 3
          and "Stereo Mix" in page.inner_text("#settingsBody select[data-k='mic']"))
    page.select_option("#settingsBody select[data-k='mic']", "Stereo Mix (Realtek High Definition Audio)")
    page.wait_for_timeout(200)
    saved_mic = [p for p in page.evaluate("() => window.__mock.calls.filter(c => c[0] === 'set_settings').map(c => c[1].patch)") if "mic" in p]
    check("Choosing an input device saves it", bool(saved_mic) and saved_mic[-1]["mic"] == "Stereo Mix (Realtek High Definition Audio)")
    page.select_option("#settingsBody select[data-k='mic']", "")
    page.wait_for_timeout(200)
    check("Settings open with the interface language, the language and the Flow Bar switch",
          page.locator("#settingsBody select[data-k='ui']").count() == 1 and page.locator("#settingsBody input[data-k='flowBar']").count() == 1 and page.is_checked("#settingsBody input[data-k='flowBar']"))
    # ---- the pastel switches: a click on the switch flips the setting and saves it; the dot follows
    dots_on = page.locator("#settingsBody .dot.on").count()
    page.click("#settingsBody .switch:has(input[data-k='keepAudio'])")
    page.wait_for_timeout(300)
    saved_keep = [p for p in page.evaluate("() => window.__mock.calls.filter(c => c[0] === 'set_settings').map(c => c[1].patch)") if "keepAudio" in p]
    check("Clicking a pastel switch flips the setting and saves it", bool(saved_keep) and saved_keep[-1]["keepAudio"] is False
          and not page.is_checked("#settingsBody input[data-k='keepAudio']") and page.locator("#settingsBody .dot.on").count() == dots_on - 1,
          f"{len(saved_keep)} save(s), {page.locator('#settingsBody .dot.on').count()} of {dots_on} coloured dots left")
    page.click("#settingsBody .switch:has(input[data-k='keepAudio'])")
    page.wait_for_timeout(300)
    if os.environ.get("UI_CHECK_SHOTS"):
        os.makedirs(os.environ["UI_CHECK_SHOTS"], exist_ok=True)
        page.locator("#settingsModal").screenshot(path=os.path.join(os.environ["UI_CHECK_SHOTS"], "settings-switches.png"))
    page.keyboard.press("Escape")
    page.wait_for_timeout(200)
    check("Escape closes the settings dialog", not page.evaluate("() => document.getElementById('settingsModal').classList.contains('open')"))

    # ---- the interface language cycles fa → en → ru and every text follows
    for expected, label in (("ru", "Модели"), ("fa", "مدل‌ها"), ("en", "Models")):  # the cycle is fa → en → ru → fa
        page.click("#uiBtn")
        page.wait_for_function(f"() => document.documentElement.lang === '{expected}'")
        page.wait_for_timeout(150)
        check(f"the language button switches to {expected}", page.inner_text("#modelsBtn").strip() == label, page.inner_text("#modelsBtn"))

    # ---- a language whose model is missing is offered, never downloaded
    page.select_option("#langSel", "de")
    page.wait_for_timeout(200)
    shot(page, "notice")
    check("choosing a language without a model shows the offer", page.evaluate("() => document.getElementById('notice').classList.contains('show')") and "Deutsch" in page.inner_text("#noticeText"), page.inner_text("#noticeText"))
    check("no download was started by choosing a language", page.evaluate("() => window.__mock.calls.filter(c => c[0] === 'download_model' && c[1].file === 'fr-de.tzf').length") == 0)
    page.click("#noticeBtn")
    page.wait_for_function("() => document.querySelector(\"[data-pack='fr-de.tzf'] [data-pause]\")", timeout=10000)
    check("the offer's button downloads that model", True)
    page.wait_for_function("() => document.querySelector(\"[data-pack='fr-de.tzf'] [data-rm]\")", timeout=10000)

    # ---- a recording that needs a model that is not installed stops with an offer
    emit(page, "need-model", file="uz.tzf")
    page.wait_for_selector("#modelsModal.open")
    check("need-model opens the model manager on that pack", page.evaluate("() => document.querySelector(\"[data-pack='uz.tzf']\").classList.contains('highlight')") and "uz.tzf" in page.inner_text("#toast"))
    page.keyboard.press("Escape")
    page.wait_for_timeout(200)

    # ---- a recording through the window
    page.click("#recordBtn")
    page.wait_for_function("() => document.getElementById('transcript').textContent.includes('And')", timeout=10000)
    page.wait_for_function("() => document.getElementById('pill').classList.contains('done')", timeout=10000)
    shot(page, "main-after-recording")
    check("a recording fills the transcript and ends with the word count", "1 word ·" in page.inner_text("#pill"), page.inner_text("#pill"))
    check("no page errors", not errors, str(errors)[:200])
    ctx.close()

    # ---- a returning user skips the first run; a failed download offers Retry
    state = fixture(); state["settings"]["onboarded"] = True
    ctx, page, errors = open_window(browser, state)
    check("a returning user does not see the first run", not page.evaluate("() => document.getElementById('obModal').classList.contains('open')"))
    check("without any model the window offers one", page.evaluate("() => document.getElementById('notice').classList.contains('show')"), page.inner_text("#noticeText"))
    # a failing download: the mock reports a failure
    page.evaluate("() => { window.__mock.failNext = true; }")
    page.click("#noticeBtn")  # with no model at all, the offer opens the model manager
    page.wait_for_selector("#modelsModal.open")
    page.locator("[data-pack='en-ru-uk.tzf'] [data-dl]").click()
    page.wait_for_function("() => document.querySelector(\"[data-pack='en-ru-uk.tzf'] [data-retry]\")", timeout=5000)
    check("a failed download shows the error with Retry and Cancel", "HTTP 503" in page.locator("[data-pack='en-ru-uk.tzf']").inner_text() and page.locator("[data-pack='en-ru-uk.tzf'] [data-cancel]").count() == 1)
    page.locator("[data-pack='en-ru-uk.tzf'] [data-cancel]").click()
    page.wait_for_function("() => document.querySelector(\"[data-pack='en-ru-uk.tzf'] [data-dl]\")", timeout=5000)
    check("Cancel returns the pack to 'not installed'", True)
    # ---- updates: the settings row, a check by hand, and the update messages driving the notice bar
    page.click("[data-close='modelsModal']"); page.wait_for_timeout(200)  # leave the model manager first
    page.click("#settingsBtn"); page.wait_for_timeout(200)
    row = page.evaluate("() => { const i = document.querySelector(\"#settingsBody input[data-k='updatesAuto']\"); return [!!i, i && i.checked, !!document.getElementById('updNow'), document.getElementById('updStatus').textContent]; }")
    check("settings offer the automatic update check (on) and a check by hand", row[0] and row[1] and row[2], f"{row}")
    page.click("#updNow"); page.wait_for_timeout(100)
    check("'Check now' asks the backend", page.evaluate("() => window.__mock.calls.filter(c => c[0] === 'update_check').length") == 1)
    emit(page, "update", state="checking"); page.wait_for_timeout(50)
    check("the result line says checking", page.inner_text("#updStatus").strip() != "", page.inner_text("#updStatus"))
    emit(page, "update", state="downloading", text="1.1.0", bytes=500, total=1000); page.wait_for_timeout(50)
    check("the download's progress shows in settings", "50%" in page.inner_text("#updStatus"), page.inner_text("#updStatus"))
    shot(page, "update-downloading")
    emit(page, "update", state="ready", text="1.1.0"); page.wait_for_timeout(100)
    check("a downloaded update is offered in the notice bar", page.evaluate("() => document.getElementById('notice').classList.contains('show')") and "1.1.0" in page.inner_text("#noticeText"), page.inner_text("#noticeText"))
    shot(page, "update-ready")
    page.click("[data-close='settingsModal']"); page.wait_for_timeout(200)  # the notice bar is behind the settings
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
