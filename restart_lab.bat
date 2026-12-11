@echo off
REM Stops any old AVENGERS lab still running on port 8765, then starts a fresh one with the newest code.
cd /d "%~dp0"
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }"
timeout /t 2 /nobreak >nul
call start_avengers_lab.bat
