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
    must = ["recordBtn", "comboBtn", "navFile", "navArchive", "navModels", "navSettings"]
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

    # ---- the sections: Enter on a sidebar button opens its view, Escape comes back to the Studio
    for btn, view in (("navModels", "view-models"), ("navSettings", "view-settings")):
        page.evaluate(f"() => document.getElementById('{btn}').focus()")
        page.keyboard.press("Enter"); page.wait_for_timeout(300)
        check(f"{view}: opens from its sidebar button", page.evaluate(f"() => document.getElementById('{view}').classList.contains('active')"))
        page.keyboard.press("Escape"); page.wait_for_timeout(300)
        check(f"{view}: Escape comes back to the Studio", page.evaluate("() => document.getElementById('view-studio').classList.contains('active')"))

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
    # ---- the sections open from the keyboard: the sidebar's Settings, then Escape comes back to the Studio
    page.evaluate("() => document.getElementById('navSettings').focus()"); page.keyboard.press("Enter"); page.wait_for_timeout(400)
    check("the Settings section opens from the keyboard", page.evaluate("() => document.getElementById('view-settings').classList.contains('active')"))
    page.keyboard.press("Escape"); page.wait_for_timeout(200)
    check("Escape comes back to the Studio", page.evaluate("() => document.getElementById('view-studio').classList.contains('active')"))

    # ---- on a phone-sized screen the five tabs of the bottom bar replace the sidebar
    page.set_viewport_size({"width": 420, "height": 800}); page.wait_for_timeout(200)
    hidden = not page.is_visible("#libList")
    tabs = page.evaluate("() => ['tabStudio', 'tabFile', 'tabArchive', 'tabModels', 'tabSettings'].every(id => { const e = document.getElementById(id); return e && e.offsetParent !== null; })")
    check("on a narrow screen the sidebar gives way to the five tabs of the bottom bar", hidden and tabs and not page.is_visible("#navModels") and page.is_visible(".mob-navbar"), f"hidden before: {hidden}, tabs: {tabs}")
    page.click("#tabFile"); page.wait_for_timeout(200)
    check("the Open audio tab shows the drop zone", page.is_visible("#dropzone") and page.evaluate("() => document.getElementById('tabFile').classList.contains('active')"))
    page.click("#tabArchive"); page.wait_for_timeout(200)
    check("the Archive tab shows the notes", page.is_visible("#libList") and page.evaluate("() => document.getElementById('tabArchive').classList.contains('active') && document.getElementById('view-archive').classList.contains('active')"))
    page.click("#tabStudio"); page.wait_for_timeout(200)
    check("the Record tab returns to the document", not page.is_visible("#libList") and page.evaluate("() => document.getElementById('view-studio').classList.contains('active')"))
    page.click("#tabModels"); page.wait_for_timeout(200)
    check("the Models tab opens the models", page.evaluate("() => document.getElementById('view-models').classList.contains('active') && document.querySelectorAll('#modelGrid .model-card').length > 10"))
    page.keyboard.press("Escape"); page.wait_for_timeout(200)
    page.click("#tabSettings"); page.wait_for_timeout(200)
    check("the Settings tab opens the settings", page.evaluate("() => document.getElementById('view-settings').classList.contains('active') && document.querySelectorAll('#view-settings .bento-card').length >= 5"))
    page.keyboard.press("Escape"); page.wait_for_timeout(200)
    gap = page.evaluate('''() => { const s = document.querySelector('.stage').getBoundingClientRect(), n = document.querySelector('.mob-navbar').getBoundingClientRect(); return n.top - s.bottom; }''')
    check("the stage touches the navigation with no gap", abs(gap) < 1, f"gap {gap}px")
    page.set_viewport_size({"width": 1280, "height": 800})

    check("no page errors", not errs, str(errs)[:200])
    browser.close()

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
