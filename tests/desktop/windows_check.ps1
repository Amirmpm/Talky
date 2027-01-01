# Talky on a real Windows machine: the installed app starts, shows the Flow Bar, and types the transcript
# into another window's text box — with screenshots of both, and no network connection of its own.
#
#   pwsh windows_check.ps1 -Exe <installed talky.exe> -Clip <speech.wav> -OutDir <dir>
#
# The app runs with TALKY_FAKE_MIC (the clip as the microphone) and TALKY_TEST_SESSION=1 (one session
# started from outside the window, as a shortcut would start it, six seconds after the app is ready).
# Results: PASS/FAIL lines on stdout and <OutDir>/windows-test.txt; screenshots main-startup.png (the window at start), main.png, bar-*.png,
# target.png.
param([string]$Exe, [string]$Clip, [string]$OutDir)
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force $OutDir | Out-Null
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Windows.Forms
Add-Type @"
using System; using System.Runtime.InteropServices; using System.Text; using System.Collections.Generic;
public static class Win {
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  public struct RECT { public int L, T, R, B; }
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc p, IntPtr l);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern IntPtr GetDesktopWindow();
  [DllImport("user32.dll")] public static extern int GetWindowLong(IntPtr h, int i);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  public static List<IntPtr> Windows() { var l = new List<IntPtr>(); EnumWindows((h, p) => { l.Add(h); return true; }, IntPtr.Zero); return l; }
  public static string Title(IntPtr h) { var sb = new StringBuilder(2048); GetWindowText(h, sb, 2048); return sb.ToString(); }
}
"@
[Win]::SetProcessDPIAware() | Out-Null

$script:results = @()
function Check([string]$name, [bool]$ok, [string]$info = "") {
  $line = if ($ok) { "PASS  $name" } else { "FAIL  $name" }
  if ($info) { $line += " - $info" }
  $script:results += $line
  Write-Host $line
}
function Shot([string]$path, $r) {
  $w = $r.R - $r.L; $h = $r.B - $r.T
  if ($w -le 0 -or $h -le 0) { return $false }
  $bmp = New-Object System.Drawing.Bitmap $w, $h
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($r.L, $r.T, 0, 0, $bmp.Size)
  $bmp.Save($path); $g.Dispose(); $bmp.Dispose()
  return $true
}
function BarWindow() {
  foreach ($h in [Win]::Windows()) {
    $t = [Win]::Title($h)
    if ($t.StartsWith("talky-bar:")) { return $h }
  }
  return [IntPtr]::Zero
}
function MainWindow() {
  foreach ($h in [Win]::Windows()) {
    if ([Win]::Title($h) -eq "Talky" -and [Win]::IsWindowVisible($h)) { return $h }
  }
  return [IntPtr]::Zero
}

# ---- the text box that should receive the transcript --------------------------------------------
$targetText = Join-Path $OutDir "target.txt"
$targetProc = Start-Process pwsh -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "$PSScriptRoot/windows_target.ps1", $targetText) -PassThru
Start-Sleep -Seconds 3

