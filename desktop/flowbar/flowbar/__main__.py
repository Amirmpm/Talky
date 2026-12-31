"""Process entry: the Flow Bar driven by the Talky desktop app over its standard input.

One JSON object per line arrives on stdin (UTF-8):
  {"cmd": "state", "state": "recording" | "busy" | "done" | "info" | "warning" | "error" | "hidden",
   "title": "optional", "subtitle": "optional", "words": 12, "sticky": true}
  {"cmd": "level", "v": 0.42}          the microphone level, 0..1 (the wave follows it)
  {"cmd": "quit"}
`sticky` keeps a state up (it is re-announced while it lasts) for states of unknown length such as
"getting ready"; the other states linger as designed and then fade.
The bar answers with {"event": "ready"} when its window can be shown, and {"event": "exit"} before it
leaves. When the standard input closes (the app is gone) the bar leaves too.
"""
import json
import os
import sys
import threading

from PySide6.QtCore import QCoreApplication, QObject, QTimer, Qt, Signal
from PySide6.QtWidgets import QApplication

from .flow import RecordingBar

DEFAULTS = {  # the bar's own texts when the app sends none
    "recording": ("در حال شنیدن…", ""),
    "busy": ("در حال نوشتن متن…", "چند لحظه صبر کنید"),
    "info": ("", ""),
}
STICKY_EVERY_MS = 3000  # shorter than the shortest linger, so a sticky state never starts to fade


def _stdin():
    if sys.stdin is not None:
        return sys.stdin
    # a windowed build without a console: the pipe the parent handed over is still file descriptor 0
    return open(0, "r", encoding="utf-8", errors="replace", closefd=False)


def _emit(obj):
    try:
        sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
        sys.stdout.flush()
    except Exception:
        pass


class _Bridge(QObject):
    """Lets the reader thread ask the GUI thread to quit (quit() only acts on the calling thread's loop)."""
    quit_requested = Signal()


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)  # the bar hides and shows; that is not "quit"
    level = {"v": 0.0}
    bar = RecordingBar(level_source=lambda: level["v"])
    bridge = _Bridge()
    bridge.quit_requested.connect(QCoreApplication.quit, Qt.QueuedConnection)

    # a sticky state is re-announced until another state (or a hide) replaces it
    sticky = {"state": None, "title": "", "subtitle": ""}

    def reannounce():
        s = sticky["state"]
        if s:
            bar.request.emit(s, sticky["title"], sticky["subtitle"])

    keepalive = QTimer()
    keepalive.setInterval(STICKY_EVERY_MS)
    keepalive.timeout.connect(reannounce)
    keepalive.start()  # ticks in the GUI thread; it only re-announces while a sticky state is set

    def reader():
        try:
            stream = _stdin()
        except Exception:
            bridge.quit_requested.emit()
            return
        try:
            for line in stream:
                line = line.strip()
                if not line:
                    continue
                try:
                    m = json.loads(line)
                except ValueError:
                    continue
                cmd = m.get("cmd")
                if cmd == "level":
                    try:
                        level["v"] = max(0.0, float(m.get("v", 0.0)))
                    except (TypeError, ValueError):
                        pass
                elif cmd == "state":
                    st = str(m.get("state", "hidden"))
                    title, sub = m.get("title"), m.get("subtitle")
                    if st == "done" and title is None:
                        bar.done(int(m.get("words") or 0))
                        sticky["state"] = None
                        continue
                    if not title:
                        title, sub0 = DEFAULTS.get(st, ("", ""))
                        sub = sub if sub is not None else sub0
                    if m.get("sticky") and st not in ("hidden", "done"):
                        sticky.update(state=st, title=title or "", subtitle=sub or "")
                    else:
                        sticky["state"] = None
                    bar.request.emit(st, title or "", sub or "")
                elif cmd == "quit":
                    bridge.quit_requested.emit()
                    return
                elif cmd == "ping":
                    _emit({"event": "pong"})
        except Exception:
            pass
        finally:
            bridge.quit_requested.emit()  # the app is gone: the bar goes with it

    threading.Thread(target=reader, name="talky-ipc", daemon=True).start()
    _emit({"event": "ready"})
    code = app.exec()
    _emit({"event": "exit", "code": code})
    return code


if __name__ == "__main__":
    os._exit(main())
