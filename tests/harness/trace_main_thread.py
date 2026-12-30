#!/usr/bin/env python3
"""Trace a page's threads during a file transcription (Chrome trace via CDP) and summarize per thread.

Usage: python3 tests/harness/trace_main_thread.py --url http://127.0.0.1:8802/index.html --audio clip.wav --lang en --pack 0 --app talky [--dump trace.json]
"""
import argparse, json, os, sys, time
from playwright.sync_api import sync_playwright

CATS = ["devtools.timeline", "disabled-by-default-devtools.timeline", "v8.execute", "disabled-by-default-v8.gc"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--audio", required=True)
    ap.add_argument("--lang", default="en")
    ap.add_argument("--pack", type=int, default=0)
    ap.add_argument("--app", choices=["talky", "demo"], default="talky")
    ap.add_argument("--dump", default="/tmp/trace.json")
    a = ap.parse_args()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context()
        page = ctx.new_page()
        events, state = [], {"done": False}
        cdp = ctx.new_cdp_session(page)
        cdp.on("Tracing.dataCollected", lambda e: events.extend(e.get("value", [])))
        cdp.on("Tracing.tracingComplete", lambda e: state.update(done=True))
        page.goto(a.url)
        if a.app == "talky":
            page.wait_for_function("() => !document.getElementById('comboBtn').disabled", timeout=120000)
            page.evaluate("() => document.getElementById('comboBtn').click()")
            page.wait_for_selector(f".combo-item[data-v='{a.pack}']", state="attached")
            page.evaluate(f"() => document.querySelector(\".combo-item[data-v='{a.pack}']\").click()")
            cdp.send("Tracing.start", {"traceConfig": {"includedCategories": CATS, "recordMode": "recordContinuously"}})
            page.evaluate("() => { window.__t0 = performance.now(); }")
            page.set_input_files("#audioInput", a.audio)
            page.wait_for_function("() => !fileBusy", timeout=120000)
        else:
            page.wait_for_function("() => document.getElementById('model') && document.getElementById('model').options.length > 1", timeout=60000)
            page.select_option("#model", str(a.pack))
            page.wait_for_function("() => !document.getElementById('file').disabled", timeout=120000)
            cdp.send("Tracing.start", {"traceConfig": {"includedCategories": CATS, "recordMode": "recordContinuously"}})
            page.set_input_files("#file", a.audio)
            page.wait_for_function("() => /Done \\(/.test(document.getElementById('status').textContent)", timeout=120000)
        cdp.send("Tracing.end")
        t0 = time.time()
        while not state["done"] and time.time() - t0 < 60:
            time.sleep(0.2)
        browser.close()
    json.dump(events, open(a.dump, "w"))
    print("events:", len(events), "->", a.dump)
    names = {}
    for e in events:
        if e.get("name") == "thread_name":
            names[(e["pid"], e["tid"])] = e["args"]["name"]
    # per thread: busy time (complete events X on the thread that are not nested RunTask)
    per = {}
    for e in events:
        if e.get("ph") != "X":
            continue
        key = (e["pid"], e["tid"])
        n = names.get(key, "?")
        d = e.get("dur", 0) / 1000.0
        if n.startswith("CrRendererMain"):
            pass
        agg = per.setdefault(key, {"name": n, "pid": e["pid"], "tid": e["tid"], "ev": {}})
        agg["ev"][e["name"]] = agg["ev"].get(e["name"], 0) + d
    for key, agg in sorted(per.items(), key=lambda kv: -sum(kv[1]["ev"].values())):
        top = sorted(agg["ev"].items(), key=lambda kv: -kv[1])[:6]
        print(f"pid {agg['pid']} tid {agg['tid']:>8} {agg['name']:32} " + " | ".join(f"{k} {v:.0f}ms" for k, v in top))


if __name__ == "__main__":
    main()
