# Phase 7: install the new brain next to the old one. Nothing is deleted.  Run in PowerShell:  .\install_brain.ps1
$ErrorActionPreference = "Stop"
if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) { Write-Host "Ollama is not installed. Get it from https://ollama.com/download" -ForegroundColor Red; exit 1 }

Write-Host "1/4  Pulling the brain model (about 2.5 GB)..." -ForegroundColor Cyan
$ok = $false
foreach ($tag in @("qwen3:4b-instruct-2507", "qwen3:4b-instruct-2507-q4_K_M", "qwen3:4b-instruct-2507-q8_0")) {
    ollama pull $tag
    if ($LASTEXITCODE -eq 0) { $ok = $true; (Get-Content Modelfile.qwen3) -replace '^FROM .*', "FROM $tag" | Set-Content Modelfile.qwen3.tmp; break }
}
if (-not $ok) { Write-Host "Could not pull a qwen3 4b-instruct-2507 tag. Check https://ollama.com/library/qwen3 for the current name." -ForegroundColor Red; exit 1 }

Write-Host "2/4  Creating 'avengers-brain' (16k context)..." -ForegroundColor Cyan
ollama create avengers-brain -f Modelfile.qwen3.tmp
Remove-Item Modelfile.qwen3.tmp -ErrorAction SilentlyContinue

Write-Host "3/4  Pulling the screen-reading model (about 3 GB)..." -ForegroundColor Cyan
ollama pull qwen2.5vl:3b

Write-Host "4/4  Memory settings for a 6 GB card (takes effect after Ollama restarts)..." -ForegroundColor Cyan
setx OLLAMA_FLASH_ATTENTION 1 | Out-Null
setx OLLAMA_KV_CACHE_TYPE q8_0 | Out-Null
setx OLLAMA_MAX_LOADED_MODELS 1 | Out-Null

Write-Host ""
Write-Host "Done. Quit Ollama from the tray icon and start it again, then compare the two brains:" -ForegroundColor Green
Write-Host "    python bench_brain.py qwen-ufo avengers-brain"
Write-Host "If avengers-brain wins, switch with:   setx AVENGERS_MODEL avengers-brain     (go back with: setx AVENGERS_MODEL qwen-ufo)"
