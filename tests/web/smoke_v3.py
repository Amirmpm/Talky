#!/usr/bin/env python3
"""Smoke-run Talky v3 in headless Chromium: load, transcribe a file through the UI, click a word, report."""
import json, sys, time
from playwright.sync_api import sync_playwright

url = sys.argv[1]; audio = sys.argv[2]; pack = sys.argv[3] if len(sys.argv) > 3 else "0"; lang = sys.argv[4] if len(sys.argv) > 4 else "en"
with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=["--use-fake-ui-for-media-stream"])
    ctx = browser.new_context()
    page = ctx.new_page()
    logs = []
    page.on("console", lambda m: logs.append(f"[{m.type}] {m.text}"))
    page.on("pageerror", lambda e: logs.append(f"[pageerror] {e}"))
    page.on("requestfailed", lambda r: logs.append(f"[reqfail] {r.url} {r.failure}"))
    t0 = time.time()
    page.goto(url)
    page.wait_for_function("() => !document.getElementById('comboBtn').disabled", timeout=120000)
    if page.evaluate("() => document.getElementById('wizardOverlay').classList.contains('open')"):
        page.click("#wzSkip")
        print("onboarding dismissed")
    print(f"engine ready in {time.time()-t0:.1f}s; coi={page.evaluate('crossOriginIsolated')} threads={page.evaluate('talky.engine.threads')}")
    page.evaluate("() => document.getElementById('comboBtn').click()")
    page.wait_for_selector(f".combo-item[data-v='{pack}']", state="attached")
    page.click(f".combo-item[data-v='{pack}']")
    if page.evaluate("() => !document.getElementById('subLangSelect').hidden"):
        page.select_option("#subLangSelect", lang)
    page.evaluate("() => { window.__t = performance.now(); }")
    page.set_input_files("#audioInput", audio)
    page.wait_for_function("() => !talky.fileBusy", timeout=120000)
    dt = page.evaluate("() => (performance.now() - window.__t) / 1000")
    print(f"file done in {dt:.2f}s")
    print("TEXT:", page.inner_text("#transcript")[:300])
    print("pill:", page.inner_text("#livePill"))
    words = page.evaluate("() => talky.transcript.paras[0].words.slice(0, 5)")
    print("words:", json.dumps(words, ensure_ascii=False))
    n_spans = page.evaluate("() => document.querySelectorAll('#transcript .w').length")
    n_click = page.evaluate("() => document.querySelectorAll('#transcript .w.click').length")
    print("spans:", n_spans, "clickable:", n_click)
    # click the 3rd word and check the player seeks to its start
    if n_click:
        w3 = page.evaluate("() => talky.transcript.paras[0].words[2]")
        page.click("#transcript .w.click >> nth=2")
        page.wait_for_timeout(400)
        ct = page.evaluate("() => document.getElementById('player').currentTime")
        paused = page.evaluate("() => document.getElementById('player').paused")
        now = page.evaluate("() => document.querySelector('#transcript .w.now')?.textContent")
        print(f"clicked word {w3['text']!r} start={w3['start']:.2f} -> currentTime={ct:.2f} paused={paused} now={now!r}")
        page.wait_for_timeout(1200)
        # the playback goes on from the word (it ends with the recording): still playing, the mark has moved on
        print("after 1.6s paused:", page.evaluate("() => document.getElementById('player').paused"), "now:", page.evaluate("() => document.querySelector('#transcript .w.now')?.textContent"))
        assert page.evaluate("() => !document.getElementById('player').paused") or w3["start"] > 1.4, "playback stopped after the word"
    print("stats:", page.inner_text("#wordCount"))
    print("--- console ---")
    for l in logs[-25:]:
        print(l)
    browser.close()
