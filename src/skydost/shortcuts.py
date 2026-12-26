"""Complete Windows 11/10 & SkyDost Keyboard Shortcuts Registry (RC39).

Covers all 7 sections of the SkyDost & Windows System Control Reference PDF:
1. Action & command verbs (open_app, web_search, window, click/double/right,
   click_name, choose, type, hotkey, press/press_key, scroll).
2. Essential Windows System & Shell shortcuts.
3. Window Management & Virtual Desktops.
4. Text Editing, Selection & Cursor Navigation.
5. Browser shortcuts (Chrome, Brave, Edge, Firefox).
6. File Explorer & PowerShell Terminal shortcuts.
7. Function Keys (F1-F12) & Accessibility.

Supports English, Tenglish (Telugu+English in Latin letters), Roman Telugu,
and Telugu script with Keys-First -> Pointer-Navigate fallback metadata.
Context-dependent shortcuts (Ctrl+Shift+N, Ctrl+H, F12, etc.) switch primarily
based on the command label the user said, then fall back to foreground app scope.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# ------------------------------------------------------------- scope helpers
BROWSER_EXES = frozenset({
    "chrome.exe", "brave.exe", "msedge.exe", "firefox.exe",
    "arc.exe", "vivaldi.exe", "opera.exe", "chromium.exe",
    "zen.exe", "waterfox.exe", "floorp.exe", "librewolf.exe",
})
EXPLORER_EXES = frozenset({"explorer.exe"})
TERMINAL_EXES = frozenset({
    "powershell.exe", "pwsh.exe", "cmd.exe", "windowsterminal.exe",
    "wt.exe", "conhost.exe", "bash.exe", "wsl.exe",
})
EDITOR_EXES = frozenset({
    "notepad.exe", "code.exe", "winword.exe", "wordpad.exe",
    "notepad++.exe", "sublime_text.exe", "excel.exe", "powerpnt.exe",
})
OFFICE_EXES = frozenset({"winword.exe", "excel.exe", "powerpnt.exe", "outlook.exe"})


def _exe(app: str | None) -> str:
    s = str(app or "").strip().lower()
    if not s:
        return ""
    if s in ("chrome", "brave", "edge", "firefox", "notepad", "explorer", "powershell", "pwsh", "cmd", "word", "excel", "powerpoint", "vscode", "code"):
        return {
            "edge": "msedge.exe",
            "word": "winword.exe",
            "powerpoint": "powerpnt.exe",
            "vscode": "code.exe",
        }.get(s, s + ".exe")
    return s if s.endswith(".exe") else s


def is_browser(app: str = "", url: str = "") -> bool:
    ex = _exe(app)
    return ex in BROWSER_EXES or any(b in ex for b in ("chrome", "brave", "edge", "firefox", "chromium"))


def is_explorer(app: str = "", title: str = "") -> bool:
    ex = _exe(app)
    return ex in EXPLORER_EXES or "file explorer" in (title or "").lower()


def is_terminal(app: str = "", title: str = "") -> bool:
    ex = _exe(app)
    tl = (title or "").lower()
    return ex in TERMINAL_EXES or any(w in tl for w in ("powershell", "windows terminal", "command prompt"))


def is_editor(app: str = "", title: str = "") -> bool:
    ex = _exe(app)
    tl = (title or "").lower()
    return ex in EDITOR_EXES or "notepad" in tl or "visual studio code" in tl


def is_office(app: str = "", title: str = "") -> bool:
    return _exe(app) in OFFICE_EXES


# Command-label scope hints: user's spoken/typed label takes priority when
# disambiguating shared chords (e.g. Ctrl+Shift+N, Ctrl+H, F12).
_LABEL_SCOPE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("explorer", re.compile(
        r"\b(?:explorer|file\s+explorer|new\s+folder|kotta\s+folder|kotha\s+folder|"
        r"folder\s+view|folder|directory|preview\s+pane|properties|vivaralu|rename|"
        r"parent\s+folder|address\s+bar\s+list)\b", re.I)),
    ("browser", re.compile(
        r"\b(?:browser|chrome|brave|edge|firefox|incognito|private\s+window|"
        r"private\s+browser|secret\s+browser|browser\s+history|history\s+page|"
        r"downloads?\s+page|devtools|dev\s+tools|inspect(?:\s+element)?|console|"
        r"bookmark|hard\s+reload|hard\s+refresh|reopen\s+tab|closed\s+tab|"
        r"new\s+tab|close\s+tab|last\s+tab|next\s+tab|prev(?:ious)?\s+tab)\b", re.I)),
    ("office", re.compile(
        r"\b(?:office|word|winword|excel|powerpoint|ppt|save\s+as(?:\s+dialog)?)\b", re.I)),
    ("editor", re.compile(
        r"\b(?:editor|notepad|vscode|vs\s+code|find\s+and\s+replace|find\s+replace|"
        r"replace(?:\s+box|\s+dialog|\s+text)?|padam\s+marchey|document|plain\s+text)\b", re.I)),
    ("terminal", re.compile(
        r"\b(?:terminal|powershell|pwsh|cmd|command\s+prompt|shell|"
        r"command\s+history|autocomplete)\b", re.I)),
)


def _label_scope_hint(text: str) -> str:
    """Infer target shortcut scope directly from the user's command label."""
    s = unicodedata.normalize("NFC", str(text or "")).strip()
    if not s:
        return ""
    for scope, rx in _LABEL_SCOPE_PATTERNS:
        if rx.search(s):
            return scope
    # Single-word 'history' or 'downloads' without 'command' favors browser
    if re.search(r"\b(?:history|downloads?)\b", s, re.I) and not re.search(r"\bcommand\b", s, re.I):
        return "browser"
    return ""


# ------------------------------------------------------------- key normalizer
KEY_SYNONYMS: dict[str, str] = {
    "ctrl": "ctrl", "control": "ctrl", "ctl": "ctrl", "కంట్రోల్": "ctrl",
    "alt": "alt", "option": "alt", "opt": "alt", "ఆల్ట్": "alt",
    "shift": "shift", "shft": "shift", "షిఫ్ట్": "shift",
    "win": "win", "windows": "win", "windowskey": "win", "winkey": "win",
    "super": "win", "meta": "win", "cmd": "win", "command": "win", "విన్": "win",
    "enter": "enter", "return": "enter", "ఎంటర్": "enter",
    "tab": "tab", "ట్యాబ్": "tab",
    "esc": "esc", "escape": "esc", "ఎస్కేప్": "esc",
    "space": "space", "spacebar": "space", "స్పేస్": "space",
    "backspace": "backspace", "bs": "backspace", "బ్యాక్‌స్పేస్": "backspace", "బ్యాక్స్పేస్": "backspace",
    "delete": "delete", "del": "delete", "forward_delete": "delete", "forwarddelete": "delete", "డిలీట్": "delete",
    "insert": "insert", "ins": "insert",
    "home": "home", "హోమ్": "home",
    "end": "end", "ఎండ్": "end",
    "pageup": "pageup", "pgup": "pageup", "page_up": "pageup",
    "pagedown": "pagedown", "pgdn": "pagedown", "page_down": "pagedown",
    "left": "left", "leftarrow": "left", "arrowleft": "left",
    "right": "right", "rightarrow": "right", "arrowright": "right",
    "up": "up", "uparrow": "up", "arrowup": "up",
    "down": "down", "downarrow": "down", "arrowdown": "down",
    "capslock": "capslock", "numlock": "numlock", "scrolllock": "scrolllock",
    "printscreen": "printscreen", "prtsc": "printscreen", "prtscr": "printscreen",
    "prtscrn": "printscreen", "prntscrn": "printscreen", "sysrq": "printscreen",
    "pause": "pause", "break": "pause", "pausebreak": "pause",
    "apps": "apps", "menu": "apps", "contextmenu": "apps",
    "backtick": "backtick", "`": "backtick", "grave": "backtick", "tilde": "backtick",
    "+": "=", "plus": "=", "=": "=", "equal": "=", "equals": "=",
    "-": "-", "minus": "-", "dash": "-", "hyphen": "-",
    ",": ",", "comma": ",",
    ".": ".", "dot": ".", "period": ".", "fullstop": ".",
    ";": ";", "semicolon": ";",
    "/": "/", "slash": "/",
    "\\": "\\", "backslash": "\\",
    "'": "'", "quote": "'",
    "[": "[", "leftbracket": "[",
    "]": "]", "rightbracket": "]",
    **{f"f{i}": f"f{i}" for i in range(1, 13)},
    **{str(i): str(i) for i in range(0, 10)},
}


