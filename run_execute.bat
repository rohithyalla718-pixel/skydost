@echo off
REM Launcher for run_execute.ps1 (execute mode, approval per action)
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_execute.ps1"
echo.
pause
