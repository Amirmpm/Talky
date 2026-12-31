#!/usr/bin/env bash
# Build the Flow Bar for Linux into desktop/flowbar/dist/talky-flowbar/talky-flowbar (Python runtime and
# PySide6 bundled). Used for the Linux package and for local testing; needs python3-venv on the machine.
set -euo pipefail
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt pyinstaller
EXC=""
for m in PySide6.QtWebEngineCore PySide6.QtWebEngineWidgets PySide6.QtWebEngineQuick PySide6.QtQuick PySide6.QtQml PySide6.QtMultimedia \
  PySide6.QtNetwork PySide6.QtSql PySide6.QtTest PySide6.QtXml PySide6.QtOpenGL PySide6.QtPrintSupport PySide6.QtCharts PySide6.QtDataVisualization \
  PySide6.Qt3DCore PySide6.Qt3DRender PySide6.QtDesigner PySide6.QtHelp PySide6.QtLocation PySide6.QtPositioning PySide6.QtRemoteObjects \
  PySide6.QtScxml PySide6.QtSensors PySide6.QtSerialPort PySide6.QtStateMachine PySide6.QtTextToSpeech PySide6.QtWebChannel PySide6.QtWebSockets \
  PySide6.QtHttpServer PySide6.QtPdf tkinter; do EXC="$EXC --exclude-module $m"; done
# shellcheck disable=SC2086
.venv/bin/python -m PyInstaller --noconfirm --clean --onedir --windowed --name talky-flowbar --paths . $EXC flowbar_entry.py
# the app bundles ONE archive (the Tauri AppImage bundler deploys every .so it finds in a resources
# directory, which the bundled Python/Qt libraries would confuse); the app unpacks it once at the first start
tar -C dist -czf dist/talky-flowbar.tar.gz talky-flowbar
echo "Flow Bar built: $(pwd)/dist/talky-flowbar/talky-flowbar ($(du -sh dist/talky-flowbar | cut -f1)), archive dist/talky-flowbar.tar.gz ($(du -sh dist/talky-flowbar.tar.gz | cut -f1))"
