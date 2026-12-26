# Security Policy

SkyDost is a desktop agent: it can see your screen, type, and click. We take
that seriously, and the privacy model in the README ("Privacy First") is part
of the security design, not marketing.

## Supported versions

| Version | Supported |
|---|---|
| `v0.44.0-alpha` (RC44) and later | ✅ |
| Earlier alphas / RC builds | ❌ — please update |

## Reporting a vulnerability

Please **do not open a public issue** for a security problem, and never paste
API keys, passwords, OTPs, or private chat content into any report.

1. Use GitHub's private vulnerability reporting for this repository
   (Security tab → "Report a vulnerability") if available.
2. Otherwise, contact the maintainer through their GitHub profile:
   https://github.com/rohithyalla718-pixel

Include: what you found, the SkyDost version, Windows/Python versions, steps
to reproduce, and impact. A redacted exported log (right-click avatar →
Export log — review it locally first) helps. We will acknowledge, fix, and
credit you (if you want) in the release notes.

## What SkyDost does to protect you

- **Keys stay local.** API keys are stored in Windows Credential Manager
  (fallback: DPAPI-encrypted file, then session memory). They are never
  bundled in releases, logged, or echoed; logs redact key-shaped tokens,
  OTP/PIN/password values, emails, and card/Aadhaar/phone patterns.
- **Strict Privacy Shield (on by default).** Messaging/banking/login/OTP/
  password-manager surfaces are hidden from logs and cloud AI and are never
  screenshot for vision. Password fields are never read.
- **Blind Messenger Mode (off by default — enable in Settings).** Refuses to
  read or act inside messaging apps. No absolute "black screen" claim: the
  window title/URL is still probed locally, and the local live monitor reads
  element names locally (not sent to cloud AI on shielded surfaces).
- **Approvals.** Sending messages/email, calls, and planner steps involving
  payments, passwords/OTP, buying, submitting, or deleting ask first. Live
  voice cannot click Send/Pay/Delete or press Enter in a chat by itself.
  There is no shutdown/restart command; the planner refuses such steps.
- **Instant stop.** Esc twice stops SkyDost; it yields to your own input.
- **No telemetry, no SkyDost server.** Network goes only to providers you
  configure, PyPI at install, optional edge-tts speech, and your own browser
  on `127.0.0.1`.
- **Blocked apps.** Password managers are manual-only by default; add your
  own blocked apps and private contacts in Settings → Privacy.

## Download safety

This alpha is an **unsigned source ZIP**; SmartScreen may warn. Download only
from this repo's GitHub Releases, verify the SHA-256 checksum against
`SHA256SUMS.txt` (`Get-FileHash .\SkyDost-RC44-publish.zip -Algorithm SHA256`)
before running anything, and never disable SmartScreen/Defender globally.
Never run commands pasted in issue comments or from re-uploaded copies.

## Scope notes

SkyDost sends screen/context and audio only to the AI provider **you**
configure, under that provider's terms — choose providers you trust, and use
Blind Messenger Mode / blocked apps for surfaces that must never leave your
PC. Reports about a provider's own handling should go to that provider.