# ---- the app -----------------------------------------------------------------------------------------
$env:TALKY_FAKE_MIC = $Clip
$env:TALKY_TEST_SESSION = "1"
$err = Join-Path $OutDir "app.err"
$p = Start-Process -FilePath $Exe -PassThru -RedirectStandardError $err -RedirectStandardOutput (Join-Path $OutDir "app.out")
$tree = @($p.Id)
$seen = @{}
$ready = $false
$startShot = $false
$t0 = Get-Date
while (((Get-Date) - $t0).TotalSeconds -lt 90) {
  $kids = Get-CimInstance Win32_Process -Filter "ParentProcessId=$($p.Id)" -ErrorAction SilentlyContinue
  $tree = @($p.Id) + @($kids | ForEach-Object { $_.ProcessId }) + @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $kids.ProcessId -contains $_.ParentProcessId } | ForEach-Object { $_.ProcessId })
  if (Test-Path $err) {
    if (Select-String -Path $err -Pattern "talky: test session starting" -Quiet) { break }
    $ready = Select-String -Path $err -Pattern "talky: ready" -Quiet
  }
  # the window as it looks right after the start, before the test session hides it (evidence of the window's design on Windows)
  if ($ready -and -not $startShot) {
    $m = MainWindow
    if ($m -ne [IntPtr]::Zero) {
      $r0 = New-Object Win+RECT
      [Win]::GetWindowRect($m, [ref]$r0) | Out-Null
      if (Shot (Join-Path $OutDir "main-startup.png") $r0) { $startShot = $true }
    }
  }
  Get-NetTCPConnection -ErrorAction SilentlyContinue | Where-Object { $tree -contains $_.OwningProcess -and $_.State -ne "Listen" -and $_.State -ne "Bound" -and $_.RemoteAddress -ne "::" -and $_.RemoteAddress -ne "0.0.0.0" -and $_.RemoteAddress -ne "127.0.0.1" -and $_.RemoteAddress -ne "::1" } | ForEach-Object { $seen["$($_.RemoteAddress):$($_.RemotePort) $($_.State)"] = $_.OwningProcess }
  Start-Sleep -Milliseconds 250
}
$names = $tree | ForEach-Object { (Get-Process -Id $_ -ErrorAction SilentlyContinue).ProcessName } | Where-Object { $_ } | Sort-Object -Unique
Check "the backend becomes ready" $ready ((Get-Content $err -ErrorAction SilentlyContinue | Select-Object -Last 3) -join " | ")
$udp = @(Get-NetUDPEndpoint -ErrorAction SilentlyContinue | Where-Object { $tree -contains $_.OwningProcess } | ForEach-Object { "$($_.LocalAddress):$($_.LocalPort) ($((Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue).ProcessName))" })
# listening and loopback sockets (the WebView's own) and a UDP endpoint the WebView binds are local and listed only
$own = @(Get-NetTCPConnection -ErrorAction SilentlyContinue | Where-Object { $tree -contains $_.OwningProcess -and (Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue).ProcessName -eq "talky" -and $_.State -ne "Listen" -and $_.State -ne "Bound" -and $_.RemoteAddress -ne "::" -and $_.RemoteAddress -ne "0.0.0.0" -and $_.RemoteAddress -ne "127.0.0.1" -and $_.RemoteAddress -ne "::1" } | ForEach-Object { "$($_.RemoteAddress):$($_.RemotePort)" } | Sort-Object -Unique)
$webview = @(Get-NetTCPConnection -ErrorAction SilentlyContinue | Where-Object { $tree -contains $_.OwningProcess -and (Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue).ProcessName -ne "talky" -and $_.State -ne "Listen" -and $_.State -ne "Bound" -and $_.RemoteAddress -ne "::" -and $_.RemoteAddress -ne "0.0.0.0" -and $_.RemoteAddress -ne "127.0.0.1" -and $_.RemoteAddress -ne "::1" } | ForEach-Object { "$((Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue).ProcessName) -> $($_.RemoteAddress):$($_.RemotePort)" } | Sort-Object -Unique)
# the app's own process (talky.exe) must open nothing; what Microsoft's WebView2 runtime does on its own is listed
Check "no internet socket of the app's own process during startup and idle (processes: $($names -join ', '))" ($own.Count -eq 0) ("app: " + ($own -join "; ") + " | WebView runtime: " + ($webview -join "; ") + " | local UDP endpoints: " + ($udp -join ", "))

