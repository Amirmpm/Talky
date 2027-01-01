#!/usr/bin/env python3
"""Offline-first check of the deployed app (issue #11): startup cost, model persistence across reload and
browser restart, and working offline once the models are in the store.

    python3 tests/web/t_offline_reload.py https://talky.kanar.ir/ /path/to/fa-clip.wav

Phases (one persistent browser profile, so a restart keeps what the first visit stored):
  1. first visit: navigation/paint timings, time until the engine is ready, bytes by kind (app shell,
     auxiliary files, model), then the Persian pack is downloaded through the store;
  2. reload: the same timings; no model or auxiliary file may be requested again;
  3. restart: the browser is closed and reopened on the same profile; same assertion;
  4. offline: the network is cut, the page reopened, the Persian clip transcribed from the store.
Model requests are recognised by their file names (.tzf/.bin/.onnx/.tpar, gzipped or not).
"""
import json, re, sys, tempfile, time
from playwright.sync_api import sync_playwright

url = sys.argv[1]; clip = sys.argv[2]
MODEL_RE = re.compile(r"\.(tzf|bin|onnx|tpar)(\.gz)?(\?|$)")
ARGS = ["--use-fake-ui-for-media-stream"]


class Net:
    """What the page fetched: its own requests (Playwright) and the resource timing entries (name, body size,
    duration). Model requests are recognised by their file names."""
    def __init__(self, page):
        self.requests = []; self.page = page
        page.on("request", lambda r: self.requests.append(r.url))

    def summary(self):
        rows = self.page.evaluate("""() => performance.getEntriesByType('resource').map(e => ({ name: e.name.split('?')[0].split('/').pop(), url: e.name,
            bytes: e.encodedBodySize, ms: Math.round(e.duration) }))""")
        app = models = 0; names = []; timings = []
        for r in rows:
            if MODEL_RE.search(r["url"]):
                models += r["bytes"]; names.append(r["name"]); timings.append(f"{r['name']} {r['bytes'] / 1e6:.1f} MB in {r['ms']} ms")
            else:
                app += r["bytes"]
        for u in self.requests:
            n = u.split("?")[0].rsplit("/", 1)[-1]
            if MODEL_RE.search(u) and n not in names: names.append(n)
        return {"requests": len(self.requests), "app_bytes": app, "model_bytes": models, "model_requests": sorted(names), "model_timings": timings}


def open_app(ctx, label):
    page = ctx.new_page()
    net = Net(page)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    t0 = time.time()
    page.goto(url, wait_until="domcontentloaded", timeout=60000)
    nav = page.evaluate("""() => { const n = performance.getEntriesByType('navigation')[0];
      const p = Object.fromEntries(performance.getEntriesByType('paint').map(e => [e.name, Math.round(e.startTime)]));
      return { ttfb_ms: Math.round(n.responseStart), dcl_ms: Math.round(n.domContentLoadedEventStart), load_ms: Math.round(n.loadEventStart),
               fcp_ms: p['first-contentful-paint'] }; }""")
    page.wait_for_function("() => !document.getElementById('comboBtn').disabled", timeout=180000)
    ready_s = time.time() - t0
    if page.evaluate("() => document.getElementById('wizardOverlay').classList.contains('open')"):
        page.click("#wzSkip")
    s = net.summary()
    print(f"[{label}] ttfb {nav['ttfb_ms']} ms, DOMContentLoaded {nav['dcl_ms']} ms, load {nav['load_ms']} ms, first paint {nav['fcp_ms']} ms, "
          f"engine ready after {ready_s:.1f} s; {s['requests']} requests, app shell {s['app_bytes'] / 1e6:.2f} MB, model files {s['model_bytes'] / 1e6:.2f} MB "
          f"{s['model_requests']}; page errors: {errors or 'none'}")
    for t in s["model_timings"]: print(f"    {t}")
    return page, nav, ready_s, net


def transcribe_fa(page, path):
    page.evaluate("() => document.getElementById('comboBtn').click()")
    page.wait_for_selector(".combo-item[data-v='3']", state="attached")
    page.click(".combo-item[data-v='3']")
    if page.evaluate("() => !document.getElementById('subLangSelect').hidden"):
        page.select_option("#subLangSelect", "fa")
    page.set_input_files("#audioInput", path)
    page.wait_for_function("() => !talky.fileBusy", timeout=180000)
    return page.inner_text("#transcript").strip()


result = {"url": url}
profile = tempfile.mkdtemp(prefix="talky-profile-")
with sync_playwright() as p:
    # 1. first visit
    ctx = p.chromium.launch_persistent_context(profile, headless=True, args=ARGS)
    page, nav, ready, net = open_app(ctx, "first visit")
    t = time.time()
    page.evaluate("() => talky.store.getBytes('fa.tzf')")  # the Persian pack, as the first recording would
    fa_s = time.time() - t
    s = net.summary()
    stored = page.evaluate("async () => Object.keys((await talky.store.usage()).files)")
    result["first"] = {**nav, "ready_s": round(ready, 2), "fa_download_s": round(fa_s, 2), "stored_after": stored, **s}
    print(f"[first visit] Persian pack downloaded in {fa_s:.1f} s; model files requested: {s['model_requests']}; stored: {stored}")
    ctx.close()
    # 2. reload (new page on the same profile)
    ctx = p.chromium.launch_persistent_context(profile, headless=True, args=ARGS)
    page, nav, ready, net = open_app(ctx, "reload")
    s = net.summary()
    again = s["model_requests"]
    print("[reload] model files requested again:", again or "none")
    result["reload"] = {**nav, "ready_s": round(ready, 2), **s}
    ctx.close()
    # 3. restart
    ctx = p.chromium.launch_persistent_context(profile, headless=True, args=ARGS)
    page, nav, ready, net = open_app(ctx, "restart")
    s = net.summary()
    again3 = s["model_requests"]
    print("[restart] model files requested again:", again3 or "none")
    result["restart"] = {**nav, "ready_s": round(ready, 2), **s}
    ctx.close()
    # 4. offline
    ok = False
    try:
        ctx = p.chromium.launch_persistent_context(profile, headless=True, args=ARGS, offline=True)
        page, nav, ready, net = open_app(ctx, "offline")
        s = net.summary()
        text = transcribe_fa(page, clip)
        print(f"[offline] transcript: {text[:80]!r}")
        result["offline"] = {"ready_s": round(ready, 2), "transcript": text, **s}
        ok = bool(text)
        ctx.close()
    except Exception as e:
        print("[offline] FAILED:", e)
        result["offline"] = {"error": str(e)[:300]}
        try: ctx.close()
        except Exception: pass
result["pass"] = not result["reload"]["model_requests"] and not result["restart"]["model_requests"] and ok
print(json.dumps(result, ensure_ascii=False, indent=1))
print("RESULT:", "PASS" if result["pass"] else "FAIL")
sys.exit(0 if result["pass"] else 1)
