# One-time setup of the floating hero window (Electron, about 100 MB). Run:  powershell -ExecutionPolicy Bypass -File .\install_mini.ps1
$ErrorActionPreference = "Continue"
Set-Location (Join-Path $PSScriptRoot "mini_app")
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { Write-Host "Node.js is not installed. Get it from https://nodejs.org and run this again."; exit 1 }
$exe = "node_modules\electron\dist\electron.exe"
npm install --no-audit --no-fund --foreground-scripts --ignore-scripts=false
if (-not (Test-Path $exe)) {
  # npm did not run Electron's own download step (it is often skipped); run it directly so any error is shown
  Write-Host "`nDownloading the Electron program (about 100 MB)..."
  node node_modules\electron\install.js
}
if (Test-Path $exe) { Write-Host "`nDone. The floating hero starts by itself the next time you start the lab."; exit 0 }
Write-Host "`nElectron could not be downloaded. Read the error above (network, antivirus or proxy), fix it, and run this again."
Write-Host "npm setting 'ignore-scripts' is: $(npm config get ignore-scripts)   (it should be false)"
exit 1
