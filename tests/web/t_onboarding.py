#!/usr/bin/env python3
"""First-run onboarding of the web app: the four-step wizard — "Hello" (the interface language changes at
once, the theme), the model (an explicit installation) with the readiness line, the first recording,
done — and it does not come back.

    python3 tests/web/t_onboarding.py <url>
"""
import sys
from playwright.sync_api import sync_playwright

url = sys.argv[1]
results = []
def check(name, ok, info=""):
    results.append((name, bool(ok))); print(("PASS " if ok else "FAIL ") + name + (f" — {info}" if info else ""))


with sync_playwright() as p:
    browser = p.chromium.launch()
    ctx = browser.new_context(viewport={"width": 1100, "height": 760})
    page = ctx.new_page(); errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.goto(url)
    page.wait_for_selector("#obModal.open", timeout=60000)
    first = page.evaluate("() => [document.getElementById('obHello').textContent.trim(), document.getElementById('obPage1').classList.contains('active'), document.getElementById('obPage2').classList.contains('active'), document.getElementById('obStart').textContent, document.getElementById('obSkip').textContent]")
    check("first run: the wizard opens on page 1 with the English greeting, Next and Skip", first[0] == "Hello" and first[1] and not first[2] and first[3] == "Next" and first[4] == "Skip", f"{first}")
    check("no model is downloaded before the user asks", page.evaluate("() => talky.store.get('en-ru-uk.tzf').state") == "not_downloaded")
    page.screenshot(path="/tmp/render/ob-1.png")
    page.click("[data-ob-ui='en']"); page.wait_for_timeout(400)
    lang = page.evaluate("() => [document.documentElement.lang, document.documentElement.dir, document.querySelector('[data-ob-ui=\"en\"]').classList.contains('selected'), document.getElementById('obHelloSub').textContent]")
    check("English: the interface changes at once, the card is marked, the wizard stays on page 1", lang[0] == "en" and lang[1] == "ltr" and lang[2] and lang[3] == "Choose your language and appearance", f"{lang}")
    page.click("[data-ob-theme='dark']"); page.wait_for_timeout(200)
    dark = page.evaluate("() => [document.documentElement.dataset.theme, localStorage.getItem('talky.set.theme'), document.querySelector('.ob-panel').dataset.theme]")
    page.click("[data-ob-theme='light']"); page.wait_for_timeout(200)
    light = page.evaluate("() => document.documentElement.dataset.theme")
    check("the theme cards change the appearance at once", dark == ["dark", "\"dark\"", "dark"] and light == "light", f"dark: {dark}, then {light}")
    page.click("[data-ob-ui='ru']"); page.wait_for_timeout(400)
    page.click("#obStart"); page.wait_for_timeout(300)
    ru = page.evaluate("""() => [document.documentElement.lang, document.getElementById('obS2Title').textContent, document.getElementById('obModelSel').value, document.getElementById('obBack').textContent, document.getElementById('obSkip').classList.contains('hidden'), document.body.scrollWidth <= innerWidth, document.querySelector('.ob-panel').scrollWidth <= document.querySelector('.ob-panel').clientWidth + 1]""")
    check("Russian on page 2: every visible string is translated, the Russian-capable pack is preselected, Back instead of Skip, nothing overflows", ru[0] == "ru" and ru[1].startswith("Настройка голоса") and ru[2] == "en-ru-uk.tzf" and ru[3] == "Назад" and ru[4] and ru[5] and ru[6], f"{ru}")
    page.screenshot(path="/tmp/render/ob-2-ru.png")
    page.click("#obBack"); page.click("[data-ob-ui='fa']"); page.wait_for_timeout(400)
    page.click("#obStart"); page.wait_for_timeout(300)
    fa = page.evaluate("() => [document.documentElement.lang, document.documentElement.dir, document.getElementById('obModelSel').value, document.body.scrollWidth <= innerWidth, document.querySelector('.ob-panel').scrollWidth <= document.querySelector('.ob-panel').clientWidth + 1]")
    check("Persian: right-to-left, the Persian pack is preselected, nothing overflows", fa[0] == "fa" and fa[1] == "rtl" and fa[2] == "fa.tzf" and fa[3] and fa[4], f"{fa}")
    page.screenshot(path="/tmp/render/ob-3-fa.png")
    page.click("#obBack"); page.click("[data-ob-ui='en']"); page.wait_for_timeout(400)
    page.click("#obStart"); page.wait_for_timeout(300)
    check("page 2 without a model: the button offers the models, the readiness line says not ready", page.inner_text("#obStart") == "Open Models" and page.evaluate("() => document.getElementById('obStatus').classList.contains('warn')"))
    page.click("#obInstall")
    page.wait_for_function("() => talky.store.get('en-ru-uk.tzf').state === 'verified'", timeout=300000)
    page.wait_for_function("() => document.getElementById('obStatus').classList.contains('ready')", timeout=180000)
    status = page.inner_text("#obStatus"); btn = page.inner_text("#obInstall"); nxt = page.inner_text("#obStart")
    check("the explicit installation downloads, verifies and the readiness line says ready", status == "Talky is ready." and btn == "Installed ✓" and nxt == "Next", f"status={status!r}, button={btn!r}, next={nxt!r}")
    page.screenshot(path="/tmp/render/ob-4-ready.png")
    page.click("#obStart"); page.wait_for_timeout(300)
    p3 = page.evaluate("() => [document.getElementById('obPage3').classList.contains('active'), document.getElementById('obTry').textContent, document.querySelectorAll('#obDots .dot-pill.active').length]")
    check("page 3: the first recording is offered, three steps are marked", p3[0] and p3[1] == "Try" and p3[2] == 3, f"{p3}")
    page.screenshot(path="/tmp/render/ob-5-try.png")
    page.click("#obStart"); page.wait_for_timeout(300)
    p4 = page.evaluate("() => [document.getElementById('obPage4').classList.contains('active'), document.getElementById('obStart').textContent]")
    check("page 4: done, the button says Start", p4[0] and p4[1] == "Start", f"{p4}")
    page.click("#obStart"); page.wait_for_timeout(300)
    closed = page.evaluate("() => !document.getElementById('obModal').classList.contains('open') && localStorage.getItem('talky.set.onboarded') === 'true'")
    check("Start closes the wizard and it does not come back", closed)
    page.reload(); page.wait_for_function("() => window.talky", timeout=60000); page.wait_for_timeout(800)
    again = page.evaluate("() => document.getElementById('obModal').classList.contains('open')")
    check("the wizard stays closed on the next visit", not again)
    check("no page errors", not errs, str(errs)[:200])
    browser.close()
print(f"\n{sum(1 for r in results if r[1])}/{len(results)} passed")
sys.exit(0 if all(r[1] for r in results) else 1)
