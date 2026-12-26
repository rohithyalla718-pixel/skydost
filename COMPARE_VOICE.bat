@echo off
setlocal
cd /d "%~dp0"
if not exist voice_samples mkdir voice_samples
set PYTHONPATH=%~dp0src
set PYTHONUTF8=1
".venv\Scripts\python.exe" -m skydost.voice_bench
pause
