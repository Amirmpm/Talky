# Build the Flow Bar for Windows into desktop/flowbar/dist/flowbar/talky-flowbar.exe with the Python runtime
# and PySide6 bundled (users do not need Python). Run on Windows from desktop/flowbar:
#   powershell -ExecutionPolicy Bypass -File build_windows.ps1
# Requirements: Python 3.11+ for Windows (python.org) on PATH. Everything else is installed here into .venv.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path .venv)) { python -m venv .venv }
& .venv\Scripts\python.exe -m pip install -q --upgrade pip
& .venv\Scripts\python.exe -m pip install -q -r requirements.txt pyinstaller
$excludes = @("PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick", "PySide6.QtQuick", "PySide6.QtQml",
  "PySide6.QtMultimedia", "PySide6.QtNetwork", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtXml", "PySide6.QtOpenGL", "PySide6.QtPrintSupport",
  "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.QtDesigner", "PySide6.QtHelp",
  "PySide6.QtLocation", "PySide6.QtPositioning", "PySide6.QtRemoteObjects", "PySide6.QtScxml", "PySide6.QtSensors", "PySide6.QtSerialPort",
  "PySide6.QtStateMachine", "PySide6.QtTextToSpeech", "PySide6.QtWebChannel", "PySide6.QtWebSockets", "PySide6.QtHttpServer", "PySide6.QtPdf", "tkinter")
$args = @("-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--windowed", "--name", "talky-flowbar", "--paths", ".", "--exclude-module", "tkinter")
foreach ($m in $excludes) { $args += @("--exclude-module", $m) }
$args += @("flowbar_entry.py")
& .venv\Scripts\python.exe @args
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
# the app bundles ONE archive (the app unpacks it once at the first start)
if (Test-Path dist\talky-flowbar.tar.gz) { Remove-Item dist\talky-flowbar.tar.gz }
tar -C dist -czf dist\talky-flowbar.tar.gz talky-flowbar
if ($LASTEXITCODE -ne 0) { throw "packing the Flow Bar failed" }
Write-Host ""
Write-Host "Flow Bar built: desktop/flowbar/dist/talky-flowbar/talky-flowbar.exe (archive dist\talky-flowbar.tar.gz)"
Get-ChildItem dist\talky-flowbar -Recurse -File | Measure-Object -Property Length -Sum | ForEach-Object { "size: {0:N0} MB" -f ($_.Sum / 1MB) }
