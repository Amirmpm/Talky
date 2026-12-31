#!/usr/bin/env python3
"""Drives the Flow Bar sidecar exactly as the desktop app does (JSON lines on stdin) under Xvfb :99 and checks
its behaviour: it announces `ready`, shows a viewable window for every state, follows the level, lingers the
configured time for the short states, hides on demand and exits on `quit` / closed stdin.

    python3 tests/desktop/flowbar_check.py <python-with-PySide6 | talky-flowbar program> <flowbar-package-dir> <out-dir>

Needs Xvfb on display :99 (Xvfb :99 -screen 0 1280x800x24), python-xlib and Pillow for the checks, and, for the
package mode, a Python with PySide6; the bundled program (desktop/flowbar/dist/talky-flowbar/talky-flowbar)
is checked the same way when given instead of the interpreter.
"""
import json, os, subprocess, sys, time

from Xlib import X
from Xlib.display import Display
from PIL import ImageGrab

py, pkg, out = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(out, exist_ok=True)
d = Display(":99")
results = []


def check(name, ok, info=""):
    results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + name + (f" — {info}" if info else ""))


def bar_windows():
    """geometry of every viewable top-level window that is not the root (the bar is the only GUI process)"""
    found = []

    def walk(w):
        try:
            g = w.get_geometry()
            a = w.get_attributes()
            if a.map_state == 2 and a.win_class == X.InputOutput and g.width > 1:  # viewable, drawn windows
                found.append((g.x, g.y, g.width, g.height))
            for c in w.query_tree().children:
                walk(c)
        except Exception:
            pass
    for c in d.screen().root.query_tree().children:  # the root itself is not a window of the bar
        walk(c)
    return found


def shot(name):
    ImageGrab.grab(xdisplay=":99").save(os.path.join(out, name))


# the system libraries PySide6 needs come from the environment (LD_LIBRARY_PATH, FONTCONFIG_PATH); Xvfb :99
env = dict(os.environ, QT_QPA_PLATFORM="xcb", QT_LOGGING_RULES="qt.qpa.*=false")
frozen = os.path.basename(py) == "talky-flowbar"  # the bundled program instead of the package in a venv
p = subprocess.Popen([py] if frozen else [py, "-X", "utf8", "-m", "flowbar"], cwd=pkg, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                     stderr=subprocess.PIPE, text=True, encoding="utf-8")
lines = []


def read_line(timeout=8.0):
    """one stdout line (the reader thread pushes into `lines`)"""
    t = time.time()
    while time.time() - t < timeout:
        if lines:
            return lines.pop(0)
        if p.poll() is not None:
            return None
        time.sleep(0.02)
    return None


import threading
threading.Thread(target=lambda: lines.extend(p.stdout), daemon=True).start()


def send(**m):
    p.stdin.write(json.dumps(m, ensure_ascii=False) + "\n"); p.stdin.flush()


t = time.time()
first = read_line()
ev = json.loads(first) if first else {}
check("the bar announces ready when its window can be shown", ev.get("event") == "ready", f"{round(time.time() - t, 2)} s after start, {first!r}")
check("no window is shown before the first state", not bar_windows(), str(bar_windows()))

