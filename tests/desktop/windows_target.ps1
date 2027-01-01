# A text box in the foreground for Talky's build test on Windows: whatever the app types lands here and is
# written to the given file every 200 ms, so the test can read it.
#   pwsh windows_target.ps1 <text-file> [lifetime seconds]
param([string]$TextFile, [int]$Seconds = 120)
Add-Type -AssemblyName System.Windows.Forms
$form = New-Object System.Windows.Forms.Form
$form.Text = "Talky test target"
$form.Width = 700; $form.Height = 300; $form.StartPosition = "CenterScreen"
$box = New-Object System.Windows.Forms.TextBox
$box.Multiline = $true; $box.Width = 660; $box.Height = 200; $box.Font = "Consolas, 12"
$form.Controls.Add($box)
$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 200
$script:box = $box; $script:TextFile = $TextFile
# the Timer's event is Tick (its handler runs in another scope: the variables are read from the script's)
$timer.Add_Tick({
    try { [System.IO.File]::WriteAllText($script:TextFile, $script:box.Text, (New-Object System.Text.UTF8Encoding $false)) } catch {}
})
$form.Add_Shown({ $box.Focus() | Out-Null; $form.Add_Activated({ $box.Focus() | Out-Null }) })
$form.TopMost = $false
$timer.Start()
$form.Add_Load({ $form.Activate() | Out-Null })
$kill = New-Object System.Windows.Forms.Timer
$kill.Interval = $Seconds * 1000
$kill.Add_Tick({ $form.Close() })
$kill.Start()
[System.Windows.Forms.Application]::Run($form)
