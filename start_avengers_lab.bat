@echo off
REM AVENGERS 3D Lab launcher (Phase 1): serves ./lab locally and opens it in its own window.
cd /d "%~dp0"
tasklist /FI "IMAGENAME eq ollama.exe" 2>nul | find /I "ollama.exe" >nul
if errorlevel 1 start "" /b ollama serve >nul 2>&1
call .venv\Scripts\activate.bat 2>nul
python avengers_lab.py
