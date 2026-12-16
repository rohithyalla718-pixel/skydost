@echo off
REM SkyDost first Windows test: offline, installs nothing, moves no mouse.
setlocal
cd /d "%~dp0"
set PYTHONPATH=%~dp0src

where py >nul 2>nul
if %errorlevel%==0 (
  set PY=py -3
) else (
  set PY=python
)

echo === SkyDost Windows test ===
echo Using: %PY%
%PY% --version
if errorlevel 1 goto :nopython

echo.
echo --- 1/3 environment check ---
%PY% -m skydost.cli --check
if errorlevel 1 goto :fail

echo.
echo --- 2/3 unit tests ---
%PY% -m unittest discover -s tests -v
if errorlevel 1 goto :fail

echo.
echo --- 3/3 offline demo (mouse will NOT move) ---
%PY% -m skydost.cli --demo "Notepad open chesi hello type chey"
if errorlevel 1 goto :fail

echo.
echo ============================================
echo  PASS: SkyDost basic test ayipoyindi mowa
echo  Ee window screenshot teesi pampu.
echo ============================================
pause
exit /b 0

:nopython
echo.
echo Python kanipinchaledu. python.org nunchi Python 3.11+ install chesi,
echo install chesetappudu "Add python.exe to PATH" tick chey.
pause
exit /b 1

:fail
echo.
echo FAIL: paina error screenshot teesi pampu, nenu fix chestha.
pause
exit /b 1
