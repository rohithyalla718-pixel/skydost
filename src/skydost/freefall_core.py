"""Core Freefall architecture primitives ported to SkyDost (MIT, freefall v0.3.0).

Includes:
- Delta & StreamGuard: ensures streamed LLM replies/plans execute each line
  strictly once, buffers out-of-order chunks, and halts on diverged retries.
- fit_size(), diff_score(), ChangeGate: 96x60 grayscale thumbnail change gate
  with heartbeat interval so unchanged frames are not re-sent to vision models.
- BACKS_OUT & is_risky_action(): dialog-safe cancel/dismiss handling plus
  expanded irreversible-action detection across English, Tenglish, and Telugu.
"""
from __future__ import annotations

import re

MAX_PENDING = 256


class Delta(str):
    """A streamed text chunk tagged with byte/char offset and retry attempt."""

    def __new__(cls, text: str, offset: int, attempt: int = 0):
        obj = super().__new__(cls, text)
        obj.offset = int(offset)
        obj.attempt = int(attempt)
        return obj


class StreamGuard:
    """Reassembles streamed deltas once and in order; detects diverged retries."""

    def __init__(self) -> None:
        self.text = ""
        self.attempt = 0
        self._got = ""
        self._pending: dict[int, str] = {}
        self.repeats = 0
        self.reordered = 0
        self.restarts = 0
        self.diverged: str | None = None

    @property
    def missing(self) -> int:
        return len(self._pending)

    def feed(self, chunk: str) -> str:
        if self.diverged is not None:
            return ""
        if not isinstance(chunk, Delta):
            self._got += chunk
            return self._emit()
        if chunk.attempt < self.attempt:
            self.repeats += 1
            return ""
        if chunk.attempt > self.attempt:
            self.attempt = chunk.attempt
            self.restarts += 1
            self._got = ""
            self._pending.clear()
        o, s = chunk.offset, str(chunk)
        if o < 0:
            return self._stop("negative offset")
        end = o + len(s)
        have = len(self._got)
        if end <= have:
            if self._got[o:end] != s:
                return self._stop("conflicting duplicate chunk")
            self.repeats += 1
            return ""
        if o > have:
            if self._pending.get(o, s) != s:
                return self._stop("conflicting out-of-order chunk")
            if o in self._pending:
                self.repeats += 1
                return ""
            if len(self._pending) >= MAX_PENDING:
                return self._stop("too many out-of-order chunks")
            self._pending[o] = s
            self.reordered += 1
            return ""
        if self._got[o:] != s[: have - o]:
            return self._stop("conflicting overlapping chunk")
        self._got += s[have - o :]
        self._drain()
        return self._emit()

    def _drain(self) -> None:
        while self._pending:
            have = len(self._got)
            ready = [o for o in self._pending if o <= have]
            if not ready:
                return
            for o in sorted(ready):
                s = self._pending.pop(o)
                if o + len(s) <= len(self._got):
                    if self._got[o : o + len(s)] != s:
                        self._stop("conflicting buffered chunk")
                        return
                    continue
                if self._got[o:] != s[: len(self._got) - o]:
                    self._stop("conflicting buffered overlap")
                    return
                self._got += s[len(self._got) - o :]

    def _emit(self) -> str:
        if self.diverged is not None:
            return ""
        n = len(self.text)
        if len(self._got) <= n:
            if self.text[: len(self._got)] != self._got:
                return self._stop("restarted reply diverged")
            return ""
        if self._got[:n] != self.text:
            return self._stop("restarted reply diverged")
        new = self._got[n:]
        self.text = self._got
        return new

    def _stop(self, why: str) -> str:
        self.diverged = why
        self._pending.clear()
        return ""


THUMB = (96, 60)


def fit_size(width: int, height: int, max_edge: int) -> tuple[int, int]:
    long_edge = max(width, height)
    if long_edge <= max_edge:
        return width, height
    s = max_edge / long_edge
    return max(1, round(width * s)), max(1, round(height * s))


def thumbnail(img):
    from PIL import Image
    return img.convert("L").resize(THUMB, Image.Resampling.BILINEAR)


def diff_score(a, b) -> float:
    from PIL import ImageChops, ImageStat
    if a is None:
        return 255.0
    return float(ImageStat.Stat(ImageChops.difference(a, b)).mean[0])


class ChangeGate:
    """Keep a screen frame only when visual diff >= threshold or heartbeat elapsed."""

    def __init__(self, threshold: float = 1.5, heartbeat_s: float = 2.0) -> None:
        self.threshold = threshold
        self.heartbeat_s = heartbeat_s
        self.last_thumb = None
        self.last_kept_t: float | None = None

    def check(self, img, t: float) -> tuple[bool, bool, float]:
        th = thumbnail(img)
        score = diff_score(self.last_thumb, th)
        changed = score >= self.threshold
        heartbeat = self.last_kept_t is None or (t - self.last_kept_t) >= self.heartbeat_s
        keep = changed or heartbeat
        if keep:
            self.last_thumb = th
            self.last_kept_t = t
        return keep, changed, score


BACKS_OUT = re.compile(
    r"^(?:cancel|no|not now|don['’]?t\b.*|keep\b.*|close|back|dismiss|never mind|"
    r"vaddu|ledu|oddu|వద్దు|కాదు|రద్దు|వదిలేయ్)$",
    re.I,
)

RISKY_ACTIONS = re.compile(
    r"(?i)(?:"
    r"\b(?:send(?:s|ing)?|submit(?:s|ting)?|publish(?:es|ing)?|post(?:s|ing)?|tweet(?:s|ing)?|"
    r"delet(?:e|es|ing|ions?)|remov(?:e|es|ing|al)|eras(?:e|es|ing|ure)|trash(?:es|ing)?|permanently|"
    r"uninstall(?:s|ing)?|format|rm\s+-rf|drop\s+table|buy(?:s|ing)?|purchas(?:e|es|ing)|"
    r"pay(?:s|ing)?|payments?|checkout|order\s+now|transfer(?:s|ring)?|wires?|"
    r"passwords?|passcodes?|passphrases?|credentials?|(?:api|secret|private)\s+keys?|"
    r"unsubscrib(?:e|es|ing)|sign(?:s|ing)?[\s-]*in|log(?:s|ging)?[\s-]*in|"
    r"cancel(?:s|ing|ling)?\s+(?:my\s+|the\s+|your\s+)?(?:subscriptions?|membership|plan|account|order))\b"
    r"|పంపు|పంపించు|డిలీట్|తొలగించు|చెల్లించు|డబ్బులు|కొనుగోలు|అన్‌సబ్‌స్క్రైబ్|పాస్‌?వర్డ్|ఓటీపీ"
    r")"
)


def is_risky_action(text: str, dialog_context: str = "") -> bool:
    """True when clicking/running `text` (optionally inside `dialog_context`) requires approval."""
    from .instant_ff import clean_label
    label = clean_label(text or "", 500).strip()
    if RISKY_ACTIONS.search(label):
        return True
    if BACKS_OUT.match(label):
        return False
    if dialog_context and RISKY_ACTIONS.search(clean_label(dialog_context, 1000)):
        return True
    return False
