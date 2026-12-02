@echo off
REM AVENGERS desktop window launcher: starts Ollama if needed, then opens the window.
cd /d "%~dp0"
tasklist /FI "IMAGENAME eq ollama.exe" 2>nul | find /I "ollama.exe" >nul
if errorlevel 1 (
    echo Starting Ollama...
    start "" /min ollama serve
    timeout /t 4 /nobreak >nul
)
call .venv\Scripts\activate.bat
start "" pythonw avengers_gui.py
