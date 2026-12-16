# SkyDost v0.2: real-model DRY-RUN on Windows.
# - Installs mss/Pillow/PyAutoGUI from PyPI into a local .venv (first run only)
# - Asks for your free Gemini key with hidden input; key lives only in this
#   PowerShell session and is cleared at the end. Never paste it in chat.
# - Takes ONE screenshot and sends it to Google Gemini to plan ONE action.
# - Dry-run: the planned action is printed, mouse/keyboard do NOT move.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$py = if (Get-Command py -ErrorAction SilentlyContinue) { "py" } else { "python" }
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "First run: creating .venv and installing screenshot packages from PyPI..."
    & $py -3 -m venv .venv
    & ".venv\Scripts\python.exe" -m pip install --upgrade pip
    & ".venv\Scripts\python.exe" -m pip install mss Pillow PyAutoGUI
}

Write-Host ""
Write-Host "WARNING: one screenshot of your screen will be sent to Google Gemini."
Write-Host "Close banking / password / OTP / private chat windows first."
$confirm = Read-Host "Type YES to continue"
if ($confirm -ne "YES") { Write-Host "Cancelled."; exit 0 }

$task = Read-Host "Task (Enter = 'Open Notepad')"
if (-not $task) { $task = "Open Notepad" }

$secure = Read-Host "Paste your free Gemini API key (hidden)" -AsSecureString
$env:SKYDOST_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
    [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
$env:SKYDOST_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
$env:SKYDOST_MODEL = "gemini-3.5-flash-lite"
$env:PYTHONPATH = Join-Path $PSScriptRoot "src"

try {
    Write-Host ""
    Write-Host "Asking $env:SKYDOST_MODEL for the first planned action (dry-run)..."
    & ".venv\Scripts\python.exe" -m skydost.cli $task
    Write-Host ""
    Write-Host "Dry-run ayipoyindi mowa. Paina planned action screenshot pampu."
} finally {
    Remove-Item Env:SKYDOST_API_KEY -ErrorAction SilentlyContinue
}
