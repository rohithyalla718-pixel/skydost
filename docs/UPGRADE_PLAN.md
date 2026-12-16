# How SkyDost becomes the Windows upgrade

Freefall already proved the demand and is macOS-first with a Windows
preview. Shipping "also on Windows" alone is therefore not an upgrade —
it is a race we could lose when their Windows build stabilises.
SkyDost earns the upgrade claim for Windows users only by beating it on
the things Windows users actually feel:

## The upgrade checklist

1. **One-click install** — a signed Windows installer, no Python, no
   terminal, no unsigned-MSI warning.
2. **Background mode via UI Automation** — act inside apps through the
   Windows accessibility tree without seizing the user's mouse, and use
   far fewer screenshots (cheaper on free-tier quotas).
3. **Telugu / Hinglish voice** — speak and get replies in the user's
   language, not only English commands.
4. **Free-tier presets + failover** — one-click Gemini free /
   OpenRouter free / Ollama setup; when one rate-limits, fail over to
   the next automatically instead of dying mid-task.
5. **Instant local commands** — open app, scroll, switch tab, type:
   handled on-device in milliseconds with zero model calls.
6. **Guide/teach mode** — overlay pointer and circles that show where
   to click instead of clicking, for learning new software.
7. **Safety first** — dry-run by default, per-action approval, app
   blocklist for banking/password screens, Esc emergency stop.
8. **Proof** — a demo video plus a small public benchmark: task,
   success, seconds, model calls, cost (target: ₹0).

## Route decision

- **Fork Freefall (MIT):** fastest to feature parity, but the brand,
  stars, and credit stay with the original project; our work becomes a
  contribution to theirs.
- **Own SkyDost repo:** slower, but the Windows-first brand and the
  Telugu/free-tier angle are ours.
- **Hybrid (recommended):** own repo and original code, study the
  public architecture ideas, and differentiate on the checklist above.

## Build order

- v0.1 (done): action schema, safety gate, dry-run loop, provider
  presets, offline Windows test pack.
- v0.2: real-model dry-run on Windows, screenshot-on-change,
  UI Automation element list, instant local commands.
- v0.3: voice in (Telugu/Hinglish), floating control pill, guide mode.
- v0.4: free-tier failover, packaged installer, demo video + benchmark.
- v1.0: signed installer, public launch post.
