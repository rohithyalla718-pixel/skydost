@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto :fail
echo Optional: installs faster-whisper from PyPI (pypi.org) and downloads
echo the open Whisper "small" speech model so voice can run fully offline.
".venv\Scripts\python.exe" -m pip install --no-input --disable-pip-version-check --index-url https://pypi.org/simple "faster-whisper>=1.0,<2" || goto :fail
".venv\Scripts\python.exe" -c "from faster_whisper import WhisperModel; WhisperModel('small',device='cpu',compute_type='int8')" || goto :fail
echo Local multilingual Whisper small is installed. Choose Local voice only in SkyDost Settings.
pause
exit /b 0
:fail
echo Local setup failed. Install SkyDost first and check the internet connection and download permissions.
pause
exit /b 1
