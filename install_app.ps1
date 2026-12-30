# Puts one "AVENGERS" icon on the desktop and removes everything that opened the app by itself.
# Run from the avengers folder:  powershell -ExecutionPolicy Bypass -File .\install_app.ps1
$desktop = [Environment]::GetFolderPath('Desktop')
$startup = [Environment]::GetFolderPath('Startup')

# 1. stop the background "open AVENGERS" listener and its window
Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" |
    Where-Object { $_.CommandLine -like '*wake_listener.ps1*' -or $_.CommandLine -like '*voice_app.ps1*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; Write-Host 'Stopped the voice listener.' }

# 2. remove the startup entries and the old voice icon
foreach ($f in @("$startup\AVENGERS Wake.lnk", "$startup\AVENGERS Lab.lnk", "$desktop\AVENGERS Voice.lnk")) {
    if (Test-Path $f) { Remove-Item $f; Write-Host "Removed $f" }
}

# 3. show any scheduled task that could also open it (nothing is deleted here)
Get-ScheduledTask -ErrorAction SilentlyContinue |
    Where-Object { "$($_.TaskName) $($_.Actions.Execute) $($_.Actions.Arguments)" -match 'avengers' } |
    ForEach-Object { Write-Host "WARNING: scheduled task found: $($_.TaskName) - delete it in Task Scheduler." }

# 4. the desktop app icon
$s = (New-Object -ComObject WScript.Shell).CreateShortcut("$desktop\AVENGERS.lnk")
$s.TargetPath = "$env:SystemRoot\System32\wscript.exe"
$s.Arguments = "`"$PSScriptRoot\avengers_app.vbs`""
$s.WorkingDirectory = $PSScriptRoot
$s.IconLocation = "$PSScriptRoot\lab\avengers.ico,0"
$s.Save()
Write-Host 'Done. Double-click "AVENGERS" on your desktop.'
