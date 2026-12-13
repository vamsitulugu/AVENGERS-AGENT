@echo off
REM Stops the old computer service (port 8766) so a fresh one starts with the new code.
for /f "tokens=5" %%a in ('netstat -ano ^| findstr "127.0.0.1:8766" ^| findstr LISTENING') do taskkill /F /PID %%a
pause
