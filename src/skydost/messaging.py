"""App-agnostic messaging surface and safety helpers.

This is deliberately heuristic: live UIA/DOM/vision evidence is required before
any action. It does not claim that every app exposes accessible controls.
"""
from __future__ import annotations
import re

KNOWN_MESSAGING_APPS = (
    "whatsapp", "linkedin", "telegram", "instagram", "messenger",
    "discord", "slack", "teams", "microsoft teams", "gmail", "signal",
    "instagram.com/direct", "facebook.com/messages", "web.telegram.org",
    "mail.google.com", "outlook.office.com", "teams.microsoft.com",
)

CHAT_WORDS = ("chat", "chats", "message", "messages", "messaging", "inbox",
              "conversation", "conversations", "direct message", "dm", "compose")
SEARCH_WORDS = ("search chats", "search messages", "search people", "search or start",
                "search conversations", "find a chat", "find messages")
COMPOSER_WORDS = ("write a message", "type a message", "message input", "message box",
                  "send a message", "reply", "compose message", "chat message",
                  "type a prompt", "ask anything", "ask gemini", "ask claude", "message muse")
SEND_WORDS = ("send", "send message", "send now")


def surface_blob(state) -> str:
    return " ".join(str(x or "") for x in (
        getattr(state, "app", ""), getattr(state, "window_title", ""),
        getattr(state, "tab_title", ""), getattr(state, "tab_url", ""),
        getattr(state, "text_blob", lambda: "")() if callable(getattr(state, "text_blob", None)) else "",
    )).casefold()


def has_chat_controls(elements) -> bool:
    labels = [str(getattr(e, "label", lambda: "")() or "").casefold() for e in elements]
    return any(any(w in label for w in CHAT_WORDS) for label in labels) and \
           any(any(w in label for w in ("chat", "message", "conversation", "compose", "reply"))
               for label in labels)


def is_messaging_surface(state) -> bool:
    """Detect known or unknown chat apps only from live app/page + UI evidence."""
    if str(getattr(state,'app','')).casefold() in ('explorer.exe','systemsettings.exe','notepad.exe'):return False
    elements = getattr(state, "elements", ()) or ()
    # A link or shortcut that merely says "Chat" or "Gmail" does not make a page a chat app:
    # known apps are matched on where we are, unknown ones need a composer or chat search box.
    title = str(getattr(state, "window_title", "")).casefold()
    url = str(getattr(state, "tab_url", "")).casefold()
    if title.startswith(("new tab", "new incognito")) or "/search?" in url:
        return False
    where = " ".join(str(getattr(state, k, "") or "") for k in ("app", "window_title", "tab_title", "tab_url")).casefold()
    if any(app in where for app in KNOWN_MESSAGING_APPS):
        return True
    words = SEARCH_WORDS + tuple(w for w in COMPOSER_WORDS if w != "reply")
    labels = [str(getattr(e, "label", lambda: "")() or "").casefold() for e in elements
              if str(getattr(e, "role", "")).lower() not in ("link", "hyperlink", "text")]
    return any(w in label for label in labels for w in words)


def is_app_search(element) -> bool:
    label = str(getattr(element, "label", lambda: "")() or "").casefold()
    meta = getattr(element, "meta", {}) or {}
    blob = " ".join((label, str(meta.get("placeholder", "")), str(meta.get("aria", "")))).casefold()
    return "search" in blob and not any(w in blob for w in ("address", "find in page", "ctrl+f"))


def is_composer(element) -> bool:
    label = str(getattr(element, "label", lambda: "")() or "").casefold()
    meta = getattr(element, "meta", {}) or {}
    blob = " ".join((label, str(meta.get("placeholder", "")), str(meta.get("aria", "")))).casefold()
    if getattr(element, "is_password", False) or any(w in blob for w in ("search", "address", "password", "find in page")):
        return False
    clean_b = re.sub(r"^[+\s]+", "", blob).strip()
    return any(w in blob for w in COMPOSER_WORDS) or clean_b in ("message", "reply", "prompt")


def send_controls(elements):
    out = []
    for e in elements or ():
        role = str(getattr(e, "role", "")).casefold()
        label = str(getattr(e, "label", lambda: "")() or "").strip().casefold()
        if role in ("button", "pushbutton") and label in SEND_WORDS:
            out.append(e)
    return out


