"""OpenAI-compatible vision provider, configured purely by environment.

Presets (see .env.example):
- Gemini free tier:  SKYDOST_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
- OpenRouter:        SKYDOST_BASE_URL=https://openrouter.ai/api/v1
- Ollama local:      SKYDOST_BASE_URL=http://localhost:11434/v1  (key can be "ollama")
Keys come from the environment only — never hard-code or commit one.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.request

from .actions import SYSTEM_PROMPT


class Provider:
    def __init__(self) -> None:
        self.base_url = os.environ.get(
            "SKYDOST_BASE_URL",
            "https://generativelanguage.googleapis.com/v1beta/openai",
        ).rstrip("/")
        self.api_key = os.environ.get("SKYDOST_API_KEY", "")
        self.model = os.environ.get("SKYDOST_MODEL", "")
        if not self.model:
            raise SystemExit(
                "Set SKYDOST_MODEL to a vision model id "
                "(see .env.example for free-tier presets)."
            )
        if not self.api_key and "localhost" not in self.base_url:
            raise SystemExit("Set SKYDOST_API_KEY (free key, see .env.example).")

    def next_action(self, task: str, screenshot_png: bytes, history: list[str]) -> str:
        image_b64 = base64.b64encode(screenshot_png).decode()
        user_text = (
            f"Task: {task}\n"
            f"Steps already taken: {history or 'none'}\n"
            "What is the single next action?"
        )
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_text},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{image_b64}"},
                        },
                    ],
                },
            ],
            "temperature": 0.1,
        }
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            data = json.load(response)
        return data["choices"][0]["message"]["content"]
