# Windows first test (5 minutes, safe)

This test is **offline**: it installs nothing, needs no API key, takes no
screenshot, and does not move your mouse.

## Steps

1. Download `skydost-windows-test.zip` and extract it (right-click ->
   Extract All). Do not run it from inside the zip.
2. Open the extracted `skydost` folder.
3. Double-click **`run_demo.bat`**.
4. Wait for the green-light line:

   ```
   PASS: SkyDost basic test ayipoyindi mowa
   ```

5. Send a screenshot of that window back in chat.

## What it checks

1. Python 3.11+ is present (`py` launcher or `python` on PATH).
2. Environment report — Python version, Windows version, whether the
   optional screenshot/mouse packages exist, and whether the
   `SKYDOST_*` variables are set (values are never printed).
3. The 7 unit tests (action parsing + safety gate).
4. The offline demo pipeline for "Notepad open chesi hello type chey".

## If it fails

- **"Python kanipinchaledu"** — install Python 3.11+ from python.org and
  tick **"Add python.exe to PATH"** during setup, then run again.
  Avoid the Microsoft Store stub that opens the Store instead of Python.
- **Anything else** — screenshot the whole window including the error
  line; do not paste API keys anywhere in chat.

## After PASS (next step, not yet)

Real-model dry-run: install the Windows extras into a venv, set a free
Gemini/OpenRouter key in your own PowerShell session, and let SkyDost
print its first planned action from a real screenshot — still without
moving the mouse. `--execute` comes only after that looks correct.
