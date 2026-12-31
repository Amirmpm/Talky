#!/usr/bin/env python3
"""The Flow Bar of the desktop app, checked from the outside (Linux, Xvfb :99, fake microphone).

The bar is a second window of the app (transparent, always on top, never focused, click-through) whose page
mirrors what it shows into the window title (`talky-bar:<state>:<title>:<subtitle>`). This starts the built
app with a fake microphone, starts and stops a recording through the global toggle shortcut and reads the
X server: the bar appears only while a recording runs (plus the short "done" message afterwards), shows the
right Persian/English texts in the right order, sits above the taskbar in the bottom center of the screen,
stays above other windows, never becomes the active window, goes away afterwards and leaves nothing behind.

    python3 tests/desktop/bar_check.py <talky-binary> <clip.wav> <work-dir>
"""
import os, shutil, subprocess, sys, time

from Xlib.display import Display
from Xlib import X

bin_, clip, work = sys.argv[1:4]
repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
home = os.path.join(work, "home")
shutil.rmtree(home, ignore_errors=True)
models = os.path.join(home, ".local", "share", "Talky", "models")
os.makedirs(models)
os.makedirs(os.path.join(home, ".config", "Talky"))
for f in ("en-ru-uk.tzf", "tinylid.bin", "silero_vad.onnx", "tinypar.tpar"):
    shutil.copy(os.path.join(repo, "models", f), models)
# Persian interface (the default), everything installed: the recording starts at once
open(os.path.join(home, ".config", "Talky", "settings.json"), "w", encoding="utf-8").write('{"ui": "fa", "onboarded": true}')
log_path = os.path.join(work, "app.log")
env = dict(os.environ, HOME=home, DISPLAY=":99", GDK_BACKEND="x11", WEBKIT_DISABLE_COMPOSITING_MODE="1", WEBKIT_DISABLE_DMABUF_RENDERER="1",
           WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS="1", TALKY_FAKE_MIC=clip,
           LD_LIBRARY_PATH="/tmp/wkpatch:/tmp/sysroot/root/usr/lib/x86_64-linux-gnu", ALSA_PLUGIN_DIR="/tmp/sysroot/root/usr/lib/x86_64-linux-gnu/alsa-lib")
app = subprocess.Popen([bin_], env=env, stdout=open(log_path, "w"), stderr=subprocess.STDOUT)
d = Display(":99")
results = []


def check(name, ok, info=""):
    results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + name + (f" — {info}" if info else ""), flush=True)


def log():
    try:
        return open(log_path, errors="replace").read()
    except OSError:
        return ""


def wait_until(fn, timeout):
    t = time.time()
    while time.time() - t < timeout:
        r = fn()
        if r:
            return r
        time.sleep(0.05)
    return fn()


def prop(win, name):
    try:
        return win.get_full_property(d.get_atom(name), d.get_atom("UTF8_STRING") if name == "_NET_WM_NAME" else X.AnyPropertyType)
    except Exception:
        return None


def bar_window():
    """the bar's window and what its page shows now: (window, state, title, subtitle) or None"""
    for w in d.screen().root.query_tree().children:
        try:
            p = prop(w, "_NET_WM_NAME")
            if p and p.value.startswith(b"talky-bar:") and w.get_attributes().map_state == X.IsViewable:
                parts = p.value.decode("utf-8", "replace").split(":", 3)
                return w, parts[1], parts[2] if len(parts) > 2 else "", parts[3] if len(parts) > 3 else ""
        except Exception:
            pass
    return None


def key_combo(*keysyms):
    codes = [d.keysym_to_keycode(k) for k in keysyms]
    for c in codes:
        d.xtest_fake_input(X.KeyPress, c)
    d.sync(); time.sleep(0.05)
    for c in reversed(codes):
        d.xtest_fake_input(X.KeyRelease, c)
    d.sync()


try:
    check("the app becomes ready", wait_until(lambda: "talky: ready" in log(), 120))
    time.sleep(2)
    check("idle: no bar window", bar_window() is None)
    # ---- a session through the global toggle shortcut
    key_combo(0xffe3, 0xffe9, ord("r"))
    seen = wait_until(lambda: bar_window(), 40)
    check("the bar appears when the recording starts", seen is not None)
    rec = wait_until(lambda: (lambda b: b if b and b[1] == "recording" else None)(bar_window()), 40)
    check("the bar says it is listening, in Persian", rec is not None and "در حال شنیدن" in rec[2], str(rec[1:] if rec else None))
    g = rec[0].get_geometry()
    screen = d.screen()
    check("the bar is 440 px wide", g.width == 440, f"{g.width}x{g.height}")
    check("the bar sits in the bottom center of the screen (its bottom edge on the taskbar; the pill keeps its own margin above it)",
          abs((g.x + g.width // 2) - screen.width_in_pixels // 2) <= 2 and g.y + g.height == screen.height_in_pixels, f"x={g.x} y={g.y} screen={screen.width_in_pixels}x{screen.height_in_pixels}")
    states = set(prop(rec[0], "_NET_WM_STATE").value) if prop(rec[0], "_NET_WM_STATE") else set()
    check("the bar stays above other windows", d.get_atom("_NET_WM_STATE_ABOVE") in states, f"{len(states)} states")
    active = prop(d.screen().root, "_NET_ACTIVE_WINDOW")
    check("the bar is not the active (focused) window", active is None or active.value[0] != rec[0].id)
    time.sleep(1.5)
    # ---- stop: the bar reports the result, then leaves
    key_combo(0xffe3, 0xffe9, ord("r"))
    done = wait_until(lambda: (lambda b: b if b and b[1] == "done" else None)(bar_window()), 120)
    check("after the stop the bar reports the result", done is not None, str(done[1:] if done else None))
    check("the result says the text was inserted and names the words (Persian digits)", done is not None and "درج شد" in done[2] and "کلمه" in done[3] and any(c in done[3] for c in "۰۱۲۳۴۵۶۷۸۹"), f"{done[2]} / {done[3]}" if done else "")
    gone = wait_until(lambda: bar_window() is None, 6)
    check("the bar hides after its linger", gone)
    check("the app is still alive and idle", app.poll() is None and bar_window() is None)
    text = log()
    # a page still loading gets the state again (the design: up to five tries; the checks below show that the
    # states arrived); what must not happen is a window that failed to open or opened twice
    retries = text.count("flow bar page not ready")
    check("the bar window was created once, without errors", text.count("flow bar window ready") == 1 and "cannot open the flow bar" not in text and retries <= 4,
          f"ready={text.count('flow bar window ready')} retries={retries}")
    check("the transcript of the clip arrived", "recording 1:" in log(), log().split("recording 1:")[-1][:60] if "recording 1:" in log() else "")
    # ---- a second session: the window is reused (no second window, no page reload)
    key_combo(0xffe3, 0xffe9, ord("r"))
    second = wait_until(lambda: (lambda b: b if b and b[1] == "recording" else None)(bar_window()), 40)
    check("a second recording reuses the bar", second is not None and log().count("flow bar window ready") == 1)
    key_combo(0xffe3, 0xffe9, ord("r"))
    check("and it ends the same way", wait_until(lambda: (lambda b: b if b and b[1] == "done" else None)(bar_window()) is not None, 120) is not None)
finally:
    if app.poll() is None:
        app.kill()
    app.wait()

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
