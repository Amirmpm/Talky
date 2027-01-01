# Builds the Talky Windows installer on your own PC (no administrator rights needed).
# The short guide with the links and the steps: desktop/BUILD-WINDOWS.fa.md (Persian) or desktop/README.md (English).
#
#   powershell -ExecutionPolicy Bypass -File desktop\build-windows.ps1
#   powershell -ExecutionPolicy Bypass -File desktop\build-windows.ps1 -Run   # builds, installs and starts Talky
#
# Needed once: Rust (MSVC toolchain, https://rustup.rs), Visual Studio Build Tools with "Desktop development with C++",
# Node.js 22 (https://nodejs.org), Git for Windows, and the WebView2 Runtime (already in Windows 11 and recent Windows 10).
param(
    [switch]$Run
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $root
$tauriDir = Join-Path $root "desktop\src-tauri"

function Fail([string]$message) {
    Write-Host ""
    Write-Host "STOPPED: $message" -ForegroundColor Red
    exit 1
}
function Need([string]$command, [string]$hint) {
    if (-not (Get-Command $command -ErrorAction SilentlyContinue)) { Fail "'$command' was not found. $hint" }
}

Write-Host "Talky - Windows build" -ForegroundColor Cyan
Write-Host "folder: $root"
Need rustc "Install Rust from https://rustup.rs (the default MSVC toolchain), close and reopen PowerShell, then run this script again."
Need cargo "Install Rust from https://rustup.rs."
Need rustup "Install Rust from https://rustup.rs."
Need node "Install Node.js 22 LTS from https://nodejs.org."
Need git "Install Git for Windows from https://git-scm.com/download/win."

$toolchain = (& rustup show active-toolchain 2>$null) -join " "
if ($toolchain -notmatch "msvc") { Fail "Rust uses the GNU toolchain ($toolchain). Run:  rustup default stable-x86_64-pc-windows-msvc" }
Write-Host "Rust: $toolchain"

$nodeVersion = (& node --version)
Write-Host "Node: $nodeVersion"

# the desktop copies of the shared web modules must equal the originals (desktop/sync.js keeps them in step)
& node desktop\sync.js --check
if ($LASTEXITCODE -ne 0) { Fail "desktop\sync.js --check failed: the shared modules (app.css, i18n.js, transcript.js) differ between the website and the desktop app. Run:  node desktop\sync.js" }

# a local build gets no updater package: that is signed with the release key, which only the release workflow has
$localConfig = Join-Path $tauriDir "tauri.local.conf.json"
Set-Content -Path $localConfig -Value '{"bundle":{"createUpdaterArtifacts":false}}' -Encoding ASCII
try {
    Write-Host ""
    Write-Host "Building (the first time it downloads the Rust crates and takes 10-30 minutes)..." -ForegroundColor Cyan
    & npx -y "@tauri-apps/cli@^2" build --bundles nsis --config $localConfig
    if ($LASTEXITCODE -ne 0) {
        Write-Host ""
        Write-Host "If the error mentions 'link.exe', 'MSVC' or 'Windows SDK': install Visual Studio Build Tools with the" -ForegroundColor Yellow
        Write-Host "'Desktop development with C++' workload (https://visualstudio.microsoft.com/visual-studio-build-tools/), then run this script again." -ForegroundColor Yellow
        Fail "the build failed (see the messages above)."
    }
} finally {
    Remove-Item $localConfig -ErrorAction SilentlyContinue
}

# the version of the app being built (desktop/src-tauri/tauri.conf.json)
$conf = Get-Content (Join-Path $tauriDir "tauri.conf.json") -Raw | ConvertFrom-Json
$version = $conf.version
$bundleDir = Join-Path $tauriDir "target\release\bundle\nsis"
$installer = Get-ChildItem $bundleDir -Filter "*-setup.exe" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $installer) { Fail "no installer was found in $bundleDir" }

$size = [math]::Round($installer.Length / 1MB, 1)
Write-Host ""
Write-Host "Ready: Talky $version" -ForegroundColor Green
Write-Host "installer: $($installer.FullName)  ($size MB)"
Write-Host "program:  $tauriDir\target\release\talky.exe  (runs without installing)"
Write-Host "A build from your own PC is not signed, so SmartScreen asks once: click 'More info' > 'Run anyway'."

if ($Run) {
    Write-Host ""
    Write-Host "Installing silently (per user, like the app's own updater) and starting Talky..." -ForegroundColor Cyan
    $process = Start-Process -FilePath $installer.FullName -ArgumentList "/S" -PassThru -Wait
    Write-Host "installer exit code: $($process.ExitCode)"
    $exe = Join-Path $env:LOCALAPPDATA "Talky\talky.exe"
    if (-not (Test-Path $exe)) { $exe = (Get-ChildItem (Join-Path $env:LOCALAPPDATA "Talky") -Recurse -Filter "talky.exe" -ErrorAction SilentlyContinue | Select-Object -First 1).FullName }
    if ($exe) { Start-Process $exe } else { Write-Host "Talky was installed; start it from the Start menu." }
} else {
    Start-Process explorer.exe -ArgumentList "/select,`"$($installer.FullName)`""
}
