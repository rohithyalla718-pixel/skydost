$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
if (-not (Test-Path ".venv\Scripts\python.exe")) {
  if (Get-Command py -ErrorAction SilentlyContinue) { py -3 -m venv .venv }
  else { python -m venv .venv }
  & ".venv\Scripts\python.exe" -m pip install --quiet sounddevice
}
& ".venv\Scripts\python.exe" -u mic_test.py
