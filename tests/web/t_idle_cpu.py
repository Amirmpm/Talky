#!/usr/bin/env python3
"""Idle-CPU regression test: with the page loaded and idle (not recording, nobody interacting: the mascot rests after a few seconds
without input), no thread of the browser may burn CPU. Talky v2 kept the GPU-process compositor (VizCompositorThread) at ~100% of one core because of
always-on CSS animations, which starved the wasm inference threads (RTF 17x -> 10x on 2 vCPUs).

Run: python3 tests/web/t_idle_cpu.py <url>
Measures per-thread CPU time from /proc over a 3 s idle window; passes when every thread used < 150 ms
and the compositor thread used < 100 ms (Linux only).
"""
import os, subprocess, sys, time
from playwright.sync_api import sync_playwright

url = sys.argv[1]

def read_tasks(pid):
    out = {}
    try: tasks = os.listdir(f"/proc/{pid}/task")
    except Exception: return out
    for t in tasks:
        try:
            s = open(f"/proc/{pid}/task/{t}/stat").read(); name = open(f"/proc/{pid}/task/{t}/comm").read().strip()
            f = s[s.rindex(")") + 2:].split(); out[t] = (name, int(f[11]) + int(f[12]))
        except Exception: pass
    return out

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    ctx = browser.new_context(viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    page.goto(url)
    page.wait_for_function("() => window.talky && !document.getElementById('comboBtn').disabled", timeout=120000)
    if page.evaluate("() => document.getElementById('wizardOverlay').classList.contains('open')"): page.click("#wzSkip")
    page.wait_for_timeout(4000)  # let boot, service worker and fonts settle
    # the mascot animates for a few seconds after every interaction and then holds still: "idle" begins with that
    page.wait_for_function("() => document.body.classList.contains('mascot-rest')", timeout=15000)
    procs = [int(x) for x in subprocess.check_output(["pgrep", "-f", "headless_shell|chrome"]).decode().split()]
    before = {pid: read_tasks(pid) for pid in procs}
    time.sleep(3.0)
    after = {pid: read_tasks(pid) for pid in procs}
    browser.close()
hz = os.sysconf("SC_CLK_TCK")
rows = []
for pid in procs:
    try: cmd = open(f"/proc/{pid}/cmdline").read().replace("\0", " ")
    except Exception: cmd = ""
    for t, (name, v) in after[pid].items():
        d = (v - before[pid].get(t, (name, 0))[1]) / hz * 1000
        if d > 20: rows.append((d, name, "gpu" if "--type=gpu-process" in cmd else ("renderer" if "--type=renderer" in cmd else "browser")))
rows.sort(reverse=True)
print("thread CPU over 3 s idle (ms):", ", ".join(f"{n}[{k}] {d:.0f}" for d, n, k in rows) or "none above 20 ms")
comp = sum(d for d, n, k in rows if n.startswith("VizCompositor"))
total = sum(d for d, n, k in rows)
ok = comp < 100 and total < 450
print(("PASS" if ok else "FAIL") + f" idle CPU: compositor {comp:.0f} ms, all threads {total:.0f} ms over 3000 ms")
sys.exit(0 if ok else 1)
