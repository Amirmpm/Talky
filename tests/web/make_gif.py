#!/usr/bin/env python3
"""Capture real screenshots and a usage GIF from the working Talky app (headless Chromium, fake
microphone playing a synthetic English clip). The browser session is recorded as WebM and converted
to an optimised GIF with ffmpeg afterwards (see make_gif.sh).

Run: python3 tests/web/make_gif.py <url> <fake48k.wav> <out_dir>
"""
import sys, time
from playwright.sync_api import sync_playwright

url, wav, out = sys.argv[1], sys.argv[2], sys.argv[3]
FAKE = ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", f"--use-file-for-fake-audio-capture={wav}"]

def shot(page, name):
    page.wait_for_timeout(350)
    page.screenshot(path=f"{out}/{name}.png")
    print("screenshot", name)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=FAKE)
    # ---- screenshots (static) ----
    ctx = browser.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=2, permissions=["microphone"])
    page = ctx.new_page()
    page.goto(url)
    page.wait_for_function("() => window.talky && !document.getElementById('comboBtn').disabled", timeout=180000)
    page.screenshot(path=f"{out}/01-onboarding.png"); print("screenshot 01-onboarding")
    page.click("#wzSkip"); page.wait_for_timeout(400)
    page.screenshot(path=f"{out}/02-main-interface.png"); print("screenshot 02-main-interface")
    # recording state (live)
    page.click("#recordBtn"); page.wait_for_function("() => talky.recording != null", timeout=60000)
    page.wait_for_timeout(5200)
    page.screenshot(path=f"{out}/03-recording-live-transcription.png"); print("screenshot 03-recording")
    page.wait_for_timeout(4000)
    page.click("#recordBtn"); page.wait_for_function("() => talky.recording == null && !talky.fileBusy", timeout=60000)
    page.wait_for_timeout(1200)
    page.screenshot(path=f"{out}/04-completed-transcription.png"); print("screenshot 04-completed")
    # word playback: click the word "weather" (or the 6th word)
    idx = page.evaluate("() => { const ws = talky.transcript.live.words; const i = ws.findIndex(w => w.text.startsWith('weather')); return i >= 0 ? i : 5; }")
    page.click(f"#transcript .w.click >> nth={idx}")
    page.wait_for_timeout(350)
    page.screenshot(path=f"{out}/05-word-playback.png"); print("screenshot 05-word-playback")
    page.wait_for_timeout(1500)
    page.click("#modelsBtn"); page.wait_for_timeout(600)
    page.screenshot(path=f"{out}/06-model-management.png"); print("screenshot 06-models")
    page.click("[data-close='modelsModal']"); page.click("#settingsBtn"); page.wait_for_timeout(500)
    page.screenshot(path=f"{out}/07-settings.png"); print("screenshot 07-settings")
    page.click("[data-close='settingsModal']"); page.click("#themeBtn"); page.wait_for_timeout(500)
    page.screenshot(path=f"{out}/08-dark-theme.png"); print("screenshot 08-dark")
    page.click("#langBtn"); page.wait_for_timeout(600)
    page.screenshot(path=f"{out}/10-persian-interface-dark.png"); print("screenshot 10-fa-dark")
    page.click("#themeBtn"); page.wait_for_timeout(600)
    page.screenshot(path=f"{out}/11-persian-interface.png"); print("screenshot 11-fa-light")
    ctx.close()
    # ---- mobile layout ----
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, user_agent="Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Mobile Safari/537.36")
    page = ctx.new_page(); page.goto(url)
    page.wait_for_function("() => window.talky && !document.getElementById('comboBtn').disabled", timeout=180000)
    if page.evaluate("() => document.getElementById('wizardOverlay').classList.contains('open')"): page.click("#wzSkip")
    page.wait_for_timeout(400)
    page.screenshot(path=f"{out}/09-mobile-layout.png"); print("screenshot 09-mobile")
    ctx.close()
    # ---- GIF recording: a realistic usage flow ----
    ctx = browser.new_context(viewport={"width": 1280, "height": 800}, permissions=["microphone"], record_video_dir=out, record_video_size={"width": 1280, "height": 800})
    page = ctx.new_page(); page.goto(url)
    page.wait_for_function("() => window.talky && !document.getElementById('comboBtn').disabled", timeout=180000)
    if page.evaluate("() => document.getElementById('wizardOverlay').classList.contains('open')"): page.click("#wzSkip")
    page.wait_for_timeout(1200)
    page.click("#recordBtn"); page.wait_for_function("() => talky.recording != null", timeout=60000)
    page.wait_for_timeout(9000)  # the clip is ~8 s; keep a moment of live transcript
    page.click("#recordBtn"); page.wait_for_function("() => talky.recording == null && !talky.fileBusy", timeout=60000)
    page.wait_for_timeout(1000)
    idx = page.evaluate("() => { const ws = talky.transcript.live.words; const i = ws.findIndex(w => w.text.startsWith('weather')); return i >= 0 ? i : 5; }")
    el = page.locator(f"#transcript .w.click >> nth={idx}")
    el.hover(); page.wait_for_timeout(600)
    el.click(); page.wait_for_timeout(2200)
    ctx.close()  # flushes the video
    browser.close()
print("video written to", out)
