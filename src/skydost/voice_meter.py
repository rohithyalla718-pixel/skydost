"""Joyride 0.1.27 audio spectrum, critically damped voice bars, reconnect wait & safe editor nav.

Ported cleanly to pure Python (no numpy required) from:
- VoiceSpectrum.java (5 logarithmic speech bands, 200-5000 Hz, Hann window, +3dB/oct tilt)
- VoiceBars.kt (exact critically damped spring, 52ms time constant)
- ControlsWait.kt (single-shot 5s reconnect state machine)
- SkydiveEditor.kt (safe Tab/Enter editor navigation that avoids submitting forms)
"""
from __future__ import annotations

import array
import math


class VoiceSpectrum:
    """Five logarithmic speech bands from mono PCM16LE, max ~25 updates/sec."""

    BANDS = 5
    LOW = 200.0
    HIGH = 5000.0
    FLOOR_DB = -62.0
    RANGE_DB = 38.0

    def __init__(self, rate: int = 16_000) -> None:
        self.rate = int(rate)
        n = max(64, int(self.rate / 24))
        p = 1
        while (p << 1) <= n:
            p <<= 1
        self.size = p
        self._buf = [0.0] * self.size
        self._at = 0
        self._since = 0
        denom = max(1, self.size - 1)
        self._win = [0.5 - 0.5 * math.cos(2.0 * math.pi * i / denom) for i in range(self.size)]
        self._cos = [math.cos(-2.0 * math.pi * i / self.size) for i in range(self.size // 2)]
        self._sin = [math.sin(-2.0 * math.pi * i / self.size) for i in range(self.size // 2)]

    def _edge(self, band: int) -> float:
        return self.LOW * math.pow(self.HIGH / self.LOW, band / self.BANDS)

    def _first_bin(self, band: int) -> int:
        return round(self._edge(band) * self.size / self.rate)

    def _fft(self, re: list[float], im: list[float]) -> None:
        n = self.size
        j = 0
        for i in range(1, n):
            bit = n >> 1
            while j & bit:
                j ^= bit
                bit >>= 1
            j ^= bit
            if i < j:
                re[i], re[j] = re[j], re[i]
                im[i], im[j] = im[j], im[i]
        span = 2
        while span <= n:
            half = span >> 1
            step = n // span
            for start in range(0, n, span):
                for k in range(half):
                    wr = self._cos[k * step]
                    wi = self._sin[k * step]
                    a = start + k
                    b = a + half
                    xr = re[b] * wr - im[b] * wi
                    xi = re[b] * wi + im[b] * wr
                    re[b] = re[a] - xr
                    im[b] = im[a] - xi
                    re[a] += xr
                    im[a] += xi
            span <<= 1

    def add(self, pcm: bytes) -> list[float] | None:
        trim = len(pcm) - (len(pcm) % 2)
        if trim <= 0:
            return None
        samples = array.array("h")
        samples.frombytes(pcm[:trim])
        n = self.size
        at = self._at
        for s in samples:
            self._buf[at] = s / 32768.0
            at = (at + 1) % n
        self._at = at
        self._since += len(samples)
        if self._since < self.rate // 25:
            return None
        self._since = 0

        re = [0.0] * n
        im = [0.0] * n
        peak = 0.0
        for i in range(n):
            v = self._buf[(at + i) % n]
            av = abs(v)
            if av > peak:
                peak = av
            re[i] = v * self._win[i]
        gain = min(1.0, (peak * 32768.0 - 150.0) / 600.0)
        if gain <= 0.0:
            return [0.0] * self.BANDS
        self._fft(re, im)
        norm_sq = (n * n) / 16.0
        out: list[float] = []
        for band in range(self.BANDS):
            first = max(0, self._first_bin(band))
            end = min(n // 2, max(first + 1, self._first_bin(band + 1)))
            strongest = max(re[b] * re[b] + im[b] * im[b] for b in range(first, end))
            tilt = 3.0 * math.log(math.sqrt(self._edge(band) * self._edge(band + 1)) / self.LOW) / math.log(2.0)
            db = 10.0 * math.log10(strongest / norm_sq + 1e-12) + tilt
            out.append(gain * max(0.0, min(1.0, (db - self.FLOOR_DB) / self.RANGE_DB)))
        return out


class VoiceBars:
    """Critically damped spring smoother for the 5 speech bands (52ms spring constant)."""

    SPRING_TIME_MS = 52.0

    def __init__(self, bands: int = VoiceSpectrum.BANDS) -> None:
        self.heights = [0.0] * bands
        self._targets = [0.0] * bands
        self._vel = [0.0] * bands
        self._last_ms = -1.0

    def level(self, bands: list[float], now_ms: float) -> bool:
        self.advance(now_ms)
        changed = False
        for i, v in enumerate(bands[: len(self._targets)]):
            nxt = max(0.0, min(1.0, float(v)))
            if abs(nxt - self._targets[i]) >= 0.04 or (nxt == 0.0 and self._targets[i] != 0.0):
                self._targets[i] = nxt
                changed = True
        if not changed or self._last_ms >= 0.0:
            return False
        self._last_ms = now_ms
        return True

    def advance(self, now_ms: float) -> bool:
        if self._last_ms < 0.0:
            return False
        if now_ms <= self._last_ms:
            return True
        dt = (now_ms - self._last_ms) / self.SPRING_TIME_MS
        decay = math.exp(-dt)
        moving = False
        for i in range(len(self.heights)):
            offset = self.heights[i] - self._targets[i]
            step = (self._vel[i] + offset) * dt
            nxt = (offset + step) * decay
            vel = (self._vel[i] - step) * decay
            if abs(nxt) < 0.005 and abs(vel) < 0.005:
                self.heights[i] = self._targets[i]
                self._vel[i] = 0.0
            else:
                self.heights[i] = self._targets[i] + nxt
                self._vel[i] = vel
                moving = True
        self._last_ms = now_ms if moving else -1.0
        return moving

    def reset(self) -> None:
        for i in range(len(self.heights)):
            self.heights[i] = self._targets[i] = self._vel[i] = 0.0
        self._last_ms = -1.0


class ControlsWait:
    """Single-shot reconnect gate (Joyride ControlsWait.kt, 5s default deadline)."""

    RECONNECT_MS = 5_000.0

    def __init__(self, deadline_ms: float = 0.0) -> None:
        self.deadline_ms = deadline_ms

    def begin(self, now_ms: float) -> None:
        self.deadline_ms = now_ms + self.RECONNECT_MS

    def advance(self, now_ms: float, connected: bool, enabled: bool) -> str:
        if self.deadline_ms == 0.0:
            return "IDLE"
        if not enabled:
            res = "ENABLE"
        elif now_ms >= self.deadline_ms:
            res = "TIMEOUT"
        elif connected:
            res = "READY"
        else:
            return "WAIT"
        self.deadline_ms = 0.0
        return res


_NAV_SAFE_ACTIONS = frozenset({"next", "previous"})
_NAV_BLOCKED_LABELS = frozenset({"send", "go", "done", "submit", "pay", "delete"})


def editor_navigation_safe(key: str, field_action: str = "") -> bool:
    """Joyride SkydiveEditor.kt guard: Tab/Enter may advance forms, never auto-Send/Go/Done."""
    k = str(key or "").strip().lower()
    act = str(field_action or "").strip().lower()
    if act in _NAV_BLOCKED_LABELS:
        return False
    if k == "tab":
        return not act or act in _NAV_SAFE_ACTIONS
    if k in ("enter", "return"):
        return act in _NAV_SAFE_ACTIONS
    return False