def normalize_key_tokens(raw_combo: str) -> list[str]:
    """Normalize 'Ctrl + Shift + Esc', 'win++', 'win plus dot', or Telugu key words."""
    s = unicodedata.normalize("NFC", str(raw_combo or "").strip())
    if not s:
        return []
    s = s.replace("\u200c", "").replace("\u200d", "").lower()
    s = re.sub(r"(\+)\s*(\+)$", r"\1 plus", s)
    s = re.sub(r"\b(?:win|ctrl|control|alt|shift)\s+\+$", lambda m: m.group(0)[:-1] + " plus", s)
    s = re.sub(r"(\+)\s*(-)$", r"\1 minus", s)
    s = re.sub(r"\b(?:win|ctrl|control|alt|shift)\s+-$", lambda m: m.group(0)[:-1] + " minus", s)
    s = re.sub(r"(\+)\s*(,)$", r"\1 comma", s)
    s = re.sub(r"(\+)\s*(\.)$", r"\1 period", s)
    s = re.sub(r"(\+)\s*(;)$", r"\1 semicolon", s)
    s = s.replace("pause/break", "pause").replace("pause break", "pause")
    s = s.replace("page up", "pageup").replace("page down", "pagedown")
    s = s.replace("forward delete", "forward_delete").replace("windows key", "win")
    s = s.replace("arrow ", "").replace("left arrow", "left").replace("right arrow", "right")
    s = s.replace("up arrow", "up").replace("down arrow", "down")
    s = s.replace("+", " ")
    s = re.sub(r"(?<=\w)-(?=\w)", " ", s)
    out: list[str] = []
    for tok in s.split():
        t = tok.strip()
        if not t:
            continue
        if t in ("key", "button", "keys", "combo", "press", "hotkey", "nokku", "kottu", "nokkandi", "kottandi", "chey", "cheyyi", "cheyandi", "please", "mowa", "bro", "the", "and", "నొక్కు"):
            continue
        if t in KEY_SYNONYMS:
            out.append(KEY_SYNONYMS[t])
        elif len(t) == 1 and t.isascii() and t.isalnum():
            out.append(t)
        else:
            return []
    return out if 1 <= len(out) <= 4 else []


@dataclass(frozen=True)
class Shortcut:
    id: str
    keys: tuple[str, ...]
    scope: str                      # global | browser | explorer | editor | terminal | office
    label: str
    aliases: tuple[str, ...] = ()
    pointer_targets: tuple[str, ...] = ()
    follow_focus: bool = False
    os_note: str = ""
    allow_direct: bool = True
    plan_safe: bool = True


