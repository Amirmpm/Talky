#!/usr/bin/env python3
"""Reproductions of the nine audit findings (and the fixes), against a running app.

    python3 tests/web/t_audit.py <url> <clip.wav>

 1 contentEditable value of the transcript editor is one the browser honours
 2 deleting the active note loads the next note's text into the editor
 3 undoing a note deletion restores its audio
 4 a worker error during a file transcription does not leave the app busy
 5 a failed audio store write is not reported as stored audio
 6 Enter and arrow keys move through the library search results
 7 the language search covers every language of a pack, not the first six
 8 a file chosen while the engine is still starting is not silently dropped
 9 the empty state and the archive items work from the keyboard
"""
import sys, time
from playwright.sync_api import sync_playwright

url, clip = sys.argv[1], sys.argv[2]
results = []
def check(name, ok, info=""):
    results.append((name, bool(ok))); print(("PASS " if ok else "FAIL ") + name + (f" — {info}" if info else ""))


def boot(page, u=url):
    page.goto(u)
    page.wait_for_function("() => !document.getElementById('comboBtn').disabled", timeout=180000)
    if page.evaluate("() => document.getElementById('wizardOverlay').classList.contains('open')"): page.click("#wzSkip")


def dismiss(page):
    page.evaluate("() => document.getElementById('toast').classList.remove('show')")


