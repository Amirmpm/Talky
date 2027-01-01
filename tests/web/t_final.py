#!/usr/bin/env python3
"""Stopping a recording must not lose the sentence that is still open (the words the engine had not committed
yet when the stop came) — with and without the higher-accuracy final pass.

Run: python3 tests/web/t_final.py <url> <fake48k.wav>
"""
import sys
from playwright.sync_api import sync_playwright

url, wav = sys.argv[1], sys.argv[2]
results = []
def check(name, ok, info=""):
    results.append((name, bool(ok), info)); print(("PASS " if ok else "FAIL ") + name + (f" — {info}" if info else ""), flush=True)

def run(browser, final_pass, stop_after_ms):
    ctx = browser.new_context(viewport={"width": 1280, "height": 800}, permissions=["microphone"])
    ctx.add_init_script(f"try {{ localStorage.setItem('talky.ui', 'en'); localStorage.setItem('talky.set.onboarded', 'true'); localStorage.setItem('talky.set.finalPass', '{'true' if final_pass else 'false'}'); localStorage.setItem('talky.set.keepAudio', 'false'); }} catch {{}}")
    page = ctx.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.goto(url)
    page.wait_for_function("() => !document.getElementById('comboBtn').disabled", timeout=180000)
    if page.evaluate("() => document.getElementById('wizardOverlay').classList.contains('open')"): page.click("#wzSkip")
    page.click(".nav-item[data-view='studio']")
    page.click("#recordBtn")
    page.wait_for_function("() => talky.recording != null", timeout=30000)
    page.wait_for_timeout(stop_after_ms)
    # the state at the moment of the stop: the words already committed and everything the user sees
    before = page.evaluate("() => { const p = talky.transcript.live; return { committed: p.words.filter(w => !['\\n', '\\n\\n'].includes(w.text)).map(w => w.text.toLowerCase().replace(/[^a-z' ]/g, '')).filter(Boolean), seen: document.getElementById('transcript').textContent.toLowerCase() }; }")
    page.click("#recordBtn")
    page.wait_for_function("() => talky.recording == null", timeout=60000)
    page.wait_for_function("() => !talky.fileBusy", timeout=120000)
    page.wait_for_timeout(500)
    after = page.evaluate("() => talky.transcript.text().toLowerCase()")
    words_after = [w for w in after.replace("\n", " ").split(" ") if w]
    import re
    norm = lambda t: re.sub(r"[^a-z' ]", "", t.lower())
    words_after = [norm(w) for w in words_after]
    words_after = [w for w in words_after if w]
    missing = [w for w in before["committed"] if w not in words_after]
    check(f"(final pass {final_pass}) every word committed before the stop is in the final text", not missing, f"{len(before['committed'])} committed, missing: {missing[:8]}")
    check(f"(final pass {final_pass}) the sentence spoken at the stop is kept (its words were not all committed yet)", "country" in after and "ask" in after, after[:120])
    check(f"(final pass {final_pass}) the final pass does not mix its own words into the ones it replaces (nothing twice)", after.count("ask not") == 1, f"ask not x{after.count('ask not')}: {after[:160]}")
    check(f"(final pass {final_pass}) no page errors", not errs, str(errs)[:200])
    ctx.close()

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", f"--use-file-for-fake-audio-capture={wav}", "--autoplay-policy=no-user-gesture-required"])
    run(browser, False, 8200)
    run(browser, True, 8200)
    browser.close()
bad = [r for r in results if not r[1]]
print(f"\n{len(results) - len(bad)}/{len(results)} passed")
sys.exit(1 if bad else 0)