# Complete PDF shortcut catalog (Sections 2-7) with English + Tenglish + Roman Telugu aliases
SHORTCUTS: tuple[Shortcut, ...] = (
    # --- Section 2: Essential Windows System & Shell Shortcuts ---
    Shortcut("start_menu", ("win",), "global", "Start Menu",
             ("start menu", "open start menu", "start menu open chey", "start menu teruvu", "win key"),
             ("Start",), follow_focus=True),
    Shortcut("quick_settings", ("win", "a"), "global", "Quick Settings",
             ("quick settings", "open quick settings", "quick settings open chey", "quick settings teruvu", "wifi brightness panel", "action center"),
             ("Quick settings", "System tray"), follow_focus=True),
    Shortcut("notification_center", ("win", "n"), "global", "Notification Center",
             ("notification center", "open notification center", "notification center open chey", "notifications and calendar", "calendar open chey", "windows notifications"),
             ("Notification Center", "Clock"), follow_focus=True),
    Shortcut("windows_search", ("win", "s"), "global", "Windows Search",
             ("windows search", "open windows search", "windows search bar", "windows search open chey", "pc search", "search bar open chey", "system search"),
             ("Search",), follow_focus=True),
    Shortcut("windows_settings_key", ("win", "i"), "global", "Windows Settings",
             ("win i", "settings shortcut", "settings key", "windows settings shortcut"),
             ("Settings",), follow_focus=True),
    Shortcut("explorer_key", ("win", "e"), "global", "File Explorer",
             ("win e", "explorer shortcut", "file explorer shortcut", "explorer key"),
             ("File Explorer",)),
    Shortcut("run_dialog", ("win", "r"), "global", "Run dialog",
             ("run dialog", "run box", "open run", "run open chey", "run box open chey", "run command", "run dialog teruvu"),
             (), follow_focus=True),
    Shortcut("power_user_menu", ("win", "x"), "global", "Quick Link Power User menu",
             ("power user menu", "quick link menu", "win x menu", "power menu", "power user menu open chey", "quick link open chey", "admin menu"),
             (), follow_focus=True),
    Shortcut("accessibility_settings", ("win", "u"), "global", "Accessibility Settings",
             ("accessibility settings", "open accessibility", "accessibility open chey", "accessibility settings open chey", "accessibility menu"),
             ("Accessibility",), follow_focus=True),
    Shortcut("lock_pc", ("win", "l"), "global", "Lock PC",
             ("lock pc", "lock computer", "lock screen", "lock laptop", "pc lock chey", "laptop lock chey", "screen lock chey", "computer lock chey", "lock windows"),
             (), os_note="LockWorkStation", plan_safe=False),
    Shortcut("show_desktop", ("win", "d"), "global", "Show Desktop",
             ("show desktop", "toggle desktop", "hide windows", "desktop chupinchu", "desktop chupi", "desktop choopinchu", "desktop open chey", "desktop ki vellu", "minimize all desktop"),
             ("Show desktop",)),
    Shortcut("peek_desktop", ("win", ","), "global", "Peek Desktop",
             ("peek desktop", "peek at desktop", "desktop peek", "desktop peek chey", "temporarily peek desktop"),
             ()),
    Shortcut("minimize_all", ("win", "m"), "global", "Minimize all windows",
             ("minimize all", "minimize all windows", "anni windows minimize chey", "anni chinnadi chey", "anni minimize chey", "windows anni minimize chey"),
             ("Minimize",)),
    Shortcut("restore_all", ("win", "shift", "m"), "global", "Restore minimized windows",
             ("restore minimized", "restore minimized windows", "restore all windows", "anni windows restore chey", "anni windows tirigi open chey", "minimize chesinavi restore chey", "unminimize all"),
             ("Restore",)),
    Shortcut("clipboard_history", ("win", "v"), "global", "Clipboard History",
             ("clipboard history", "clipboard history chupi", "open clipboard", "clipboard open chey", "clipboard chupi", "copied items chupi", "paste history", "clipboard history open chey"),
             (), follow_focus=True),
    Shortcut("emoji_panel", ("win", "."), "global", "Emoji panel",
             ("emoji panel", "open emoji", "emoji picker", "emoji open chey", "emoji chupi", "emoji chupinchu", "gif panel", "symbol panel"),
             (), follow_focus=True),
    Shortcut("screenshot_snip", ("win", "shift", "s"), "global", "Snipping Tool screenshot",
             ("take screenshot", "take a screenshot", "screenshot", "screenshot teey", "screenshot teeyi", "screenshot teesuko", "screen photo teey", "snipping tool", "snip screen", "screen snip", "screenshot capture chey"),
             ("Snipping Tool",), follow_focus=True),
    Shortcut("screenshot_full", ("win", "printscreen"), "global", "Full screen screenshot",
             ("full screenshot", "full screen screenshot", "save screenshot", "full screenshot teey", "full screen photo teey", "entire screen screenshot"),
             ()),
    Shortcut("task_manager", ("ctrl", "shift", "esc"), "global", "Task Manager",
             ("task manager", "open task manager", "task manager open chey", "task manager teruvu", "taskmgr shortcut"),
             ("Task Manager",)),
    Shortcut("security_options", ("ctrl", "alt", "delete"), "global", "Security Options",
             ("ctrl alt delete", "ctrl alt del", "security options", "security screen", "lock sign out screen"),
             (), os_note="SAS_BLOCKED", plan_safe=False),
    Shortcut("system_about", ("win", "pause"), "global", "System About",
             ("system about", "system info", "system specifications", "pc specs", "about pc", "system details chupi", "laptop specs chupi", "system info chupi"),
             ("About",)),

    # --- Section 3: Window Management & Virtual Desktops ---
    Shortcut("switch_app", ("alt", "tab"), "global", "Switch open app",
             ("alt tab", "switch window", "switch app", "window switch", "window switch chey", "app switch chey", "next app", "maro window", "inkoka app"),
             (), follow_focus=True),
    Shortcut("cycle_windows", ("alt", "esc"), "global", "Cycle windows",
             ("alt esc", "cycle windows", "cycle through windows", "windows cycle chey", "previous open window"),
             ()),
    Shortcut("window_close_key", ("alt", "f4"), "global", "Close active window",
             ("alt f4", "force close window", "exit active app", "close active item", "active window close chey", "ee window close chey", "ee window moosey", "app moosey"),
             ("Close",), plan_safe=False),
    Shortcut("window_system_menu", ("alt", "space"), "global", "Window system menu",
             ("alt space", "window system menu", "system menu", "window menu", "system menu open chey", "window menu open chey"),
             (), follow_focus=True),
    Shortcut("task_view", ("win", "tab"), "global", "Task View",
             ("task view", "open task view", "all windows", "virtual desktops view", "task view open chey", "anni windows chupi", "anni desktops chupi"),
             ("Task View",), follow_focus=True),
    Shortcut("window_maximize_key", ("win", "up"), "global", "Maximize active window",
             ("snap up", "window maximize shortcut", "win up", "maximize window key"),
             ("Maximize",)),
    Shortcut("window_minimize_key", ("win", "down"), "global", "Restore or minimize active window",
             ("snap down", "window minimize shortcut", "win down", "minimize window key"),
             ("Minimize", "Restore")),
    Shortcut("snap_left", ("win", "left"), "global", "Snap window left",
             ("snap left", "snap window left", "window left", "move window left", "left snap", "window left ki snap chey", "edama vaipu pettu", "window edama vaipu pettu", "left side pettu", "left half pettu"),
             ()),
    Shortcut("snap_right", ("win", "right"), "global", "Snap window right",
             ("snap right", "snap window right", "window right", "move window right", "right snap", "window right ki snap chey", "kudi vaipu pettu", "window kudi vaipu pettu", "right side pettu", "right half pettu"),
             ()),
    Shortcut("snap_layouts", ("win", "z"), "global", "Snap Layouts picker",
             ("snap layouts", "snap layout", "snap picker", "snap layouts chupi", "snap layouts open chey", "window layouts chupi", "layout picker"),
             (), follow_focus=True),
    Shortcut("move_monitor_prev", ("win", "shift", "left"), "global", "Move window to previous monitor",
             ("previous monitor", "move to previous monitor", "move window to left monitor", "left monitor ki move chey", "mundu monitor ki pettu"),
             ()),
    Shortcut("move_monitor_next", ("win", "shift", "right"), "global", "Move window to next monitor",
             ("next monitor", "move to next monitor", "move window to right monitor", "right monitor ki move chey", "next monitor ki move chey", "taruvata monitor ki pettu"),
             ()),
    Shortcut("minimize_others", ("win", "home"), "global", "Minimize all except active",
             ("minimize others", "minimize other windows", "minimize background windows", "minimize all except active", "migatha windows minimize chey", "migathavi chinnadi chey", "other windows minimize chey"),
             ()),
    Shortcut("new_virtual_desktop", ("win", "ctrl", "d"), "global", "New virtual desktop",
             ("new virtual desktop", "create virtual desktop", "new desktop", "add virtual desktop", "kotha desktop", "kotta desktop", "new virtual desktop create chey", "kotta virtual desktop chey"),
             ()),
    Shortcut("prev_virtual_desktop", ("win", "ctrl", "left"), "global", "Previous virtual desktop",
             ("previous virtual desktop", "left virtual desktop", "previous desktop", "prev desktop", "mundu desktop", "venaka desktop", "left desktop ki vellu", "previous desktop ki vellu"),
             ()),
    Shortcut("next_virtual_desktop", ("win", "ctrl", "right"), "global", "Next virtual desktop",
             ("next virtual desktop", "right virtual desktop", "next desktop", "taruvata desktop", "right desktop ki vellu", "next desktop ki vellu"),
             ()),
    Shortcut("close_virtual_desktop", ("win", "ctrl", "f4"), "global", "Close virtual desktop",
             ("close virtual desktop", "close current virtual desktop", "close desktop", "virtual desktop close chey", "desktop moosey", "ee virtual desktop moosey"),
             (), plan_safe=False),

    # --- Section 4: Text Editing, Selection & Cursor Navigation ---
    Shortcut("editor_select_all", ("ctrl", "a"), "global", "Select all",
             ("ctrl a", "select all", "select everything", "mottam select chey", "motham select chey", "anthaa select chey", "anni select chey"),
             ("Select all",)),
    Shortcut("editor_copy", ("ctrl", "c"), "global", "Copy",
             ("ctrl c",),
             ("Copy",)),
    Shortcut("editor_cut", ("ctrl", "x"), "global", "Cut",
             ("ctrl x",),
             ("Cut",)),
    Shortcut("editor_paste", ("ctrl", "v"), "global", "Paste",
             ("ctrl v",),
             ("Paste",)),
    Shortcut("paste_plain", ("ctrl", "shift", "v"), "global", "Paste as plain text",
             ("paste as plain text", "paste plain", "plain paste", "plain text paste", "paste without formatting", "plain text ga paste chey", "plain ga paste chey", "format lekunda paste chey"),
             ("Paste as plain text", "Paste without formatting")),
    Shortcut("editor_undo", ("ctrl", "z"), "global", "Undo",
             ("ctrl z",),
             ("Undo",)),
    Shortcut("editor_redo", ("ctrl", "y"), "global", "Redo",
             ("ctrl y",),
             ("Redo",)),
    Shortcut("editor_save", ("ctrl", "s"), "editor", "Save",
             ("ctrl s",),
             ("Save",)),
    Shortcut("editor_find", ("ctrl", "f"), "global", "Find",
             ("ctrl f", "open find bar", "find box", "find bar open chey", "padam vetuku"),
             ("Find",), follow_focus=True),
    Shortcut("editor_replace", ("ctrl", "h"), "editor", "Find and Replace",
             ("find and replace", "open replace", "replace dialog", "replace box", "find replace open chey", "padam marchey", "replace open chey"),
             ("Replace",), follow_focus=True),
    Shortcut("word_left", ("ctrl", "left"), "global", "Word left",
             ("word left", "previous word", "move word left", "oka padam edama vaipuki vellu", "oka padam venakki", "left word ki vellu", "edama padam"),
             ()),
    Shortcut("word_right", ("ctrl", "right"), "global", "Word right",
             ("word right", "next word", "move word right", "oka padam kudi vaipuki vellu", "oka padam munduku", "right word ki vellu", "kudi padam"),
             ()),
    Shortcut("para_prev", ("ctrl", "up"), "global", "Previous paragraph",
             ("previous paragraph", "paragraph up", "prev paragraph", "mundu paragraph", "paiki paragraph", "previous paragraph ki vellu"),
             ()),
    Shortcut("para_next", ("ctrl", "down"), "global", "Next paragraph",
             ("next paragraph", "paragraph down", "taruvata paragraph", "kinda paragraph", "next paragraph ki vellu"),
             ()),
    Shortcut("line_start", ("home",), "global", "Line start",
             ("line start", "start of line", "beginning of line", "line modatiki vellu", "line starting ki vellu", "line start ki vellu"),
             ()),
    Shortcut("line_end", ("end",), "global", "Line end",
             ("line end", "end of line", "line chivariki vellu", "line ending ki vellu", "line end ki vellu"),
             ()),
    Shortcut("doc_start", ("ctrl", "home"), "global", "Document start",
             ("document start", "top of document", "top of page", "go to top", "document modatiki vellu", "document paiki vellu", "page top ki vellu", "top ki vellu"),
             ()),
    Shortcut("doc_end", ("ctrl", "end"), "global", "Document end",
             ("document end", "bottom of document", "bottom of page", "go to bottom", "document chivariki vellu", "document kindaki vellu", "page bottom ki vellu", "bottom ki vellu"),
             ()),
    Shortcut("select_char_left", ("shift", "left"), "global", "Select character left",
             ("select character left", "select char left", "select left", "oka aksharam edama select chey", "left character select chey"),
             ()),
    Shortcut("select_char_right", ("shift", "right"), "global", "Select character right",
             ("select character right", "select char right", "select right", "oka aksharam kudi select chey", "right character select chey"),
             ()),
    Shortcut("select_word_left", ("ctrl", "shift", "left"), "global", "Select word left",
             ("select word left", "select previous word", "edama padam select chey", "left word select chey", "mundu padam select chey"),
             ()),
    Shortcut("select_word_right", ("ctrl", "shift", "right"), "global", "Select word right",
             ("select word right", "select next word", "kudi padam select chey", "right word select chey", "next padam select chey"),
             ()),
    Shortcut("select_line_start", ("shift", "home"), "global", "Select to line start",
             ("select to line start", "select line start", "select start of line", "line modati varaku select chey", "line start varaku select chey"),
             ()),
    Shortcut("select_line_end", ("shift", "end"), "global", "Select to line end",
             ("select to line end", "select line end", "select end of line", "line chivari varaku select chey", "line end varaku select chey"),
             ()),
    Shortcut("select_doc_start", ("ctrl", "shift", "home"), "global", "Select to document start",
             ("select to top", "select to document start", "select to start of document", "paiki varaku select chey", "modati varaku select chey"),
             ()),
    Shortcut("select_doc_end", ("ctrl", "shift", "end"), "global", "Select to document end",
             ("select to bottom", "select to document end", "select to end of document", "kinda varaku select chey", "chivari varaku select chey"),
             ()),
    Shortcut("delete_word_left", ("ctrl", "backspace"), "global", "Delete word left",
             ("delete word left", "delete previous word", "remove last word", "ctrl backspace", "edama vaipu padam teesey", "mundu padam delete chey", "last word delete chey", "oka padam delete chey"),
             ()),
    Shortcut("delete_word_right", ("ctrl", "delete"), "global", "Delete word right",
             ("delete word right", "delete next word", "ctrl delete", "kudi vaipu padam teesey", "next padam delete chey"),
             ()),
    Shortcut("permanent_delete", ("shift", "delete"), "global", "Permanently delete",
             ("permanent delete", "permanently delete", "shift delete", "bypass recycle bin", "permanent ga delete chey", "shashwatamga teesey", "recycle bin lekunda delete chey"),
             ("Delete",), plan_safe=False),

    # --- Section 5: Browser Shortcuts (Chrome, Brave, Edge, Firefox) ---
    Shortcut("browser_new_tab", ("ctrl", "t"), "browser", "New browser tab",
             ("ctrl t", "kotta tab", "kotta tab teruvu", "kotha tab open chey"),
             ("New tab",)),
    Shortcut("browser_close_tab", ("ctrl", "w"), "browser", "Close current tab",
             ("ctrl w", "tab moosey", "ee tab moosey", "current tab close chey"),
             ("Close",)),
    Shortcut("browser_reopen_tab", ("ctrl", "shift", "t"), "browser", "Reopen closed tab",
             ("ctrl shift t", "reopen closed tab", "restore closed tab", "reopen last tab", "moosina tab malli teruvu", "closed tab reopen chey", "last closed tab open chey"),
             ()),
    Shortcut("browser_new_window", ("ctrl", "n"), "browser", "New browser window",
             ("new browser window", "new window", "kotha browser window", "kotta window teruvu", "browser new window open chey"),
             ("New window",)),
    Shortcut("browser_incognito", ("ctrl", "shift", "n"), "browser", "New Incognito / Private window",
             ("incognito", "incognito window", "private window", "open incognito", "new incognito window", "incognito open chey", "private browser open chey", "incognito window open chey", "secret browser open chey"),
             ("New Incognito window", "New InPrivate window")),
    Shortcut("browser_address_bar", ("ctrl", "l"), "browser", "Focus address bar",
             ("focus address bar", "select address bar", "address bar focus chey", "url bar focus chey", "address bar ki vellu", "alt d", "ctrl l"),
             ("Address and search bar", "Address bar"), follow_focus=True),
    Shortcut("browser_next_tab", ("ctrl", "tab"), "browser", "Next tab",
             ("next tab", "ctrl tab", "next tab ki vellu", "taruvata tab", "mundu tab"),
             ()),
    Shortcut("browser_prev_tab", ("ctrl", "shift", "tab"), "browser", "Previous tab",
             ("previous tab", "prev tab", "ctrl shift tab", "previous tab ki vellu", "venaka tab"),
             ()),
    Shortcut("browser_last_tab", ("ctrl", "9"), "browser", "Jump to last tab",
             ("last tab", "jump to last tab", "ctrl 9", "chivari tab", "last tab ki vellu", "chivari tab ki vellu"),
             ()),
    Shortcut("browser_back", ("alt", "left"), "browser", "Browser Back",
             ("alt left", "go back", "venakki vellu", "page venakki vellu", "browser back"),
             ("Back",)),
    Shortcut("browser_forward", ("alt", "right"), "browser", "Browser Forward",
             ("alt right", "go forward", "munduku vellu", "page munduku vellu", "browser forward"),
             ("Forward",)),
    Shortcut("browser_reload", ("f5",), "browser", "Reload page",
             ("ctrl r", "reload page", "refresh page", "page refresh chey", "malli load chey"),
             ("Reload", "Refresh")),
    Shortcut("browser_hard_reload", ("ctrl", "shift", "r"), "browser", "Hard reload page",
             ("hard reload", "hard refresh", "ctrl shift r", "force reload", "cache clear reload", "hard refresh chey", "hard reload chey", "mottam refresh chey"),
             ("Reload", "Refresh")),
    Shortcut("browser_bookmark", ("ctrl", "d"), "browser", "Bookmark page",
             ("bookmark", "bookmark page", "bookmark this page", "add bookmark", "bookmark chey", "bookmark add chey", "ee page bookmark chey", "page save chey bookmark"),
             ("Bookmark this tab",)),
    Shortcut("browser_history", ("ctrl", "h"), "browser", "Browser History",
             ("browser history", "chrome history", "brave history", "edge history", "open history page", "history page", "history page open chey", "browser history chupi", "history chupinchu"),
             ("History",)),
    Shortcut("browser_downloads", ("ctrl", "j"), "browser", "Browser Downloads",
             ("browser downloads", "downloads page", "chrome downloads", "open downloads page", "downloads page open chey", "browser downloads chupi", "ctrl j"),
             ("Downloads",)),
    Shortcut("browser_zoom_in", ("ctrl", "="), "browser", "Zoom in",
             ("ctrl plus", "ctrl +", "browser zoom in"),
             ("Zoom in",)),
    Shortcut("browser_zoom_out", ("ctrl", "-"), "browser", "Zoom out",
             ("ctrl minus", "ctrl -", "browser zoom out"),
             ("Zoom out",)),
    Shortcut("browser_zoom_reset", ("ctrl", "0"), "browser", "Reset zoom 100%",
             ("ctrl 0", "reset zoom", "zoom 100", "normal zoom", "zoom reset chey"),
             ("Reset zoom",)),
    Shortcut("fullscreen_toggle", ("f11",), "global", "Toggle full screen",
             ("full screen", "fullscreen", "toggle full screen", "exit full screen", "full screen chey", "full screen off chey", "tera peddadi chey", "screen full chey"),
             ("Full screen",)),
    Shortcut("browser_page_down", ("space",), "browser", "Scroll down one screen",
             ("page down screen", "scroll one screen down", "next screen", "oka screen kindaki vellu"),
             ()),
    Shortcut("browser_page_up", ("shift", "space"), "browser", "Scroll up one screen",
             ("shift space", "page up screen", "scroll one screen up", "oka screen paiki vellu"),
             ()),
    Shortcut("browser_devtools", ("ctrl", "shift", "i"), "browser", "Developer Tools",
             ("devtools", "dev tools", "developer tools", "inspect element", "open devtools", "dev tools open chey", "devtools open chey", "inspect open chey", "console open chey"),
             ("Developer tools",)),

    # --- Section 6: File Explorer & PowerShell Terminal Shortcuts ---
    Shortcut("explorer_new_folder", ("ctrl", "shift", "n"), "explorer", "Create new folder",
             ("new folder", "create new folder", "create folder", "kotha folder", "kotta folder", "kotha folder create chey", "kotta folder chey", "new folder create chey"),
             ("New folder", "New"), follow_focus=True),
    Shortcut("explorer_rename", ("f2",), "explorer", "Rename selected item",
             ("rename item", "rename selected", "rename file", "rename folder", "peru marchu", "file peru marchu", "folder peru marchu", "rename chey"),
             ("Rename",), follow_focus=True),
    Shortcut("explorer_properties", ("alt", "enter"), "explorer", "Open Properties",
             ("properties", "open properties", "file properties", "folder properties", "alt enter", "properties open chey", "vivaralu chupinchu", "details open chey", "file vivaralu chupi"),
             ("Properties",)),
    Shortcut("explorer_up", ("alt", "up"), "explorer", "Go up one folder",
             ("up one folder", "parent folder", "go up folder", "alt up", "folder back vellu", "oka folder paiki vellu", "oka folder paiki", "paiki folder ki vellu", "parent folder ki vellu"),
             ("Up",)),
    Shortcut("explorer_preview", ("alt", "p"), "explorer", "Toggle Preview pane",
             ("preview pane", "toggle preview pane", "show preview pane", "alt p", "preview pane on chey", "preview pane off chey", "preview chupinchu", "preview toggle chey"),
             ("Preview", "Preview pane")),
    Shortcut("explorer_search", ("ctrl", "e"), "explorer", "Focus Explorer search box",
             ("explorer search", "focus explorer search", "focus search box", "search box focus chey", "explorer search focus chey", "file search focus chey", "ctrl e"),
             ("Search", "Search box"), follow_focus=True),
    Shortcut("explorer_address_list", ("f4",), "explorer", "Address bar list in Explorer",
             ("address bar list", "explorer address list", "address dropdown", "path list chupi"),
             ("Address",), follow_focus=True),
    Shortcut("terminal_interrupt", ("ctrl", "c"), "terminal", "Interrupt running terminal command",
             ("stop command", "interrupt command", "cancel command", "command aapu", "stop terminal command"),
             ()),
    Shortcut("terminal_autocomplete", ("tab",), "terminal", "Autocomplete path or command",
             ("autocomplete", "auto complete", "complete path", "complete command", "tab complete"),
             ()),
    Shortcut("terminal_hist_prev", ("up",), "terminal", "Previous terminal command",
             ("previous command", "last command", "mundu command", "terminal history up"),
             ()),
    Shortcut("terminal_hist_next", ("down",), "terminal", "Next terminal command",
             ("next command", "taruvata command", "terminal history down"),
             ()),
    Shortcut("terminal_history_popup", ("f7",), "terminal", "Terminal history popup",
             ("command history popup", "terminal history", "powershell history", "history popup", "command history chupi", "terminal history open chey"),
             (), follow_focus=True),

    # --- Section 7: Function Keys (F1-F12) & Accessibility ---
    Shortcut("key_help", ("f1",), "global", "Help",
             ("open help", "help open chey", "sahayam open chey", "help menu"),
             ("Help",)),
    Shortcut("key_search", ("f3",), "global", "Search file or text",
             ("f3 search", "search next", "file vetuku"),
             ("Search",), follow_focus=True),
    Shortcut("key_refresh", ("f5",), "global", "Refresh active window",
             ("refresh window", "window refresh chey", "malli refresh chey"),
             ("Refresh", "Reload")),
    Shortcut("cycle_elements", ("f6",), "global", "Cycle screen elements",
             ("cycle screen elements", "cycle elements", "next pane", "next area", "elements cycle chey"),
             ()),
    Shortcut("menu_bar", ("f10",), "global", "Activate Menu bar",
             ("menu bar", "activate menu bar", "focus menu bar", "menu bar open chey", "menu bar focus chey"),
             (), follow_focus=True),
    Shortcut("context_menu", ("shift", "f10"), "global", "Open right-click context menu",
             ("context menu", "right click menu", "shift f10", "right click menu open chey", "options menu open chey", "kudi click menu"),
             (), follow_focus=True),
    Shortcut("office_save_as", ("f12",), "office", "Save As dialog",
             ("office save as", "save as dialog"),
             ("Save As",), follow_focus=True),
    Shortcut("magnifier_in", ("win", "="), "global", "Magnifier zoom in",
             ("magnifier zoom in", "magnifier on", "magnifier open", "win plus", "win +", "magnifier penchu", "screen zoom in chey", "magnifier zoom penchu"),
             ()),
    Shortcut("magnifier_out", ("win", "-"), "global", "Magnifier zoom out",
             ("magnifier zoom out", "win minus", "win -", "magnifier taggu", "screen zoom out chey", "magnifier zoom taggu"),
             ()),
    Shortcut("magnifier_exit", ("win", "esc"), "global", "Exit Magnifier",
             ("exit magnifier", "close magnifier", "win esc", "magnifier close chey", "magnifier moosey", "magnifier aapu"),
             ()),
    Shortcut("narrator_toggle", ("win", "ctrl", "enter"), "global", "Toggle Narrator",
             ("narrator", "toggle narrator", "start narrator", "stop narrator", "screen reader", "narrator on chey", "narrator off chey", "narrator toggle chey", "screen reader on chey"),
             ()),
    Shortcut("voice_typing", ("win", "h"), "global", "Windows Voice Typing",
             ("voice typing", "windows voice typing", "start dictation", "dictation", "voice typing start chey", "voice typing on chey", "dictation start chey"),
             (), follow_focus=True),
    Shortcut("color_filters", ("win", "ctrl", "c"), "global", "Toggle color filters",
             ("color filters", "color filter", "grayscale", "toggle color filters", "grayscale mode", "color filter on chey", "color filter off chey", "color filter toggle chey", "black and white mode"),
             ()),
)

