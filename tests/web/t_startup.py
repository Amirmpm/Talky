#!/usr/bin/env python3
"""Startup and latency measurement of the web app (headless Chromium), for the normal and a slow network.

    python3 tests/web/t_startup.py <url> <clip.wav> [--json out.json]

Measured, per network profile (none, slow 4G = 1.6 Mbit/s, 150 ms RTT):
  shell:      time to first byte, first contentful paint, DOMContentLoaded, load
  engine:     time until the record button is enabled (engine ready), bytes fetched for it by kind
              (app shell / wasm / auxiliary files), number of wasm and model requests
  model:      time to load the English pack through the store and into the engine
  record:     time from the record click until the microphone stream is open (fake media device)
  transcribe: time of a whole-file transcription of the clip (file input, UI path)
  memory/cpu: JS heap and the script/task CPU time at the end, CPU time while idle for 3 s
"""
import json, sys, time
from playwright.sync_api import sync_playwright

url, clip = sys.argv[1], sys.argv[2]
out = sys.argv[sys.argv.index("--json") + 1] if "--json" in sys.argv else None
PROFILES = {"none": None, "slow4g": {"download": 1.6e6 / 8, "upload": 0.75e6 / 8, "latency": 150}}


def run(browser, name, net, clip):
    ctx = browser.new_context(permissions=["microphone"])
    page = ctx.new_page()
    cdp = ctx.new_cdp_session(page)
    cdp.send("Network.enable"); cdp.send("Performance.enable")
    if net:
        cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": net["latency"], "downloadThroughput": net["download"], "uploadThroughput": net["upload"]})
    reqs = {}
    page.on("response", lambda r: reqs.setdefault(r.url, {"type": r.request.resource_type, "bytes": 0}))
    page.on("requestfinished", lambda r: reqs[r.url].__setitem__("bytes", reqs.get(r.url, {}).get("bytes", 0)))
    logs = []
    page.on("pageerror", lambda e: logs.append(str(e)))
    t0 = time.time()
    page.goto(url, wait_until="domcontentloaded", timeout=120000)
    nav = page.evaluate("""() => { const n = performance.getEntriesByType('navigation')[0];
      return { ttfb_ms: Math.round(n.responseStart), dcl_ms: Math.round(n.domContentLoadedEventStart), load_ms: Math.round(n.loadEventStart) }; }""")
    # first paint
    try:
        page.wait_for_function("() => performance.getEntriesByType('paint').some(e => e.name === 'first-contentful-paint')", timeout=60000)
        nav["fcp_ms"] = page.evaluate("() => Math.round(performance.getEntriesByType('paint').find(e => e.name === 'first-contentful-paint').startTime)")
    except Exception:
        nav["fcp_ms"] = None
    # engine ready
    page.wait_for_function("() => !document.getElementById('comboBtn').disabled", timeout=300000)
    ready_s = time.time() - t0
    if page.evaluate("() => document.getElementById('wizardOverlay').classList.contains('open')"):
        page.click("#wzSkip")
    res = page.evaluate("""() => performance.getEntriesByType('resource').map(e => ({ u: e.name, b: e.encodedBodySize, ms: Math.round(e.duration) }))""")
    kinds = {"wasm_bytes": 0, "aux_bytes": 0, "shell_bytes": 0, "wasm_requests": 0, "model_requests": 0}
    for r in res:
        n = r["u"].split("?")[0]
        if n.endswith(".wasm"):
            kinds["wasm_bytes"] += r["b"]; kinds["wasm_requests"] += 1
        elif any(n.endswith(x) for x in (".tzf", ".bin", ".onnx", ".tpar", ".tzf.gz", ".bin.gz", ".onnx.gz", ".tpar.gz")):
            kinds["aux_bytes"] += r["b"]; kinds["model_requests"] += 1
        else:
            kinds["shell_bytes"] += r["b"]
    if net:  # on the throttled network the 38 MB pack would take minutes: shell and engine are what matters here
        row = {"profile": name, **nav, "engine_ready_s": round(ready_s, 2), **kinds, "requests": len(res), "errors": logs}
        ctx.close()
        return row
    # model load: the English pack through store + engine (the path a recording takes)
    t = time.time()
    page.evaluate("() => talky.engine.ensureModel('en-ru-uk.tzf')")
    page.wait_for_function("() => !!talky.engine.loaded['en-ru-uk.tzf']", timeout=300000)
    model_s = time.time() - t
    # recording start latency with the fake microphone
    page.wait_for_function("() => !document.getElementById('recordBtn').disabled", timeout=120000)
    t = time.time()
    page.click("#recordBtn")
    page.wait_for_function("() => talky.recorder.stream !== null", timeout=60000)  # the microphone is open
    rec_s = time.time() - t
    page.click("#recordBtn")  # stop
    page.wait_for_function("() => talky.recorder.stream === null", timeout=60000)
    page.wait_for_timeout(1500)
    # transcription latency (file)
    t = time.time()
    page.set_input_files("#audioInput", clip)
    page.wait_for_function("() => !talky.fileBusy", timeout=300000)
    file_s = time.time() - t
    text = page.inner_text("#transcript").strip()
    # memory and CPU
    m = cdp.send("Performance.getMetrics")["metrics"]
    mk = {k: v for k, v in map(lambda x: (x["name"], x["value"]), m)}
    c0 = mk.get("ScriptDuration", 0) + mk.get("TaskDuration", 0)
    page.wait_for_timeout(3000)
    m2 = {x["name"]: x["value"] for x in cdp.send("Performance.getMetrics")["metrics"]}
    idle_cpu_s = (m2.get("ScriptDuration", 0) + m2.get("TaskDuration", 0)) - c0
    row = {"profile": name, **nav, "engine_ready_s": round(ready_s, 2), **kinds, "model_load_s": round(model_s, 2),
           "record_start_s": round(rec_s, 2), "file_transcribe_s": round(file_s, 2), "js_heap_mb": round(mk.get("JSHeapUsedSize", 0) / 1e6, 1),
           "script_cpu_s": round(mk.get("ScriptDuration", 0), 2), "task_cpu_s": round(mk.get("TaskDuration", 0), 2), "idle_cpu_s_3s": round(idle_cpu_s, 3),
           "requests": len(res), "text": text[:60], "errors": logs}
    ctx.close()
    return row


with sync_playwright() as p:
    browser = p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
    rows = [run(browser, n, net, clip) for n, net in PROFILES.items()]
    browser.close()
for r in rows:
    print(json.dumps(r, ensure_ascii=False))
if out:
    json.dump(rows, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
