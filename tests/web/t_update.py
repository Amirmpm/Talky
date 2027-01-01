#!/usr/bin/env python3
"""A newer version of the site: the page notices it (version.json, never cached, against its own build
stamp), shows the update bar, and one click makes the service worker fetch the cached files afresh and
reloads the page — while the downloaded models' storage and the notes stay as they were.

    python3 tests/web/t_update.py [port]
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # the repository
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8791  # another copy of this test running on the same machine: give it its own port
results = []


def check(name, ok, info=""):
    results.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (f" — {info}" if info else ""))


# a copy of the site that the test changes underneath the page, as a deploy would (the browser app under
# app/, the shared icons under assets/, the test server)
work = tempfile.mkdtemp(prefix="talky-upd-")
site = os.path.join(work, "site")
os.makedirs(os.path.join(site, "app", "models"))
for name in ["app/index.html", "app/version.json", "app/sw.js", "app/manifest.webmanifest", "app/css", "app/js", "app/wasm", "app/fonts", "app/assets",
             "serve.py", "_headers", "assets"]:
    src = os.path.join(ROOT, name)
    if os.path.isdir(src):
        shutil.copytree(src, os.path.join(site, name))
    elif os.path.exists(src):
        os.makedirs(os.path.dirname(os.path.join(site, name)), exist_ok=True)
        shutil.copy2(src, os.path.join(site, name))
SHELL_CACHE = re.search(r'const VER = "([^"]+)"', open(os.path.join(site, "app", "sw.js"), encoding="utf-8").read()).group(1)
server = subprocess.Popen([sys.executable, os.path.join(site, "serve.py"), str(PORT)], cwd=site, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1.5)

cached_app_has_marker = """async () => {
  const c = await caches.open(%r), r = await c.match("/app/js/app.js");
  return r ? (await r.text()).includes("__newBuild") : null;
}""" % SHELL_CACHE

try:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1100, "height": 760})
        ctx.add_init_script("try { localStorage.setItem('talky.ui', 'en'); localStorage.setItem('talky.set.onboarded', 'true'); } catch {}")
        page = ctx.new_page()
        errs = []
        page.on("pageerror", lambda e: errs.append(str(e)))
        page.goto(f"http://127.0.0.1:{PORT}/app/")
        page.wait_for_function("() => window.talky", timeout=60000)
        page.wait_for_function("() => navigator.serviceWorker.ready.then(() => !!navigator.serviceWorker.controller)", timeout=30000)
        build = page.evaluate("() => talky.currentBuild()")
        check("the page has a build stamp", bool(build), str(build))
        check("version.json names the running build", json.load(open(os.path.join(site, "app", "version.json")))["build"] == build)
        # what must survive the update: a model in the models' cache, the models' list the app keeps in
        # localStorage (read again after the reload), and a note of our own
        page.evaluate("""async () => {
          const c = await caches.open("talky-models-v3");
          await c.put("/app/models/__marker.tzf", new Response("model bytes"));
          localStorage.setItem("talky.test.marker", "__kept__");
        }""")
        page.wait_for_timeout(3000)  # the engine's auxiliary files are registered by then
        # what must survive: which models are stored, with their size and checksum (timestamps and states may change)
        models_stored = page.evaluate("() => Object.entries(JSON.parse(localStorage.getItem('talky.models.meta.v3') || '{}')).map(([n, m]) => [n, m.bytes, m.sha256]).sort()")
        check("models are registered before the update (the engine's auxiliary files)", len(models_stored) >= 2, str([m[0] for m in models_stored]))
        check("no update is offered while the builds are equal", page.evaluate("() => talky.checkWebUpdate()") is False and not page.evaluate("() => document.getElementById('updBar').classList.contains('show')"))

        # the deploy: a new stamp in version.json and in the page, and a change in a script
        new = build + "-next"
        vj = os.path.join(site, "app", "version.json")
        d = json.load(open(vj, encoding="utf-8"))
        d["build"] = new
        json.dump(d, open(vj, "w", encoding="utf-8"))
        ix = os.path.join(site, "app", "index.html")
        s = open(ix, encoding="utf-8").read()
        assert f'name="talky-build" content="{build}"' in s
        open(ix, "w", encoding="utf-8").write(s.replace(f'name="talky-build" content="{build}"', f'name="talky-build" content="{new}"'))
        with open(os.path.join(site, "app", "js", "app.js"), "a", encoding="utf-8") as f:
            f.write("\nwindow.__newBuild = true;\n")
        check("the page notices the newer build", page.evaluate("() => talky.checkWebUpdate()") is True)
        page.wait_for_function("() => document.getElementById('updBar').classList.contains('show')", timeout=5000)
        bar = page.inner_text("#updText") + " / " + page.inner_text("#updBtn")
        check("the update bar says that a version is ready and offers the update", bar == "A new version of Talky is ready / Update", bar)
        page.screenshot(path="/tmp/render/upd-bar.png")
        before = page.evaluate(cached_app_has_marker)
        page.click("#updBtn")
        page.wait_for_function("() => window.__newBuild === true", timeout=30000)
        page.wait_for_function("() => window.talky", timeout=60000)
        after = page.evaluate(cached_app_has_marker)
        check("one click refreshes the cached files and reloads into the new build", page.evaluate("() => talky.currentBuild()") == new and before is False and after is True, f"new script in the cache before: {before}, after: {after}")
        page.wait_for_timeout(500)
        check("the update bar is gone on the new build", not page.evaluate("() => document.getElementById('updBar').classList.contains('show')"))
        # the engine registers its auxiliary files again after the reload: give it the same moment as before
        try:
            page.wait_for_function("n => Object.keys(JSON.parse(localStorage.getItem('talky.models.meta.v3') || '{}')).length >= n", arg=len(models_stored), timeout=20000)
        except Exception:
            pass
        kept = page.evaluate("""async () => {
          const c = await caches.open("talky-models-v3"), r = await c.match("/app/models/__marker.tzf");
          const stored = Object.entries(JSON.parse(localStorage.getItem('talky.models.meta.v3') || '{}')).map(([n, m]) => [n, m.bytes, m.sha256]).sort();
          return [r ? await r.text() : null, stored, localStorage.getItem("talky.test.marker")];
        }""")
        # (the engine may register more files after the reload: every model stored before must still be there, unchanged)
        check("the downloaded models' storage and the notes survive the update", kept[0] == "model bytes" and all(m in kept[1] for m in models_stored) and kept[2] == "__kept__", f"model: {kept[0]!r}, note: {kept[2]!r}, models before: {[m[0] for m in models_stored]}, after: {[m[0] for m in kept[1]]}")
        check("no page errors", not errs, str(errs)[:200])
        browser.close()
finally:
    server.terminate()
    shutil.rmtree(work, ignore_errors=True)

print(f"\n{sum(1 for r in results if r[1])}/{len(results)} passed")
sys.exit(0 if all(r[1] for r in results) else 1)
