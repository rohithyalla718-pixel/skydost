@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (echo Run INSTALL_SKYDOST.bat first. & pause & exit /b 1)
set "PYTHONPATH=%~dp0src"
set "PYTHONUTF8=1"
start "" ".venv\Scripts\pythonw.exe" -m skydost