# ---- the session: the bar shows, the focus stays with the text box, the text arrives -----------------
$main = MainWindow
$barStates = @{}
$barShot = $false
$focusStayed = $null
$barStyle = 0
$sessionT0 = Get-Date
while (((Get-Date) - $sessionT0).TotalSeconds -lt 45) {
  $bar = BarWindow
  if ($bar -ne [IntPtr]::Zero) {
    $t = [Win]::Title($bar)
    $state = $t.Split(":")[1]
    if (-not $barStates.ContainsKey($state)) { $barStates[$state] = $t }
    $barStyle = [Win]::GetWindowLong($bar, -20)
    if ($state -eq "recording" -and -not $barShot) {
      $r = New-Object Win+RECT
      [Win]::GetWindowRect($bar, [ref]$r) | Out-Null
      $barShot = Shot (Join-Path $OutDir "bar-recording.png") $r
      $fg = [Win]::GetForegroundWindow()
      $focusStayed = ($fg -ne $bar)
    }
    if ($state -eq "done" -or $state -eq "error" -or $state -eq "warning") {
      $r = New-Object Win+RECT
      [Win]::GetWindowRect($bar, [ref]$r) | Out-Null
      Shot (Join-Path $OutDir "bar-$state.png") $r | Out-Null
    }
  }
  if ((Test-Path $targetText) -and (Get-Content $targetText -Raw).Length -gt 20) { break }
  if (Test-Path $err) {
    if (Select-String -Path $err -Pattern "talky: test session stopped" -Quiet) { Start-Sleep -Milliseconds 1500; break }
  }
  Start-Sleep -Milliseconds 100
}
Check "the Flow Bar window appears" ($barStates.Count -gt 0) (($barStates.Keys | Sort-Object) -join ", ")
Check "the bar shows the Persian recording title (UTF-8 through the whole chain)" ($barStates.ContainsKey("recording") -and $barStates["recording"].Contains([string][char]0x062F + [char]0x0631 + " " + [char]0x062D + [char]0x0627 + [char]0x0644)) $barStates["recording"]
Check "the bar screenshot was taken" $barShot
# no-activate and click-through come from the window's extended styles; "no taskbar button" is done through the
# taskbar's own interface when the window is shown (it leaves no trace in the styles): the screen shot shows it
$noActivate = 0x08000000; $transparent = 0x20; $topmost = 0x8
Check "the bar is no-activate, click-through and always on top (WS_EX_NOACTIVATE|TRANSPARENT|TOPMOST)" (($barStyle -band $noActivate) -ne 0 -and ($barStyle -band $transparent) -ne 0 -and ($barStyle -band $topmost) -ne 0) ("ex-style 0x{0:X}" -f $barStyle)
Check "the bar did not take the keyboard focus" ($focusStayed -eq $true) "foreground during recording: $([Win]::Title([Win]::GetForegroundWindow()))"
# the final pass and the typing take a moment on the runner: wait for the text rather than sleep
$typed = ""
$typedT0 = Get-Date
while (((Get-Date) - $typedT0).TotalSeconds -lt 30) {
  if (Test-Path $targetText) {
    $typed = Get-Content $targetText -Raw -Encoding UTF8
    if ($typed.Length -gt 20) { break }
  }
  Start-Sleep -Milliseconds 250
}
$screen = New-Object Win+RECT
[Win]::GetWindowRect([Win]::GetDesktopWindow(), [ref]$screen) | Out-Null
Shot (Join-Path $OutDir "screen-after-typing.png") $screen | Out-Null
Check "the transcript was typed into the foreground text box" ($typed.Trim().Length -ge 20) ("typed: '" + $typed.Trim() + "' | foreground now: " + [Win]::Title([Win]::GetForegroundWindow()) + " | app log: " + ((Get-Content $err -ErrorAction SilentlyContinue | Select-String "talky: typing") -join " | ") + ")")
if ($main -ne [IntPtr]::Zero) {
  $r = New-Object Win+RECT
  [Win]::GetWindowRect($main, [ref]$r) | Out-Null
  Check "the main window screenshot was taken" (Shot (Join-Path $OutDir "main.png") $r) "$($r.L),$($r.T) $($r.R - $r.L)x$($r.B - $r.T)"
} else {
  Check "the main window exists" $false
}
$target = [Win]::Windows() | Where-Object { [Win]::Title($_) -eq "Talky test target" } | Select-Object -First 1
if ($target) {
  $r = New-Object Win+RECT
  [Win]::GetWindowRect($target, [ref]$r) | Out-Null
  Shot (Join-Path $OutDir "target.png") $r | Out-Null
}

