"""Universal control layer (RC27).

Catalogues are shortcuts, never limits. Any live window is controlled
through generic primitives against its live elements and full Windows
keyboard shortcuts: UIA tree for Windows apps, CDP DOM for Chromium
browsers (Chrome/Brave/Edge), UIA/vision/keyboard for Firefox."""
from __future__ import annotations

import re

BROWSERS = {
    "chrome": {"exe": "chrome.exe", "name": "Chrome", "chromium": True,
               "user_data": r"Google\Chrome\User Data", "port_file": "cdp-port.txt"},
    "brave": {"exe": "brave.exe", "name": "Brave", "chromium": True,
              "user_data": r"BraveSoftware\Brave-Browser\User Data",
              "port_file": "cdp-port-brave.txt"},
    "edge": {"exe": "msedge.exe", "name": "Edge", "chromium": True,
             "user_data": r"Microsoft\Edge\User Data",
             "port_file": "cdp-port-edge.txt"},
    "firefox": {"exe": "firefox.exe", "name": "Firefox", "chromium": False,
                "user_data": r"Mozilla\Firefox\Profiles", "port_file": ""},
}
BROWSER_BY_EXE = {v["exe"]: k for k, v in BROWSERS.items()}

EDITOR_APPS = {"notepad.exe", "code.exe", "winword.exe", "wordpad.exe",
               "notepad++.exe", "sublime_text.exe", "excel.exe",
               "powerpnt.exe"}
PAGE_ACTIONS = {"click_link", "open_link", "tab", "address", "site_search"}
EDITOR_ACTIONS = {"editor_save", "editor_find", "editor_replace",
                  "editor_select_all", "editor_cut", "editor_clear",
                  "editor_print", "editor_wrap", "editor_zoom",
                  "editor_new", "editor_undo", "editor_redo", "clear_annotations"}

_KEY_ALIASES = {
    "ctrl": "ctrl", "control": "ctrl", "alt": "alt", "option": "alt", "shift": "shift",
    "win": "win", "windows": "win", "super": "win", "cmd": "win", "command": "win",
    "enter": "enter", "return": "enter", "tab": "tab",
    "esc": "esc", "escape": "esc", "space": "space", "spacebar": "space",
    "backspace": "backspace", "delete": "delete", "del": "delete",
    "insert": "insert", "home": "home", "end": "end",
    "pageup": "pageup", "pgup": "pageup", "pagedown": "pagedown", "pgdn": "pagedown",
    "left": "left", "right": "right", "up": "up", "down": "down",
    "capslock": "capslock", "numlock": "numlock", "scrolllock": "scrolllock",
    "printscreen": "printscreen", "prtsc": "printscreen", "prtscr": "printscreen", "prtscrn": "printscreen",
    "pause": "pause", "break": "pause", "apps": "apps", "menu": "apps",
    "backtick": "backtick", "`": "backtick",
    "+": "=", "plus": "=", "=": "=", "equals": "=",
    "-": "-", "minus": "-",
    ",": ",", "comma": ",",
    ".": ".", "dot": ".", "period": ".",
    ";": ";", "semicolon": ";",
    "/": "/", "slash": "/", "\\": "\\", "backslash": "\\",
    "[": "[", "]": "]", "'": "'",
    **{f"f{i}": f"f{i}" for i in range(1, 13)},
    **{str(i): str(i) for i in range(0, 10)},
}


def browser_kind(app: str = "", url: str = "") -> str:
    return BROWSER_BY_EXE.get((app or "").lower(), "")


def is_editor(app: str = "", title: str = "") -> bool:
    return (app or "").lower() in EDITOR_APPS or "notepad" in (title or "").lower()


def capability(action: str, app: str = "", url: str = "",
               elements=()) -> tuple[bool, str]:
    kind = browser_kind(app, url)
    if action in PAGE_ACTIONS:
        if kind:
            return True, ""
        return False, "that needs a browser page"
    if action in EDITOR_ACTIONS:
        if action in ("editor_select_all", "editor_cut", "editor_undo", "editor_redo", "editor_clear", "editor_print"):
            return True, ""
        if is_editor(app) or kind:
            return True, ""
        return False, "that needs a document/editor"
    if action in ("type", "copy", "paste", "select", "scroll", "click",
                  "menu", "dialog", "keys", "key", "shortcut", "pointer_click",
                  "window_focus", "drag", "universal"):
        return True, ""
    return True, ""