BY_ID: dict[str, Shortcut] = {s.id: s for s in SHORTCUTS}

# Safe IDs allowed when an AI planner proposes a shortcut step
ALLOWED_PLAN_SHORTCUT_IDS: frozenset[str] = frozenset(s.id for s in SHORTCUTS if s.plan_safe)

# Build fast alias index: normalized_phrase -> list[Shortcut]
_ALIAS_INDEX: dict[str, list[Shortcut]] = {}
for _sc in SHORTCUTS:
    for _al in _sc.aliases:
        _k = " ".join(re.sub(r"[^\w\u0c00-\u0c7f+]+", " ", _al.lower()).split())
        if _k:
            _ALIAS_INDEX.setdefault(_k, []).append(_sc)

# Key-chord lookup: tuple(keys) -> list[Shortcut]
_CHORD_INDEX: dict[tuple[str, ...], list[Shortcut]] = {}
for _sc in SHORTCUTS:
    _CHORD_INDEX.setdefault(_sc.keys, []).append(_sc)

_FILLER_TAIL_RE = re.compile(
    r"(?:\s+(?:chey+i?|cheyyandi|chesey+i?|karo|kottu|kottandi|nokku|nokkandi|press|hit|tap|"
    r"please|pls|mowa|mava|bro|ippudu|now|ok|oka|sari))+$",
    re.I,
)
_FILLER_HEAD_RE = re.compile(
    r"^(?:(?:please|pls|hey\s+skydost|skydost|mowa|mava|bro|ippudu|now|use\s+shortcut|shortcut)\s+)+",
    re.I,
)

