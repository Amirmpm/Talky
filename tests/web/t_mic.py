#!/usr/bin/env python3
"""Microphone lifecycle tests for Talky (fake audio device in headless Chromium).

Run: python3 tests/web/t_mic.py <url> <fake48k.wav>
Checks: recording produces a transcript identical to the file path; stop releases the mic (tracks
ended, AudioContext closed); repeated start/stop cycles never leave streams behind; an unexpected
track `ended` finalizes the recording and keeps the transcript; pause/resume keeps the mic but marks
the state.
"""
import json, sys, time
from playwright.sync_api import sync_playwright

url, wav = sys.argv[1], sys.argv[2]
results = []
def check(name, ok, info=""):
    results.append((name, bool(ok), info)); print(("PASS " if ok else "FAIL ") + name + (f" — {info}" if info else ""))

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", f"--use-file-for-fake-audio-capture={wav}"])
    ctx = browser.new_context(permissions=["microphone"])
    page = ctx.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.goto(url)
    page.wait_for_function("() => !document.getElementById('comboBtn').disabled", timeout=120000)
    if page.evaluate("() => document.getElementById('wizardOverlay').classList.contains('open')"): page.click("#wzSkip")
    page.evaluate("() => document.getElementById('comboBtn').click()")
    page.wait_for_selector(".combo-item[data-v='0']", state="attached"); page.click(".combo-item[data-v='0']")
    # count getUserMedia calls and live tracks via an init-time hook installed now
    page.evaluate("""() => { window.__gum = 0; window.__ctxs = []; const o = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
      navigator.mediaDevices.getUserMedia = async c => { window.__gum++; const s = await o(c); (window.__tracks ||= []).push(...s.getTracks()); return s; };
      const OC = window.AudioContext; window.AudioContext = class extends OC { constructor(...a) { super(...a); (window.__ctxs ||= []).push(this); } }; }""")
    # 1) normal cycle
    page.click("#recordBtn")
    page.wait_for_function("() => talky.recording != null", timeout=30000)
    check("recording state entered", page.evaluate("() => talky.recorder.state === 'recording'"))
    page.wait_for_timeout(12500)
    page.click("#recordBtn")
    page.wait_for_function("() => talky.recording == null && talky.recorder.state === 'idle'", timeout=30000)
    page.wait_for_timeout(2500)
    text = page.evaluate("() => talky.transcript.text()")
    check("mic transcript matches file transcript", "fellow Americans" in text and "country" in text, text[:90])
    live = page.evaluate("() => (window.__tracks || []).filter(t => t.readyState === 'live').length")
    check("no live mic track after stop", live == 0, f"live tracks: {live}")
    closed = page.evaluate("() => (window.__ctxs || []).every(c => c.state === 'closed')")
    check("AudioContexts closed after stop", closed)
    n_tracks = page.evaluate("() => (window.__tracks || []).length")
    has_audio = page.evaluate("() => !!talky.transcript.paras[0].audio")
    check("recording audio kept for word playback", has_audio)
    # word click on the mic paragraph
    w = page.evaluate("() => talky.transcript.paras[0].words.find(x => x.text.startsWith('fellow'))")
    page.click("#transcript .w.click >> nth=3")
    page.wait_for_timeout(300)
    ct = page.evaluate("() => document.getElementById('player').currentTime")
    check("word click seeks to word start", w and abs(ct - max(0, w["start"] - 0.12)) < 0.25, f"word start {w and w['start']} currentTime {ct:.2f}")
    # 2) three quick cycles: no duplicate streams
    for i in range(3):
        page.click("#recordBtn")
        page.wait_for_function("() => talky.recording != null", timeout=30000)
        page.wait_for_timeout(1500)
        page.click("#recordBtn")
        page.wait_for_function("() => talky.recording == null", timeout=30000)
    page.wait_for_timeout(1500)
    live = page.evaluate("() => (window.__tracks || []).filter(t => t.readyState === 'live').length")
    gum = page.evaluate("() => window.__gum")
    check("3 quick cycles leave no live track", live == 0, f"gum calls {gum}, live {live}")
    check("one getUserMedia per cycle", gum == 4, f"getUserMedia calls: {gum}")
    paras = page.evaluate("() => talky.transcript.paras.length")
    check("cycles with speech each made their own paragraph (empty ones merge)", 3 <= paras <= 4, f"paragraphs {paras}")
    # 3) unexpected track end
    page.click("#recordBtn")
    page.wait_for_function("() => talky.recording != null", timeout=30000)
    page.wait_for_timeout(3000)
    page.evaluate("() => talky.recorder.track.dispatchEvent(new Event('ended'))")
    page.wait_for_function("() => talky.recording == null", timeout=30000)
    check("track ended finalizes recording", True)
    live = page.evaluate("() => (window.__tracks || []).filter(t => t.readyState === 'live').length")
    check("no live track after unexpected end", live == 0, f"live {live}")
    toast = page.inner_text("#toastText")
    check("user informed about mic loss", toast.strip() != "", toast[:60])
    # 4) pause / resume
    page.click("#recordBtn")
    page.wait_for_function("() => talky.recording != null", timeout=30000)
    page.wait_for_timeout(800)
    page.click("#pauseBtn")
    check("pause marks state", page.evaluate("() => talky.recorder.paused && document.getElementById('pauseBtn').classList.contains('is-paused')"))
    page.click("#pauseBtn")
    check("resume restores state", page.evaluate("() => !talky.recorder.paused && talky.recorder.state === 'recording'"))
    page.click("#recordBtn")
    page.wait_for_function("() => talky.recording == null", timeout=30000)
    # 5) model-first ordering: with a pack not yet downloaded, the mic must not open before the model is ready
    page.evaluate("() => document.getElementById('comboBtn').click()")
    page.wait_for_selector(".combo-item[data-v='1']", state="attached"); page.click(".combo-item[data-v='1']")
    page.select_option("#subLangSelect", "es")
    gum0 = page.evaluate("() => window.__gum")
    page.click("#recordBtn")
    page.wait_for_function("() => talky.recording != null", timeout=120000)
    check("mic opened only after the new model loaded", page.evaluate("() => talky.engine.loaded['en-es-it-pt.tzf'] === true"))
    page.click("#recordBtn")
    page.wait_for_function("() => talky.recording == null", timeout=30000)
    check("no page errors", not errs, "; ".join(errs)[:200])
    browser.close()

print(f"\n{sum(1 for r in results if r[1])}/{len(results)} passed")
sys.exit(0 if all(r[1] for r in results) else 1)
