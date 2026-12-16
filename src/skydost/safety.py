"""Safety gate: flag actions that need an extra explicit confirmation."""

from __future__ import annotations

import re

from .actions import Action

RISKY_WORDS = re.compile(
    r"\b(send|delete|remove|pay|payment|buy|purchase|checkout|submit|"
    r"password|otp|pin|cvv|bank|transfer|uninstall|format|erase|"
    r"confirm order|place order)\b",
    re.IGNORECASE,
)


def risk_reason(action: Action, task: str = "") -> str | None:
    """Return why this action is risky, or None if it looks routine."""
    haystack = f"{action.reason} {action.text} {task}"
    match = RISKY_WORDS.search(haystack)
    if match:
        return f"mentions '{match.group(0)}'"
    if action.type == "key" and action.key in {"delete", "shift+delete"}:
        return "delete key"
    return None
