# SkyDost

**Talk to your Windows PC. It sees the screen, plans one step at a time, and clicks/types for you — with free models.**

SkyDost is a clean-room, open-source computer-use agent inspired by the new
generation of voice + screen agents (such as OpenAI's Skydive for Mac).
It is **not affiliated with OpenAI**, contains no OpenAI code or assets, and
was designed from publicly documented behaviour only.

> Status: **alpha / v0.5.3.** Verified on a real Windows laptop
> (2026-12-16): offline demo, Gemini dry-run from a live screenshot, and a
> execute runs where SkyDost opened Notepad with per-action approval,
> and a local-sequence run that typed "hello mowa" into Notepad.
> Telugu voice input verified too: "నోట్ పాడ్ ఓపెన్ చెయ్" opened Notepad.
> Real task verified too: "open chrome and search telugu songs"
> opened YouTube search results. Dry-run is the default.

## Why another one?

|  | OpenAI Skydive | Freefall | **SkyDost (goal)** |
|---|---|---|---|
| Platform | macOS only at launch | macOS first, Windows preview | **Windows-first** |
| Price | ChatGPT Pro / Business Premium | Free, bring your own model | **Free, free-tier presets** |
| Models | GPT-6.1 Terra only | Any provider | Gemini free tier, OpenRouter free, Ollama local |
| Language | English-first | English-first | **Telugu / Hinglish / English voice** |
| Safety default | Pauses for sensitive actions | Dry-run + confirmations | **Dry-run by default, approve every action** |
| Screen input | Live video stream | Changed frames | Screenshot per step today; changed-frame + UI tree (roadmap) |

The honest trade-off: free models are rate-limited and a screenshot loop is
slower than Skydive's live-video model. SkyDost aims to be *useful and free
on a student Windows laptop*, not a 1:1 speed clone.

## How it works

```
voice / text task
      |
      v
screenshot of the current screen
      |
      v
vision model  ->  ONE JSON action  {click | type | key | scroll | wait | done}
      |
      v
safety check  ->  risky? (send / delete / pay / password) -> ask first
      |
      v
you approve  ->  execute  ->  screenshot again  ->  repeat (max steps)
```

## Quick start (Windows)

```powershell
git clone <your-repo-url> skydost
cd skydost
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[windows]"

# Offline demo — no API key, no mouse movement:
python -m skydost.cli --demo "Notepad open chesi hello type chey"

# Real model, still dry-run (prints planned actions only):
$env:SKYDOST_API_KEY = "<your free Gemini / OpenRouter key>"
$env:SKYDOST_MODEL = "<vision model id>"
python -m skydost.cli "Open Notepad and type hello"

# Actually control the PC (asks before every action):
python -m skydost.cli --execute "Open Notepad and type hello"
```

Copy `.env.example` for provider presets. **Never commit a real API key.**

## Safety rules built in

- Dry-run by default; `--execute` is opt-in.
- Every action needs approval in execute mode, with a 3-second countdown
  before typing so you can click the target window first.
- Actions mentioning send / delete / pay / password / OTP / submit are
  flagged and need an extra explicit confirmation.
- Coordinates are validated to 0–1000 relative space before scaling.
- Hard max-steps limit so the agent cannot loop forever.
- Emergency stop: move the mouse to the top-left corner (PyAutoGUI failsafe)
  or press Ctrl+C.

Never run any screen agent on banking, password, or OTP screens. A model
that can see your screen can see secrets on it, and text on screen can try
to prompt-inject the agent.

## Roadmap

- [x] v0.1 — action schema, safety gate, dry-run loop, provider presets
- [x] v0.2 — instant local commands (no model call) + Gemini dry-run verified on Windows
- [x] v0.3 — execute verified on Windows: Notepad opened, "hello mowa" typed
- [ ] Windows UI Automation tree first (fewer screenshots, fewer API calls)
- [ ] Changed-frame detection + screenshot downscaling
- [ ] Telugu/Hinglish voice input (Whisper) + floating control pill
- [ ] Teach mode: overlay pointer/circle instead of clicking
- [ ] Free-tier failover: Gemini -> OpenRouter free -> Ollama local
- [ ] Signed Windows installer

## Licence

MIT — see [LICENSE](LICENSE).