# Leading/trailing scope qualifiers allowed around explicit chords (e.g. "explorer ctrl+shift+n", "ctrl+h replace")
_CHORD_CTX_WORDS = (
    r"browser|chrome|brave|edge|firefox|explorer|file\s+explorer|folder|"
    r"editor|notepad|vscode|vs\s+code|office|word|excel|powerpoint|ppt|"
    r"terminal|powershell|cmd|incognito|private|history|replace|devtools|dev\s+tools|save\s+as"
)

_NUM_WORDS = {
    "1": 1, "one": 1, "first": 1, "1st": 1, "okati": 1, "okato": 1, "modati": 1, "ఒకటి": 1, "మొదటి": 1,
    "2": 2, "two": 2, "second": 2, "2nd": 2, "rendu": 2, "rendo": 2, "రెండు": 2, "రెండో": 2,
    "3": 3, "three": 3, "third": 3, "3rd": 3, "moodu": 3, "moodo": 3, "మూడు": 3, "మూడో": 3,
    "4": 4, "four": 4, "fourth": 4, "4th": 4, "nalugu": 4, "naalugu": 4, "nalugo": 4, "నాలుగు": 4,
    "5": 5, "five": 5, "fifth": 5, "5th": 5, "aidu": 5, "ayidu": 5, "aido": 5, "ఐదు": 5,
    "6": 6, "six": 6, "sixth": 6, "6th": 6, "aaru": 6, "aaro": 6, "ఆరు": 6,
    "7": 7, "seven": 7, "seventh": 7, "7th": 7, "edu": 7, "edo": 7, "ఏడు": 7,
    "8": 8, "eight": 8, "eighth": 8, "8th": 8, "enimidi": 8, "ఎనిమిది": 8,
    "9": 9, "nine": 9, "ninth": 9, "9th": 9, "tommidi": 9, "తొమ్మిది": 9,
}

