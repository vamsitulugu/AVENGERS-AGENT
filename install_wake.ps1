# Say "open AVENGERS" to start the app.
# Install:  powershell -ExecutionPolicy Bypass -File .\install_wake.ps1
# Undo:     powershell -ExecutionPolicy Bypass -File .\install_wake.ps1 -Remove
param([switch]$Remove)
$link = Join-Path ([Environment]::GetFolderPath('Startup')) 'AVENGERS Wake.lnk'
$old = Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object { $_.CommandLine -like '*wake_listener.ps1*' }
$old | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
if ($Remove) {
    if (Test-Path $link) { Remove-Item $link }
    Write-Host 'Wake listener removed.'
    exit
}
Add-Type -AssemblyName System.Speech
if ([System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers().Count -eq 0) {
    Write-Host 'Windows has no speech recognizer. Add English speech in Settings > Time & language > Speech, then run this again.'
    exit 1
}
$script = Join-Path $PSScriptRoot 'wake_listener.ps1'
$run = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$script`""
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
$s.TargetPath = 'powershell.exe'
$s.Arguments = $run
$s.WorkingDirectory = $PSScriptRoot
$s.WindowStyle = 7
$s.Save()
Start-Process powershell.exe -ArgumentList $run -WindowStyle Hidden
Write-Host 'Done. Close AVENGERS, then say: open AVENGERS'