send(cmd="state", state="recording", title="در حال شنیدن…", subtitle="")
time.sleep(0.6)
w = bar_windows()
check("the recording state shows a viewable window", len(w) == 1 and w[0][2] >= 388 and w[0][3] >= 58, str(w))
if w:
    x, y, wd, ht = w[0]
    scr = d.screen()
    check("the bar sits at the bottom of the screen, centred", abs((x + wd // 2) - scr.width_in_pixels // 2) < 4 and scr.height_in_pixels - (y + ht) < 90,
          f"x={x}, y={y}, {wd}x{ht}, screen {scr.width_in_pixels}x{scr.height_in_pixels}")
shot("recording.png")

# the level only changes the wave: the window must not move or multiply
for v in (0.05, 0.6, 0.9, 0.3):
    send(cmd="level", v=v); time.sleep(0.25)
w2 = bar_windows()
check("level updates keep the same window", w2 == w, str(w2))
shot("recording-loud.png")

# a subtitle change (language detected) keeps the state
send(cmd="state", state="recording", title="در حال شنیدن…", subtitle="زبان: فارسی (۹۷٪)")
time.sleep(0.4)
check("a subtitle update keeps one window", bar_windows() == w)
shot("recording-detected.png")

# busy (final pass)
send(cmd="state", state="busy", title="در حال نوشتن متن…", subtitle="چند لحظه صبر کنید")
time.sleep(0.4)
shot("busy.png")
check("the busy state keeps the bar visible", bar_windows() == w)

# done lingers ~1.35 s then fades (0.23 s)
send(cmd="state", state="done", title="متن درج شد", subtitle="۱۲ کلمه")
time.sleep(0.5)
still = bar_windows() == w
time.sleep(2.2)
check("the done state lingers briefly and then hides", still and not bar_windows(), f"visible at 0.5 s: {still}, at 2.7 s: {bar_windows()}")
shot("after-done.png")

# error lingers longer
send(cmd="state", state="error", title="خطا", subtitle="میکروفون در دسترس نیست")
time.sleep(1.2)
check("the error state is shown", bar_windows() == w)
shot("error.png")
time.sleep(4.2)
check("the error state hides by itself", not bar_windows())

# a sticky state (unknown length, e.g. "getting ready") stays up until another state replaces it
send(cmd="state", state="info", title="در حال آماده‌سازی…", subtitle="", sticky=True)
time.sleep(5.0)  # longer than the 3.5 s linger of a plain info state
check("a sticky state stays visible beyond its normal linger", bar_windows() == w, str(bar_windows()))
shot("sticky.png")
send(cmd="state", state="recording", title="در حال شنیدن…", subtitle="")
time.sleep(0.5)
send(cmd="state", state="hidden")
time.sleep(0.8)
time.sleep(3.5)  # the keep-alive tick must not bring a replaced sticky state back
check("a sticky state stops once it is replaced", not bar_windows(), str(bar_windows()))

# hidden on demand
send(cmd="state", state="recording", title="در حال شنیدن…", subtitle="")
time.sleep(0.5)
send(cmd="state", state="hidden")
time.sleep(0.8)
check("hidden closes the bar", not bar_windows())

# sticky: the host re-announces a long state; here just check a malformed line is ignored
p.stdin.write("this is not json\n"); p.stdin.flush()
send(cmd="state", state="recording", title="در حال شنیدن…", subtitle="")
time.sleep(0.5)
check("a malformed line does not stop the bar", p.poll() is None and bar_windows() == w)
send(cmd="ping")
line = read_line()
check("ping is answered", line is not None and json.loads(line).get("event") == "pong", repr(line))

# quit
send(cmd="quit")
t = time.time()
line = read_line()
try:
    p.wait(timeout=8)
except subprocess.TimeoutExpired:
    p.kill()
check("quit makes the bar exit with a final exit event", line is not None and json.loads(line).get("event") == "exit", f"{line!r}, {round(time.time() - t, 2)} s")
check("the bar leaves no window behind", not bar_windows())

# closed stdin = the app is gone
p2 = subprocess.Popen([py] if frozen else [py, "-X", "utf8", "-m", "flowbar"], cwd=pkg, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
p2.stdout.readline()
send_state = json.dumps({"cmd": "state", "state": "recording", "title": "در حال شنیدن…", "subtitle": ""})
p2.stdin.write(send_state + "\n"); p2.stdin.flush(); time.sleep(0.5)
p2.stdin.close()
t = time.time()
try:
    rc = p2.wait(timeout=8)
except subprocess.TimeoutExpired:
    p2.kill(); rc = "timeout"
check("closing the standard input ends the bar (no orphan)", rc == 0, f"exit={rc} after {round(time.time() - t, 2)} s")

err = p.stderr.read()
print("stderr:", err.strip()[:600])
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