EXPLORER_VIEWS = {
    "extra large icons": 1, "extra large": 1,
    "large icons": 2,
    "medium icons": 3,
    "small icons": 4,
    "list view": 5, "list": 5,
    "details view": 6, "details": 6,
    "tiles view": 7, "tiles": 7,
    "content view": 8, "content": 8,
}


def scope_matches(sc: Shortcut, app: str = "", title: str = "", url: str = "") -> bool:
    if sc.scope == "global":
        return True
    if sc.scope == "browser":
        return is_browser(app, url)
    if sc.scope == "explorer":
        return is_explorer(app, title)
    if sc.scope == "terminal":
        return is_terminal(app, title)
    if sc.scope == "editor":
        return is_editor(app, title)
    if sc.scope == "office":
        return is_office(app, title)
    return True


def _pick_for_context(cands: list[Shortcut], app: str = "", title: str = "", url: str = "", label_text: str = "") -> Shortcut:
    """Switch primarily by the user's command label; fall back to foreground app scope."""
    hint = _label_scope_hint(label_text)
    if hint:
        for sc in cands:
            if sc.scope == hint:
                return sc
        # Allow browser <-> global or editor <-> office if exact hint isn't present
        if hint == "office":
            for sc in cands:
                if sc.scope == "editor":
                    return sc
    # Fall back to active app scope when no explicit label hint matched
    for sc in cands:
        if sc.scope != "global" and scope_matches(sc, app, title, url):
            return sc
    for sc in cands:
        if sc.scope == "global":
            return sc
    return cands[0]


def make_shortcut_action(sc: Shortcut, *, keys_override: tuple[str, ...] | None = None,
                         label_override: str = "", from_chord: bool = False) -> dict:
    return {
        "action": "shortcut",
        "shortcut_id": sc.id,
        "keys": list(keys_override or sc.keys),
        "label": label_override or sc.label,
        "scope": sc.scope,
        "pointer_targets": list(sc.pointer_targets),
        "follow_focus": sc.follow_focus,
        "os_note": sc.os_note,
        "from_chord": from_chord,
    }


