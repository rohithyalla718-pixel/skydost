@echo off
title SkyDost - install
cd /d "%~dp0"
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
%PY% --version >nul 2>nul || (echo Python 3.11+ is required: https://www.python.org/downloads/ & pause & exit /b 1)
if not exist ".venv\Scripts\python.exe" %PY% -m venv .venv
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install keyring sounddevice pycaw comtypes psutil uiautomation Pillow
".venv\Scripts\python.exe" -c "import tkinter" || (echo Tkinter missing: re-run the Python installer and tick "tcl/tk and IDLE" & pause & exit /b 1)
echo.
echo Running the simulated release gate (about 2 minutes)...
set PYTHONPATH=%~dp0src
".venv\Scripts\python.exe" -m skydost --gate > "%~dp0gate-result.txt" 2>&1
findstr /C:"GATE RESULT" "%~dp0gate-result.txt"
echo.
echo Installed. Start SkyDost with START_SKYDOST.bat
pause