with sync_playwright() as p:
    browser = p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
    ctx = browser.new_context(permissions=["microphone"])
    ctx.add_init_script("try { localStorage.setItem('talky.ui', 'en'); localStorage.setItem('talky.set.onboarded', 'true'); localStorage.setItem('talky.set.modelSel', '0'); } catch {}")
    page = ctx.new_page(); errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    boot(page)
    page.evaluate("() => talky.engine.ensureModel('en-ru-uk.tzf')")
    page.wait_for_function("() => !!talky.engine.loaded['en-ru-uk.tzf']", timeout=180000)

    # ---- 1: the editor's contentEditable value
    page.set_input_files("#audioInput", clip); page.wait_for_function("() => !talky.fileBusy", timeout=180000)
    page.click(".nav-item[data-view='studio']"); page.wait_for_timeout(120); page.click("#editBtn")
    ce = page.evaluate("() => [document.getElementById('transcript').contentEditable, document.getElementById('transcript').isContentEditable]")
    check("1 editor uses a contentEditable value the browser honours", ce[1] is True and ce[0] in ("true", "plaintext-only"), f"contentEditable={ce[0]!r}, editable={ce[1]}")
    page.click(".nav-item[data-view='studio']"); page.wait_for_timeout(120); page.click("#editBtn")

    # ---- 2: deleting the active note shows the next note
    page.evaluate("() => { talky.notes.active.title = 'first'; talky.notes.save(); }")
    first = page.evaluate("() => talky.notes.activeId")
    page.click(".nav-item[data-view='archive']"); page.wait_for_timeout(150); page.click("#newNoteBtn"); page.wait_for_timeout(150)
    page.set_input_files("#audioInput", clip); page.wait_for_function("() => !talky.fileBusy", timeout=180000)
    page.evaluate("() => { talky.notes.active.title = 'second'; talky.notes.save(); }")
    second = page.evaluate("() => talky.notes.activeId")
    page.click(".nav-item[data-view='archive']"); page.wait_for_timeout(150); page.click(f".lib-item[data-id='{first}']"); page.wait_for_timeout(300)
    page.click(".nav-item[data-view='archive']"); page.wait_for_timeout(150); page.click(f"[data-del='{first}']"); page.wait_for_timeout(400)
    active = page.evaluate("() => talky.notes.activeId")
    shown = page.inner_text("#transcript")
    check("2 deleting the active note loads the next note into the editor", active == second and "fellow Americans" in shown, f"active={active == second}, text shown={'fellow Americans' in shown!r}")
    dismiss(page)

    # ---- 3: undo of a deletion keeps the audio
    page.evaluate("() => talky.recorder")  # (recorder exists)
    page.click(".nav-item[data-view='studio']"); page.wait_for_timeout(120); page.click("#recordBtn"); page.wait_for_timeout(2500); page.click(".nav-item[data-view='studio']"); page.wait_for_timeout(120); page.click("#recordBtn")
    page.wait_for_function("() => !talky.recording", timeout=30000)
    page.wait_for_function("() => talky.notes.active && talky.notes.active.hasAudio", timeout=30000)
    note = page.evaluate("() => talky.notes.activeId")
    page.click(".nav-item[data-view='archive']"); page.wait_for_timeout(150); page.click(f"[data-del='{note}']"); page.wait_for_timeout(300)
    page.click("#toastUndo"); page.wait_for_timeout(500)
    blob = page.evaluate("async id => { const b = await talky.audioStore.get(id + ':0'); return b ? b.size : 0; }", note)
    restored = page.evaluate("id => talky.notes.list.some(n => n.id === id)", note)
    check("3 undoing a note deletion restores its audio", restored and blob > 0, f"note restored={restored}, audio bytes={blob}")

    # ---- 4: a worker error during a file transcription releases the busy state
    page.evaluate("() => { talky.engine.transcribe = () => talky.engine._onWorker({ type: 'error', text: 'simulated worker failure' }); }")
    page.set_input_files("#audioInput", clip)
    page.wait_for_function("() => document.getElementById('toast').classList.contains('show')", timeout=30000)
    page.wait_for_timeout(300)
    busy = page.evaluate("() => talky.fileBusy")
    btn = page.evaluate("() => document.getElementById('recordBtn').disabled")
    check("4 a worker error during file transcription does not leave the app busy", busy is False and btn is False, f"fileBusy={busy}, record disabled={btn}")
    dismiss(page)
    boot(page)  # a fresh page for the remaining checks (the stuck state above is the finding itself)

    # ---- 6: keyboard in the library search (arrows + Enter)
    page.click(".nav-item[data-view='archive']"); page.wait_for_timeout(150)
    page.evaluate("() => document.getElementById('libSearch').focus()")
    n_items = page.evaluate("() => document.querySelectorAll('.lib-item').length")
    page.keyboard.press("ArrowDown"); page.wait_for_timeout(100)
    f1 = page.evaluate("() => document.activeElement && document.activeElement.classList.contains('lib-item')")
    target = page.evaluate("() => document.activeElement && document.activeElement.dataset.id")
    page.keyboard.press("Enter"); page.wait_for_timeout(400)
    now = page.evaluate("() => talky.notes.activeId")
    check("6 arrow keys and Enter move through the library search results", f1 and target and now == target, f"items={n_items}, focused item={f1}, opened={target == now}")

    # ---- 7: the language search covers all languages of a pack (Afrikaans is the 7th of its pack)
    page.click("#comboBtn"); page.fill("#langSearch", "Tunisia"); page.wait_for_timeout(200)  # ar-TN, 8th of the 12 Arabic variants
    hits = page.evaluate("() => [...document.querySelectorAll('#comboList .combo-item')].filter(x => x.dataset.v !== 'auto').map(x => x.dataset.v)")
    check("7 language search finds a language beyond the first six of a pack", "5" in hits, f"hits={hits}")
    # ---- 6b: Enter in the language search picks the highlighted result
    page.fill("#langSearch", "Persian"); page.wait_for_timeout(200)
    page.keyboard.press("ArrowDown"); page.keyboard.press("Enter"); page.wait_for_timeout(200)
    sel = page.evaluate("() => JSON.parse(localStorage.getItem('talky.set.modelSel'))")
    check("6b Enter in the language search selects the highlighted pack", sel == "3", f"modelSel={sel}")
    page.keyboard.press("Escape")

    # ---- 9: keyboard on the empty state
    page.click(".nav-item[data-view='archive']"); page.wait_for_timeout(150); page.click("#newNoteBtn"); page.wait_for_timeout(300)
    empty_focusable = page.evaluate("() => { const e = document.getElementById('emptyState'); return !e.classList.contains('hidden') && e.tabIndex >= 0; }")
    if empty_focusable:
        page.evaluate("() => document.getElementById('emptyState').focus()")
        page.wait_for_timeout(200)  # the focus must have settled before the key
        try:
            with page.expect_file_chooser(timeout=3000) as fc:
                page.keyboard.press("Enter")
            opened = True
        except Exception:
            opened = False
    else:
        opened = False
    check("9 the empty state opens the file chooser with the keyboard", empty_focusable and opened, f"focusable={empty_focusable}, chooser opened={opened}")

    # ---- 5: a failed audio write is not reported as stored audio
    ctx2 = browser.new_context(permissions=["microphone"])
    ctx2.add_init_script("try { localStorage.setItem('talky.ui', 'en'); localStorage.setItem('talky.set.onboarded', 'true'); localStorage.setItem('talky.set.modelSel', '0'); } catch {}")
    ctx2.add_init_script("Object.defineProperty(window, 'indexedDB', { value: { open() { throw new Error('blocked'); } } });")
    page2 = ctx2.new_page()
    boot(page2)
    page2.evaluate("() => talky.engine.ensureModel('en-ru-uk.tzf')")
    page2.wait_for_function("() => !!talky.engine.loaded['en-ru-uk.tzf']", timeout=180000)
    page2.click("#recordBtn"); page2.wait_for_timeout(2500); page2.click("#recordBtn")
    page2.wait_for_function("() => !talky.recording", timeout=30000); page2.wait_for_timeout(800)
    stored = page2.evaluate("() => talky.notes.active ? !!talky.notes.active.hasAudio : null")
    warned = page2.evaluate("() => document.getElementById('toast').classList.contains('show') && document.getElementById('toast').className.includes('err')")
    check("5 a failed audio store write is not reported as stored audio", stored is False and warned, f"hasAudio={stored}, warning shown={warned}")
    ctx2.close()

    # ---- 8: a file chosen while the engine is still starting
    ctx3 = browser.new_context()
    ctx3.add_init_script("try { localStorage.setItem('talky.ui', 'en'); localStorage.setItem('talky.set.onboarded', 'true'); } catch {}")
    page3 = ctx3.new_page()
    page3.route("**/wasm/**", lambda route: route.abort())  # the engine cannot start
    page3.goto(url); page3.wait_for_selector("#audioInput", state="attached"); page3.wait_for_timeout(1500)
    page3.set_input_files("#audioInput", clip); page3.wait_for_timeout(1500)
    note3 = page3.evaluate("() => document.getElementById('toast').classList.contains('show') ? document.getElementById('toastText').textContent : ''")
    check("8 a file chosen before the engine is ready is not silently dropped", bool(note3), f"toast={note3!r}")
    ctx3.close()
    check("no page errors in the main session", not errs, str(errs)[:200])
    browser.close()

print(f"\n{sum(1 for r in results if r[1])}/{len(results)} passed")
sys.exit(0 if all(r[1] for r in results) else 1)
