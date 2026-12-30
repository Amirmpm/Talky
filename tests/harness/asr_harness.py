#!/usr/bin/env python3
"""Differential ASR harness: the same audio through the official TinyASR web demo and through Talky.

Both apps are served locally with cross-origin-isolation headers and load the SAME local model
files (no network), so any difference comes from the app layer, not from the engine or the model
bytes. For each run it records, separately:
  * raw engine events (every message the recognition worker posts: partial / commit / replace ...),
  * the final raw word array (text / start / end / join) kept by the page,
  * the rendered UI text,
  * timing: drop -> first event, drop -> done, engine RTF, threads the engine reports,
  * main-thread CPU time (Chrome Performance metrics) during the transcription window,
  * console output of the page and its dedicated workers.

Usage (two servers must already be running, see tests/harness/run_local.sh):
  python3 tests/harness/asr_harness.py --demo http://127.0.0.1:8801/web/index.html \
      --talky http://127.0.0.1:8802/index.html --audio clip.wav --lang en --pack 0 --out test-results/harness
"""
import argparse, json, os, time
from playwright.sync_api import sync_playwright

TAP = r"""
(() => {
  const Orig = window.Worker;
  window.__evlog = [];
  window.__cmdlog = [];
  const tap = (fn) => (ev) => { try { window.__evlog.push({ t: performance.now(), data: ev.data }); } catch (e) {} return fn.call(this, ev); };
  window.Worker = class extends Orig {
    set onmessage(fn) { super.onmessage = fn ? tap(fn) : fn; }
    get onmessage() { return super.onmessage; }
    addEventListener(type, fn, opts) { return super.addEventListener(type, type === 'message' ? tap(fn) : fn, opts); }
    postMessage(m, t) { try { window.__cmdlog.push({ t: performance.now(), type: m && m.type, file: m && m.file, lang: m && m.lang, n: m && m.x ? m.x.length : undefined }); } catch (e) {} return super.postMessage(m, t); }
  };
})();
"""

WORDS_JS = "(() => { try { return JSON.stringify(paras); } catch (e) { return '[]'; } })()"
PROBE_JS = """() => { window.__probe = { maxGap: 0, n: 0, last: performance.now() };
  window.__probeTimer = setInterval(() => { const now = performance.now(); const gap = now - window.__probe.last;
  if (gap > window.__probe.maxGap) window.__probe.maxGap = gap; window.__probe.last = now; window.__probe.n++; }, 5);
  window.__t_drop = performance.now(); }"""
METRICS = ("TaskDuration", "ScriptDuration", "LayoutDuration", "RecalcStyleDuration", "V8CompileDuration")


def _tap_console(page):
    log = []
    page.on("worker", lambda w: w.on("console", lambda m: log.append({"src": "worker", "type": m.type, "text": m.text})))
    page.on("console", lambda m: log.append({"src": "page", "type": m.type, "text": m.text}))
    page.on("pageerror", lambda e: log.append({"src": "pageerror", "type": "error", "text": str(e)}))
    return log


def _start(page, ctx, variants):
    if "no-anim" in variants:
        page.add_style_tag(content="*, *::before, *::after { animation: none !important; transition: none !important; }")
    if "hide-ui" in variants:
        page.add_style_tag(content="body { display: none !important; }")
    if "busy-loop" in variants:  # synthetic main-thread load (~50% of one core) to test CPU contention
        page.evaluate("() => { window.__busy = setInterval(() => { const end = performance.now() + 8; while (performance.now() < end) {} }, 16); }")
    cdp = ctx.new_cdp_session(page)
    cdp.send("Performance.enable")
    m0 = {k["name"]: k["value"] for k in cdp.send("Performance.getMetrics")["metrics"]}
    page.evaluate(PROBE_JS)
    return cdp, m0


