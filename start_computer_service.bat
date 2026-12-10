@echo off
REM AVENGERS Computer Service (Phase 2): local action service on 127.0.0.1:8766
cd /d "%~dp0"
call .venv\Scripts\activate.bat 2>nul
python -m computer_service
