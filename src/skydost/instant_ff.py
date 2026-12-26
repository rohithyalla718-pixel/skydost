"""Freefall-inspired instant local grammar, audio silence filter & text sanitizer.

Ported concepts from Freefall (MIT, github.com/walidboulanouar/freefall):
- clean_label(): drop Unicode Cf format characters (ZWSP/ZWNJ/ZWJ/soft hyphen)
  so obfuscated labels like "Se\u200bnd" still match safety checks.
- clean_transcript(): strip non-speech STT tags ("[BLANK_AUDIO]", "(coughs)", "♪").
- heard_speech(): skip cloud STT uploads on pure digital/near-silence (<-55 dBFS).
- match_instant(): zero-model fast-paths for scroll repeats ("again", "malli",
  "maroka sari", "inkonchem", "a little more"), page/half-page scrolls, and
  browser-guarded shortcuts (find/back/forward/reload/new tab run only inside
  known browsers; undo runs globally).
"""
from __future__ import annotations

import array
import io
import math
import re
import time
import unicodedata
import wave
from dataclasses import dataclass

REPEAT_WINDOW_S = 15.0
SILENCE_DBFS = -55.0
DEFAULT_SCROLL_AMOUNT = 3
PAGE_SCROLL_AMOUNT = 7
MAX_SCROLL_AMOUNT = 24

_TAGS = re.compile(r"\[[^\]]*\]|\([^)]*\)|\*[^*]*\*|[♪♫]+")

BROWSER_NAMES = frozenset({
    "chrome", "brave", "msedge", "edge", "firefox", "arc", "orion", "zen",
    "zen browser", "duckduckgo", "librewolf", "tor browser", "mullvad browser",
    "waterfox", "floorp", "vivaldi", "opera", "chromium", "comet", "dia",
})

_BROWSER_ONLY = frozenset({"find", "back", "forward", "reload", "new_tab"})

_NUM = {"a": 1, "one": 1, "1": 1, "two": 2, "three": 3, "four": 4, "five": 5}
_PAGE_SCROLL = re.compile(
    r"^(?:scroll|go|move)\s+(up|down)\s+(?:by\s+)?"
    r"(?:(half)\s+(?:a\s+|of\s+a\s+)?|(a|one|two|three|four|five|\d{1,2})\s+(?:full\s+|whole\s+|entire\s+)?)"
    r"(?:page|screen)s?$",
    re.I,
)
_SCROLL_N = re.compile(
    r"^scroll\s+(up|down)(?:\s+(?:by\s+)?(\d{1,2})(?:\s+(?:times|notches|steps|lines))?|\s+(a\s+(?:little\s+)?bit|a\s+little|a\s+lot|more))?$",
    re.I,
)
_REPEAT = re.compile(
    r"^(?:(again|once\s+more|one\s+more\s+time|keep\s+going|keep\s+scrolling|scroll\s+more|malli|maroka\s*sari|inka\s+scroll|మళ్ళీ|మరోసారి)"
    r"|((?:a\s+)?(?:little|tiny|bit|wee)(?:\s+bit)?\s+more|inkonchem|konchem|కొంచెం|ఇంకొంచెం))$",
    re.I,
)
_ANOTHER_PAGE = re.compile(
    r"^(?:another|one\s+more|next)\s+(?:full\s+)?(?:page|screen)$",
    re.I,
)
_SHORTCUT_RX = re.compile(
    r"^(?:"
    r"(?P<find>find(?:\s+(?:on|in)\s+(?:this\s+|the\s+)?page)?|(?:open|show)\s+(?:the\s+)?find(?:\s+bar)?|search\s+(?:on\s+)?(?:this|the)\s+page)"
    r"|(?P<back>go\s+back(?:\s+a\s+page)?|venakki\s+vellu|వెనక్కి\s+వెళ్ళు)"
    r"|(?P<forward>go\s+forward|munduku\s+vellu|ముందుకు\s+వెళ్ళు)"
    r"|(?P<reload>(?:reload|refresh)(?:\s+(?:the|this)\s+page)?)"
    r"|(?P<new_tab>(?:open\s+)?(?:a\s+)?new\s+tab)"
    r"|(?P<undo>undo(?:\s+(?:that|it|this))?)"
    r")$",
    re.I,
)


def clean_label(text: str, limit: int = 200) -> str:
    """One line of printable text with Unicode Cf format chars removed."""
    if not text:
        return ""
    s = str(text)
    if not s.isprintable():
        s = "".join(
            ch if ch.isprintable() else ("" if unicodedata.category(ch) == "Cf" else " ")
            for ch in s
        )
    return " ".join(s.split())[:limit]


def clean_transcript(text: str) -> str:
    """Strip STT noise tags like '[BLANK_AUDIO]', '(coughs)', '♪'."""
    if not text:
        return ""
    cleaned = _TAGS.sub(" ", text)
    if not any(unicodedata.category(ch)[0] in "LN" for ch in cleaned):
        return ""
    return cleaned.strip()


def _rms_dbfs(pcm_chunk: bytes) -> float:
    if len(pcm_chunk) < 2:
        return -120.0
    samples = array.array("h")
    samples.frombytes(pcm_chunk[: len(pcm_chunk) - (len(pcm_chunk) % 2)])
    if not samples:
        return -120.0
    mean_sq = sum(s * s for s in samples) / len(samples)
    if mean_sq <= 0:
        return -120.0
    return 20.0 * math.log10(math.sqrt(mean_sq) / 32768.0)


