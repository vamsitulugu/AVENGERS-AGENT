# Installs the free local movie-style voices (Kokoro). Run once. The first speech downloads the ~330 MB model.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$py = if (Test-Path ".\.venv\Scripts\python.exe") { ".\.venv\Scripts\python.exe" } else { "python" }
& $py -m pip install --upgrade kokoro soundfile sounddevice
if ($LASTEXITCODE -ne 0) { Write-Host "Install failed. Send me the red text above."; exit 1 }
& $py -c "import kokoro, soundfile; print('Kokoro installed.')"
Write-Host "Done. Hear the voices with:  $py voice_test.py   then restart the lab."