def _match_chord(raw: str, app: str = "", title: str = "", url: str = "") -> dict | None:
    s = unicodedata.normalize("NFC", str(raw or "").strip())
    low = s.lower().strip(" .!?")
    label_hint = _label_scope_hint(low)

    # Strip explicit leading/trailing command-label scope words around a chord
    # e.g. "explorer ctrl+shift+n", "ctrl+h replace", "office lo f12", "browser ctrl+h"
    body_candidate = re.sub(
        rf"^(?:(?:{_CHORD_CTX_WORDS})(?:\s+lo)?\s+)+",
        "",
        low,
    ).strip()
    body_candidate = re.sub(
        rf"(?:\s+(?:for|in|ki|lo))?(?:\s+(?:{_CHORD_CTX_WORDS}))+$",
        "",
        body_candidate,
    ).strip()
    # Keep original if stripping left nothing
    check_text = body_candidate or low

    m_pref = re.fullmatch(r"(?:hotkey|shortcut|press_key|press|hit|tap|nokku|kottu)\s+(.+)", check_text)
    if m_pref:
        body = m_pref.group(1).strip()
        # Allow trailing context label after hotkey/press_key too (e.g., "hotkey ctrl+h history")
        body = re.sub(rf"(?:\s+(?:for|in|ki|lo))?(?:\s+(?:{_CHORD_CTX_WORDS}))+$", "", body).strip() or body
    elif re.fullmatch(r"(?:win|windows|ctrl|control|alt|option|shift|cmd|command|meta|super)(?:\s*[+\-]\s*|\s+)(?:(?:win|windows|ctrl|control|alt|option|shift|cmd|command|meta|super)(?:\s*[+\-]\s*|\s+))?[a-z0-9f+,.;`/\-\[\]\\']+|(?:f(?:1[0-2]|[1-9])|home|end|pageup|pagedown|pgup|pgdn|printscreen|prtsc|prtscr|pause|esc|escape|enter|backspace|delete|tab|space)", check_text):
        body = check_text
    else:
        return None

    keys = normalize_key_tokens(body)
    if not keys:
        return None

    # Special aliases mapping directly to canonical IDs
    if tuple(keys) == ("alt", "d"):
        return make_shortcut_action(BY_ID["browser_address_bar"], keys_override=("alt", "d"), from_chord=True)
    if tuple(keys) == ("win", ";"):
        return make_shortcut_action(BY_ID["emoji_panel"], keys_override=("win", ";"), from_chord=True)
    if tuple(keys) == ("win", "q"):
        return make_shortcut_action(BY_ID["windows_search"], keys_override=("win", "q"), from_chord=True)
    if tuple(keys) == ("f12",):
        if label_hint == "office" or (not label_hint and is_office(app, title)):
            return make_shortcut_action(BY_ID["office_save_as"], from_chord=True)
        if label_hint == "browser" or (not label_hint and is_browser(app, url)):
            return make_shortcut_action(BY_ID["browser_devtools"], keys_override=("f12",), from_chord=True)
    if tuple(keys) == ("ctrl", "h"):
        if label_hint == "browser":
            return make_shortcut_action(BY_ID["browser_history"], keys_override=("ctrl", "h"), from_chord=True)
        if label_hint in ("editor", "office"):
            return make_shortcut_action(BY_ID["editor_replace"], keys_override=("ctrl", "h"), from_chord=True)
        if is_browser(app, url):
            return make_shortcut_action(BY_ID["browser_history"], keys_override=("ctrl", "h"), from_chord=True)
        if is_editor(app, title):
            return make_shortcut_action(BY_ID["editor_replace"], keys_override=("ctrl", "h"), from_chord=True)
    if tuple(keys) == ("ctrl", "shift", "n"):
        if label_hint == "explorer":
            return make_shortcut_action(BY_ID["explorer_new_folder"], keys_override=("ctrl", "shift", "n"), from_chord=True)
        if label_hint == "browser":
            return make_shortcut_action(BY_ID["browser_incognito"], keys_override=("ctrl", "shift", "n"), from_chord=True)
        if is_explorer(app, title):
            return make_shortcut_action(BY_ID["explorer_new_folder"], keys_override=("ctrl", "shift", "n"), from_chord=True)
        if is_browser(app, url):
            return make_shortcut_action(BY_ID["browser_incognito"], keys_override=("ctrl", "shift", "n"), from_chord=True)
    # Dynamic taskbar Win+1..9
    if len(keys) == 2 and keys[0] == "win" and keys[1] in "123456789":
        n = int(keys[1])
        return {
            "action": "shortcut", "shortcut_id": f"taskbar_app_{n}",
            "keys": ["win", str(n)], "label": f"Taskbar app {n}",
            "scope": "global", "pointer_targets": [], "follow_focus": False,
            "os_note": "", "from_chord": True,
        }
    # Dynamic browser tab Ctrl+1..8
    if len(keys) == 2 and keys[0] == "ctrl" and keys[1] in "12345678":
        n = int(keys[1])
        return {
            "action": "shortcut", "shortcut_id": f"browser_tab_{n}",
            "keys": ["ctrl", str(n)], "label": f"Browser tab {n}",
            "scope": "browser", "pointer_targets": [], "follow_focus": False,
            "os_note": "", "from_chord": True,
        }
    # Dynamic Explorer folder view Ctrl+Shift+1..8
    if len(keys) == 3 and keys[:2] == ["ctrl", "shift"] and keys[2] in "12345678":
        n = int(keys[2])
        return {
            "action": "shortcut", "shortcut_id": f"explorer_view_{n}",
            "keys": ["ctrl", "shift", str(n)], "label": f"Explorer view {n}",
            "scope": "explorer", "pointer_targets": ["View"], "follow_focus": False,
            "os_note": "", "from_chord": True,
        }
    cands = _CHORD_INDEX.get(tuple(keys))
    if cands:
        sc = _pick_for_context(cands, app, title, url, label_text=low)
        return make_shortcut_action(sc, keys_override=tuple(keys), from_chord=True)
    # Arbitrary valid Windows key combination (directly allowed as requested)
    return {
        "action": "shortcut",
        "shortcut_id": "custom_" + "_".join(keys),
        "keys": list(keys),
        "label": "+".join(k.title() for k in keys),
        "scope": "global",
        "pointer_targets": [],
        "follow_focus": False,
        "os_note": "SAS_BLOCKED" if tuple(keys) in (("ctrl", "alt", "delete"), ("alt", "ctrl", "delete")) else "",
        "from_chord": True,
    }


