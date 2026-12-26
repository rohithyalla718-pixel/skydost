@echo off
cd /d "%~dp0"
set "PYTHONPATH=%~dp0src"
set "PYTHONUTF8=1"
".venv\Scripts\python.exe" -m skydost
pause
