"""Screen/context model + pure decision logic (testable on any OS).

RC3's Jarvis layer: SkyDost must know the foreground app, the exact Chrome
profile/tab, and what is visible (UI Automation first, vision fallback),
then act inside the page and verify.  Everything here is pure data/logic;
the OS calls live in platform_win.py / platform_fake.py.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Element:
    name: str
    role: str = ""            # Button, Link, Edit, Text, ListItem, ...
    value: str = ""
    rect: tuple = ()          # (l, t, r, b) screen coords when known
    is_password: bool = False
    source: str = "uia"       # cdp | uia | vision
    meta: dict = field(default_factory=dict)  # cdp id/href/placeholder/aria/tag

    def label(self) -> str:
        return (self.name or self.value or "").strip()


@dataclass
class ChromeProfile:
    directory: str            # "Default", "Profile 1", ...
    name: str = ""
    email: str = ""

    def as_dict(self):
        return {"directory": self.directory, "name": self.name, "email": self.email}


@dataclass
class ScreenState:
    app: str = ""             # process image, e.g. chrome.exe
    window_title: str = ""
    chrome_profile: str = ""  # profile directory of foreground Chrome window
    chrome_profile_name: str = ""
    tab_url: str = ""
    tab_title: str = ""
    picker_visible: bool = False
    browser: str = ""          # chrome|brave|edge|firefox (live browser)
    doc_text: str = ""         # editor document text when readable
    elements: list = field(default_factory=list)   # list[Element]
    source: str = "title"     # title | uia | vision

    def as_dict(self):
        from .privacy import is_sensitive_surface, is_blocked_security_surface, safe_url_for_log
        sensitive = is_sensitive_surface(self)
        sec_only = is_blocked_security_surface(self)
        if sensitive:
            return {"app": self.app,
                    "window_title": "[hidden-private-window]" if sec_only else self.window_title[:40],
                    "element_count": len(self.elements),
                    "chrome_profile": self.chrome_profile,
                    "chrome_profile_name": self.chrome_profile_name,
                    "tab_url": safe_url_for_log(self.tab_url),
                    "tab_title": "[hidden-private-surface]" if sec_only else "[private-chat-surface]",
                    "picker_visible": self.picker_visible, "source": self.source,
                    "elements": ["[hidden-private-surface]"]}
        return {"app": self.app, "window_title": self.window_title,
                "element_count": len(self.elements),
                "chrome_profile": self.chrome_profile,
                "chrome_profile_name": self.chrome_profile_name,
                "tab_url": self.tab_url, "tab_title": self.tab_title,
                "picker_visible": self.picker_visible, "source": self.source,
                "elements": [e.label() for e in self.elements[:40] if e.label()]}

    def text_blob(self) -> str:
        parts = [self.window_title, self.tab_title, self.tab_url]
        parts += [e.label() for e in self.elements]
        return " \n ".join(p for p in parts if p)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", (s or "").lower()).strip()


# ------------------------------------------------------------- Chrome profiles
def parse_local_state(data: dict) -> list[ChromeProfile]:
    """Chrome 'Local State' JSON -> profiles (pure, unit-tested)."""
    out = []
    cache = ((data or {}).get("profile") or {}).get("info_cache") or {}
    for directory, info in cache.items():
        if not isinstance(info, dict):
            continue
        out.append(ChromeProfile(directory=directory,
                                 name=str(info.get("name") or ""),
                                 email=str(info.get("user_name") or info.get("gaia_name") or "")))
    return out


def choose_profile(profiles: list[ChromeProfile], preferred: str = "",
                   want_name: str = "") -> ChromeProfile | None:
    """Exact profile, never a guess at the picker: saved preference first,
    then the profile whose name/email matches the user, then a non-Guest
    named profile, then Default."""
    if not profiles:
        return None
    if preferred:
        for p in profiles:
            if p.directory == preferred or _norm(p.name) == _norm(preferred):
                return p
    for p in profiles:
        if want_name and want_name in _norm(p.name + " " + p.email):
            return p
    named = [p for p in profiles if p.name and _norm(p.name) not in ("person 1", "guest")]
    if len(named) == 1:
        return named[0]
    for p in profiles:
        if p.directory == "Default":
            return p
    return profiles[0]


# ------------------------------------------------------------- page state
def linkedin_state(state: ScreenState) -> str:
    """'signed_in' | 'login' | 'unknown' from title/URL/visible text."""
    blob = _norm(state.text_blob())
    url = (state.tab_url or "").lower()
    if "linkedin" not in blob and "linkedin.com" not in url:
        return "unknown"
    if any(s in blob for s in ("sign in", "login", "join now", "forgot password")) \
            and not any(s in blob for s in ("feed", "messaging", "my network", "start a post")):
        return "login"
    if "/login" in url or "uas/login" in url:
        return "login"
    if any(s in blob for s in ("feed", "messaging", "start a post", "my network")) \
            or "/feed" in url or "/messaging" in url or "/in/" in url:
        return "signed_in"
    return "unknown"


def is_profile_picker(state: ScreenState) -> bool:
    blob = _norm(state.text_blob())
    return bool(state.picker_visible or "who s using chrome" in blob
                or "whos using chrome" in blob)


def find_element(elements: list[Element], want: str,
                 roles: tuple = ()) -> Element | None:
    """Best visible element for `want`: exact > prefix > contains, links first."""
    w = _norm(want)
    if not w:
        return None
    scored = []
    for e in elements:
        label = _norm(e.label())
        if not label or e.is_password:
            continue
        if roles and e.role and e.role not in roles:
            continue
        if label == w or label.replace(" ", "") == w.replace(" ", ""):
            score = 100
        elif label.startswith(w):
            score = 80
        elif w in label:
            score = 60
        elif all(tok in label or tok.rstrip("s") in label
                 or tok + "s" in label for tok in w.split()):
            score = 40
        else:
            # partial overlap: "india match score" -> "India Matches"
            toks = [x for x in w.split() if len(x) > 2]
            hit = sum(1 for tok in toks
                      if tok in label or tok.rstrip("s") in label
                      or tok + "s" in label)
            if toks and hit >= 2 and hit / len(toks) >= 0.5:
                score = 25 + hit
            else:
                continue
        if e.role in ("Link", "Hyperlink"):
            score += 5
        if e.role in ("Button",):
            score += 3
        scored.append((score, e))
    if not scored:
        return None
    scored.sort(key=lambda x: -x[0])
    return scored[0][1]


def describe_screen(state: ScreenState, question: str = "") -> str:
    """Answer a screen question from what is actually in front (never a
    generic chat model, never 'I cannot view your screen')."""
    title = state.tab_title or state.window_title or "an untitled window"
    app = state.app or "the foreground app"
    prof = f" in your {state.chrome_profile_name} Chrome profile" \
        if state.chrome_profile_name else ""
    q = _norm(question)
    blob = _norm(state.text_blob())
    site = ""
    for name in ("linkedin", "youtube", "gmail", "github", "whatsapp"):
        if name in blob or name in (state.tab_url or ""):
            site = name.capitalize()
            break
    if site and site.lower() in q:
        extra = ""
        if site == "LinkedIn":
            st = linkedin_state(state)
            extra = (" You are signed in." if st == "signed_in" else
                     " It is showing the sign-in page, so this Chrome profile is not signed in."
                     if st == "login" else "")
        return f"Yes. {site} is open{prof}: \"{title}\".{extra}"
    visible = [e.label() for e in state.elements if e.label() and not e.is_password][:6]
    seen = f" Visible: {', '.join(visible)}." if visible else ""
    return f"I can see {app}{prof} showing \"{title}\".{seen}"


def mask_note(elements: list[Element]) -> list[tuple]:
    """Rects that must be blacked out before any screenshot leaves the PC."""
    return [e.rect for e in elements if e.is_password and len(e.rect) == 4]


# ------------------------------------------------- RC5: page vs window chrome
WINDOW_CONTROLS = {"minimize", "maximize", "restore", "close", "back",
                   "forward", "reload", "refresh", "address and search bar",
                   "address bar", "new tab", "tab search", "ask gemini",
                   "bookmark this tab", "view site information", "extensions"}


def is_window_control(element) -> bool:
    """Chrome window/browser controls are NEVER page links/chats/buttons.
    RC4's root failure: UIA returned only these, and they were treated as
    the page ('Minimize' became the 1st chat)."""
    return _norm(element.label()) in WINDOW_CONTROLS


def page_elements(elements: list) -> list:
    """Only real page/app elements: window controls and passwords excluded."""
    return [e for e in elements if e.label() and not e.is_password
            and not is_window_control(e)]


def is_search_box(element) -> bool:
    blob = _norm(" ".join([element.label(), str(element.meta.get("placeholder", "")),
                           str(element.meta.get("aria", ""))]))
    return "search" in blob


def is_message_box(element) -> bool:
    """Compose box by placeholder/aria — never the search box (RC4 typed
    'hi' into LinkedIn's messaging SEARCH box)."""
    blob = _norm(" ".join([element.label(), str(element.meta.get("placeholder", "")),
                           str(element.meta.get("aria", ""))]))
    if element.is_password or any(w in blob for w in ("search","address","comment","password")):
        return False
    return any(k in blob for k in ("write a message", "type a message",
                                   "message", "reply", "comment"))


# ------------------------------------------------- RC6: link/chat ranking
NAV_LABELS = {"skip to main content", "accessibility help", "go to google home",
              "ai mode", "all", "news", "videos", "images", "forums", "shopping",
              "short videos", "more", "tools", "settings", "privacy", "terms",
              "about", "advertising", "business", "how search works", "home",
              "my account", "browse series", "browse team", "browse player",
              "schedule", "archives", "photos", "get support", "iphone",
              "android", "sign in", "to get missing image descriptions open the context menu"}
NAV_PREFIXES = ("skip to", "accessibility", "to get missing image")


def is_nav_link(element) -> bool:
    """Header/footer/nav/extension links are never numbered results.
    RC5 log: '1st link' clicked 'Skip to main content' three times."""
    lab = _norm(element.label())
    href = str(element.meta.get("href", "")).lower()
    if element.meta.get("nav") or element.meta.get("kind") == "nav":
        return True
    if lab in NAV_LABELS or any(lab.startswith(x) for x in NAV_PREFIXES):
        return True
    if href.startswith(("chrome://", "chrome-extension://", "about:", "javascript:")):
        return True
    if "wallsflow" in lab or "extension" in lab and "new tab" in lab:
        return True
    return False


def rank_links(elements, url: str = "") -> list:
    """Numbered page links in user order. On Google Search the numbered
    links are the main results (h3 anchors / external result hrefs);
    nav/header/footer/extension links are excluded everywhere."""
    links = [e for e in page_elements(elements)
             if e.role in ("Link", "Hyperlink") and not is_nav_link(e)]
    seen, out = set(), []
    for e in links:
        k = (e.label().lower(), str(e.meta.get("href", "")))
        if k in seen:
            continue
        seen.add(k); out.append(e)
    if "google." in (url or "") and "/search" in (url or ""):
        main = [e for e in out if e.meta.get("main_result")]
        if main:
            return main
        ext = [e for e in out
               if str(e.meta.get("href", "")).startswith("http")
               and "google." not in str(e.meta.get("href", "")).split("/")[2:3].__str__()]
        # external result anchors (not google.com nav) first, in DOM order
        ext = [e for e in out if str(e.meta.get("href", "")).startswith("http")
               and "://www.google." not in str(e.meta.get("href", ""))
               and "://google." not in str(e.meta.get("href", ""))]
        if ext:
            return ext
        junk = ("read more", "more results", "translate this")
        clean = [e for e in out if not e.label().lower().startswith(junk)]
        titled = [e for e in clean if re.search(r"https?://", e.label())]
        return titled or clean
    return out


def conversation_elements(elements) -> list:
    """Real conversation rows only — never nav (Home/Jobs/Notifications)."""
    nav = {"home", "my network", "jobs", "notifications", "messaging",
           "message", "post a job", "linkedin", "search", "focused",
           "unread", "connections", "inmail", "starred"}
    out, seen = [], set()
    for e in page_elements(elements):
        lab = e.label()
        if _norm(lab) in nav or "notifications" in _norm(lab):
            continue
        if e.meta.get("kind") == "chat" or e.role == "ListItem":
            if lab.lower() not in seen:
                seen.add(lab.lower()); out.append(e)
    return out


def surface_label(state) -> str:
    """Live surface for context lock: desktop app vs Chrome tab vs Settings."""
    app = (state.app or "").lower()
    title = (state.window_title or state.tab_title or "")
    url = (state.tab_url or "").lower()
    blob = (app + " " + title).lower()
    if "systemsettings" in app or title.strip().lower() == "settings":
        return "Settings app"
    from .universal import BROWSERS, browser_kind
    kind = getattr(state, "browser", "") or browser_kind(app)
    if kind or url.startswith("http"):
        bname = BROWSERS.get(kind or "chrome", {}).get("name", "Chrome")
        for name in ("linkedin", "whatsapp", "youtube", "gmail", "github",
                     "cricbuzz"):
            if name in url or name in title.lower():
                disp = {"linkedin": "LinkedIn", "whatsapp": "WhatsApp"}.get(name, name.title())
                return f"{disp} ({bname} tab)"
        return f"{bname} tab"
    for name in ("linkedin", "whatsapp", "spotify", "discord", "telegram"):
        if name in blob:
            disp = {"linkedin": "LinkedIn", "whatsapp": "WhatsApp"}.get(name, name.title())
            return f"{disp} (desktop app)"
    if "code" in app or "visual studio code" in blob:
        return "VS Code (desktop app)"
    if "notepad" in app:
        return "Notepad (desktop app)"
    if app:
        return f"{app.replace('.exe','').title()} (desktop app)"
    return title or "desktop"


def live_site(state) -> str:
    """Site key of live surface (desktop or tab), else ''."""
    blob = ((state.app or "") + " " + (state.window_title or "") + " " +
            (state.tab_url or "")).lower()
    for name in ("linkedin", "whatsapp", "youtube", "gmail", "github",
                 "cricbuzz", "facebook", "instagram"):
        if name in blob:
            return name
    return ""


def is_desktop_surface(state) -> bool:
    return "(desktop app)" in surface_label(state) or \
        surface_label(state) == "Settings app"