def resolve_shortcut(raw: str, *, app: str = "", title: str = "", url: str = "",
                     require_scope: bool = False) -> dict | None:
    """Resolve any English/Tenglish/Roman Telugu/Telugu shortcut phrase or combo."""
    if not raw or "\n" in raw.strip():
        return None
    s = unicodedata.normalize("NFC", raw.strip()).replace("\u200c", "").replace("\u200d", "")
    # Never steal literal quotes, messages, or negation phrases
    if any(q in s for q in ('"', "'", "“", "”")):
        return None
    if re.search(r"(?i)\b(?:don'?t|do not|never|cheyy?aku|pampaku|pettaku|vaddu|oddu)\b|వద్దు|చేయకు|పంపకు", s):
        return None
    if re.search(r"(?i)\b(?:message|msg|sandesam|మెసేజ్|సందేశం)\b", s) and re.search(r"(?i)\b(?:send|pampu|pettu|ki|to)\b", s):
        return None

    # 1) Direct key chord / hotkey / press verb (honors explicit label hints first)
    chord = _match_chord(s, app, title, url)
    if chord:
        if require_scope and chord["scope"] != "global":
            # Honor scope if user explicitly named the target label, or if active app matches
            if not _label_scope_hint(s):
                dummy = Shortcut(chord["shortcut_id"], tuple(chord["keys"]), chord["scope"], chord["label"])
                if not scope_matches(dummy, app, title, url):
                    return None
        return chord

    # 2) Normalize & strip trailing filler/action verbs BEFORE dynamic checks
    low = " ".join(re.sub(r"[^\w\u0c00-\u0c7f+]+", " ", s.lower()).split())
    low_clean = _FILLER_TAIL_RE.sub("", _FILLER_HEAD_RE.sub("", low)).strip()
    verb_tail = re.sub(
        r"\s+(?:open|show|chupi|chupinchu|choopinchu|teruvu|theruvu|focus|toggle|on|off|create|start|use|ki\s+vellu|lo\s+vellu|loki\s+vellu|vellu)$",
        "",
        low_clean,
    ).strip()

    # Dynamic taskbar app 1..9 (e.g., "taskbar 3", "taskbar lo 3rd app open chey", "3rd taskbar app")
    for cand_t in (low_clean, verb_tail):
        mt = re.fullmatch(
            r"(?:(?:open|switch to)\s+)?(?:taskbar(?:\s+lo)?\s+(\w+)(?:\s+app)?|(\w+)\s+taskbar\s+app(?:\s+open)?)",
            cand_t,
        )
        if mt:
            tok = mt.group(1) or mt.group(2)
            n = _NUM_WORDS.get(tok) or (int(tok) if tok.isdigit() and 1 <= int(tok) <= 9 else None)
            if n and 1 <= n <= 9:
                return {
                    "action": "shortcut", "shortcut_id": f"taskbar_app_{n}",
                    "keys": ["win", str(n)], "label": f"Taskbar app {n}",
                    "scope": "global", "pointer_targets": [], "follow_focus": False,
                    "os_note": "", "from_chord": False,
                }

    # Explorer folder view modes (Ctrl+Shift+1..8)
    for cand_v in (low_clean, verb_tail):
        for vname, vnum in EXPLORER_VIEWS.items():
            if re.fullmatch(rf"(?:switch\s+(?:to\s+)?|folder\s+|explorer\s+)?{re.escape(vname)}(?:\s+(?:view|mode|lo\s+pettu|pettu))?", cand_v):
                if vnum in (5, 6, 7, 8) and "view" not in cand_v and "mode" not in cand_v and not is_explorer(app, title):
                    continue
                if require_scope and not is_explorer(app, title):
                    return None
                return {
                    "action": "shortcut", "shortcut_id": f"explorer_view_{vnum}",
                    "keys": ["ctrl", "shift", str(vnum)], "label": f"{vname.title()} view",
                    "scope": "explorer", "pointer_targets": ["View", vname.title()],
                    "follow_focus": False, "os_note": "", "from_chord": False,
                }

    # 3) Exact alias table lookup (raw normalized, stripped fillers, leading/trailing verbs)
    candidates_text = [low, low_clean]
    if low_clean.startswith(("open ", "show ", "toggle ", "start ", "switch to ", "go to ")):
        stripped = re.sub(r"^(?:open|show|toggle|start|switch to|go to)\s+", "", low_clean)
        candidates_text.append(stripped)
    if verb_tail and verb_tail not in candidates_text:
        candidates_text.append(verb_tail)
    for key in candidates_text:
        cands = _ALIAS_INDEX.get(key)
        if not cands:
            continue
        sc = _pick_for_context(cands, app, title, url, label_text=low)
        if require_scope and not scope_matches(sc, app, title, url):
            continue
        return make_shortcut_action(sc, from_chord=False)
    return None


def parse_cmd_verb(raw: str) -> tuple[str, dict] | None:
    """Parse SkyDost PDF Page 1 protocol verbs (CMD: Reference) directly."""
    s = unicodedata.normalize("NFC", str(raw or "").strip())
    if not s:
        return None
    s = re.sub(r"(?i)^cmd\s*:\s*", "", s).strip()
    m = re.fullmatch(r"(?i)open_app\s+([A-Za-z0-9._ -]{1,48})", s)
    if m:
        from .catalog import APPS as _APPS, SITES as _SITES
        _raw_a = m.group(1).strip()
        _low_a = _raw_a.lower()
        _norm_a = {
            "calc": "calculator", "calc.exe": "calculator",
            "mspaint": "paint", "mspaint.exe": "paint",
            "winword": "word", "winword.exe": "word",
            "powerpnt": "powerpoint", "powerpnt.exe": "powerpoint",
            "code": "vscode", "code.exe": "vscode",
            "msedge": "edge", "msedge.exe": "edge",
            "file explorer": "explorer", "task manager": "taskmgr",
            "command prompt": "cmd", "visual studio code": "vscode",
            "vs code": "vscode", "google chrome": "chrome",
        }.get(_low_a, _low_a.removesuffix(".exe"))
        if _norm_a in _APPS:
            return "open_app", {"app": _norm_a}
        _compact = _norm_a.replace(" ", "")
        if _compact in _SITES:
            return "open_site", {"site": _compact}
        return "open_any", {"target": _raw_a}
    m = re.fullmatch(r"(?i)open_any\s+(.+)", s)
    if m:
        return "open_any", {"target": m.group(1).strip().strip('"“”')}
    m = re.fullmatch(r"(?i)web_search\s+(google|youtube|github|amazon|flipkart|bing)\s+(.+)", s)
    if m:
        site, query = m.group(1).lower(), m.group(2).strip()
        if site == "google":
            return "search", {"query": query, "site": None}
        return "site_search", {"site": site, "query": query}
    m = re.fullmatch(r"(?i)window\s+(minimize|maximize|restore|focus|close)(?:\s+(.+))?", s)
    if m:
        act = m.group(1).lower()
        app = (m.group(2) or "").strip()
        if act == "focus":
            return "window_focus", {"app": app}
        return "caption", {"action": act, "app_hint": app}
    m = re.fullmatch(r"(?i)(click|double_click|right_click)\s+(-?\d{1,5})\s+(-?\d{1,5})", s)
    if m:
        verb, xs, ys = m.group(1).lower(), int(m.group(2)), int(m.group(3))
        btn = "right" if verb == "right_click" else "left"
        cnt = 2 if verb == "double_click" else 1
        return "pointer_click", {"x": xs, "y": ys, "button": btn, "count": cnt}
    m = re.fullmatch(r'(?i)click[_ ]name\s+["“](.+?)["”]|click[_ ]name\s+(.+)', s)
    if m:
        lbl = (m.group(1) or m.group(2) or "").strip()
        if lbl:
            return "click", {"target": lbl, "kind": "control", "ranked": True}
    m = re.fullmatch(r"(?i)choose\s+(\d{1,2})", s)
    if m:
        return "choose_number", {"n": int(m.group(1))}
    m = re.fullmatch(r'(?is)type(?:_exact)?\s+["“](.+?)["”]', s)
    if m:
        return "type_text", {"text": m.group(1)}
    m = re.fullmatch(r"(?i)hotkey\s+(.+)", s)
    if m:
        action = _match_chord("hotkey " + m.group(1).strip())
        if action:
            return "universal", action
    m = re.fullmatch(r"(?i)press(?:_key)?\s+(.+)", s)
    if m:
        _kraw = m.group(1).strip().strip('"“”\'')
        _kraw = {"return": "enter", "escape": "esc", "del": "delete"}.get(_kraw.lower(), _kraw)
        action = _match_chord("press " + _kraw)
        if action:
            return "universal", action
    m = re.fullmatch(r"(?i)scroll\s+(up|down)(?:\s+(\d{1,2}))?", s)
    if m:
        return "scroll", {"direction": m.group(1).lower(), "amount": int(m.group(2) or 3)}
    return None