def heard_speech(audio_bytes: bytes, rate: int = 16000) -> bool:
    """True when at least one 30ms window exceeds -55 dBFS (supports WAV or PCM16LE)."""
    if not audio_bytes:
        return False
    pcm = audio_bytes
    if audio_bytes[:4] == b"RIFF" and len(audio_bytes) > 44:
        try:
            with wave.open(io.BytesIO(audio_bytes), "rb") as w:
                if w.getsampwidth() == 2 and w.getnchannels() == 1:
                    rate = w.getframerate() or rate
                    pcm = w.readframes(w.getnframes())
        except Exception:
            pass
    step = max(2, int(rate * 0.03) * 2)
    return any(_rms_dbfs(pcm[i : i + step]) > SILENCE_DBFS for i in range(0, len(pcm), step))


def is_browser_app(app: str | None) -> bool:
    if not app:
        return False
    base = re.sub(r"\.exe$", "", str(app).strip().lower()).strip()
    return base in BROWSER_NAMES or any(b in base for b in ("chrome", "brave", "edge", "firefox", "chromium"))


@dataclass(frozen=True)
class InstantAction:
    kind: str       # "scroll" | "tab" | "universal"
    args: dict


def mr_skip(low: str) -> bool:
    return low in ("again", "malli", "inkonchem", "konchem", "find", "undo", "redo", "copy", "cut", "paste", "save", "print", "back", "forward", "reload", "refresh", "new tab", "home", "end")


def match_instant(
    text: str,
    *,
    last_scroll: tuple[float, str, int] | None = None,
    now: float | None = None,
    app: str | None = None,
) -> InstantAction | None:
    """Zero-model fast-path for high-frequency navigation & repeat commands."""
    if not isinstance(text, str) or "\n" in text.strip():
        return None
    s = re.sub(r"^(?:please\s+|hey\s+skydost[,\s]+|skydost[,\s]+|mowa[,\s]+)+", "", text.strip(), flags=re.I)
    s = re.sub(r"\s+(?:please|mowa|bro)[.!]*$", "", s, flags=re.I).rstrip(" .!?").strip()
    if not s or any(q in s for q in ('"', "'", "“", "”")):
        return None
    low = unicodedata.normalize("NFC", s.lower())
    ts = time.monotonic() if now is None else now

    # 1) Browser-guarded single-chord shortcuts (Freefall BROWSER_ONLY safety!)
    ms = _SHORTCUT_RX.match(low)
    if ms and ms.lastgroup:
        grp = ms.lastgroup
        if grp in _BROWSER_ONLY and not is_browser_app(app):
            return None
        if grp == "find":
            return InstantAction("universal", {"action": "key", "keys": ["ctrl", "f"]})
        if grp == "back":
            return InstantAction("tab", {"action": "back"})
        if grp == "forward":
            return InstantAction("tab", {"action": "forward"})
        if grp == "reload":
            return InstantAction("tab", {"action": "refresh"})
        if grp == "new_tab":
            return InstantAction("tab", {"action": "new"})
        if grp == "undo":
            return InstantAction("universal", {"action": "editor_undo"})

    # 2) Page & half-page scrolls
    mp = _PAGE_SCROLL.match(low)
    if mp:
        direction = mp.group(1)
        if mp.group(2):
            amt = max(2, PAGE_SCROLL_AMOUNT // 2)
        else:
            n = _NUM.get(mp.group(3)) or int(mp.group(3))
            amt = min(MAX_SCROLL_AMOUNT, max(1, n * PAGE_SCROLL_AMOUNT))
        return InstantAction("scroll", {"direction": direction, "amount": amt})

    if _ANOTHER_PAGE.match(low):
        if last_scroll and 0 <= ts - last_scroll[0] <= REPEAT_WINDOW_S:
            return InstantAction("scroll", {"direction": last_scroll[1], "amount": last_scroll[2]})
        return InstantAction("scroll", {"direction": "down", "amount": PAGE_SCROLL_AMOUNT})

    # 3) Explicit notch scroll ("scroll down 5", "scroll up a lot")
    mn = _SCROLL_N.match(low)
    if mn:
        direction = mn.group(1)
        if mn.group(2):
            amt = max(1, min(MAX_SCROLL_AMOUNT, int(mn.group(2))))
        elif mn.group(3):
            w = mn.group(3)
            amt = 8 if "lot" in w else DEFAULT_SCROLL_AMOUNT if w == "more" else 1
        else:
            amt = DEFAULT_SCROLL_AMOUNT
        return InstantAction("scroll", {"direction": direction, "amount": amt})

    # 3.5) RC39 zero-model scoped keyboard shortcuts from PDF registry
    if not mr_skip(low):
        from .shortcuts import resolve_shortcut
        _sc = resolve_shortcut(s, app=app or "", require_scope=True)
        if _sc and _sc.get("shortcut_id") not in (
            "editor_select_all", "editor_copy", "editor_cut", "editor_paste",
            "editor_undo", "editor_redo", "editor_save", "editor_find", "browser_reload",
            "browser_back", "browser_forward", "browser_new_tab", "browser_close_tab",
            "key_refresh",
        ):
            return InstantAction("universal", _sc)

    # 4) Context repeat ("again", "a little more", "malli", "inkonchem")
    mr = _REPEAT.match(low)
    if mr and last_scroll and 0 <= ts - last_scroll[0] <= REPEAT_WINDOW_S:
        _, prev_dir, prev_amt = last_scroll
        scale = 0.5 if mr.group(2) else 1.0
        amt = max(1, round(prev_amt * scale))
        return InstantAction("scroll", {"direction": prev_dir, "amount": amt})
    return None