def parse_universal(raw: str):
    """Classify generic UI/OS/keyboard actions in English, Tenglish, or Telugu."""
    t = re.sub(r"\s+", " ", (raw or "").strip().lower())
    t = re.sub(r"\s+_(do|open|put)\b", " chey", t)
    plain = re.sub(r"\b(chey|cheyyi|cheyandi|karo|please|mowa|bro|ani|nokku|nokkandi|press|hit|tap)\b", "", t).strip()
    plain = re.sub(r"\s+", " ", plain)
    plain = re.sub(r"\s+(txt|docx?|xlsx?|pptx?|pdf|md|py|json|csv|png|jpe?g)\b",
                   r".\1", plain)

    m = re.search(r"(-?\d+(?:\.\d+)?)\s*(plus|minus|times|multiplied by|divided by|\+|-|\*|/|x)\s*(-?\d+(?:\.\d+)?)", t)
    if m and any(w in t for w in ("calculate", "calculator", "entha", "how much", "compute", "+", "*", "/")):
        return {"action": "calculate", "a": m.group(1), "op": m.group(2), "b": m.group(3)}
    if re.search(r"\b(?:clear|erase|remove|hide)\s+(?:all\s+)?(?:drawings?|annotations?|ink|marks?)\b|డ్రాయింగ్స్\s*(?:తీసేయి|క్లియర్)", t):
        return {"action": "clear_annotations"}
    if "_open" not in t and (re.search(r"\bdraw\b", t) or any(w in t for w in ("rectangle", "circle veyyi", "circle draw"))):
        shape = "rectangle" if "rectangle" in t else "circle" if "circle" in t else "line"
        return {"action": "draw", "shape": shape}
    m = re.match(r"(?:rename)\s+(.+?)\s+(?:to|ga)\s+(.+)$", plain)
    if m:
        return {"action": "rename_file", "target": m.group(1).strip(), "text": m.group(2).strip()}
    m = re.match(r"(?:copy)\s+(.+?)\s+(?:to|ki)\s+(.+)$", plain)
    if m and "file" in t or (m and any(w in t for w in ("downloads", "documents", "desktop", "folder"))):
        return {"action": "copy_file", "target": m.group(1).strip(), "text": m.group(2).strip()}
    if any(w in t for w in ("mute chey", "mute me", "unmute", "join meeting", "join chey",
                            "leave meeting", "share screen", "camera on", "camera off")):
        act = ("unmute" if "unmute" in t else "mute" if "mute" in t else
               "leave" if "leave" in t else "share" if "share" in t else
               "camera" if "camera" in t else "join")
        return {"action": "meeting", "target": act}
    if any(w in t for w in ("bold", "italic", "underline", "font size")):
        return {"action": "format", "target": "bold" if "bold" in t else
                "italic" if "italic" in t else "underline" if "underline" in t else "font"}
    if any(w in t for w in ("play pause", "pause chey", "resume chey")) and \
            any(w in t for w in ("spotify", "music", "song", "media")):
        return {"action": "media_toggle"}
    m = re.match(r"(?:right click|double click)\s+(?:on\s+)?(.+)$", plain)
    if m:
        return {"action": "click", "target": m.group(1).strip(),
                "button": "right" if t.startswith("right") else "double"}
    m = re.match(r"(?:drag)\s+(.+?)\s+(?:to|ki)\s+(.+)$", plain)
    if m:
        return {"action": "drag", "target": m.group(1).strip(), "text": m.group(2).strip()}

    if re.search(r"\b(?:show desktop|minimize all|desktop chupinchu|desktop chupi)\b", t):
        return {"action": "key", "keys": ["win", "d"]}
    if re.search(r"\b(?:task view|all windows|switch window|alt tab|window switch)\b", t):
        return {"action": "key", "keys": ["win", "tab"] if "task view" in t or "all windows" in t else ["alt", "tab"]}
    if re.search(r"\b(?:take (?:a )?screenshot|screenshot teeyi|screenshot teesuko|snipping)\b", t):
        return {"action": "key", "keys": ["win", "shift", "s"]}
    # RC35 (Joyride/Skydive imported navigation & annotation commands)
    if re.search(r"\bselect\s+(?:to\s+)?(?:the\s+)?(?:top|start(?:\s+of\s+document)?)\b", t):
        return {"action": "key", "keys": ["ctrl", "shift", "home"]}
    if re.search(r"\bselect\s+(?:to\s+)?(?:the\s+)?(?:bottom|end(?:\s+of\s+document)?)\b", t):
        return {"action": "key", "keys": ["ctrl", "shift", "end"]}
    if re.search(r"\bselect\s+(?:the\s+)?(?:word\s+left|previous\s+word)\b", t):
        return {"action": "key", "keys": ["ctrl", "shift", "left"]}
    if re.search(r"\bselect\s+(?:the\s+)?(?:word\s+right|next\s+word)\b", t):
        return {"action": "key", "keys": ["ctrl", "shift", "right"]}
    if re.search(r"\bselect\s+(?:to\s+)?(?:line\s+start|start\s+of\s+line)\b", t):
        return {"action": "key", "keys": ["shift", "home"]}
    if re.search(r"\bselect\s+(?:to\s+)?(?:line\s+end|end\s+of\s+line)\b", t):
        return {"action": "key", "keys": ["shift", "end"]}
    if re.search(r"\b(?:word\s+left|previous\s+word)\b", t):
        return {"action": "key", "keys": ["ctrl", "left"]}
    if re.search(r"\b(?:word\s+right|next\s+word)\b", t):
        return {"action": "key", "keys": ["ctrl", "right"]}
    if re.search(r"\b(?:line\s+start|start\s+of\s+line)\b", t):
        return {"action": "key", "keys": ["home"]}
    if re.search(r"\b(?:line\s+end|end\s+of\s+line)\b", t):
        return {"action": "key", "keys": ["end"]}
    if re.search(r"\b(?:document\s+start|top\s+of\s+(?:the\s+)?(?:document|page)|go\s+to\s+top)\b", t):
        return {"action": "key", "keys": ["ctrl", "home"]}
    if re.search(r"\b(?:document\s+end|bottom\s+of\s+(?:the\s+)?(?:document|page)|go\s+to\s+bottom)\b", t):
        return {"action": "key", "keys": ["ctrl", "end"]}
    if re.search(r"\bforward\s+delete\b", t):
        return {"action": "key", "keys": ["delete"]}

    # RC39: Complete PDF keyboard shortcuts (English + Tenglish + Roman Telugu + Telugu)
    from .shortcuts import resolve_shortcut
    _sc = resolve_shortcut(raw)
    if _sc and _sc.get("shortcut_id") not in ("editor_select_all", "editor_copy", "editor_cut", "editor_paste", "editor_undo", "editor_redo", "editor_save", "editor_find", "browser_back", "browser_forward", "browser_reload", "browser_new_tab", "browser_close_tab", "browser_next_tab", "browser_prev_tab", "key_refresh"):
        if _sc.get("shortcut_id") == "word_left": return {"action": "key", "keys": ["ctrl", "left"]}
        if _sc.get("shortcut_id") == "word_right": return {"action": "key", "keys": ["ctrl", "right"]}
        if _sc.get("shortcut_id") == "line_start": return {"action": "key", "keys": ["home"]}
        if _sc.get("shortcut_id") == "line_end": return {"action": "key", "keys": ["end"]}
        if _sc.get("shortcut_id") == "doc_start": return {"action": "key", "keys": ["ctrl", "home"]}
        if _sc.get("shortcut_id") == "doc_end": return {"action": "key", "keys": ["ctrl", "end"]}
        return _sc

    if re.search(r"\b(?:press|hit|nokku|nokkandi|press chey)\b|నొక్కు", t):
        combo = re.sub(r"(?i)\b(?:press|hit|nokku|nokkandi|key|button|the|please|mowa|bro|chey|cheyyi)\b|నొక్కు", " ", t)
        combo = combo.replace("+", " ").replace("-", " ")
        combo = combo.replace("page up", "pageup").replace("page down", "pagedown")
        combo = combo.replace("arrow ", "").replace("control", "ctrl").replace("windows", "win")
        combo = combo.replace("ఎంటర్", "enter").replace("బ్యాక్‌స్పేస్", "backspace").replace("బ్యాక్స్పేస్", "backspace")
        combo = combo.replace("ఎస్కేప్", "esc").replace("స్పేస్", "space").replace("ట్యాబ్", "tab")
        parts = [p.strip() for p in combo.split() if p.strip()]
        keys = []
        for p in parts:
            if p in _KEY_ALIASES:
                keys.append(_KEY_ALIASES[p])
            elif len(p) == 1 and p.isalnum():
                keys.append(p)
        if keys and len(keys) <= 4 and not (set(keys) == {"delete"} and re.search(r"\b(?:account|file|message|chat|email|photo|video|folder)\b", t)):
            return {"action": "key", "keys": keys}
    if _sc and _sc.get("shortcut_id") not in ("browser_back", "browser_forward", "browser_reload", "browser_new_tab", "browser_close_tab", "browser_next_tab", "browser_prev_tab", "key_refresh"):
        return _sc
    if re.fullmatch(r"(?:page up|pageup|page down|pagedown|enter|backspace|escape|esc|home|end|arrow up|arrow down|arrow left|arrow right|f[1-9]|f1[0-2]|ctrl\s*\+?\s*[a-z0-9]|ctrl\s*\+?\s*shift\s*\+?\s*[a-z0-9]|alt\s*\+?\s*(?:tab|f4|left|right|up|p|d|enter|space|esc)|win\s*\+?\s*[a-z0-9+,.;]|win\s*\+?\s*(?:ctrl|shift)\s*\+?\s*[a-z0-9f]+|shift\s*\+?\s*(?:delete|space|f10|home|end|left|right))", plain):
        norm = plain.replace("+", " ").replace("page up", "pageup").replace("page down", "pagedown").replace("arrow ", "")
        keys = [_KEY_ALIASES.get(k, k) for k in norm.split() if k in _KEY_ALIASES or (len(k) == 1 and k.isalnum())]
        if keys:
            return {"action": "key", "keys": keys}
    return None


