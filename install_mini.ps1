# One-time setup of the floating hero window (Electron, about 100 MB). Run:  powershell -ExecutionPolicy Bypass -File .\install_mini.ps1
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "mini_app")
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { Write-Host "Node.js is not installed. Get it from https://nodejs.org and run this again."; exit 1 }
npm install --no-audit --no-fund
if (Test-Path "node_modules\electron\dist\electron.exe") { Write-Host "`nDone. The floating hero starts by itself the next time you start the lab." } else { Write-Host "`nInstall did not finish: electron.exe is missing."; exit 1 }
