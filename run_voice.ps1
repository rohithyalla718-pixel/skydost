$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path ".venv\Scripts\python.exe")) {
  if (Get-Command py -ErrorAction SilentlyContinue) { py -3 -m venv .venv }
  else { python -m venv .venv }
}
Write-Host "Packages install chesthunna mowa, 1-2 nimishalu..."
& ".venv\Scripts\python.exe" -m pip install --quiet mss Pillow PyAutoGUI
& ".venv\Scripts\python.exe" -m pip install --quiet SpeechRecognition sounddevice
Write-Host "VOICE TEST: mic permission adigithe Allow kottu mowa."
Write-Host "Enter kottina taruvatha matladu: 'Notepad open chey' leda Telugu lo cheppu."
$env:PYTHONPATH = "src"
& ".venv\Scripts\python.exe" -u -m skydost.cli --voice --local-first --execute --approve hotkey --countdown 1
Read-Host "Ayipoyindi mowa. Screenshot teesina taruvatha Enter kottu"
