#!/usr/bin/env python3
"""Model store tests (run against a local server that has the model files, plus an SPA-fallback server
without them): bogus HTTP-200 HTML is never cached; a corrupted cache entry is detected and replaced;
a valid-magic file with the wrong sha256 is rejected; an interrupted download resumes with HTTP Range;
remove/purge really delete; storage persistence is reported honestly.

Run: python3 tests/web/t_models.py <url-with-models> <url-spa-without-models>

The SPA server must be started with `serve.py <port> --spa --no-csp`: the Content-Security-Policy of the
deployed site (which serve.py sends by default) does not allow a model source on another http origin, and the
check of a source that never answers uses one. The server with the model files needs web/models/fa.tzf and,
for the sha256 check, a wrong file under web/models-wrong/fa.tzf.gz (any other pack, gzipped).
"""
import sys, time, json
from playwright.sync_api import sync_playwright

url, spa = sys.argv[1], sys.argv[2]
results = []
def check(name, ok, info=""):
    results.append((name, bool(ok), info)); print(("PASS " if ok else "FAIL ") + name + (f" — {info}" if info else ""))

def boot(page, u):
    page.goto(u)
    page.wait_for_function("() => window.talky && !document.getElementById('comboBtn').disabled", timeout=120000)
    if page.evaluate("() => document.getElementById('wizardOverlay').classList.contains('open')"): page.click("#wzSkip")

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    # ---- A. SPA-fallback server: every missing /models/* is index.html with 200 ----
    ctx = browser.new_context(); page = ctx.new_page()
    boot(page, spa)
    r = page.evaluate("""async () => {
      const s = window.talky.store; s.setBase(""); s.sameOriginDead = false; await s.remove("tinypar.tpar");
      const htmlBefore = await (await fetch("models/tinypar.tpar.gz")).text();  // the trap itself: index.html with 200
      let err = null; try { await s.getBytes("tinypar.tpar"); } catch (e) { err = e.message; }
      const meta = JSON.parse(localStorage.getItem("talky.models.meta.v3") || "{}")["tinypar.tpar"];
      return { err, trap: htmlBefore.trimStart().startsWith("<!DOCTYPE"), state: s.get("tinypar.tpar").state, sha: meta && meta.sha256, sameOriginDead: s.sameOriginDead };
    }""")
    check("SPA-fallback host: trap detected, file taken from a real source and verified", r["trap"] and r["sameOriginDead"] is True and r["sha"] == "0a1d94dd4580a67ba3a38946ff66681e2640bf02e411604410a12b6103896ac9", f"trap={r['trap']} sameOriginDead={r['sameOriginDead']} state {r['state']} err {r['err']} sha {str(r['sha'])[:12]}")
    # custom base that only serves the trap -> must fail, never cache
    r = page.evaluate("""async () => { const s = window.talky.store; s.setBase("models/"); await s.remove("tinypar.tpar");
      let err = null; try { await s.getBytes("tinypar.tpar"); } catch (e) { err = e.message; }
      const keys = await caches.open("talky-models-v3").then(c => c.keys()); s.setBase("");
      return { err, state: s.get("tinypar.tpar").state, cached: keys.filter(k => k.url.endsWith("tinypar.tpar")).length }; }""")
    check("all-sources-bogus download fails without caching", r["state"] == "failed" and r["cached"] == 0, f"state {r['state']}, err {r['err']}")
    # A2. the source that delivered is remembered and tried first next time (no huggingface.co attempt before every file)
    r = page.evaluate("""async () => { const s = window.talky.store; await s.remove("tinypar.tpar"); s.setBase("");
      let err = null; try { await s.getBytes("tinypar.tpar"); } catch (e) { err = e.message; }
      const rem = s.rememberedSource(), order = s.sources();
      return { err, src: s.state["tinypar.tpar"].source, rem, order, dead: s.sameOriginDead, stored: localStorage.getItem("talky.sodead") }; }""")
    check("the source that delivered a file is remembered and tried first", r["rem"] and r["src"].startswith(r["rem"]) and r["order"][0] == r["rem"] and len(r["order"]) == 2,
          f"source …{r['src'][-30:]}, order {r['order']}, err {r['err']}")
    check("a host that answers with HTML is remembered (24 h) as having no models", r["dead"] is True and bool(r["stored"]), f"dead={r['dead']}, stored={bool(r['stored'])}")
    # A3. next visit: the host is skipped at boot without a request
    page.evaluate("() => talky.store.remove('tinypar.tpar')")
    page.reload(); page.wait_for_function("() => window.talky && !document.getElementById('comboBtn').disabled", timeout=120000)
    n_local = page.evaluate("() => performance.getEntriesByType('resource').filter(e => e.name.includes('/models/') && new URL(e.name).origin === location.origin).length")
    check("on the next visit the HTML host is not asked for models", page.evaluate("() => talky.store.sameOriginDead === true") and n_local == 0, f"/models/ requests at boot: {n_local}")
    # A4. a source that never answers is given up after the header timeout (10 s), long before the 45 s stall watchdog
    import threading, http.server
    class Hang(http.server.BaseHTTPRequestHandler):
        def do_GET(self): time.sleep(60); self.send_response(200); self.end_headers()
        def log_message(self, *a): pass
    hang = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hang); threading.Thread(target=hang.serve_forever, daemon=True).start()
    r = page.evaluate("""async (base) => { const s = window.talky.store; await s.remove("tinypar.tpar"); s.setBase(base); const t0 = performance.now();
      let err = null; try { await s.getBytes("tinypar.tpar"); } catch (e) { err = String(e.message || e); }
      s.setBase(""); const cached = await caches.open("talky-models-v3").then(c => c.keys()).then(k => k.filter(x => x.url.endsWith("tinypar.tpar")).length);
      return { ms: performance.now() - t0, err, state: s.get("tinypar.tpar").state, cached }; }""", f"http://127.0.0.1:{hang.server_address[1]}/models/")
    hang.shutdown()
    check("a source that sends no response is given up after the header timeout", 9000 <= r["ms"] < 20000 and r["state"] == "failed" and r["cached"] == 0, f"{r['ms'] / 1000:.1f} s, state {r['state']}, err {r['err']}")
    ctx.close()

    # ---- B. real model files ----
    ctx = browser.new_context(); page = ctx.new_page()
    boot(page, url)
    page.evaluate("() => document.getElementById('comboBtn').click()"); page.wait_for_selector(".combo-item[data-v='3']", state="attached"); page.click(".combo-item[data-v='3']")
    # B1. interrupted download resumes with Range
    r = page.evaluate("""async () => {
      const s = window.talky.store; await s.purge();
      const p = s.getBytes("fa.tzf");
      while (s.get("fa.tzf").got < 3e6) await new Promise(r => setTimeout(r, 20));  // let it get going
      s.cancel("fa.tzf");
      let err = null; try { await p; } catch (e) { err = e.message; }
      const parts = JSON.parse(localStorage.getItem("talky.models.parts.v3") || "{}");
      const part = await caches.open("talky-models-v3").then(c => c.match("https://cache.talky/fa.tzf.part"));
      const partBytes = part ? (await part.arrayBuffer()).byteLength : 0;
      const ranges = []; const of = window.fetch; window.fetch = (u, o) => { if (o && o.headers && o.headers.Range) ranges.push(o.headers.Range); return of(u, o); };
      const bytes = await s.getBytes("fa.tzf");
      window.fetch = of;
      const meta = JSON.parse(localStorage.getItem("talky.models.meta.v3"))["fa.tzf"];
      return { err, state: s.get("fa.tzf").state, part: parts["fa.tzf"] ? parts["fa.tzf"].bytes : null, partBytes, ranges, len: bytes.byteLength, sha: meta && meta.sha256, ts: Date.now() }; }""")
    check("interrupted download keeps a .part", r["err"] == "interrupted" and (r["part"] or 0) > 0 and r["partBytes"] == r["part"], f"err {r['err']}, part {r['part']} bytes")
    check("resume uses HTTP Range from the .part length", len(r["ranges"]) >= 1 and r["ranges"][0] == f"bytes={r['part']}-", f"ranges {r['ranges']}")
    check("resumed download yields the verified sha256", r["sha"] == "a80a02ad9ebf8d07b44ab748f7117a76406dab060b4db24d919095e4aab18d8e" and r["len"] == 40114515, f"len {r['len']} sha {str(r['sha'])[:16]}…")
    # B2. cache hit: no network
    r = page.evaluate("""async () => { const s = window.talky.store; let n = 0; const of = window.fetch; window.fetch = (...a) => { if (String(a[0]).includes("fa.tzf")) n++; return of(...a); };  // only this file: other components may load in the background
      const bytes = await s.getBytes("fa.tzf"); window.fetch = of; return { n, len: bytes.byteLength }; }""")
    check("cached model is served without any network request", r["n"] == 0 and r["len"] == 40114515, f"fetches {r['n']}")
    # B3. corrupted cache entry (bad magic) is dropped and re-downloaded
    r = page.evaluate("""async () => { const s = window.talky.store; const c = await caches.open("talky-models-v3");
      await c.put("https://cache.talky/fa.tzf", new Response("<html>oops</html>", { headers: { "Content-Type": "text/html" } }));
      const bytes = await s.getBytes("fa.tzf"); const meta = JSON.parse(localStorage.getItem("talky.models.meta.v3"))["fa.tzf"];
      return { len: bytes.byteLength, sha: meta.sha256, state: s.get("fa.tzf").state }; }""")
    check("corrupted cache entry is replaced by a verified download", r["len"] == 40114515 and r["sha"].startswith("a80a02ad"), f"len {r['len']}")
    # B4a. cache entry with valid magic but wrong content -> detected by sha256, replaced by a verified download
    r = page.evaluate("""async () => { const s = window.talky.store; const c = await caches.open("talky-models-v3");
      await s.getBytes("en-ru-uk.tzf");
      const en = await (await c.match("https://cache.talky/en-ru-uk.tzf")).arrayBuffer();
      await c.put("https://cache.talky/fa.tzf", new Response(en.slice(0)));
      const bytes = await s.getBytes("fa.tzf"); const meta = JSON.parse(localStorage.getItem("talky.models.meta.v3"))["fa.tzf"];
      return { len: bytes.byteLength, sha: meta.sha256 }; }""")
    check("wrong content in cache is detected (sha256) and re-downloaded", r["len"] == 40114515 and r["sha"].startswith("a80a02ad"), f"len {r['len']} sha {str(r['sha'])[:12]}")
    # B4b. a SOURCE that serves a different file under a known name -> sha256-mismatch, never cached silently
    r = page.evaluate("""async () => { const s = window.talky.store; await s.remove("fa.tzf"); s.setBase("models-wrong/");
      let err = null; try { await s.getBytes("fa.tzf"); } catch (e) { err = e.message; }
      const cached = await caches.open("talky-models-v3").then(c => c.match("https://cache.talky/fa.tzf")); s.setBase("");
      return { err, state: s.get("fa.tzf").state, cached: !!cached }; }""")
    check("a different file from the source is rejected (sha256 pin) and not cached", r["err"] == "sha256-mismatch" and not r["cached"], f"err {r['err']} state {r['state']}")
    # B5. remove / purge / usage honesty
    r = page.evaluate("""async () => { const s = window.talky.store; await s.getBytes("fa.tzf").catch(() => {});
      await s.remove("fa.tzf"); const c = await caches.open("talky-models-v3"); const gone = !(await c.match("https://cache.talky/fa.tzf"));
      const u = await s.usage(); return { state: s.get("fa.tzf").state, gone, persistent: u.persistent, total: u.total }; }""")
    check("remove deletes the cached file", r["gone"] and r["state"] == "not_downloaded")
    check("storage persistence status is reported as a boolean", isinstance(r["persistent"], bool), f"persistent={r['persistent']}")
    ctx.close()
    browser.close()
print(f"\n{sum(1 for r in results if r[1])}/{len(results)} passed")
sys.exit(0 if all(r[1] for r in results) else 1)
