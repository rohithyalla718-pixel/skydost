# SkyDost architecture notes

## Clean-room rule

SkyDost is built from publicly documented behaviour of voice + screen
agents (announcements, help pages, reviews). No proprietary app was
decompiled, no traffic was intercepted, and no third-party code, name,
logo, or UI assets are copied. The name, UI, and code are original.

## Why screenshot-on-change, not live video

Skydive streams live video to a paid model tuned for it. Free tiers cannot
sustain that: every frame would burn rate limit. SkyDost instead:

1. Reads the Windows UI Automation tree first (roadmap) — element names and
   bounds are cheap text and often enough to click accurately.
2. Falls back to a downscaled screenshot only when the screen changed.
3. Asks the model for exactly one JSON action, validates it, gates it
   through the safety check, and only then executes.

That keeps a 10-step task near 10 model calls instead of hundreds.

## Provider strategy

One OpenAI-compatible client, three free presets: Gemini free tier,
OpenRouter `:free` vision models, and Ollama local models (including
open computer-use models such as UI-TARS builds). Failover between them
on rate-limit is roadmap v0.2.

## Threat model

- Screen content is untrusted data: it can contain prompt injection.
  The system prompt says so, and every action still needs user approval.
- Secrets on screen (passwords, OTPs, banking) must never be typed or
  sent to a cloud model. Teach/dry-run mode is the safe default.
- API keys live only in environment variables, never in the repo.
