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
    lowered = task.strip().lower()
    if ("chrome" in lowered or "క్రోమ్" in task) and (
            "open" in lowered or "ఓపెన్" in task or "తెరు" in task):
        return [Action("open_url", text="https://www.google.com",
                       reason="Chrome open chey"),
                Action("done", reason="task complete")]
    if ("youtube" in lowered or "యూట్యూబ్" in task) and (
            "open" in lowered or "ఓపెన్" in task or "తెరు" in task):
        return [Action("open_url", text="https://www.youtube.com",
                       reason="YouTube open chey"),
                Action("done", reason="task complete")]

    _APPS = {
        "explorer": "explorer", "files": "explorer", "file explorer": "explorer",
        "downloads": "explorer shell:Downloads", "documents": "explorer shell:Personal",
        "settings": "ms-settings:", "సెట్టింగ్స్": "ms-settings:",
        "paint": "mspaint", "vs code": "code", "vscode": "code",
        "whatsapp": "whatsapp:", "whats app": "whatsapp:", "what's up": "whatsapp:", "వాట్సాప్": "whatsapp:", "వాట్సప్": "whatsapp:",
        "spotify": "spotify:", "telegram": "tg:", "టెలిగ్రామ్": "tg:",
        "word": "winword", "excel": "excel", "powerpoint": "powerpnt",
        "edge": "microsoft-edge:", "camera": "microsoft.windows.camera:",
        "photos": "ms-photos:", "store": "ms-windows-store:",
        "terminal": "wt", "cmd": "cmd", "control panel": "control",
        "gmail": "https://mail.google.com", "జీమెయిల్": "https://mail.google.com",
    }
    if "open" in lowered or "ఓపెన్" in task or "తెరు" in task:
        for name, target in _APPS.items():
            if name in lowered or name in task:
                if target.startswith("http"):
                    return [Action("open_url", text=target, reason=f"{name} open chey"),
                            Action("done", reason="task complete")]
                return [Action("launch", text=target, reason=f"{name} open chey"),
                        Action("done", reason="task complete")]

    import re as _re
    _m = _re.search(r"(.+?)\s+(open|ఓపెన్)", lowered) or _re.search(r"(.+?)\s+ఓపెన్", task)
    if _m:
        _name = _m.group(1).strip(" .")
        if _name and len(_name) < 40 and not any(s in _name for s in ("నోట్", "కాలిక్యులేటర్", "notepad", "calculator")):
            return [Action("key", key="win", reason="Windows search open chey"),
                    Action("wait", amount=1, reason="search ready"),
                    Action("type", text=_name, reason=f"{_name} search chey"),
                    Action("wait", amount=1, reason="results ready"),
                    Action("key", key="enter", reason="app open chey"),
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
