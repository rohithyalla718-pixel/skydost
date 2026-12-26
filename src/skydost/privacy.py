"""Centralized privacy & security shield rules for SkyDost RC30.

Goals:
- Keep private chat messages, credentials, OTPs, PINs, card/Aadhaar numbers,
  and banking/auth screens hidden from logs, cloud LLMs, and screenshots.
- Let users lock specific contacts or banking/password apps as manual-only.
- Support optional Blind Messenger Mode (open app/tab without reading DOM/UIA).
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

MESSAGING_HOSTS = (
    "web.whatsapp.com", "whatsapp.com",
    "web.telegram.org", "telegram.org",
    "mail.google.com", "outlook.live.com", "outlook.office.com",
    "mail.yahoo.com", "mail.proton.me",
    "messenger.com", "teams.microsoft.com",
    "discord.com", "app.slack.com", "slack.com",
)
MESSAGING_PATHS = ("/messaging", "/direct/", "/messages", "/mail/")
MESSAGING_APPS = (
    "whatsapp.exe", "telegram.exe", "signal.exe", "discord.exe",
    "slack.exe", "teams.exe", "ms-teams.exe", "thunderbird.exe", "outlook.exe",
)
MESSAGING_TITLE_RE = re.compile(
    r"\b(?:whatsapp|telegram|signal|messenger|discord|slack|teams|gmail|outlook|proton\s*mail|instagram\s*direct|messaging)\b",
    re.I,
)

SECURITY_HOSTS = (
    "bitwarden.com", "vault.bitwarden.com", "1password.com", "lastpass.com",
    "dashlane.com", "keepass", "digilocker.gov.in", "myaadhaar.uidai.gov.in",
    "uidai.gov.in", "incometax.gov.in", "onlinesbi.sbi", "hdfcbank.com",
    "icicibank.com", "axisbank.com", "kotak.com", "netbanking", "paytm.com",
    "phonepe.com", "razorpay.com", "stripe.com", "paypal.com", "accounts.google.com",
    "login.microsoftonline.com", "login.live.com", "appleid.apple.com",
)
SECURITY_TITLE_RE = re.compile(
    r"\b(?:incognito|inprivate|private browsing|sign in|log ?in|password|passkey|two[- ]factor|2fa|verification code|otp|net ?banking|checkout|payment|upi|digilocker|aadhaar|aadhar|bitwarden|1password|keepass|keepassxc|lastpass|dashlane|proton\s*pass|keychain|credential manager)\b",
    re.I,
)
BUILTIN_BLOCKED_APPS = (
    "1password", "bitwarden", "keepass", "keepassxc", "lastpass", "dashlane",
    "protonpass", "credentialuibroker", "credentialmanager",
)

SENSITIVE_TEXT_RE = re.compile(
    r"(?i)(?:"
    r"\b(?:passwords?|passcodes?|passkeys?|otp|one[- ]time[- ](?:password|code)|"
    r"upi\s*pin|atm\s*pin|mpin|tpin|pin\s*(?:code|number)|cvv|cvc|card\s*number|"
    r"debit\s*card|credit\s*card|aadhaar|aadhar|pan\s*card|bank\s*password|"
    r"net\s*banking|api[ _-]?key|secret[ _-]?key|private[ _-]?key|access[ _-]?token|"
    r"seed\s*phrase|recovery\s*phrase|2fa\s*code|auth\s*code)\b"
    r"|పాస్‌?వర్డ్|ఓటీపీ|ఓటిపి|పిన్|ఆధార్|పాన్\s*కార్డు|సీవీవీ"
    r"|AIza[\w-]{16,}|gsk_[\w-]{12,}|sk-(?:or-|proj-)?[\w-]{16,}|hf_[\w]{16,}|xox[baprs]-[\w-]{12,}|ghp_[\w]{16,}"
    r")"
)

_SEND_DRAFT_MSG_RE = re.compile(r'(?s)^(Send\s+[“"]).*?(["”]\s+to\s+.+?\?\s*Yes or no\.)$')
_SECRET_VALUE_RE = re.compile(
    r"(?i)\b(otp|pin|upi\s*pin|mpin|atm\s*pin|password|passcode|cvv|cvc|secret|api[ _-]?key)\b(\s*[:=]\s*|\s+is\s+)([^\s,;\"']+)"
)
_KEY_TOKENS_RE = re.compile(
    r"(?i)(?:AIza[\w-]{16,}|gsk_[\w-]{12,}|sk-(?:or-|proj-)?[\w-]{16,}|hf_[\w]{16,}|xox[baprs]-[\w-]{12,}|ghp_[\w]{16,}|Bearer\s+[^\s]+)"
)
_QUERY_SECRET_RE = re.compile(
    r"(?i)([?&](?:token|code|key|access_token|session|auth|sig|signature|gclid|fbclid)=)[^&\s]+"
)
_EMAIL_RE = re.compile(r"(?i)[\w.+-]+@[\w.-]+\.[a-z]{2,}")
_CARD_AADHAAR_RE = re.compile(r"(?<!\d)(?:\d{4}[ -]\d{4}[ -]\d{4}(?:[ -]\d{4})?|\d{12}|\d{16})(?!\d)")
_INDIAN_PHONE_RE = re.compile(r"(?<!\d)(?:\+91[ -]?)?[6-9]\d{4}[ -]?\d{5}(?!\d)")


def is_sensitive_text(text: str) -> bool:
    from .instant_ff import clean_label
    return bool(SENSITIVE_TEXT_RE.search(clean_label(text or "", 4000)))


def _host_of(url: str) -> str:
    u = (url or "").strip().casefold()
    if not u:
        return ""
    if "://" not in u:
        u = "https://" + u
    try:
        return (urlsplit(u).hostname or "").removeprefix("www.")
    except Exception:
        return ""


def _path_of(url: str) -> str:
    u = (url or "").strip().casefold()
    if not u:
        return ""
    if "://" not in u:
        u = "https://" + u
    try:
        return urlsplit(u).path or ""
    except Exception:
        return ""


def is_messaging_private_surface(st) -> bool:
    if st is None:
        return False
    app = (getattr(st, "app", "") or "").casefold()
    url = getattr(st, "tab_url", "") or ""
    title = getattr(st, "window_title", "") or ""
    host = _host_of(url)
    path = _path_of(url)
    if app in MESSAGING_APPS:
        return True
    if host and any(host == h or host.endswith("." + h) for h in MESSAGING_HOSTS):
        return True
    if any(p in path for p in MESSAGING_PATHS):
        return True
    if MESSAGING_TITLE_RE.search(title):
        return True
    return False


def is_blocked_security_surface(st) -> bool:
    if st is None:
        return False
    app = (getattr(st, "app", "") or "").casefold()
    url = getattr(st, "tab_url", "") or ""
    title = getattr(st, "window_title", "") or ""
    host = _host_of(url)
    if any(b in app for b in BUILTIN_BLOCKED_APPS):
        return True
    if host and any(h in host for h in SECURITY_HOSTS):
        return True
    if SECURITY_TITLE_RE.search(title):
        return True
    return False


def is_sensitive_surface(st) -> bool:
    return is_messaging_private_surface(st) or is_blocked_security_surface(st)


def safe_url_for_log(url: str) -> str:
    u = (url or "").strip()
    if not u:
        return ""
    try:
        sp = urlsplit(u if "://" in u else "https://" + u)
        if sp.hostname:
            return f"{sp.scheme or 'https'}://{sp.hostname}/[hidden]"
    except Exception:
        pass
    return "[hidden-url]"


def redact_text(s: str) -> str:
    if not s:
        return s
    s = _KEY_TOKENS_RE.sub("[private]", s)
    s = _QUERY_SECRET_RE.sub(r"\1[private]", s)
    s = _SECRET_VALUE_RE.sub(lambda m: m.group(1) + m.group(2) + "[private]", s)
    s = _EMAIL_RE.sub("[email]", s)
    s = _CARD_AADHAAR_RE.sub("[number]", s)
    s = _INDIAN_PHONE_RE.sub("[phone]", s)
    return s


def redact_message_for_log(msg: str) -> str:
    if not msg:
        return msg
    m = _SEND_DRAFT_MSG_RE.match(msg.strip())
    if m:
        return f"{m.group(1)}[message hidden]{m.group(2)}"
    return redact_text(msg)


def _split_csv(val) -> list[str]:
    if not val:
        return []
    return [x.strip().casefold() for x in str(val).split(",") if x.strip()]


def is_private_contact(name: str, prefs=None) -> bool:
    if not name or prefs is None:
        return False
    raw = prefs.get("privacy_private_contacts") if hasattr(prefs, "get") else None
    locked = _split_csv(raw)
    if not locked:
        return False
    target = " ".join(str(name).casefold().split())
    for item in locked:
        if target == item or (len(item) >= 3 and re.search(r"(?<![\w])" + re.escape(item) + r"(?![\w])", target)):
            return True
    return False


def is_blocked_app(name: str, prefs=None) -> bool:
    if not name:
        return False
    key = re.sub(r"[^a-z0-9]+", "", str(name).casefold())
    if not key:
        return False
    if any(b in key for b in BUILTIN_BLOCKED_APPS):
        return True
    if prefs is not None and hasattr(prefs, "get"):
        for item in _split_csv(prefs.get("privacy_blocked_apps")):
            ik = re.sub(r"[^a-z0-9]+", "", item)
            if ik and (key == ik or (len(ik) >= 3 and ik in key)):
                return True
    return False


def shield_enabled(prefs=None) -> bool:
    if prefs is None or not hasattr(prefs, "get"):
        return True
    return bool(prefs.get("privacy_shield", True))


def blind_messengers_enabled(prefs=None) -> bool:
    if prefs is None or not hasattr(prefs, "get"):
        return False
    return bool(prefs.get("privacy_blind_messengers", False))
