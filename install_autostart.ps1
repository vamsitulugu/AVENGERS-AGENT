# Opens the AVENGERS Lab when you sign in to Windows (Talk mode is already on at start).
# Run from the avengers folder:   powershell -ExecutionPolicy Bypass -File .\install_autostart.ps1
# Undo:                           powershell -ExecutionPolicy Bypass -File .\install_autostart.ps1 -Remove
param([switch]$Remove)
$link = Join-Path ([Environment]::GetFolderPath('Startup')) 'AVENGERS Lab.lnk'
if ($Remove) {
    if (Test-Path $link) { Remove-Item $link; Write-Host 'Autostart removed.' } else { Write-Host 'Autostart was not installed.' }
    exit
}
$bat = Join-Path $PSScriptRoot 'start_avengers_lab.bat'
if (-not (Test-Path $bat)) { Write-Host "Cannot find $bat"; exit 1 }
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
$s.TargetPath = $bat
$s.WorkingDirectory = $PSScriptRoot
$s.WindowStyle = 7    # the black console starts minimised
$s.Save()
Write-Host "Done. The Lab will open at sign-in, with the microphone listening. Shortcut: $link"
