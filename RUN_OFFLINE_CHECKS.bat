@echo off
cd /d "%~dp0"
set "PYTHONPATH=%~dp0src"
set "PYTHONUTF8=1"
".venv\Scripts\python.exe" tests\rc14_gate.py || goto :failed
".venv\Scripts\python.exe" tests\run_offline.py || goto :failed
".venv\Scripts\python.exe" tests\rc10_sequence.py || goto :failed
".venv\Scripts\python.exe" tests\rc37_core_checks.py || goto :failed
".venv\Scripts\python.exe" tests\rc38_checks.py || goto :failed
".venv\Scripts\python.exe" tests\rc39_checks.py || goto :failed
".venv\Scripts\python.exe" tests\rc40_checks.py || goto :failed
".venv\Scripts\python.exe" tests\rc41_checks.py || goto :failed
".venv\Scripts\python.exe" tests\rc42_checks.py || goto :failed
".venv\Scripts\python.exe" tests\rc43_checks.py || goto :failed
".venv\Scripts\python.exe" tests\rc44_checks.py || goto :failed
echo Offline simulations passed. Live Windows operation remains unverified.
pause
exit /b 0
:failed
echo At least one check failed. Review the output above.
pause
exit /b 1
