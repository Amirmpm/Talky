#!/usr/bin/env python3
"""First-run onboarding of the web app: the three-step wizard — welcome (the interface language changes
at once, the calligraphy plays and replays), the quick microphone test (a real input), ready — and it does
not come back, but Settings and the More menu run it again.

    python3 tests/web/t_onboarding.py <url> <fake16k.wav>
"""
import re, sys
from playwright.sync_api import sync_playwright

url, wav = sys.argv[1], sys.argv[2]
results = []
def check(name, ok, info=""):
    results.append((name, bool(ok))); print(("PASS " if ok else "FAIL ") + name + (f" — {info}" if info else ""))


with sync_playwright() as p:
    browser = p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", f"--use-file-for-fake-audio-capture={wav}"])
    ctx = browser.new_context(viewport={"width": 1100, "height": 760}, permissions=["microphone"])
    page = ctx.new_page(); errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.goto(url)
    page.wait_for_selector("#wizardOverlay.open", timeout=60000)
    first = page.evaluate("""() => [document.querySelector('[data-wz="0"]').classList.contains('active'), document.querySelectorAll('#wizardOverlay .wz-pane').length,
        document.getElementById('wz1Title').textContent, document.getElementById('wzNext').textContent, document.getElementById('wzSkip').textContent,
        document.getElementById('wzBack').classList.contains('hidden'), document.getElementById('wzFooter').classList.contains('solo'),
        document.getElementById('wzHelloSvg').classList.contains('is-playing'), document.getElementById('wzHelloReplay').dir,
        document.querySelectorAll('[data-wz-lang]').length, document.querySelector('[data-wz-lang="en"]').classList.contains('sel'),
        document.getElementById('wizardOverlay').contains(document.activeElement)]""")
    check("first run: the wizard opens on step 1 — three steps, the welcome title, Next alone in the footer and Skip on top", first[0] and first[1] == 3 and first[2] == "Welcome to Talky" and first[3] == "Next" and first[4] == "Skip" and first[5] and first[6], f"{first}")
    check("the calligraphy is writing, from left to right whatever the interface language; the browser's language is preselected; the focus is inside the wizard", first[7] and first[8] == "ltr" and first[9] == 3 and first[10] and first[11], f"{first[7:]}")
    check("no model is downloaded before the user asks", page.evaluate("() => talky.store.get('en-ru-uk.tzf').state") == "not_downloaded")
    page.screenshot(path="/tmp/render/wz-1.png")
    page.click("[data-wz-lang='fa']"); page.wait_for_timeout(400)
    fa = page.evaluate("() => [document.documentElement.lang, document.documentElement.dir, document.querySelector('[data-wz-lang=\"fa\"]').classList.contains('sel'), document.getElementById('wz1Title').textContent, document.getElementById('wzNext').textContent, document.getElementById('wzHelloReplay').dir, document.body.scrollWidth <= innerWidth]")
    check("Persian: the interface changes at once (right-to-left), the choice is marked, the calligraphy keeps its left-to-right direction", fa[0] == "fa" and fa[1] == "rtl" and fa[2] and fa[3] == "به تاکی خوش آمدی" and fa[4] == "ادامه" and fa[5] == "ltr" and fa[6], f"{fa}")
    page.screenshot(path="/tmp/render/wz-1-fa.png")
    page.click("[data-wz-lang='ru']"); page.wait_for_timeout(300)
    ru = page.evaluate("() => [document.documentElement.lang, document.getElementById('wz1Title').textContent, document.getElementById('wzNext').textContent, document.getElementById('wzSkip').textContent]")
    check("Russian: every visible string is translated", ru == ["ru", "Добро пожаловать в Talky", "Далее", "Пропустить"], f"{ru}")
    page.click("[data-wz-lang='en']"); page.wait_for_timeout(300)
    page.wait_for_timeout(3200)  # the writing is over
    num = lambda v: float(re.sub(r"[^0-9.+-]", "", v) or 0)
    before = num(page.evaluate("() => getComputedStyle(document.querySelector('#wzHelloSvg .hw-pen')).strokeDashoffset"))
    page.click("#wzHelloReplay"); page.wait_for_timeout(300)
    after = page.evaluate("() => [document.getElementById('wzHelloSvg').classList.contains('is-playing'), getComputedStyle(document.querySelector('#wzHelloSvg .hw-pen')).strokeDashoffset]")
    check("clicking the calligraphy replays it", after[0] and num(after[1]) > before, f"before {before}, after {after[1]}")

    # ---- step 2: the microphone test with a real input
    page.click("#wzNext"); page.wait_for_timeout(400)
    two = page.evaluate("""() => [document.querySelector('[data-wz="1"]').classList.contains('active'), document.getElementById('wz2Title').textContent,
        document.getElementById('wzBack').classList.contains('hidden'), document.querySelectorAll('#wzDots .dot-pill.done').length, document.querySelectorAll('#wzDots .dot-pill.active').length,
        document.getElementById('wzMicSel').options.length, document.getElementById('wzMicSel').hidden, document.getElementById('obMicTest').textContent, document.getElementById('obMicSub').textContent]""")
    check("step 2: the microphone test — Back appears, the first step is marked done, the real inputs are listed, Test is offered", two[0] and two[1] == "Quick microphone test" and not two[2] and two[3] == 1 and two[4] == 1 and two[5] >= 2 and not two[6] and two[7] == "Test" and two[8] == "Press Test and say a few words.", f"{two}")
    page.click("#obMicTest"); page.wait_for_timeout(600)
    running = page.evaluate("() => [document.getElementById('obMicTest').textContent, document.getElementById('obMicEq').classList.contains('active'), talky.recorder.state]")
    page.screenshot(path="/tmp/render/wz-2.png")
    page.wait_for_function("() => !document.getElementById('obMicTest').textContent.includes('Stop')", timeout=15000)
    verdict = page.evaluate("() => [document.getElementById('obMicSub').textContent, document.getElementById('obMicSub').className, talky.recorder.state, document.getElementById('obMicEq').classList.contains('active')]")
    check("the test hears the fake microphone, says so, and releases it", running[0] == "Stop test" and running[1] and verdict[0] == "Your voice is received ✓" and verdict[1].endswith("ok") and verdict[2] == "idle" and not verdict[3], f"while: {running}, after: {verdict}")
    page.click("#wzBack"); page.wait_for_timeout(200)
    check("Back returns to the welcome, which writes again", page.evaluate("() => document.querySelector('[data-wz=\"0\"]').classList.contains('active') && document.getElementById('wzHelloSvg').classList.contains('is-playing')"))
    page.click("#wzNext"); page.click("#wzNext"); page.wait_for_timeout(300)
    three = page.evaluate("() => [document.querySelector('[data-wz=\"2\"]').classList.contains('active'), document.getElementById('wz3Title').textContent, document.getElementById('wzNext').textContent, document.querySelectorAll('#wzDots .dot-pill.done').length]")
    check("step 3: ready, the button says Open Talky", three[0] and three[1] == "You’re all set!" and three[2] == "Open Talky" and three[3] == 2, f"{three}")
    page.screenshot(path="/tmp/render/wz-3.png")
    page.click("#wzNext"); page.wait_for_timeout(300)
    closed = page.evaluate("() => !document.getElementById('wizardOverlay').classList.contains('open') && localStorage.getItem('talky.set.onboarded') === 'true'")
    check("Open Talky closes the wizard", closed)
    page.reload(); page.wait_for_function("() => window.talky", timeout=60000); page.wait_for_timeout(800)
    check("the wizard stays closed on the next visit", not page.evaluate("() => document.getElementById('wizardOverlay').classList.contains('open')"))
    page.click(".nav-item[data-view='settings']"); page.wait_for_timeout(200)
    check("the sidebar opens the Settings view of the app's shell", page.evaluate("() => document.getElementById('view-settings').classList.contains('active') && document.getElementById('navSettings').classList.contains('active') && document.getElementById('stageTitle').textContent.length > 3"))
    page.click("#openWizardFromSettings"); page.wait_for_timeout(300)
    again = page.evaluate("() => [document.getElementById('wizardOverlay').classList.contains('open'), document.getElementById('view-settings').classList.contains('active'), document.querySelector('[data-wz=\"0\"]').classList.contains('active'), document.getElementById('wizardOverlay').contains(document.activeElement)]")
    check("Settings runs the wizard again from the first step, with the focus inside", again == [True, True, True, True], f"{again}")
    page.keyboard.press("Escape"); page.wait_for_timeout(200)
    check("Escape closes it too", not page.evaluate("() => document.getElementById('wizardOverlay').classList.contains('open')"))
    page.click("#openWizardFromSettings"); page.wait_for_timeout(300)
    check("Settings runs it again as well", page.evaluate("() => document.getElementById('wizardOverlay').classList.contains('open')"))
    page.click("#wzSkip"); page.wait_for_timeout(300)
    check("Skip closes it and remembers", not page.evaluate("() => document.getElementById('wizardOverlay').classList.contains('open')") and page.evaluate("() => localStorage.getItem('talky.set.onboarded') === 'true'"))
    check("no page errors", not errs, str(errs)[:200])
    browser.close()
print(f"\n{sum(1 for r in results if r[1])}/{len(results)} passed")
sys.exit(0 if all(r[1] for r in results) else 1)
