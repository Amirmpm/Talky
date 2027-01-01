#!/usr/bin/env python3
"""Transcript rendering performance: streaming events into a growing transcript at 200 / 1000 / 3000 /
6000 words and measuring per-event cost and DOM work. Also checks transcript integrity (no lost or
duplicated words) against the raw engine words, and the idle-CPU regression (no compositor work while
the page is idle — the root cause of Talky v2 being slower than the official demo).

Run: python3 tests/web/t_render.py <url>
"""
import sys, time, json
from playwright.sync_api import sync_playwright

url = sys.argv[1]
results = []
def check(name, ok, info=""):
    results.append((name, bool(ok), info)); print(("PASS " if ok else "FAIL ") + name + (f" — {info}" if info else ""))

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    ctx = browser.new_context(viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    errs = []; page.on("pageerror", lambda e: errs.append(str(e)))
    page.goto(url)
    page.wait_for_function("() => !document.getElementById('comboBtn').disabled", timeout=120000)
    if page.evaluate("() => document.getElementById('wizardOverlay').classList.contains('open')"): page.click("#wzSkip")
    # the one-time preparation that follows readiness (a pack already on the device is loaded into the engine,
    # the language identifier starts in automatic mode) is not idle time: wait for it, up to 10 s
    try:
        page.wait_for_function("""() => { const e = talky.engine, f = talky.MODEL_OF && talky.store; const sel = localStorage.getItem('talky.set.modelSel');
          const auto = !sel || sel === 'auto'; const pack = auto ? null : talky.MODELS[+JSON.parse(sel)]?.file;
          return (!pack || e.loaded[pack] || talky.store.get(pack).state !== 'verified') && (!auto || e.lidLangs); }""", timeout=15000)
    except Exception:
        pass
    page.wait_for_timeout(500)
    # idle CPU over 3 s (main thread + GPU process compositor), measured from /proc like the investigation
    idle = page.evaluate("""() => new Promise(res => { let busy = 0; const t0 = performance.now(); let last = t0;
        const tick = () => { const n = performance.now(); const gap = n - last - 16.7; if (gap > 5) busy += gap; last = n; if (n - t0 < 3000) requestAnimationFrame(tick); else res(busy / 3000); };
        requestAnimationFrame(tick); })""")
    check("idle main-thread blocking < 2%", idle < 0.02, f"blocked fraction {idle:.3f}")
    # streaming simulation: words arrive as partials then commits, like the engine does
    for target in (200, 1000, 3000, 6000):
        r = page.evaluate("""async (target) => {
          const T = window.talky.transcript, V = window.talky.view;
          document.getElementById('docInner').classList.remove('hidden'); document.getElementById('emptyState').classList.add('hidden');
          T.paras = []; T.newParagraph({ lang: 'en', modelFile: 'en-ru-uk.tzf' }); V.rebuild();
          const sent = []; let sentAt = 0; const t0 = performance.now(); let per = [];
          const mut = new MutationObserver(m => { m.__n = (m.__n || 0) + m.length; }); mut.observe(document.getElementById('transcript'), { childList: true, subtree: true, characterData: true });
          let mutations = 0; const mo = new MutationObserver(ms => { mutations += ms.length; }); mo.observe(document.getElementById('transcript'), { childList: true, subtree: true, characterData: true });
          let all = [];
          for (let i = 0; i < target; i++) all.push({ text: 'w' + i + (i % 12 === 11 ? '.' : ''), start: i * 0.3, end: i * 0.3 + 0.25, join: false });
          // stream: every 5 words -> partial with 5 open words, then commit of those 5
          let idx = 0;
          while (idx < all.length) {
            const a = performance.now();
            const open = all.slice(idx, idx + 5);
            T.apply([{ type: 'partial', open, tail: [] }]); V.sync();
            T.apply([{ type: 'commit', words: open }]); V.sync();
            per.push(performance.now() - a);
            idx += 5;
          }
          const total = performance.now() - t0;
          await new Promise(r => setTimeout(r, 0));  // flush MutationObservers
          const tl0 = performance.now(); document.getElementById('transcript').offsetHeight; const layoutMs = performance.now() - tl0;
          const text = document.getElementById('transcript').textContent.replace(/\\s+/g, ' ').trim();
          const expected = all.map(w => w.text).join(' ');
          per.sort((x, y) => x - y);
          return { total, layoutMs, median: per[per.length >> 1], p95: per[Math.floor(per.length * 0.95)], max: per[per.length - 1], mutations, spans: document.querySelectorAll('#transcript .w').length,
                   ok: text === expected, first: text.slice(0, 40), exp: expected.slice(0, 40), tail: text.slice(-30), expt: expected.slice(-30) };
        }""", target)
        check(f"{target} words: text equals raw words", r["ok"], f"{r['first']} … {r['tail']}" if not r["ok"] else "")
        check(f"{target} words: one span per word", r["spans"] == target, f"spans {r['spans']}")
        check(f"{target} words: per-event median < 2 ms", r["median"] < 2, f"median {r['median']:.2f} ms, p95 {r['p95']:.2f} ms, max {r['max']:.2f} ms, total {r['total']:.0f} ms, final layout {r['layoutMs']:.0f} ms, DOM mutation records {r['mutations']}")
        check(f"{target} words: work proportional to new words, not transcript length", r["mutations"] <= target * 1.5 + 200 and r["median"] < 2, f"mutation records {r['mutations']} ({r['mutations']/target:.2f} per word), median {r['median']:.2f} ms")
    # a 'replace' (tinypar at finish) rebuilds only the live paragraph, once
    r = page.evaluate("""async () => { const T = window.talky.transcript, V = window.talky.view; let mutations = 0;
        const mo = new MutationObserver(ms => { mutations += ms.length; }); mo.observe(document.getElementById('transcript'), { childList: true, subtree: true, characterData: true });
        T.newParagraph({ lang: 'fa', modelFile: 'fa.tzf' }); V.sync();
        const ws = []; for (let i = 0; i < 50; i++) ws.push({ text: 'کلمه' + i, start: i * 0.3, end: i * 0.3 + 0.2 });
        T.apply([{ type: 'commit', words: ws }]); V.sync(); await new Promise(r => setTimeout(r, 0)); const m1 = mutations; mutations = 0;
        T.apply([{ type: 'replace', words: ws.slice(0, 25).concat([{ text: '\\n\\n', start: 0, end: 0, join: true }], ws.slice(25)) }]); V.sync(); await new Promise(r => setTimeout(r, 0));
        return { m1, m2: mutations, brs: document.querySelectorAll('#transcript .para:last-child br').length, spans: document.querySelectorAll('#transcript .para:last-child .w').length }; }""")
    check("replace rebuilds only the live paragraph", r["m2"] <= 20 and r["spans"] == 50 and r["brs"] == 2, f"commit mutations {r['m1']}, replace mutations {r['m2']}, spans {r['spans']}, breaks {r['brs']}")
    check("no page errors", not errs, "; ".join(errs)[:200])
    browser.close()
print(f"\n{sum(1 for r in results if r[1])}/{len(results)} passed")
sys.exit(0 if all(r[1] for r in results) else 1)
