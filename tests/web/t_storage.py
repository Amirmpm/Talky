#!/usr/bin/env python3
"""Storage and data reliability (section 13 of the overhaul): damaged note data is kept, not overwritten;
notes can be exported to a file and restored from it; the text of a recording is saved while it runs.

    python3 tests/web/t_storage.py <url> <clip.wav>
"""
import json, sys, time
from playwright.sync_api import sync_playwright

url, clip = sys.argv[1], sys.argv[2]
results = []
def check(name, ok, info=""):
    results.append((name, bool(ok))); print(("PASS " if ok else "FAIL ") + name + (f" — {info}" if info else ""))


with sync_playwright() as p:
    browser = p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
    # ---- damaged notes: kept under another key, never silently replaced
    ctx = browser.new_context()
    ctx.add_init_script("try { localStorage.setItem('talky.ui', 'en'); localStorage.setItem('talky.set.onboarded', 'true'); localStorage.setItem('talky.notes.v3', '{\"broken\": '); } catch {}")
    page = ctx.new_page()
    page.goto(url); page.wait_for_function("() => window.talky", timeout=60000); page.wait_for_timeout(1500)
    kept = page.evaluate("() => Object.keys(localStorage).filter(k => k.startsWith('talky.notes.v3.damaged.')).length")
    raw = page.evaluate("() => Object.keys(localStorage).filter(k => k.startsWith('talky.notes.v3.damaged.')).map(k => localStorage.getItem(k))")
    told = page.evaluate("() => document.getElementById('toastText').textContent")
    # the warning follows the engine's ready message; on a machine with two cores the engine's "single thread"
    # notice comes right after it and is what the line shows then, so the app's own flag is what is checked
    recovered = page.evaluate("() => talky.notes.recovered")
    check("damaged notes are kept under another key and reported", kept == 1 and raw == ['{"broken": '] and recovered is True and ("could not be read" in told or "single thread" in told), f"kept={kept}, raw={raw}, recovered={recovered}, toast={told!r}")
    ctx.close()

    # ---- export and restore
    ctx = browser.new_context()
    ctx.add_init_script("try { localStorage.setItem('talky.ui', 'en'); localStorage.setItem('talky.set.onboarded', 'true'); localStorage.setItem('talky.set.modelSel', '0'); } catch {}")
    page = ctx.new_page()
    page.goto(url); page.wait_for_function("() => !document.getElementById('comboBtn').disabled", timeout=180000)
    page.evaluate("() => talky.engine.ensureModel('en-ru-uk.tzf')"); page.wait_for_function("() => !!talky.engine.loaded['en-ru-uk.tzf']", timeout=180000)
    page.set_input_files("#audioInput", clip); page.wait_for_function("() => !talky.fileBusy", timeout=180000)
    page.evaluate("() => { talky.notes.active.title = 'backup me'; talky.notes.save(); }"); page.wait_for_timeout(1200)
    with page.expect_download() as dl:
        page.click(".nav-item[data-view='settings']")
        page.evaluate("() => document.getElementById('exportNotesBtn').click()")
    path = dl.value.path()
    data = json.load(open(path, encoding="utf-8"))
    ok_export = data.get("app") == "talky" and any(n.get("title") == "backup me" and "fellow Americans" in (n.get("text") or "") for n in data["notes"])
    check("notes export to a JSON file with text and title", ok_export, f"file={dl.value.suggested_filename}, notes={len(data.get('notes', []))}")
    # restore into an empty profile: the note comes back with its text
    ctx2 = browser.new_context()
    ctx2.add_init_script("try { localStorage.setItem('talky.ui', 'en'); localStorage.setItem('talky.set.onboarded', 'true'); } catch {}")
    page2 = ctx2.new_page()
    page2.goto(url); page2.wait_for_function("() => window.talky", timeout=60000)
    page2.click(".nav-item[data-view='settings']")
    page2.set_input_files("#notesInput", path); page2.wait_for_timeout(600)
    back = page2.evaluate("() => talky.notes.list.some(n => n.title === 'backup me' && n.text.includes('fellow Americans'))")
    twice = page2.evaluate("() => talky.notes.list.length")
    page2.set_input_files("#notesInput", path); page2.wait_for_timeout(600)
    check("notes restore from the file (and a second restore adds nothing twice)", back and page2.evaluate("() => talky.notes.list.length") == twice, f"restored={back}, notes={twice}")
    page2.set_input_files("#notesInput", {"name": "bad.json", "mimeType": "application/json", "buffer": b"not json"})
    page2.wait_for_timeout(400)
    bad = page2.evaluate("() => document.getElementById('toastText').textContent")
    check("an invalid backup file is rejected with a message", "valid backup" in bad, f"toast={bad!r}")
    ctx.close(); ctx2.close()

    # ---- the text of a running recording is saved while it runs
    ctx = browser.new_context(permissions=["microphone"])
    ctx.add_init_script("try { localStorage.setItem('talky.ui', 'en'); localStorage.setItem('talky.set.onboarded', 'true'); localStorage.setItem('talky.set.modelSel', '0'); } catch {}")
    page = ctx.new_page()
    page.goto(url); page.wait_for_function("() => !document.getElementById('comboBtn').disabled", timeout=180000)
    page.evaluate("() => talky.engine.ensureModel('en-ru-uk.tzf')"); page.wait_for_function("() => !!talky.engine.loaded['en-ru-uk.tzf']", timeout=180000)
    page.evaluate("() => { talky.notes.active.title = 'live'; talky.notes.save(); }")
    page.click("#recordBtn"); page.wait_for_timeout(4000)
    saved_during = page.evaluate("() => { const raw = localStorage.getItem('talky.notes.v3'); const n = JSON.parse(raw).find(n => n.title === 'live'); return n && n.paras && n.paras.length; }")
    page.click("#recordBtn"); page.wait_for_function("() => !talky.recording", timeout=30000)
    check("a running recording is written to storage while it runs", bool(saved_during), f"paragraphs stored during recording: {saved_during}")
    ctx.close(); browser.close()

print(f"\n{sum(1 for r in results if r[1])}/{len(results)} passed")
sys.exit(0 if all(r[1] for r in results) else 1)
