@echo off
REM AVENGERS one-click launcher: starts Ollama if needed, then the agent in voice mode.
title AVENGERS
cd /d C:\Users\vamsi\avengers
tasklist /FI "IMAGENAME eq ollama.exe" 2>nul | find /I "ollama" >nul
if errorlevel 1 (
    echo Starting Ollama...
    start "" /min ollama serve
    timeout /t 4 /nobreak >nul
)
call .venv\Scripts\activate.bat
python avengers_core.py --listen
echo.
echo AVENGERS has stopped. Press any key to close.
pause >nul
