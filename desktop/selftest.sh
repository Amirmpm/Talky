#!/usr/bin/env bash
# Headless end-to-end self-test of the Linux desktop app: launches the built binary under Xvfb with a fake
# microphone (TALKY_FAKE_MIC reads a WAV at the microphone's pace), starts and stops a recording through the
# global toggle shortcut and checks the transcript the recorder logs.
#
# Requirements: xvfb-run, xdotool, the WAV clip and a directory with the English pack + auxiliary files.
#   TALKY_BIN=/path/talky TALKY_MODELS=/dir TALKY_CLIP=/path/jfk16k-or-48k.wav bash desktop/selftest.sh
set -euo pipefail
BIN=${TALKY_BIN:?set TALKY_BIN}; MODELS=${TALKY_MODELS:?set TALKY_MODELS}; CLIP=${TALKY_CLIP:?set TALKY_CLIP}
for f in en-ru-uk.tzf tinylid.bin silero_vad.onnx tinypar.tpar; do [ -s "$MODELS/$f" ] || { echo "missing $MODELS/$f" >&2; exit 2; }; done
export HOME=$(mktemp -d)
mkdir -p "$HOME/.local/share/Talky"
cp "$MODELS"/* "$HOME/.local/share/Talky/" 2>/dev/null || true
mkdir -p "$HOME/.local/share/Talky/models" && mv "$HOME/.local/share/Talky"/*.tzf "$HOME/.local/share/Talky"/*.bin "$HOME/.local/share/Talky"/*.onnx "$HOME/.local/share/Talky"/*.tpar "$HOME/.local/share/Talky/models/"
LOG=$(mktemp)
TALKY_FAKE_MIC="$CLIP" xvfb-run -a -s "-screen 0 1280x900x24" "$BIN" >"$LOG" 2>&1 &
PID=$!
trap 'kill $PID 2>/dev/null || true' EXIT
export DISPLAY=${DISPLAY:-:99}
# xvfb-run picks a display; find it from the process if DISPLAY was unset
if ! xdpyinfo >/dev/null 2>&1; then
  D=$(ps -o args= -p "$(pgrep -n Xvfb)" | sed -n 's/.*Xvfb :\([0-9]*\).*/\1/p'); export DISPLAY=":$D"
fi
sleep 6
xdotool key --clearmodifiers ctrl+alt+r     # start (global toggle shortcut)
sleep 15                                    # the clip is ~11 s
xdotool key --clearmodifiers ctrl+alt+r     # stop
sleep 4
kill $PID 2>/dev/null || true
echo "--- recorder log:"; grep -E "^\[fake mic\]|^recording " "$LOG" || true
if grep -qE "^recording 1: [0-9.]+s audio, [0-9]+ words, lang en: And so my fellow American" "$LOG"; then
  echo "SELFTEST OK: recording via the global shortcut produced the expected transcript"; exit 0
fi
echo "SELFTEST FAILED" >&2; exit 1
