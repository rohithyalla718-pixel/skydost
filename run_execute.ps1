# SkyDost v0.3: first EXECUTE test on Windows.
# The model plans one action at a time from a screenshot; YOU approve
# every action with y + Enter. After approval there is a 3-second
# countdown so you can click back into the target app (e.g. Notepad)
# before SkyDost types. Emergency stop: slam mouse to top-left corner,
# or Ctrl+C in this window. Key is hidden input, session-only, cleared after.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    $py = if (Get-Command py -ErrorAction SilentlyContinue) { "py" } else { "python" }
    Write-Host "First run in this folder: creating .venv and installing packages from PyPI..."
    & $py -3 -m venv .venv
    & ".venv\Scripts\python.exe" -m pip install --upgrade pip
    & ".venv\Scripts\python.exe" -m pip install mss Pillow PyAutoGUI
}

Write-Host ""
Write-Host "EXECUTE MODE: SkyDost will really press keys / click, one approved"
Write-Host "action at a time. Screenshots go to Google Gemini each step."
Write-Host "Close banking / password / OTP / private chat windows first."
$confirm = ""
for ($i = 0; $i -lt 3 -and $confirm -ne "EXECUTE"; $i++) {
    $confirm = Read-Host "EXECUTE ani type chesi Enter kottu (only Enter saripodu)"
}
if ($confirm -ne "EXECUTE") {
    Write-Host "EXECUTE type cheyyaledu kabatti aagipoyindi mowa. Malli run_execute.bat double-click chey."
    Read-Host "Screenshot teesina taruvatha Enter kottu"
    exit 0
}

$task = Read-Host "Task (Enter = 'Open Notepad and type hello mowa')"
if (-not $task) { $task = "Open Notepad and type hello mowa" }

$secure = $null
for ($i = 0; $i -lt 3; $i++) {
    $secure = Read-Host "Paste your free Gemini API key (hidden)" -AsSecureString
    if ($secure.Length -gt 0) { break }
    Write-Host "Key empty ga undi mowa, malli paste chey."
}
if ($secure.Length -eq 0) { Write-Host "Key ledu kabatti aagipoyindi."; Read-Host "Enter kottu"; exit 0 }
$env:SKYDOST_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
    [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
$env:SKYDOST_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
$env:SKYDOST_MODEL = "gemini-3.5-flash-lite"
$env:PYTHONPATH = Join-Path $PSScriptRoot "src"

try {
    Write-Host ""
    Write-Host "Prathi action ki Ctrl+Shift+Home = approve, Ctrl+Shift+End = stop. Terminal click cheyyaku,"
    Write-Host "target app (Run dialog / Notepad) focus lone unchu."
    $ErrorActionPreference = "Continue"
    & ".venv\Scripts\python.exe" -u -m skydost.cli --execute --max-steps 8 --countdown 1 --approve hotkey --local-first $task 2>&1 |
        Tee-Object -FilePath "run.log"
    Write-Host ""
    Write-Host "Ayipoyindi mowa. Error vachhina, Notepad open ayina, ee window close cheyyakunda screenshot pampu."
    Write-Host "Log kuda save ayindi: run.log"
    Read-Host "Screenshot teesina taruvatha Enter kottu"
} finally {
    Remove-Item Env:SKYDOST_API_KEY -ErrorAction SilentlyContinue
}
