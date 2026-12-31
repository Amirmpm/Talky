#!/usr/bin/env python3
"""First-run onboarding of the web app: "Hello", the interface language (the whole interface changes at
once), the essentials, an explicit model installation, and the readiness line.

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
    check("first run: the wizard opens with the English greeting", page.inner_text("#obHello").strip() == "Hello" and page.evaluate("() => document.getElementById('obPage2').classList.contains('hidden')"))
    page.screenshot(path="/tmp/render/ob-1.png")
    page.click("[data-ob-ui='en']"); page.wait_for_timeout(500)
    lang = page.evaluate("() => [document.documentElement.lang, document.documentElement.dir, document.getElementById('obStart').textContent, document.getElementById('obPage2').classList.contains('hidden')]")
    check("English: the interface changes at once and the wizard goes on", lang[0] == "en" and lang[1] == "ltr" and lang[2] == "Start" and lang[3] is False, f"{lang}")
    page.screenshot(path="/tmp/render/ob-2-en.png")
    page.click("#obBack"); page.wait_for_timeout(200); page.click("[data-ob-ui='ru']"); page.wait_for_timeout(500)
    ru = page.evaluate("""() => [document.documentElement.lang, document.getElementById('obStart').textContent, document.querySelector('[data-i18n="obStepKeys"]').textContent.slice(0, 20), document.getElementById('obModelSel').value]""")
    check("Russian: every visible string is translated, the Russian-capable pack is preselected", ru[0] == "ru" and ru[1] == "Начать" and ru[2].startswith("Горячие клавиши") and ru[3] == "en-ru-uk.tzf", f"{ru}")
    page.screenshot(path="/tmp/render/ob-3-ru.png")
    page.click("#obBack"); page.wait_for_timeout(200); page.click("[data-ob-ui='fa']"); page.wait_for_timeout(500)
    fa = page.evaluate("() => [document.documentElement.lang, document.documentElement.dir, document.getElementById('obModelSel').value, document.body.scrollWidth <= innerWidth]")
    check("Persian: right-to-left, the Persian pack is preselected, nothing overflows", fa[0] == "fa" and fa[1] == "rtl" and fa[2] == "fa.tzf" and fa[3], f"{fa}")
    page.screenshot(path="/tmp/render/ob-4-fa.png")
    page.click("#obBack"); page.wait_for_timeout(200); page.click("[data-ob-ui='en']"); page.wait_for_timeout(400)
    before = page.evaluate("() => talky.store.get('en-ru-uk.tzf').state")
    check("no model is downloaded before the user asks", before == "not_downloaded", f"state before: {before}")
    page.click("#obInstall")
    page.wait_for_function("() => talky.store.get('en-ru-uk.tzf').state === 'verified'", timeout=300000)
    page.wait_for_function("() => document.getElementById('obStatus').classList.contains('ready')", timeout=180000)
    status = page.inner_text("#obStatus"); btn = page.inner_text("#obInstall")
    check("the explicit installation downloads, verifies and the readiness line says ready", status == "Talky is ready." and btn == "Installed ✓", f"status={status!r}, button={btn!r}")
    page.screenshot(path="/tmp/render/ob-5-ready.png")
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
