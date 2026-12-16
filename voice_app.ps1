# Small window with Run / Stop for the "open AVENGERS" listener.
# Put its icon on the desktop once:  powershell -ExecutionPolicy Bypass -File .\voice_app.ps1 -Install
param([switch]$Install)
if ($Install) {
    $link = Join-Path ([Environment]::GetFolderPath('Desktop')) 'AVENGERS Voice.lnk'
    $s = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
    $s.TargetPath = 'powershell.exe'
    $s.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$PSCommandPath`""
    $s.WorkingDirectory = $PSScriptRoot
    $s.IconLocation = "$env:SystemRoot\System32\SndVol.exe,0"
    $s.WindowStyle = 7
    $s.Save()
    Write-Host 'Done. Double-click "AVENGERS Voice" on your desktop.'
    exit
}
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()
$wake = Join-Path $PSScriptRoot 'install_wake.ps1'

function Color($r, $g, $b) { [System.Drawing.Color]::FromArgb($r, $g, $b) }
function Running { [bool](Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object { $_.CommandLine -like '*wake_listener.ps1*' }) }

$form = New-Object System.Windows.Forms.Form -Property @{ Text = 'AVENGERS Voice'; ClientSize = '320,290'; StartPosition = 'CenterScreen'
    FormBorderStyle = 'FixedSingle'; MaximizeBox = $false; BackColor = (Color 7 16 32); ForeColor = 'White' }
$status = New-Object System.Windows.Forms.Label -Property @{ Bounds = '20,20,280,40'; TextAlign = 'MiddleCenter'
    Font = New-Object System.Drawing.Font('Segoe UI', 14, [System.Drawing.FontStyle]::Bold) }
$button = New-Object System.Windows.Forms.Button -Property @{ Bounds = '60,80,200,70'; FlatStyle = 'Flat'; ForeColor = 'White'
    Font = New-Object System.Drawing.Font('Segoe UI', 18, [System.Drawing.FontStyle]::Bold) }
$hint = New-Object System.Windows.Forms.Label -Property @{ Bounds = '20,165,280,50'; TextAlign = 'MiddleCenter'; ForeColor = (Color 147 166 200)
    Font = New-Object System.Drawing.Font('Segoe UI', 9) }
$heard = New-Object System.Windows.Forms.Label -Property @{ Bounds = '10,220,300,60'; TextAlign = 'MiddleCenter'; ForeColor = (Color 255 193 77)
    Font = New-Object System.Drawing.Font('Segoe UI', 9) }
$form.Controls.AddRange(@($status, $button, $hint, $heard))
$note = Join-Path $env:TEMP 'avengers_heard.txt'
$timer = New-Object System.Windows.Forms.Timer -Property @{ Interval = 1000 }
$timer.Add_Tick({
    if (Test-Path $note) { $heard.Text = "Last heard: $(Get-Content $note -ErrorAction SilentlyContinue)" }
    else { $heard.Text = 'Nothing heard yet. Close AVENGERS first, then speak.' }
})
$timer.Start()

function Refresh-View {
    if (Running) {
        $status.Text = 'Voice is RUNNING'; $status.ForeColor = Color 67 224 140
        $button.Text = 'STOP'; $button.BackColor = Color 190 20 45
        $hint.Text = 'You can close this window. Say "open AVENGERS".'
    } else {
        $status.Text = 'Voice is OFF'; $status.ForeColor = Color 147 166 200
        $button.Text = 'RUN'; $button.BackColor = Color 18 85 196
        $hint.Text = 'Press RUN to start listening in the background.'
    }
}

$button.Add_Click({
    $button.Enabled = $false
    $problem = ''
    try {
        if (Running) { & $wake -Remove } else { & $wake }
        Start-Sleep -Seconds 2
    } catch { $problem = "$_" }
    Refresh-View
    if ($problem) { [System.Windows.Forms.MessageBox]::Show($problem, 'AVENGERS Voice') | Out-Null }
    elseif ($button.Text -eq 'RUN' -and $LASTEXITCODE -eq 1) {
        [System.Windows.Forms.MessageBox]::Show('Add English speech in Windows Settings > Time & language > Speech.', 'AVENGERS Voice') | Out-Null
    }
    $button.Enabled = $true
})
# double-clicking the icon starts listening straight away (this also restarts an older listener)
$form.Add_Shown({
    $status.Text = 'Starting...'
    $form.Refresh()
    if (Test-Path $note) { Remove-Item $note -ErrorAction SilentlyContinue }
    try { & $wake; Start-Sleep -Seconds 2 } catch { [System.Windows.Forms.MessageBox]::Show("$_", 'AVENGERS Voice') | Out-Null }
    Refresh-View
})
[void]$form.ShowDialog()
