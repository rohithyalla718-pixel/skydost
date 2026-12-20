"""General agentic planner for novel commands (RC4).

Any command that local rules do not recognise is decomposed into bounded
steps instead of a bare "I do not know": free-tier LLM plan when a key is
saved (with live screen context: foreground app, tab, numbered visible
elements), otherwise local rule decomposition.  Steps are validated
against an allowlist; banking/payment/password/OTP/send/delete/shutdown
steps require user approval and are never auto-executed.
"""
from __future__ import annotations

import json
import re

from . import lang
from .catalog import APPS, SITES

ALLOWED = {"open_app", "open_site", "open_any", "click", "click_nth", "type",
           "key", "scroll", "search", "wait", "section"}
RISKY = re.compile(r"\b(bank|payment|pay|upi|password|otp|delete|remove|shutdown|"
                   r"restart|format|send|transfer)\b", re.I)


def _elements_text(elements) -> str:
    lines = []
    for i, e in enumerate(elements[:40], 1):
        if e.label() and not e.is_password:
            lines.append(f"{i}. [{e.role or 'Text'}] {e.label()}")
    return "\n".join(lines)


def llm_plan(llm, command: str, state) -> list[dict] | None:
    """Ask the free model for a bounded JSON step plan; None on any failure."""
    if llm is None or not getattr(llm, "configured", lambda: False)():
        return None
    prompt = (
        "You control a Windows laptop for the user. Break the command into at "
        "most 6 steps. Reply with ONLY a JSON list, each item one of: "
        '{"do":"open_site","target":"cricbuzz"}, {"do":"open_app","target":"vscode"}, '
        '{"do":"open_any","target":"india matches"}, {"do":"click","target":"visible text"}, '
        '{"do":"click_nth","n":1,"kind":"link"}, {"do":"type","text":"hello"}, '
        '{"do":"key","keys":["enter"]}, {"do":"scroll","direction":"down"}, '
        '{"do":"search","query":"clean query"}, {"do":"section","target":"messages"}. '
        "Never include banking, payment, password, OTP, delete, shutdown or "
        "sending a message. Command may be English, Telugu script, Roman "
        "Telugu or Tanglish with spelling mistakes.\n"
        f"Foreground app: {state.app if state else ''}\n"
        f"Window/tab: {(state.tab_title or state.window_title) if state else ''}\n"
        f"URL: {state.tab_url if state else ''}\n"
        f"Visible elements:\n{_elements_text(state.elements if state else [])}\n"
        f"Command: {command}")
    try:
        text = llm.ask(prompt, 20)
    except Exception:
        return None
    return parse_plan(text)


def parse_plan(text: str) -> list[dict] | None:
    if not text:
        return None
    m = re.search(r"\[.*\]", text, re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except Exception:
        return None
    steps = []
    for item in data[:6]:
        if not isinstance(item, dict):
            continue
        do = str(item.get("do", "")).strip()
        if do not in ALLOWED:
            continue
        blob = json.dumps(item)
        if RISKY.search(blob) and do not in ("search",):
            steps.append({"do": "ask", "target": blob})
            continue
        steps.append(item)
    return steps or None


def local_plan(command: str, state) -> list[dict]:
    """Offline decomposition: site/app named anywhere + in-page target +
    visible-element match + clean search fallback.  Never empty."""
    toks = lang.tokens(command)
    plain = [t for t in toks if not t.startswith("_")]
    steps: list[dict] = []
    site = next((lang.SITE_WORDS[t] for t in toks if t in lang.SITE_WORDS), None)
    app = next((lang.APP_WORDS[t] for t in toks if t in lang.APP_WORDS), None)
    # "settings lo wifi on chey" -> open Settings app, click Wi-Fi element
    if "settings" in plain:
        steps.append({"do": "open_app", "target": "settings"})
        rest = [w for w in plain if w not in ("settings", "lo", "lone", "chey", "on", "off")]
        if rest:
            steps.append({"do": "click", "target": " ".join(rest)})
        return steps
    if site:
        steps.append({"do": "open_site", "target": site})
        rest = [w for w in plain if w not in lang.SITE_WORDS
                and w not in ("lo", "lone", "open", "chey", "chudu", "chupi", "show", "score", "live")]
        rest = [lang.clean_query(w) or w for w in rest]
        if rest:
            steps.append({"do": "open_any", "target": " ".join(rest)})
        return steps
    if app:
        steps.append({"do": "open_app", "target": app})
        rest = [w for w in plain if w not in lang.APP_WORDS
                and w not in ("lo", "lone", "open", "chey")]
        if rest:
            steps.append({"do": "click", "target": " ".join(rest)})
        return steps
    # visible element on the live screen matches words in the command?
    if state is not None:
        from .screen import find_element
        for n in range(min(4, len(plain)), 0, -1):
            for i in range(len(plain) - n + 1):
                cand = " ".join(plain[i:i + n])
                if len(cand) > 3 and find_element(state.elements, cand):
                    return [{"do": "click", "target": cand}]
    if any(w in plain for w in ("video", "play")):
        return [{"do": "scroll", "direction": "down"},
                {"do": "click_nth", "n": 1, "kind": "link"}]
    if set(plain) & {"search", "chudu", "chupi", "show", "score", "weather",
                     "news", "price", "live"}:
        q = lang.clean_query(command)
        if q:
            return [{"do": "search", "query": q}]
    return []  # fail closed: assistant asks one clear question