# ---- the automatic update check: about 15 s after the start the app asks GitHub for the latest release;
# it must be the only connection the app makes on its own (the addresses GitHub's servers resolve to) ----
# GitHub's addresses rotate between answers: they are collected the whole time, and an address is also
# accepted when its reverse lookup ends with github.com or githubusercontent.com
$github = @{}
function Resolve-GitHub {
  foreach ($h in "github.com", "api.github.com", "objects.githubusercontent.com") {
    foreach ($type in "A", "AAAA") {
      try { (Resolve-DnsName $h -Type $type -ErrorAction Stop | Where-Object { $_.IPAddress }).IPAddress | ForEach-Object { $github["$_"] = $true } } catch {}
    }
  }
}
function Test-GitHubAddress([string]$ip) {
  if ($github.ContainsKey($ip)) { return $true }
  try { return ([System.Net.Dns]::GetHostEntry($ip).HostName -match "(^|\.)(github\.com|githubusercontent\.com)$") } catch { return $false }
}
Resolve-GitHub
$updateT0 = Get-Date
$after = @{}
$logged = $false
while (((Get-Date) - $updateT0).TotalSeconds -lt 45) {
  Resolve-GitHub
  Get-NetTCPConnection -ErrorAction SilentlyContinue | Where-Object { $tree -contains $_.OwningProcess -and $_.State -ne "Listen" -and $_.State -ne "Bound" -and $_.RemoteAddress -ne "::" -and $_.RemoteAddress -ne "0.0.0.0" -and $_.RemoteAddress -ne "127.0.0.1" -and $_.RemoteAddress -ne "::1" } | ForEach-Object { $after["$($_.RemoteAddress):$($_.RemotePort) $($_.State)"] = $_.RemoteAddress }
  if ((Test-Path $err) -and (Select-String -Path $err -Pattern "talky: (automatic update check|no update|update found|update check failed)" -Quiet)) { $logged = $true; break }
  Start-Sleep -Milliseconds 500
}
Start-Sleep -Seconds 3
Get-NetTCPConnection -ErrorAction SilentlyContinue | Where-Object { $tree -contains $_.OwningProcess -and $_.State -ne "Listen" -and $_.State -ne "Bound" -and $_.RemoteAddress -ne "::" -and $_.RemoteAddress -ne "0.0.0.0" -and $_.RemoteAddress -ne "127.0.0.1" -and $_.RemoteAddress -ne "::1" } | ForEach-Object { $after["$($_.RemoteAddress):$($_.RemotePort) $($_.State)"] = $_.RemoteAddress }
$foreign = @($after.Values | Sort-Object -Unique | Where-Object { -not (Test-GitHubAddress $_) })
$updaterLog = (Get-Content $err -ErrorAction SilentlyContinue | Select-String "talky: (automatic update check|no update|update found|update check failed)") -join " | "
Check "the automatic update check asks GitHub, and nothing else is contacted" ($logged -and $foreign.Count -eq 0) ("connections: " + (($after.Keys | Sort-Object) -join "; ") + " | other addresses: " + ($foreign -join ", ") + " | " + $updaterLog)

Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
Stop-Process -Id $targetProc.Id -Force -ErrorAction SilentlyContinue
$lines = @("Talky on Windows: $($script:results.Count) checks, $(@($script:results | Where-Object { $_.StartsWith("PASS") }).Count) passed", "") + $script:results + @("", "stderr (last lines):") + @(Get-Content $err -ErrorAction SilentlyContinue | Select-Object -Last 15)
$lines | Set-Content (Join-Path $OutDir "windows-test.txt") -Encoding UTF8
if (@($script:results | Where-Object { $_.StartsWith("FAIL") }).Count -gt 0) { exit 1 }
exit 0
