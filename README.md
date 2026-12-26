<p align="center"><img src="docs/assets/banner.png" alt="SkyDost — Free Telugu + English Voice Agent for Windows — Privacy First" width="100%"></p>

<h1 align="center"><img src="docs/assets/skydost-icon.png" alt="SkyDost blue-orb ping icon" width="56" valign="middle"> SkyDost <img src="docs/assets/skydost-icon.png" alt="ping" width="28" valign="middle"></h1>

<p align="center"><strong>Free Telugu + English Voice Agent for Windows — Privacy First</strong></p>

<p align="center">Talk to your laptop the way you naturally speak — Telugu, English, or Tanglish — and SkyDost works hands-free in the app you are already in, asking first only when safety matters.</p>

<p align="center">
  <img alt="MIT license" src="https://img.shields.io/badge/license-MIT-green">
  <img alt="Windows 10/11" src="https://img.shields.io/badge/Windows-10%2F11-0078D6">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB">
  <img alt="Status alpha" src="https://img.shields.io/badge/status-alpha-orange">
  <img alt="Privacy First" src="https://img.shields.io/badge/Privacy-First-success">
</p>

<p align="center"><img src="docs/assets/skydost-demo.gif" alt="SkyDost demo" width="720"></p>

<p align="center">
  <a href="../../releases/latest"><strong>⬇ Download the alpha</strong></a> ·
  <a href="#see-it-work">▶ See it work</a> ·
  <a href="#install-windows--pin-to-pin">Install</a> ·
  <a href="#privacy-first">Privacy First</a> ·
  <a href="#models-and-workflow">Models</a> ·
  <a href="#frequently-asked-questions">FAQ</a>
</p>

> **Status: alpha (`v0.44.0-alpha`, RC44).** SkyDost is under active development. Behaviour varies by machine, microphone, network, and free-tier rate limits. Expect rough edges — and please report them with the built-in log export (right-click the avatar → **Export log**; review the log locally before sharing it). Typed commands are currently the most reliable path; voice is improving release by release.

---

## Watch the two main demos

