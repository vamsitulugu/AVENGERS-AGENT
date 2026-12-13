@echo off
cd /d "%~dp0"
if exist .venv\Scripts\python.exe (.venv\Scripts\python.exe -m team.cloud_brain) else (python -m team.cloud_brain)
pause
