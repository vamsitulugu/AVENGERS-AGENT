@echo off
REM Starts only the floating hero window (the lab must already be running).
cd /d "%~dp0mini_app"
if not exist node_modules\electron\dist\electron.exe ( echo Run install_mini.ps1 first. & pause & exit /b 1 )
start "" node_modules\electron\dist\electron.exe .
