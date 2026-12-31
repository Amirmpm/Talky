#!/usr/bin/env bash
# Headless end-to-end self-test of the Linux desktop app: starts Xvfb, launches the built binary with a fake
# microphone (TALKY_FAKE_MIC reads a WAV at the microphone's pace), starts and stops a recording through the
# global toggle shortcut (xdotool) and checks the transcript the recorder logs.
#
# Requirements: Xvfb, xdotool, the WAV clip and a directory with the English pack + auxiliary files.
#   TALKY_BIN=/path/talky TALKY_MODELS=/dir TALKY_CLIP=/path/clip.wav bash desktop/selftest.sh
set -euo pipefail
BIN=${TALKY_BIN:?set TALKY_BIN}; MODELS=${TALKY_MODELS:?set TALKY_MODELS}; CLIP=${TALKY_CLIP:?set TALKY_CLIP}
for f in en-ru-uk.tzf tinylid.bin silero_vad.onnx tinypar.tpar; do [ -s "$MODELS/$f" ] || { echo "missing $MODELS/$f" >&2; exit 2; }; done
[ -x "$BIN" ] || { echo "not executable: $BIN" >&2; exit 2; }
export HOME=$(mktemp -d)
mkdir -p "$HOME/.local/share/Talky/models" "$HOME/.config/Talky"
echo '{"ui": "en", "onboarded": true}' > "$HOME/.config/Talky/settings.json"   # English interface: the first auto recording starts with the English pack
cp "$MODELS"/* "$HOME/.local/share/Talky/models/"
LOG=$(mktemp)
export DISPLAY=:99
Xvfb :99 -screen 0 1280x900x24 -nolisten tcp >/dev/null 2>&1 &
XVFB_PID=$!
APP_PID=""
cleanup() { [ -n "$APP_PID" ] && kill "$APP_PID" 2>/dev/null || true; kill "$XVFB_PID" 2>/dev/null || true; }
trap cleanup EXIT
sleep 2
# CI containers usually cannot create user namespaces; these only affect the test environment
export WEBKIT_DISABLE_COMPOSITING_MODE=1 WEBKIT_DISABLE_DMABUF_RENDERER=1 WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS=1 GDK_BACKEND=x11
TALKY_FAKE_MIC="$CLIP" "$BIN" >"$LOG" 2>&1 &
APP_PID=$!
# wait until the backend reports ready (tray + shortcuts registered), up to 90 s
for i in $(seq 1 90); do
  grep -q "^talky: ready" "$LOG" && break
  kill -0 "$APP_PID" 2>/dev/null || { echo "the app exited early; log:"; cat "$LOG"; exit 1; }
  sleep 1
done
grep -q "^talky: ready" "$LOG" || { echo "the app did not become ready in 90 s; log:"; cat "$LOG"; exit 1; }
echo "app ready after ${i} s; windows: $(xdotool search --name Talky 2>/dev/null | wc -l)"
sleep 2
xdotool key --clearmodifiers ctrl+alt+r     # start (global toggle shortcut)
sleep 9                                     # stop before the 11 s clip ends: the stop is the shortcut's
xdotool key --clearmodifiers ctrl+alt+r     # stop
sleep 4
kill "$APP_PID" 2>/dev/null || true; APP_PID=""
echo "--- recorder log:"; grep -E "^\[fake mic\]|^recording " "$LOG" || true
if grep -qE "^recording 1: [0-9.]+s audio, [0-9]+ words, lang en: And so my fellow Americans" "$LOG"; then
  echo "SELFTEST OK: recording via the global shortcut produced the expected transcript"; exit 0
fi
echo "SELFTEST FAILED" >&2; echo "--- full log:"; cat "$LOG"; exit 1