def editor_action(raw: str):
    """Universal editing/document shortcuts (Notepad/Word/VS Code/Chrome/WhatsApp/...)."""
    t = re.sub(r"\s+", " ", (raw or "").strip().lower())
    t = re.sub(r"\s+_(do|open|put)\b", " chey", t)
    m = re.search(r"save as\s+(.+?)(?:\s+chey|\s+ani|$)", t)
    if m:
        name = m.group(1).strip()
        name = re.sub(r"\s+(txt|docx?|xlsx?|pptx?|pdf|md|py|json|csv)$",
                      r".\1", name)
        return {"action": "editor_save_as", "text": name}
    if re.search(r"\bsave\b|సేవ్", t) and not re.search(r"save as", t):
        return {"action": "editor_save"}
    m = re.search(r"(?:replace)\s+(.+?)\s+(?:with|tho)\s+(.+?)(?:\s+chey|$)", t)
    if m:
        return {"action": "editor_replace", "target": m.group(1).strip(),
                "text": m.group(2).strip()}
    m = re.search(r"(?:find in (?:this )?(?:page|document|file)|search in (?:this )?(?:document|file)|ctrl\s*\+\s*f|find|vetuku)\s+(.+?)(?:\s+chey|\s+ani|$)", t)
    if m and not re.search(r"\b(?:chrome|google|youtube|whatsapp|linkedin|brave|edge|messaging)\b", t):
        return {"action": "editor_find", "target": m.group(1).strip()}
    if re.search(r"\b(?:select all(?: the text| text| everything)?|anthaa? select|mothh?am select|mothh?anni select|anni select|text mothh?am select|text mothh?anni select|select the whole text|(?:type\s+chesina|typed|aa|ee|the|that|this)?\s*text(?:\s+ni)?\s+select)\b|మొత్తం సెలెక్ట్|అన్నీ సెలెక్ట్", t):
        return {"action": "editor_select_all"}
    if re.search(r"\bcopy\b|కాపీ", t) and "file" not in t and not any(
            w in t for w in ("downloads", "documents", "desktop", "folder")):
        return {"action": "copy"}
    if re.search(r"\bcut\b|కట్", t) and "file" not in t and not re.search(r"\b(?:call|video|audio|power)\b", t):
        return {"action": "editor_cut"}
    if re.search(r"\bpaste\b|పేస్ట్", t):
        return {"action": "paste"}
    if re.search(r"\b(?:clear(?: all)?(?: the)? text|clear (?:all|field|box)|erase all|text clear|anni erase)\b", t):
        return {"action": "editor_clear"}
    if re.search(r"\bprint\b|ప్రింట్", t) and not re.search(r"\b(?:printscreen|prtsc|print\s+function|python)\b", t):
        return {"action": "editor_print"}
    if "new file" in t or "kottha file" in t or "new tab" in t and "notepad" in t:
        return {"action": "editor_new"}
    if "word wrap" in t or "wrap on" in t or "wrap off" in t:
        return {"action": "editor_wrap", "on": "off" not in t}
    if "zoom" in t and "_open" not in t and any(
            w in t for w in ("zoom in", "zoom out", "zoom penchu",
                             "zoom taggu", "zoom reset")):
        return {"action": "editor_zoom",
                "dir": "out" if any(w in t for w in ("out", "taggu", "small")) else
                       "reset" if "reset" in t else "in"}
    if re.search(r"\bundo\b|అన్‌డూ|అన్డూ", t):
        return {"action": "editor_undo"}
    if re.search(r"\bredo\b|రీడూ", t):
        return {"action": "editor_redo"}
    return None
