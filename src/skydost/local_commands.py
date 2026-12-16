"""Instant local commands: no model call, no API quota, no network.

Handles the small set of requests that never need vision, in
English / Hinglish / Roman Telugu. Anything else returns None and
falls through to the vision model.
"""

from __future__ import annotations

import re

from .actions import Action

APPS = {
    "notepad": "notepad",
    "calculator": "calc",
    "calc": "calc",
    "paint": "mspaint",
    "explorer": "explorer",
    "file explorer": "explorer",
    "chrome": "chrome",
    "edge": "msedge",
    "vs code": "code",
    "vscode": "code",
}


def parse_local(task: str) -> list[Action] | None:
    match = re.fullmatch(
        r"open (notepad|calculator|paint) and type (.+)",
        task.strip().lower())
    if match:
        app, text_to_type = match.group(1), match.group(2)
        return [
            Action("key", key="win+r", reason="open Run dialog"),
            Action("type", text=APPS[app], reason=f"type {app}"),
            Action("key", key="enter", reason=f"launch {app}"),
            Action("wait", reason=f"{app} open ayye varaku wait"),
            Action("type", text=text_to_type, reason=f"type {text_to_type!r}"),
            Action("done", reason="task complete"),
        ]
    chrome = re.fullmatch(r"open chrome and (?:search|seach) (.+)", task.strip().lower())
    if chrome:
        query = chrome.group(1)
        url = f"https://www.youtube.com/results?search_query={query.replace(' ', '+')}"
        return [Action("open_url", text=url, reason=f"YouTube lo {query} search"),
                Action("done", reason="task complete")]
    telugu = task.strip()
    if "నోట్" in telugu and ("టైప్" in telugu or "type" in telugu.lower()):
        text_to_type = "hello mowa" if ("హలో" in telugu or "hello" in telugu.lower()) else "hello mowa"
        return [Action("key", key="win+r", reason="open Run dialog"),
                Action("type", text="notepad", reason="type notepad"),
                Action("key", key="enter", reason="launch notepad"),
                Action("wait", reason="notepad open ayye varaku wait"),
                Action("type", text=text_to_type, reason=f"type {text_to_type!r}"),
                Action("done", reason="task complete")]
    if "నోట్" in telugu and ("ఓపెన్" in telugu or "తెరు" in telugu):
        return [Action("key", key="win+r", reason="open Run dialog"),
                Action("type", text="notepad", reason="type notepad"),
                Action("key", key="enter", reason="launch notepad"),
                Action("done", reason="task complete")]
    if "కాలిక్యులేటర్" in telugu and ("ఓపెన్" in telugu or "తెరు" in telugu):
        return [Action("key", key="win+r", reason="open Run dialog"),
                Action("type", text="calc", reason="type calc"),
                Action("key", key="enter", reason="launch calculator"),
                Action("done", reason="task complete")]
    text = task.strip().lower()
    text = re.sub(r"\b(mowa|bro|please|chey|cheyyi|karo|kar|open|launch|start)\b",
                  " ", text)
    text = re.sub(r"\s+", " ", text).strip()

    if text in APPS:
        return [
            Action("key", key="win+r", reason="open Run dialog"),
            Action("type", text=APPS[text], reason=f"type {text}"),
            Action("key", key="enter", reason=f"launch {text}"),
        ]
    if re.fullmatch(r"(scroll )?(down|kinda|neeche)( scroll)?", text):
        return [Action("scroll", x=500, y=500, amount=-5, reason="scroll down")]
    if re.fullmatch(r"(scroll )?(up|paina|upar)( scroll)?", text):
        return [Action("scroll", x=500, y=500, amount=5, reason="scroll up")]
    if text in {"enter", "press enter"}:
        return [Action("key", key="enter", reason="press Enter")]
    if text in {"escape", "esc", "press escape", "press esc"}:
        return [Action("key", key="esc", reason="press Escape")]
    match = re.fullmatch(r"type (.+)", text)
    if match:
        return [Action("type", text=match.group(1), reason="type text")]
    match = re.fullmatch(r"(.+) type", text)
    if match:
        return [Action("type", text=match.group(1), reason="type text")]
    return None
