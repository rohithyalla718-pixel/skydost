# Contributing to SkyDost

SkyDost is a free, Windows-first desktop agent that understands Telugu,
Tanglish, and English commands. Contributions of every size are welcome:
code, tests, docs, Tanglish/Telugu phrasings, and — very valuable — test
reports from real Windows laptops.

## Setup

```powershell
py -3 -m venv .venv
.venv\Scripts\python -m pip install -e ".[windows]" pytest
$env:PYTHONPATH = "src"
.venv\Scripts\python -m pytest tests
.venv\Scripts\python -m skydost --gate   # simulated release gate, ~2-3 min
```

The core package has no required dependencies; the gate runs against a
simulated Windows/Chrome rig (`platform_fake.py`) on any OS.

## Rules

- **Clean-room only.** Do not copy code, UI, or assets from OpenAI Skydive,
  Freefall, or any proprietary agent. Build original code from publicly
  documented behaviour.
- **Safety first.** Send/delete/pay/password/OTP actions must stop for
  explicit approval. Negated commands ("cheyaku") must run nothing.
  Unknown or low-confidence commands ask — they never guess-launch.
- **Never commit secrets.** No API keys, `.env` files, tokens, personal
  emails/names in fixtures (use `example.com` placeholders), or screenshots
  with private data.
- **Honest claims.** Simulation passing is not live verification. Say
  exactly what you tested, on what machine, and attach the exported log
  for failures.

## Good first contributions

- Add Tanglish/Telugu phrasings you actually say (`src/skydost/lang.py`)
  with a unit test in `tests/`.
- Add unit tests for parsing/routing edge cases.
- Run the live checklist on your Windows laptop and report results.
- Docs: install troubleshooting, command examples, demo recordings.

## Pull requests

Fork, branch, make the change, run `pytest tests` (and `--gate` for
behaviour changes), and open a PR describing what you verified and how.