def _finish(page, ctx, cdp, m0):
    m1 = {k["name"]: k["value"] for k in cdp.send("Performance.getMetrics")["metrics"]}
    probe = page.evaluate("() => ({ maxGap: window.__probe.maxGap, ticks: window.__probe.n })")
    return probe, {k: round(m1.get(k, 0) - m0.get(k, 0), 3) for k in METRICS}


def _collect(page, app, tag, audio, pack, lang, ok, t_wall, status, words, text, extra=None):
    log = page.evaluate("() => window.__evlog")
    cmds = page.evaluate("() => window.__cmdlog")
    t_drop = page.evaluate("() => window.__t_drop")
    res = {"app": app, "tag": tag, "audio": os.path.basename(audio), "pack": pack, "lang": lang,
           "crossOriginIsolated": page.evaluate("() => window.crossOriginIsolated"),
           "hardwareConcurrency": page.evaluate("() => navigator.hardwareConcurrency"),
           "status": status, "done": ok, "ui_text": text, "raw_words": words,
           "wall_drop_to_done_s": t_wall,
           "engine": _timeline(log, cmds, t_drop),
           "events": log, "commands": cmds}
    if extra:
        res.update(extra)
    return res


def _timeline(log, cmds, t_drop):
    t_file = next((c["t"] for c in cmds if c["type"] == "file"), None)
    if t_file is None:
        return {}
    ev = [e for e in log if e["t"] >= t_file]
    seen, uniq = set(), []
    for e in ev:  # the tap logs a message twice when both onmessage and addEventListener are used
        key = (e["t"], json.dumps(e["data"], sort_keys=True)[:200])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(e)
    first = next((e["t"] for e in uniq if e["data"].get("type") == "events"), None)
    done = next((e["t"] for e in uniq if e["data"].get("type") == "filedone"), None)
    fd = next((e["data"] for e in uniq if e["data"].get("type") == "filedone"), None)
    ready = [e["data"].get("threads") for e in log if e["data"].get("type") == "ready"]
    return {"threads_reported": ready[:1], "file_to_first_event_s": (first - t_file) / 1000 if first else None,
            "file_to_done_s": (done - t_file) / 1000 if done else None, "rtf": fd and (1 / fd["rtf"]),
            "n_events": len(uniq), "commands": [c["type"] for c in cmds if c["t"] >= t_file]}


def _wait(page, timeout_s, js):
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        if page.evaluate(js):
            return True
        page.wait_for_timeout(40)
    return False


def run_demo(browser, url, audio, pack, lang, tag, variants):
    ctx = browser.new_context()
    page = ctx.new_page()
    clog = _tap_console(page)
    page.add_init_script(TAP)
    page.goto(url)
    page.wait_for_function("() => document.getElementById('model') && document.getElementById('model').options.length > 1", timeout=60000)
    page.select_option("#model", str(pack))
    if page.evaluate("() => !document.getElementById('lang').hidden"):
        page.select_option("#lang", lang)
    page.wait_for_function("() => !document.getElementById('file').disabled", timeout=120000)  # engine ready
    cdp, m0 = _start(page, ctx, variants)
    page.set_input_files("#file", audio)
    ok = _wait(page, 600, "() => /Done \\(/.test(document.getElementById('status').textContent)")
    probe, cpu = _finish(page, ctx, cdp, m0)
    res = _collect(page, "demo", tag, audio, pack, lang, ok, None, page.inner_text("#status"),
                   json.loads(page.evaluate(WORDS_JS)), page.inner_text("#out"),
                   {"main_thread_probe": probe, "main_thread_cpu_s": cpu, "console": clog[-40:]})
    ctx.close()
    return res