| 🇬🇧 **English main demo** | 🇮🇳 **Telugu main demo** |
|---|---|
| [![▶ Watch the English main demo on the SkyDost website](docs/assets/thumbnails/clip05-english-intro.jpg)](https://rohithyalla718-pixel.github.io/skydost/#demo) | [![▶ Watch the Telugu main demo on the SkyDost website](docs/assets/thumbnails/clip02-telugu-greeting.jpg)](https://rohithyalla718-pixel.github.io/skydost/#demo) |
| **[▶ Watch on the website](https://rohithyalla718-pixel.github.io/skydost/#demo)** · 11s — “Can you explain how you work?” SkyDost answers in English on a real Windows desktop. ([MP4 file](docs/assets/clips/main-english.mp4)) | **[▶ Watch on the website](https://rohithyalla718-pixel.github.io/skydost/#demo)** · 13s — “తెలుగులోనే మాట్లాడు” / “హాయ్, మీరు ఎవరు?” SkyDost replies in Telugu. ([MP4 file](docs/assets/clips/main-telugu.mp4)) |

<p align="center"><strong><a href="https://rohithyalla718-pixel.github.io/skydost/#demo">▶ Open the demo page — both main videos, all 8 clips, and how they were recorded</a></strong></p>

> **Honest dubbing disclosure.** These are real screen recordings of SkyDost working on a real laptop. The **user's spoken lines — English and Telugu — were re-voiced (dubbed) after recording for clarity**, because the original microphone audio was noisy. **SkyDost's own replies are the original audio from the session.** Editing only removed errors, dead air, waiting time, and private information (jump cuts where time was removed; typed text is sped up). The commands you hear are the commands that were given; nothing was staged after the fact. Demo footage may show an older `RC29` label on the avatar card — RC44 shows `SkyDost • RC44`.

## See it work

All eight short clips from the same real sessions — one command or flow per clip, so you can check exactly what SkyDost did. Click any clip to watch it on the [SkyDost demo page](https://rohithyalla718-pixel.github.io/skydost/#demo), with the commands and recording notes beside it:

| # | Clip | What it shows | Length |
|---|---|---|---|
| 1 | [![Clip 1](docs/assets/thumbnails/clip01-english-youtube.jpg)](https://rohithyalla718-pixel.github.io/skydost/#demo) **[clip01 — English / YouTube](https://rohithyalla718-pixel.github.io/skydost/#demo)** ([MP4](docs/assets/clips/clip01-english-youtube.mp4)) | English voice command opening and using YouTube | 25s |
| 2 | [![Clip 2](docs/assets/thumbnails/clip02-telugu-greeting.jpg)](https://rohithyalla718-pixel.github.io/skydost/#demo) **[clip02 — Telugu greeting](https://rohithyalla718-pixel.github.io/skydost/#demo)** ([MP4](docs/assets/clips/clip02-telugu-greeting.mp4)) | Telugu greeting and reply (also the Telugu main demo) | 13s |
| 3 | [![Clip 3](docs/assets/thumbnails/clip03-telugu-long-demo.jpg)](https://rohithyalla718-pixel.github.io/skydost/#demo) **[clip03 — Telugu long demo](https://rohithyalla718-pixel.github.io/skydost/#demo)** ([MP4](docs/assets/clips/clip03-telugu-long-demo.mp4)) | Longer Telugu voice session, multiple commands | 74s |
| 4 | [![Clip 4](docs/assets/thumbnails/clip04-telugu-english-how-it-works.jpg)](https://rohithyalla718-pixel.github.io/skydost/#demo) **[clip04 — How it works](https://rohithyalla718-pixel.github.io/skydost/#demo)** ([MP4](docs/assets/clips/clip04-telugu-english-how-it-works.mp4)) | Telugu/English mix: asking SkyDost how it works | 26s |
| 5 | [![Clip 5](docs/assets/thumbnails/clip05-english-intro.jpg)](https://rohithyalla718-pixel.github.io/skydost/#demo) **[clip05 — English intro](https://rohithyalla718-pixel.github.io/skydost/#demo)** ([MP4](docs/assets/clips/clip05-english-intro.mp4)) | English introduction (also the English main demo) | 11s |
| 6 | [![Clip 6](docs/assets/thumbnails/clip06-english-assistant.jpg)](https://rohithyalla718-pixel.github.io/skydost/#demo) **[clip06 — English assistant](https://rohithyalla718-pixel.github.io/skydost/#demo)** ([MP4](docs/assets/clips/clip06-english-assistant.mp4)) | English assistant conversation | 16s |
| 7 | [![Clip 7](docs/assets/thumbnails/clip07-notepad-control.jpg)](https://rohithyalla718-pixel.github.io/skydost/#demo) **[clip07 — Notepad control](https://rohithyalla718-pixel.github.io/skydost/#demo)** ([MP4](docs/assets/clips/clip07-notepad-control.mp4)) | Controlling Notepad by voice/typing | 14s |
| 8 | [![Clip 8](docs/assets/thumbnails/clip08-settings-control.jpg)](https://rohithyalla718-pixel.github.io/skydost/#demo) **[clip08 — Settings control](https://rohithyalla718-pixel.github.io/skydost/#demo)** ([MP4](docs/assets/clips/clip08-settings-control.mp4)) | Opening and clicking through Windows Settings | 27s |

Same disclosure as above: user voice re-voiced for clarity (English and Telugu), SkyDost replies original, errors/private details/gaps cut.

---

## Privacy First

SkyDost controls your desktop, so privacy is built in — not bolted on. This is the headline feature, not fine print.

- 🔑 **Your keys stay on your PC.** API keys saved in Settings are stored locally in **Windows Credential Manager** (fallback: an encrypted DPAPI file at `~/.skydost/secrets.dpapi`, then session memory only). Settings shows only the last 4 characters. Keys are never bundled in releases, never logged, never echoed — and SkyDost has **no server of its own** to send them to. There is **no telemetry or analytics** in the code.
- 🛡️ **Strict Privacy Shield — ON by default.** Messaging, email, banking/UPI, login/OTP/checkout, and password-manager surfaces are hidden from logs and cloud AI and are never screenshot for vision. URLs are reduced to `scheme://host/[hidden]`, and sensitive text (OTPs, PINs, passwords, card/Aadhaar numbers, key-shaped tokens) is redacted before anything is logged or sent to a model. Honest limit: elements on shielded surfaces are still read **locally** so voice actions can work, and the local live monitor reads element names locally every few seconds — that local reading is not sent to cloud AI on shielded surfaces, and monitoring can be turned off in Settings.
- 🙈 **Blind Messenger Mode — OFF by default; enable it in Settings for manual-only chats.** When ON, SkyDost does not read inside messaging apps: click/search/message actions inside chats are refused and you handle those conversations yourself. It ships OFF so voice messaging can work out of the box, so **turn it on if you want maximum chat privacy**. We do not claim an absolute "black screen": the window title/URL is still probed locally to detect the surface, and the local monitor limit above still applies.
- 🔒 **Passwords are never read.** Fields marked as password fields by Windows or the browser are excluded from screen reading, clicking, and typing helpers; password areas are masked in screenshots; spoken/typed password/OTP/PIN/card text is refused with "enter manually" and logged only as `[private]`.
- 🚫 **Manual-only blocked apps & private contacts.** Password managers (1Password, Bitwarden, KeePass, LastPass, Dashlane, Proton Pass, …) are blocked by default — SkyDost asks you to open them yourself. Add your own blocked apps/sites (e.g. your bank) and private contacts in Settings → Privacy; SkyDost will not open, search, or message them.
- ⏹️ **Instant stop, always.** Press **Esc twice** (within a second) at any time to stop SkyDost immediately. It also yields the moment you click or type mid-action (instant takeover, on by default).
- ✅ **Approval only for security actions.** Sending a message or email, voice/video calls, and planner steps involving payments/banking, passwords/OTP, buying, submitting, or deleting always draft/ask first (`Send "…" to X? Yes or no.`). Click targets labelled Send/Pay/Delete/Password/OTP/Submit and similar are refused to a specific-action prompt, and live voice cannot click Send/Pay/Delete or press Enter in a chat by itself. Normal actions run hands-free. Honest limits: there is **no shutdown/restart command** (the planner refuses such steps), and explicit editor delete / close-all-windows commands you give directly run without an approval prompt.
- 🌐 **Network only where you point it.** Calls go only to the AI providers **you** configure with your own keys, to PyPI during install, to Microsoft's speech service only if the optional online voice speaks a reply, and to your own browser locally (`127.0.0.1`, Chrome DevTools) to work on the page you asked about. Screen/context is sent only to your configured provider, only while a command runs.

## Features

- **Telugu / English / Tanglish commands** — say it how you speak: `youtube open chey`, `paata pettu`, `linkedin open chesi message chey`. Telugu script and Roman Telugu are both understood; replies and the interface are in professional English.
- **Free workflow by default** — bring your own free-tier keys (Gemini + Groq + OpenRouter recommended). No subscription, no SkyDost account. See [Models and workflow](#models-and-workflow) for the exact, honest details.
- **An avatar that watches your cursor** — the floating SkyDost character follows your pointer with its eyes, breathes and blinks at rest, and shows Rest / Listening / Working state with a visible step list. If a step cannot be verified, it says so instead of claiming success.
- **Works in context** — commands run in the app/tab you are already in; a named app or site opens directly (installed app first, else web), one tab per task, no raw-prompt Google searches. Duplicate matches get numbered choices instead of a guess-click.
- **Real, visible control** — the pointer glides to the exact element and clicks with hit verification; keyboard shortcuts, typing (including long text), scrolling, tabs, volume, media, Windows Settings, editor shortcuts, and more.
- **Polarity guard** — `chrome open cheyaku` ("don't open Chrome") runs **nothing**. Complaints clarify instead of acting.
- **Typing always available** — if voice is unavailable or quota runs out, typing still works (see [Fallback](#fallback--when-voice-is-unavailable)).

---

## Download

| Your PC | Download | First launch |
|---|---|---|
| Windows 10/11 (64-bit) | **[SkyDost-RC44-publish.zip](../../releases/latest)** + `SHA256SUMS.txt` | Verify checksum → extract → run `INSTALL_SKYDOST.bat` |

Source ZIP only for this alpha — no compiled installer yet, nothing hidden: you can read every script before you run it. Signing is on the roadmap; see [Download safety](#download-safety--the-windows-smartscreen-warning).

## Install (Windows) — pin to pin

**Requirements:** Windows 10/11 · **64-bit Python 3.11, 3.12, 3.13, or 3.14** with Tcl/Tk (tick "tcl/tk and IDLE" and the Python launcher in the [python.org](https://www.python.org/downloads/windows/) installer) · a microphone for voice · your own free API key(s).

1. **Download** `SkyDost-RC44-publish.zip` and `SHA256SUMS.txt` from this repo's [Releases](../../releases/latest) page — nowhere else.
2. **Verify the checksum** before running anything: in PowerShell, in the download folder, run `Get-FileHash .\SkyDost-RC44-publish.zip -Algorithm SHA256` and confirm it matches the `SkyDost-RC44-publish.zip` line in `SHA256SUMS.txt` exactly. If it does not match, delete the file and re-download.
3. **Quit any running SkyDost** first (right-click the avatar → **Quit**).
4. **Extract** the ZIP into a fresh folder (e.g. `C:\SkyDost`). Do not run it from inside the ZIP.
5. **Run `INSTALL_SKYDOST.bat`** once. It checks Python (64-bit, 3.11+, Tkinter), creates a local `.venv` in that folder, installs the listed open-source packages from **PyPI (pypi.org) only**, and **starts SkyDost automatically** when setup passes. It needs **no administrator rights** and changes no system settings. If an *optional* package (Live SDK, websockets, online speech) fails to install, setup warns and continues — recorded speech/typing still work. Re-running the installer reuses the existing `.venv`.
6. **Later launches:** run **`START_SKYDOST.bat`**. The avatar appears on your desktop. (`START_SKYDOST_DEBUG.bat` shows a console for troubleshooting.)
7. **Add your free API key(s):** right-click the avatar → **Settings** → *AI Providers & Keys* → choose the provider, paste the key, **Save key**. Recommended free set: **Gemini + Groq + OpenRouter** (links in [Models and workflow](#models-and-workflow)). Keys are stored locally in Windows Credential Manager — never share them or commit them.
8. **Pick your Chrome profile:** Settings → *Agent Controls & Chrome Profile* → choose **your own** profile (the one you are signed in with), or leave it on Auto.
9. **Try it:** double-click the avatar (or press `Ctrl+Shift+Space`) and say `youtube open chey` — or single-click it and type the same.

### Click controls (exactly as built)

| Action | What happens |
|---|---|
| **Single click** | Opens/closes the type/chat panel. It appears after a short delay (your Windows double-click time, ~400 ms fallback) so a double click can be told apart — that pause is deliberate, not lag. |
| **Double click** | Voice toggle: starts/stops continuous live voice (main model), or starts/finishes one recorded voice turn in recorded modes. |
| **`Ctrl+Shift+Space`** | Same as double click — talk from anywhere. |
| **Right click** | Menu: **Stop · Export log · Settings · Quit**. |
| **Drag** | Moves the avatar; position is saved. Dragging never triggers a click action. |
| **Esc × 2** | Instant stop, any time. |

## Download safety & the Windows SmartScreen warning

SkyDost is a plain source ZIP from this repo's Releases — there is no compiled `.exe` installer. `INSTALL_SKYDOST.bat` is readable plain text: it creates a local `.venv`, installs the listed packages from **PyPI only**, and starts SkyDost. No admin rights, no registry/startup persistence, no Defender/firewall changes, no unknown binaries, no execution-policy bypass.

**Why Windows may still warn you.** This alpha is **not code-signed yet** and has no download reputation, so Microsoft Defender SmartScreen may show **"Windows protected your PC"** when you run the setup script from a downloaded ZIP. That means "Windows doesn't recognise this publisher yet" — expected for new unsigned open-source projects, and not by itself proof of harm. We cannot honestly guarantee zero warnings until SkyDost is code-signed or distributed via the Microsoft Store (both on the [roadmap](#roadmap)).

**Before running anything:**

1. Download only from this repo's official Releases page.
2. Verify the SHA-256 checksum (step 2 above). Mismatch → delete and re-download.
3. Optionally scan the ZIP with Windows Security (right-click → **Scan with Microsoft Defender**) and/or look the hash up on [VirusTotal](https://www.virustotal.com/) (searching by hash uploads nothing). A clean scan is reassuring, not a guarantee.
4. If SmartScreen appears **and** the checksum matched: **More info → Run anyway**. Never turn SmartScreen or Defender off globally for SkyDost. If "Run anyway" is unavailable (managed/work PC policy or Smart App Control), do not fight it — ask your administrator or wait for the signed release.

**Why antivirus tools may look closely.** A desktop agent legitimately uses features scanners watch: global hooks (only to detect *your* Esc×2 stop and takeover clicks — keystrokes are not recorded), synthetic keyboard/mouse input to type and click for you, screen/UI-Automation reading and occasional screenshots (masked/refused on private surfaces), clipboard access for paste-typing, local browser control via `127.0.0.1`, and reading SkyDost's own saved keys from Credential Manager. All of it is in the open source you just downloaded — read `src/skydost/` first if you like. That transparency is the point of shipping source instead of a binary.

---

## Try saying

Say it or type it — English, Telugu, or Tanglish, however you naturally phrase it. Commands run in the foreground app/tab unless you name another.

### Try saying — English

| Say / type this | SkyDost does |
|---|---|
| `Open YouTube` | Opens YouTube directly |
| `Play a song` | Plays a song in the current context |
| `Open LinkedIn and draft a message` | Opens LinkedIn, then drafts a message — and asks before sending |
| `Open Notepad and type hello` | Opens Notepad and types the text |
| `Volume up` / `Volume down` | Volume up / down (`Mute the volume` also works) |
| `Close Chrome` | Closes Chrome |
| `Don't open Chrome` | **Nothing** — SkyDost respects polarity |
| `Open Settings` | Opens Windows Settings (if it's ambiguous, SkyDost asks: app settings or desktop settings?) |
| `Select all and copy` | Select all, then copy — in the current app |
| `Next tab` / `Close tab` | Next tab / close tab |
| `Scroll down` | Scrolls the current page/app |
| `Explain this page` | Answers about what's on screen (shielded surfaces stay private) |

### Telugu / Tanglish

| Say / type this | SkyDost does |
|---|---|
| `youtube open chey` | Opens YouTube directly |
| `paata pettu` | Plays a song in the current context |
| `linkedin open chesi message chey` | Opens LinkedIn, then drafts a message — and asks before sending |
| `notepad open chesi hello type chey` | Opens Notepad and types the text |
| `volume penchu` / `volume tagginchu` | Volume up / down (`volume mute chey` also works) |
| `chrome close chey` | Closes Chrome |
| `chrome open cheyaku` | **Nothing** — "cheyaku" means *don't*, and SkyDost respects polarity (`vaddu` / "don't" work the same way) |
| `settings open chey` | Opens Windows Settings (if it's ambiguous, SkyDost asks: app settings or desktop settings?) |
| `select all chesi copy chey` | Select all, then copy — in the current app |
| `next tab ki vellu` / `tab close chey` | Next tab / close tab |
| `scroll down chey` | Scrolls the current page/app |
| `ee page gurinchi cheppu` | Answers about what's on screen (shielded surfaces stay private) |

Also supported: open/close apps and sites, maximise/minimise/focus windows, click by name or number (duplicate labels get numbered choices — say the number), in-app and web search using the live app's own search, play/pause/next/previous media, Wi-Fi on/off and Windows Settings sections, open a chat and draft a message (approval to send), voice/video calls (approval first), file upload, asking ChatGPT/Claude/Gemini in the browser, multi-step plans, and 100+ editor/browser/Windows shortcuts. Wake word "Hey SkyDost" exists but is **off by default** (the mic stays active when it's on).

## Models and workflow

**Free workflow is the default.** Add free-tier keys and SkyDost fails over between providers automatically, so one rate limit doesn't stop your day. There is no SkyDost subscription and no SkyDost server.

### Voice (Settings → *Voice & AI Brain* → voice model)

| Voice model | Role |
|---|---|
| **`v253-gemini-live-1`** | **Main voice (default).** Continuous Gemini Live conversation; needs a Gemini key. (Wire note: this UI name connects as Google's `models/gemini-live-1`.) |
| **`gemini-4-live`** | **Automatic fallback only** — if the main voice hits quota/access limits and auto-fallback is on (default), your next mic press runs one recorded-voice turn on the fallback path instead of failing. It is not an instant in-session switch. |
| `Recorded audio` | No live session: record one turn, transcribe, act. |
| `Gemini direct` | Batch Gemini transcription. |
| `Local voice only` | Offline faster-whisper `small` model — run `INSTALL_LOCAL_VOICE.bat` once (downloads the open Whisper model; that model fetch is by the library, not PyPI). |
| `gpt-live-1.2` | Optional OpenAI live voice — needs your own (paid) OpenAI key. Not part of the free default. |

Spoken replies use Microsoft edge-tts neural voices (English `en-IN-NeerjaNeural`, Telugu `te-IN-ShrutiNeural`) with an offline Windows SAPI fallback. Note: on a fresh profile the online-voice checkbox may show on while online replies are actually off until you toggle it once — known alpha quirk.

### Brain (Settings → *Voice & AI Brain* → brain provider)

Choose **`auto` (default), `gemini`, `groq`, `openai`, or `openrouter`**. Your chosen provider is tried first; the rest still fail over in Gemini → Groq → OpenAI → OpenRouter order. **There is no big-model picker in this alpha** — brain models are fixed in code so the free workflow stays predictable:

| Provider | Key | Brain model(s) used | Free? |
|---|---|---|---|
| Gemini | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) | `gemini-3.1-flash-lite` (also vision + transcription fallback) | Free tier |
| Groq | [console.groq.com/keys](https://console.groq.com/keys) | `llama-3.1-8b-instant`, `openai/gpt-oss-20b`, `openai/gpt-oss-120b`; speech-to-text `whisper-large-v3` | Free tier |
| OpenRouter | [openrouter.ai/keys](https://openrouter.ai/keys) | `openrouter/free` | Free models |
| OpenAI | [platform.openai.com/api-keys](https://platform.openai.com/api-keys) | `gpt-4o-mini`; `whisper-1`; optional `gpt-live-1.2` voice | **Paid** — optional |
| Sarvam | [dashboard.sarvam.ai](https://dashboard.sarvam.ai/) | Optional Telugu speech-to-text (`saaras:v4`, off by default) | Optional |

**Want bigger/paid models?** In this alpha that means adding that provider's API key in Settings (e.g. an OpenAI key enables the OpenAI brain/voice above) — there is no model-name picker to type arbitrary models into yet; that's on the roadmap. ⚠️ **Free users, read this:** with an OpenAI key saved, `auto` may try paid `gpt-4o-mini` **before** free OpenRouter. If you want a strictly free workflow, **don't add a paid key**, or pick a free provider (`gemini` / `groq` / `openrouter`) as your brain. The free default holds when no paid key is saved and `gpt-live-1.2` is not selected.

Speech-to-text (recorded mode) falls over Groq Whisper → Gemini → OpenAI → OpenRouter → local Whisper. Vision falls over Gemini → OpenAI → OpenRouter. Keys can also come from environment variables (`GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `OPENAI_API_KEY`, `SARVAM_API_KEY`); the Settings UI is the recommended route. Save 2–3 free keys — that's the whole trick to "free and it keeps working".

### Fallback — when voice is unavailable

If the main voice hits quota, SkyDost tells you and falls back (above). If **every** voice provider is exhausted, it says so honestly — *"Voice unavailable. Check quota or install local Whisper. You can still type."* — and **typing still works**: single-click the avatar and type the same command. Typing bypasses the mic and speech-to-text entirely, so it's the most accurate path and it **saves voice/STT API usage**; local commands (open/close/type/click/shortcuts) need no API key at all. Typed questions/plans still call the brain chain, with a small offline fallback if every provider fails.

## How SkyDost compares (honest)

|  | SkyDost | OpenAI Skydive | Opensky |
|---|---|---|---|
| Desktop | Windows 10/11 | macOS (ChatGPT app) | macOS, Windows, Linux |
| Price | Free, open source (MIT), your own free-tier keys | Paid ChatGPT plans | Free, open source (MIT) |
| Languages | **Telugu, English, Tanglish** — built for how India actually speaks | English-first | Many languages, English-first |
| Presence | Floating avatar that watches your cursor | Voice bar | Command bar |
| Privacy | **Privacy First**: Strict Privacy Shield on by default, Blind Messenger mode, keys in Windows Credential Manager, no telemetry | Cloud screen + voice | Local speech option, own-key/local models |
| Models | Free-tier failover: Gemini → Groq → OpenRouter (+ optional OpenAI/Sarvam) | OpenAI models | ChatGPT, Gemini, OpenRouter, local |
| Maturity | **Alpha** — rough edges, unsigned source ZIP | Commercial product | Signed installers, auto-update |

SkyDost does not claim to beat mature products at everything. Its bet is different: **your language, your keys, your privacy — free.** It is an independent clean-room open-source project, not affiliated with OpenAI or any other company, and claims no equivalence with any commercial product.

## Frequently asked questions

### Is SkyDost free?
Yes — the app is free and open source (MIT). You bring your own API key; free tiers from Gemini/Groq/OpenRouter are enough to start, and SkyDost fails over across providers when one hits its limit. Just don't add a paid key if you want it strictly free (see [Models and workflow](#models-and-workflow)).

### Who hears my voice?
Only the provider you configured. The main voice is `v253-gemini-live-1` (Gemini); `gemini-4-live` is only an automatic fallback. SkyDost has no server and no telemetry. Typed commands send text, not audio. `Local voice only` keeps transcription on your PC.

### Can it read my chats?
With Strict Privacy Shield on (default), chat/banking surfaces are hidden from logs and cloud AI and never screenshot. Turn on **Blind Messenger Mode** in Settings and SkyDost refuses to read or act inside messaging apps at all — you handle those conversations yourself. (Honest limits are spelled out under [Privacy First](#privacy-first) — no absolute black-screen claim.)

### Why does Windows warn me on download?
This alpha is an unsigned source ZIP with no download reputation yet, so SmartScreen may warn. Verify the SHA-256 checksum first — see [Download safety](#download-safety--the-windows-smartscreen-warning).

### Voice stopped working / quota error. What now?
Wait for the free-tier limit to reset, add another free provider key (Groq/OpenRouter) for failover, install local voice (`INSTALL_LOCAL_VOICE.bat`), or just type — typing always works and saves API usage.

### Does it work offline?
Not fully today. Local Whisper speech-to-text works offline and local commands need no key, but the brain needs a provider. Fuller offline mode is on the roadmap.

### Mac or Linux?
Windows-first for now. Other platforms are not supported yet.

### How do I report a bug?
Right-click the avatar → **Export log**, review the redacted log locally, then open an issue with the exact phrase you said/typed (Telugu/Tanglish examples especially welcome) and the log attached. Never paste API keys into an issue. See [SECURITY.md](SECURITY.md) for security reports.

## Known limits (alpha)

- Voice click/open reliability is still being hardened — typed commands are the most reliable today. Voice accuracy depends on your microphone, accent, network, and free-tier rate limits.
- Duplicate on-screen labels are handled with numbered choices, but some dense pages/apps still confuse targeting.
- Messaging send is approval-gated and verified, but some chat apps change layout often; a flow that works today may need a fix tomorrow.
- No big-model picker yet; brain models are fixed per provider (table above).
- Unsigned source ZIP: SmartScreen may warn; Python 3.11–3.14 must be installed first. No auto-update yet.
- Windows only. No shutdown/restart command (by design — the planner refuses it).

## Contributing

Issues and pull requests are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md). Especially valuable right now, from real alpha errors:

- 🎙️ **Voice click/open reliability** — commands understood but the click/open step failing.
- 🔢 **Duplicate labels** — better disambiguation when two elements share a name.
- 💬 **Messaging send verification** — proving a message actually sent, per chat app.
- ⚡ **Fallback & latency** — faster provider failover, fewer dead-air seconds.
- 📦 **Signed installer** — packaging/signing so SmartScreen stops warning (SignPath / Microsoft Store MSIX).

Start with a `good first issue`, include the exact phrase that failed, and attach an exported log (reviewed first). Please never run commands from issue comments, and never share API keys.

## Roadmap

- Signed installer (no SmartScreen warning) + auto-update
- Voice click/open reliability to typed-command level
- Big-model picker in Settings (choose your provider model explicitly)
- Fuller offline mode; more Indian languages
- Telugu README; macOS/Linux exploration

## Contributors

<table>
  <tr>
    <td align="center"><a href="https://github.com/rohithyalla718-pixel"><img src="https://github.com/rohithyalla718-pixel.png" width="80" alt="rohithyalla718-pixel"><br><strong>rohithyalla718-pixel</strong></a><br>Maintainer</td>
    <td align="center"><a href="https://github.com/Vishalyanamala27"><img src="https://github.com/Vishalyanamala27.png" width="80" alt="Vishalyanamala27"><br><strong>Vishalyanamala27</strong></a><br>Contributor</td>
    <td align="center"><a href="https://github.com/SaiScripts001"><img src="https://github.com/SaiScripts001.png" width="80" alt="SaiScripts001"><br><strong>SaiScripts001</strong></a><br>Contributor</td>
    <td align="center"><a href="https://github.com/Vamsikrishna799"><img src="https://github.com/Vamsikrishna799.png" width="80" alt="Vamsikrishna799"><br><strong>Vamsikrishna799</strong></a><br>Contributor</td>
  </tr>
</table>

## License

MIT — see [LICENSE](LICENSE). Copyright © 2026 Rohith Yalla.

<p align="center"><img src="docs/assets/skydost-icon.png" alt="SkyDost ping" width="40"><br><em>Your language. Your keys. Your privacy. Free.</em></p>
