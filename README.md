# SkyDost

**Talk to your Windows PC in Telugu, English, or Tanglish — free, open source, and safety-first.**

SkyDost is a clean-room, Windows-first desktop agent. You give a typed or
spoken command ("Chrome open chey", "Telugu songs play chey", "1st link
click chey", "volume penchu"); SkyDost works in your current app/tab,
verifies what actually happened on screen, and always ends in a clear
**Done**, **Failed**, or **Question** state — never stuck on "Working".

It is built for people who think in Telugu but use English software:
commands are understood in Telugu script, Roman Telugu (Tanglish), English,
and mixed forms, including common misspellings and speech-recognition
mishears. The interface and replies are in professional English.

> **Status: alpha, active development (v5.0.0rc5).** The simulated release
> gate passes (234/234 checks against a fake Windows/Chrome rig), and parts
> have been verified on the maintainer's real Windows laptop (Chrome profile
> opening, YouTube playback with sound check, volume control, fast verified
> Chrome close). The full RC5 flow is **not yet live-verified end to end** —
> real Chrome/LinkedIn/mic behaviour can still differ from simulation.
> Expect rough edges; bug reports with the exported log are very welcome.

SkyDost is not affiliated with OpenAI. It contains no OpenAI or other
proprietary code or assets and was designed clean-room from publicly
documented behaviour of screen/voice agents.

## Why SkyDost?

| | Paid screen agents | **SkyDost** |
| --- | --- | --- |
| Platform | macOS first | **Windows-first** |
| Price | Subscription | **Free, bring a free-tier key** |
| Models | One vendor | Gemini / Groq / OpenRouter free tiers, OpenAI optional |
| Language | English-first | **Telugu / Tanglish / English commands** |
| Safety | Varies | Approval before send/delete/pay/password actions; negation ("cheyaku") runs nothing |

## What it does today

- **Understands mixed-language commands** — Telugu script, Roman Telugu,
  English, Tanglish, misspellings ("circkbuzz", "chuupi"), and negations
  ("Chrome open cheyaku" opens nothing). Complaints clarify instead of
  executing nonsense.
- **Works where you are** — follow-ups act in the current app/tab
  ("andulo messages open chey" = open messages *in there*); naming another
  app/site overrides the current screen. One tab per task by default.
- **Real page control** — Chrome is driven via the DevTools Protocol (CDP,
  localhost) so numbered links, chat lists, and message boxes are clicked
  and typed into by element identity, with the result verified. Windows UI
  Automation and a masked-screenshot vision fallback cover native apps.
- **Exact Chrome profile** — picks your signed-in profile (never a picker
  guess), can open a named profile ("open chrome with work profile").
- **App-first** — if a desktop app is installed it opens that; otherwise it
  opens the web version. The chosen route is logged.
- **Media & system** — YouTube search/play in the same tab with sound
  verification, "third song pettu", volume, scroll, tab controls
  (new/previous/reopen/refresh/back), Settings deep links.
- **Voice** — push-to-talk (Ctrl+Shift+Space) with provider failover across
  free speech models; low-confidence transcripts ask instead of acting.
- **Never stuck** — every step has a time limit, a watchdog force-recovers
  hangs, Stop/Pause always work, and every command ends Done/Failed/Question
  with a reason. One-click log export for bug reports.

## Safety model

- **Approval before consequences**: sending a message, deleting, paying,
  passwords/OTP, and closing Chrome with open tabs all stop and ask first.
  A drafted message is typed but never sent without your "yes".
- **Destination lock**: a named site opens directly — never via a Google
  search of your raw sentence, never into the wrong app.
- **Fail closed**: unknown voice sites ask for confirmation and launch
  nothing; a login page is never reported as success.
- **Keys stay local**: API keys live in Windows Credential Manager or a
  DPAPI-encrypted file under `~/.skydost`, never in the repo, logs, or chat.
- **Screen privacy**: vision fallback masks password fields; do not use any
  screen agent on banking/OTP screens — a model that sees your screen can
  see secrets on it, and on-screen text can attempt prompt injection.

## Quick start (Windows)

Requirements: Windows 10/11, Python 3.11+ (tick "tcl/tk and IDLE" in the
installer), Google Chrome.

```
git clone https://github.com/rohithyalla718-pixel/skydost.git
cd skydost
INSTALL_SKYDOST.bat
START_SKYDOST.bat
```

`INSTALL_SKYDOST.bat` creates a venv, installs the Windows dependencies,
and runs the simulated release gate (about 2–3 minutes; do not close it
until it prints "Installed"). Then try, typed first:

- `Chrome open chey`
- `Telugu songs play chey` → `third song pettu`
- `LinkedIn open chey` → `andulo messages open chey`
- `volume penchu`
- `Chrome open cheyaku` (should run nothing)

Voice: press **Ctrl+Shift+Space** or the mic button. Add a free Gemini,
Groq, or OpenRouter key in Settings for speech/vision/planning; local
commands work without any key. Keys are stored locally only — never commit
or share them.

Developers: `PYTHONPATH=src python -m skydost --gate` runs the full
simulated gate on any OS; `python -m pytest tests` runs the unit tests.

## Architecture

```
typed / voice command (Telugu · Tanglish · English)
        |
  lang.py        intent parsing, mishear/spelling repair, polarity guard
        |
  planner.py     goal loop: observe -> act -> verify, bounded replan
        |
  assistant.py   command routing, approvals, same-tab/context rules
        |
  runner.py      step time limits, watchdog, Stop/Pause, outcome log
        |
  platform_win   Windows UIA, Chrome profiles, volume, app launch
  cdp.py         Chrome DevTools Protocol page control (stdlib only)
  screen.py      screen/profile state, element finding, vision fallback
  llm.py/voice.py free-tier provider failover (Gemini/Groq/OpenRouter)
  platform_fake  simulated Windows/Chrome rig used by the release gate
```

The core has **zero required dependencies**; Windows extras (keyring,
sounddevice, pycaw, uiautomation, Pillow, …) are optional installs.

## Roadmap

- Live-verify the RC5 checklist on more Windows laptops; publish results
- Signed one-click Windows installer
- More Tanglish/Telugu command coverage from real user phrasings
- Changed-frame screen updates (fewer screenshots, lower latency)
- Teach mode: point at things instead of clicking
- Plugin/command packs for common apps

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Good first issues are labelled
`good first issue` — Tanglish phrasings, tests, docs, and Windows test
reports are especially valuable. Please keep claims honest: only report
what you verified on a real machine, and attach the exported log for bugs.

## Licence

MIT — see [LICENSE](LICENSE).