def exact_unique(matches):
    """Return (single, duplicate). Never select first among ambiguous recipients."""
    matches = list(matches or ())
    return (matches[0], False) if len(matches) == 1 else (None, len(matches) > 1)


# Universal live-control helpers. These intentionally return evidence, not actions:
# caller must re-read the same foreground surface and use the verified pointer path.
CHAT_ROW_ROLES = {"listitem", "button", "link", "text", ""}
CHAT_ROW_HINTS = ("chat", "conversation", "message", "direct", "dm", "inbox")
SEARCH_HINTS = ("search", "find a chat", "find messages", "search people",
                "search or start", "search conversations", "search chats")
COMPOSER_HINTS = ("write a message", "type a message", "message input",
                   "message box", "send a message", "reply", "compose",
                   "type a reply", "enter message", "chat message")

def normalized_label(element) -> str:
    label = str(getattr(element, "label", lambda: "")() or "")
    return re.sub(r"\s+", " ", label).strip().casefold()

def recipient_matches(elements, name: str):
    """Find visible recipient/chat candidates by exact or safe whole-name match."""
    q = re.sub(r"\s+", " ", (name or "").strip()).casefold()
    if not q:
        return []
    candidates = []
    for e in elements or ():
        label = normalized_label(e)
        role = str(getattr(e, "role", "")).casefold()
        meta = getattr(e, "meta", {}) or {}
        hint = " ".join((label, str(meta.get("aria", "")),
                         str(meta.get("title", "")),
                         str(meta.get("data-testid", "")))).casefold()
        if not label or role not in CHAT_ROW_ROLES:
            continue
        if any(x in label for x in ("minimize", "maximize", "close", "back",
                                    "forward", "reload", "address bar", "new tab")):
            continue
        # Exact label first; otherwise recipient name must be a complete token phrase.
        if label == q or re.search(r"(?<![\w])" + re.escape(q) + r"(?![\w])", label):
            if role in ("listitem", "button", "link") or any(x in hint for x in CHAT_ROW_HINTS):
                candidates.append(e)
    return candidates

def resolve_recipient(elements, name: str):
    """Return (element, status, choices); status is exact/unique/none/duplicate."""
    found = recipient_matches(elements, name)
    exact = [e for e in found if normalized_label(e) == (name or "").strip().casefold()]
    found = exact or found
    if len(found) == 1:
        return found[0], "unique", found
    return None, "duplicate" if len(found) > 1 else "none", found

def app_search_fields(elements):
    """Return likely in-app search controls; excludes browser address and Ctrl+F."""
    out = []
    for e in elements or ():
        role = str(getattr(e, "role", "")).casefold()
        meta = getattr(e, "meta", {}) or {}
        blob = " ".join((normalized_label(e), str(meta.get("placeholder", "")),
                         str(meta.get("aria", "")), str(meta.get("title", "")))).casefold()
        if role in ("edit", "combobox", "textbox", "") and any(x in blob for x in SEARCH_HINTS):
            if not any(x in blob for x in ("address", "find in page", "ctrl+f", "browser search")):
                out.append(e)
    return out

def universal_composers(elements):
    """Candidate message editors across web/native apps; caller validates active chat."""
    out = []
    for e in elements or ():
        role = str(getattr(e, "role", "")).casefold()
        meta = getattr(e, "meta", {}) or {}
        blob = " ".join((normalized_label(e), str(meta.get("placeholder", "")),
                         str(meta.get("aria", "")), str(meta.get("title", "")))).casefold()
        if role not in ("edit", "textbox", "textarea", "", "document"):
            continue
        if getattr(e, "is_password", False) or any(x in blob for x in
                ("search", "address", "password", "find in page", "subject", "to:")):
            continue
        if any(x in blob for x in COMPOSER_HINTS) or blob.strip() in ("message", "reply"):
            out.append(e)
    return out

def messaging_gate_cases() -> tuple[str, ...]:
    """Required surface labels for shared engine simulations, not live-app certification."""
    return (*KNOWN_MESSAGING_APPS, "unknown chat app with visible chat list and composer")
