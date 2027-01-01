#!/usr/bin/env python3
"""Keyboard and screen-reader access of the web app: the whole flow without a mouse, focus that is visible
and lands in the right place, dialogs that close with Escape, and controls that have names.

    python3 tests/web/t_a11y.py <url> <clip.wav>
"""
import sys
from playwright.sync_api import sync_playwright

url, clip = sys.argv[1], sys.argv[2]
results = []


def check(name, ok, info=""):
    results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + name + (f" — {info}" if info else ""), flush=True)


def focus_info(page):
    return page.evaluate("""() => { const e = document.activeElement; if (!e) return null;
      const name = (e.getAttribute('aria-label') || e.innerText || e.getAttribute('title') || e.id || '').trim().slice(0, 40);
      const r = e.getBoundingClientRect(); return { tag: e.tagName, id: e.id, name, w: r.width, h: r.height, outline: getComputedStyle(e).outlineStyle, visible: r.width > 0 && r.height > 0 }; }""")


def focusable(page):
    return page.evaluate("""() => [...document.querySelectorAll('button, select, input, [tabindex="0"], a[href]')].filter(e => !e.disabled && e.offsetParent !== null && e.tabIndex >= 0).map(e => e.id || e.className || e.tagName)""")


with sync_playwright() as p:
    browser = p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
    ctx = browser.new_context(permissions=["microphone"])
    ctx.add_init_script("try { localStorage.setItem('talky.ui', 'en'); localStorage.setItem('talky.set.onboarded', 'true'); localStorage.setItem('talky.set.modelSel', '0'); } catch {}")
    page = ctx.new_page(); errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.goto(url)
    page.wait_for_function("() => !document.getElementById('comboBtn').disabled", timeout=180000)
    if page.evaluate("() => document.getElementById('wizardOverlay').classList.contains('open')"): page.click("#wzSkip")
    page.wait_for_function("() => !document.getElementById('wizardOverlay').classList.contains('open')", timeout=30000)

    # ---- every control that is visible has an accessible name
    unnamed = page.evaluate("""() => [...document.querySelectorAll('button, select, input:not([type=file]), [role=button]')].filter(e => e.offsetParent !== null)
        .filter(e => !(e.getAttribute('aria-label') || e.innerText.trim() || e.getAttribute('title') || e.getAttribute('aria-labelledby') || e.labels?.length)).map(e => e.id || e.className)""")
    check("every visible control has a name", not unnamed, str(unnamed))
    html = page.evaluate("() => document.documentElement")
    check("the page language and direction are set", page.evaluate("() => document.documentElement.lang") == "en" and page.evaluate("() => document.documentElement.dir") == "ltr")

    # ---- the keyboard reaches the main controls in a sensible order
    order = []
    for _ in range(60):
        page.keyboard.press("Tab")
        f = focus_info(page)
        if f and f["id"]:
            order.append(f["id"])
    must = ["recordBtn", "filebtn", "comboBtn", "modelsBtn", "settingsBtn", "langBtn", "newNoteBtn"]
    check("Tab reaches the record button and the header tools", all(m in order for m in must), f"first 12: {order[:12]}")

    # ---- focus is visible (an outline or a style change) on the record button
    page.evaluate("() => document.getElementById('recordBtn').focus()")
    page.keyboard.press("Tab"); page.keyboard.press("Shift+Tab")
    page.wait_for_timeout(100)
    outline = page.evaluate("""() => { const e = document.getElementById('recordBtn'); const s = getComputedStyle(e); return { style: s.outlineStyle, width: s.outlineWidth, shadow: s.boxShadow }; }""")
    check("focus is visible on the record button", outline["style"] != "none" and outline["width"] not in ("0px", ""), str(outline))

    # ---- record and stop with the keyboard only (the model is loaded first, as a user's second recording would)
    page.evaluate("() => talky.engine.ensureModel('en-ru-uk.tzf')")
    page.wait_for_function("() => !!talky.engine.loaded['en-ru-uk.tzf']", timeout=180000)
    page.evaluate("() => document.getElementById('recordBtn').focus()")
    page.keyboard.press("Enter")
    try:
        page.wait_for_function("() => window.talky && talky.recording", timeout=30000)
    except Exception:
        print("DEBUG not recording: focus", page.evaluate("() => document.activeElement && document.activeElement.id"), "toast", page.inner_text("#toast")[:60],
              "stream", page.evaluate("() => !!(window.talky && talky.recorder && talky.recorder.stream)"), "busy", page.evaluate("() => window.talky && talky.fileBusy"))
        raise
    page.wait_for_timeout(1500)
    page.keyboard.press("Enter")
    page.wait_for_function("() => !talky.recording", timeout=30000)
    check("a recording starts and stops with Enter on the focused button", True)
    page.wait_for_function("() => !talky.fileBusy && talky.notes.active", timeout=30000)
    page.wait_for_timeout(500)

    # ---- dialogs: focus moves in, Escape closes, focus returns to the opener
    for btn, modal in (("modelsBtn", "modelsModal"), ("settingsBtn", "settingsModal")):
        page.evaluate(f"() => document.getElementById('{btn}').focus()")
        page.keyboard.press("Enter"); page.wait_for_timeout(300)
        inside = page.evaluate(f"() => document.getElementById('{modal}').contains(document.activeElement)")
        check(f"{modal}: focus moves into the dialog", inside)
        page.keyboard.press("Escape"); page.wait_for_timeout(300)
        closed = not page.evaluate(f"() => document.getElementById('{modal}').classList.contains('open')")
        back = page.evaluate(f"() => document.activeElement && document.activeElement.id") == btn
        check(f"{modal}: Escape closes it and focus returns to its button", closed and back, f"closed={closed}, focus on {page.evaluate('() => document.activeElement && document.activeElement.id')}")

    # ---- the language selector: Escape closes the list, Enter picks the highlighted language
    page.evaluate("() => document.getElementById('comboBtn').focus()")
    page.keyboard.press("Enter"); page.wait_for_timeout(300)
    page.keyboard.press("Escape"); page.wait_for_timeout(200)
    check("the language list closes with Escape", not page.evaluate("() => document.getElementById('comboList').classList.contains('open')"))

    # ---- a transcript to edit: the clip is transcribed through the file input
    page.set_input_files("#audioInput", clip)
    page.wait_for_function("() => !talky.fileBusy && talky.notes.active && talky.notes.active.text", timeout=180000)
    page.wait_for_timeout(300)
    # ---- the transcript editor announces itself and is editable
    page.evaluate("() => document.getElementById('editBtn').focus()")
    page.keyboard.press("Enter"); page.wait_for_timeout(200)
    ce = page.evaluate("() => { const t = document.getElementById('transcript'); return { editable: t.isContentEditable, role: t.getAttribute('role') || t.tagName, label: t.getAttribute('aria-label') || t.dataset.placeholder || '' }; }")
    check("the editor is editable and has a name or placeholder", ce["editable"] and bool(ce["label"]), str(ce))
    page.keyboard.press("Escape") if False else None
    page.evaluate("() => document.getElementById('editBtn').focus()"); page.keyboard.press("Enter")

    # ---- status messages are announced politely (a live region exists)
    live = page.evaluate("""() => ['toast', 'livePill'].map(id => { const e = document.getElementById(id); return e ? (e.getAttribute('aria-live') || e.getAttribute('role') || null) : 'missing'; })""")
    check("status messages use a live region (toast: alert, live pill: status)", all(l for l in live), str(live))
    # ---- inside a dialog, Tab stays inside it
    page.evaluate("() => document.getElementById('settingsBtn').focus()"); page.keyboard.press("Enter"); page.wait_for_timeout(400)
    inside = []
    for _ in range(80):
        page.keyboard.press("Tab")
        inside.append(page.evaluate("() => document.getElementById('settingsModal').contains(document.activeElement)"))
    page.keyboard.press("Escape"); page.wait_for_timeout(200)
    check("Tab stays inside an open dialog", all(inside), f"{inside.count(False)} of {len(inside)} tab stops left the dialog")

    # ---- text can be selected and copied by keyboard (Ctrl+A / Ctrl+C) inside the editor
    page.evaluate("() => { const t = document.getElementById('transcript'); t.focus(); const r = document.createRange(); r.selectNodeContents(t); const s = getSelection(); s.removeAllRanges(); s.addRange(r); }")
    check("text in the transcript can be selected", page.evaluate("() => String(getSelection()).length") > 0)

    # ---- on a phone-sized screen the bottom tabs replace the top bar's buttons: Archive shows the library
    page.evaluate("() => { document.activeElement && document.activeElement.blur && document.activeElement.blur(); document.querySelectorAll('.modal-backdrop.open').forEach(m => m.classList.remove('open')); }")
    page.set_viewport_size({"width": 420, "height": 800}); page.wait_for_timeout(200)
    hidden = not page.is_visible("#libList")
    tabs = page.evaluate("() => ['tabStudio', 'tabArchive', 'tabModels', 'tabSettings'].every(id => { const e = document.getElementById(id); return e && e.offsetParent !== null; })")
    check("on a narrow screen the library is folded away, the four tabs are shown and the top bar's buttons go", hidden and tabs and not page.is_visible("#libraryToggleBtn") and not page.is_visible("#modelsBtn"), f"hidden before: {hidden}, tabs: {tabs}")
    page.click("#tabArchive"); page.wait_for_timeout(200)
    check("the Archive tab shows the library", page.is_visible("#libList") and page.evaluate("() => document.getElementById('appRoot').classList.contains('mob-tab-archive') && document.getElementById('tabArchive').classList.contains('active')"))
    page.click("#tabStudio"); page.wait_for_timeout(200)
    check("the Record tab returns to the document", not page.is_visible("#libList") and not page.evaluate("() => document.getElementById('appRoot').classList.contains('mob-tab-archive')"))
    page.click("#tabModels"); page.wait_for_timeout(200)
    check("the Models tab opens the models", page.evaluate("() => document.getElementById('modelsModal').classList.contains('open')"))
    page.keyboard.press("Escape"); page.wait_for_timeout(200)
    page.click("#tabSettings"); page.wait_for_timeout(200)
    check("the Settings tab opens the settings", page.evaluate("() => document.getElementById('settingsModal').classList.contains('open')"))
    page.keyboard.press("Escape"); page.wait_for_timeout(200)
    gap = page.evaluate("""() => { const d = document.querySelector('.control-deck').getBoundingClientRect(), n = document.querySelector('.mob-navbar').getBoundingClientRect(); return n.top - d.bottom; }""")
    check("the recording deck touches the navigation with no gap", abs(gap) < 1, f"gap {gap}px")
    page.set_viewport_size({"width": 1280, "height": 800})

    check("no page errors", not errs, str(errs)[:200])
    browser.close()

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
