@echo off
REM AVENGERS 3D Lab launcher (Phase 1): serves ./lab locally and opens it in its own window.
cd /d "%~dp0"
call .venv\Scripts\activate.bat 2>nul
python avengers_lab.py
