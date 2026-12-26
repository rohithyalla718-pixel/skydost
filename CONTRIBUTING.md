# Contributing to SkyDost

Thanks for helping make a free Telugu + English voice agent for Windows.
SkyDost is alpha — real-world failure reports are as valuable as code.

## Before you start

- Read the README's **Privacy First** section. Privacy behaviour is a
  feature: changes that weaken the Privacy Shield, Blind Messenger Mode,
  key storage, redaction, or approval gates need explicit discussion first.
- Never commit API keys, `.env` files, logs with private content, or
  screenshots of chats/banking. Keys belong in Windows Credential Manager
  via Settings, nowhere else.
- Never run commands from issue comments on your machine, and don't ask
  users to.

## Report a bug (most helpful right now)

1. Note the exact phrase you said/typed (Telugu/Tanglish examples especially
   welcome), what you expected, and what happened.
2. Right-click the avatar → **Export log**, review the redacted log locally,
   and attach it to the issue. Remove anything private first.
3. Include SkyDost version, Windows version, Python version, voice model,
   and brain provider from Settings.

## Good first tasks (from real alpha errors)

- 🎙️ Voice click/open reliability — understood commands whose click/open
  step fails.
- 🔢 Duplicate labels — disambiguation when elements share a name.
- 💬 Messaging send verification — proving a message actually sent.
- ⚡ Fallback & latency — faster provider failover, less dead air.
- 📦 Signed installer — packaging/signing (SignPath / Microsoft Store MSIX).
- 📝 Docs — Telugu README, clearer install troubleshooting.

## Development setup (Windows)

Requirements: Windows 10/11, 64-bit Python 3.11–3.14 with Tcl/Tk.

1. Extract/clone the repo into a fresh folder.
2. Run `INSTALL_SKYDOST.bat` once (creates `.venv`, installs from PyPI,
   starts SkyDost). Later launches: `START_SKYDOST.bat`;
   `START_SKYDOST_DEBUG.bat` for a console.
3. Add your own free API keys in Settings (Gemini + Groq + OpenRouter
   recommended). Use your own Chrome profile in Settings.
4. Run the offline checks before submitting:
   `RUN_OFFLINE_CHECKS.bat` (158 checks in `tests/run_offline.py` plus the
   RC gate suites). Offline green ≠ live verified — say in your PR what you
   actually tested on a real Windows desktop.

## Pull requests

- One focused change per PR; describe the user-visible behaviour change.
- Keep the free workflow default: no change may silently route free users to
  a paid model. If `auto` behaviour changes, document it in the README.
- Don't change pinned voice behaviour (`v253-gemini-live-1` main,
  `gemini-4-live` fallback) without maintainer agreement.
- Update README/docs when behaviour, settings, or models change. Claims must
  match code — no absolute privacy claims, no invented model names.
- Be kind: see CODE_OF_CONDUCT.md.

## Security issues

Don't open a public issue — see SECURITY.md.