def run_talky(browser, url, audio, pack, lang, tag, variants, a_settle=0):
    ctx = browser.new_context()
    page = ctx.new_page()
    if "block-sw" in variants:
        page.route("**/sw.js", lambda route: route.abort())
    if "single-thread" in variants:
        page.route("**/tinyasr-mt*.wasm", lambda route: route.abort())
    clog = _tap_console(page)
    page.add_init_script(TAP)
    page.goto(url)
    page.wait_for_function("() => !document.getElementById('comboBtn').disabled", timeout=120000)  # engine ready
    if page.evaluate("() => document.getElementById('obModal') && document.getElementById('obModal').classList.contains('open')"):
        page.click("#obStart")
    if pack is not None:
        page.evaluate("() => document.getElementById('comboBtn').click()")
        page.wait_for_selector(f".combo-item[data-v='{pack}']", state="attached")
        page.click(f".combo-item[data-v='{pack}']")
        page.wait_for_timeout(100)
        if page.evaluate("() => !document.getElementById('subLangSelect').hidden"):
            page.select_option("#subLangSelect", lang)
    if a_settle:
        page.wait_for_timeout(a_settle)
    cdp, m0 = _start(page, ctx, variants)
    page.set_input_files("#audioInput", audio)
    ok = _wait(page, 600, "() => !(window.talky ? talky.fileBusy : fileBusy) && window.__evlog.some(e => e.data && e.data.type === 'filedone')")
    probe, cpu = _finish(page, ctx, cdp, m0)
    pill = page.evaluate("() => { const p = document.querySelector('#livePill, .live-pill'); return p ? p.textContent : null; }")
    words_js = "(() => { try { return JSON.stringify(window.talky ? talky.transcript.paras : paras); } catch (e) { return '[]'; } })()"
    res = _collect(page, "talky", tag, audio, pack, lang, ok, None, pill,
                   json.loads(page.evaluate(words_js)), page.inner_text("#transcript"),
                   {"main_thread_probe": probe, "main_thread_cpu_s": cpu, "console": clog[-40:]})
    ctx.close()
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", help="demo index.html URL")
    ap.add_argument("--talky", help="talky index.html URL")
    ap.add_argument("--audio", required=True)
    ap.add_argument("--lang", required=True, help="recognition language code, e.g. en, fa")
    ap.add_argument("--pack", type=int, default=None, help="model pack index (upstream order); omit for auto-detect")
    ap.add_argument("--out", default="test-results/harness")
    ap.add_argument("--tag", default=time.strftime("%Y%m%d-%H%M%S"))
    ap.add_argument("--variants", default="", help="comma list: no-anim, hide-ui, block-sw, busy-loop, single-thread")
    ap.add_argument("--settle", type=int, default=0, help="ms to wait after the model is loaded before dropping the file")
    a = ap.parse_args()
    variants = [v for v in a.variants.split(",") if v]
    os.makedirs(a.out, exist_ok=True)
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--use-fake-ui-for-media-stream"])
        if a.demo:
            r = run_demo(browser, a.demo, a.audio, a.pack if a.pack is not None else 0, a.lang, a.tag, variants)
            results.append(r)
            _print(r)
        if a.talky:
            r = run_talky(browser, a.talky, a.audio, a.pack, a.lang, a.tag, variants, a.settle)
            results.append(r)
            _print(r)
        browser.close()
    apps = "+".join(r["app"] for r in results) or "none"
    v = ("-" + "-".join(variants)) if variants else ""
    out = os.path.join(a.out, f"{a.tag}-{apps}{v}-{os.path.splitext(os.path.basename(a.audio))[0]}.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    print("saved", out)


def _print(r):
    e = r.get("engine") or {}
    rtf = e.get("rtf")
    print(f"{r['app']:6} done={r['done']} coi={r['crossOriginIsolated']} threads={e.get('threads_reported')} "
          f"file->done={e.get('file_to_done_s') and round(e['file_to_done_s'], 3)}s rtf={rtf and round(rtf, 1)} "
          f"mainCPU={r['main_thread_cpu_s'].get('TaskDuration')}s status={str(r['status'])[:60]!r}")
    print("        ", r["ui_text"][:160].replace("\n", " | "))


if __name__ == "__main__":
    main()
