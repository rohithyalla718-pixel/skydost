@echo off
setlocal
cd /d "%~dp0"
title SkyDost RC44 Setup
echo SkyDost setup: creates a local .venv in this folder and installs the
echo open-source Python packages listed below from PyPI (pypi.org) only.
echo No administrator rights, no system changes, nothing is hidden.
echo You can read this script before running it - it is plain text.
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
%PY% -c "import sys, tkinter; assert sys.version_info >= (3,11) and sys.maxsize > 2**32" || goto :python
if not exist ".venv\Scripts\python.exe" %PY% -m venv .venv
if not exist ".venv\Scripts\python.exe" goto :failed
set "PYTHONPATH=%~dp0src"
set "PYTHONUTF8=1"
".venv\Scripts\python.exe" -m pip install --no-input --disable-pip-version-check --index-url https://pypi.org/simple "numpy>=1.26,<3" "keyring>=24,<26" "sounddevice>=0.4.6,<0.6" "pycaw>=20230407" "comtypes>=1.2,<2" "psutil>=5.9,<8" "uiautomation>=2.0.18,<3" "Pillow>=10,<13" || goto :failed
".venv\Scripts\python.exe" -c "import tkinter, keyring, sounddevice, pycaw, comtypes, psutil, uiautomation, PIL;from skydost.platform_win import WindowsPlatform;from skydost.ui import run" || goto :failed
".venv\Scripts\python.exe" -m pip install --no-input --disable-pip-version-check --index-url https://pypi.org/simple "google-genai>=3.2.0,<4" || echo Live SDK unavailable. Recorded speech remains enabled.
".venv\Scripts\python.exe" -m pip install --no-input --disable-pip-version-check --index-url https://pypi.org/simple "websockets>=12.0,<16" || echo Optional websockets unavailable (GPT-Live 1.2 needs it).
".venv\Scripts\python.exe" -m pip install --no-input --disable-pip-version-check --index-url https://pypi.org/simple "edge-tts>=6.1,<8" || echo Optional online speech unavailable.
echo Setup checks passed. Starting SkyDost RC44.
call START_SKYDOST.bat
exit /b 0
:python
echo Install 64-bit Python 3.11, 3.12, 3.13, or 3.14 with Tcl/Tk and the Python launcher.
pause
exit /b 1
:failed
echo Installation failed. Check the error above. SkyDost was not started.
pause
exit /b 1
