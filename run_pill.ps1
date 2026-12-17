$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path ".venv\Scripts\python.exe")) {
  if (Get-Command py -ErrorAction SilentlyContinue) { py -3 -m venv .venv }
  else { python -m venv .venv }
}
& ".venv\Scripts\python.exe" -m pip install --quiet mss Pillow PyAutoGUI SpeechRecognition sounddevice
$env:PYTHONPATH = "src"
& ".venv\Scripts\python.exe" -m skydost.gui
