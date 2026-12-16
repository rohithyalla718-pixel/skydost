@echo off
REM Launcher for run_dryrun.ps1 (dry-run only, mouse will not move)
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_dryrun.ps1"
echo.
pause
