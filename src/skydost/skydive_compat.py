"""Joyride/Skydive desktop protocol compatibility, palette, timing & safety guards.

Adapted from Joyride 0.1.27 (MIT, fun.inc — Android port of OpenAI Skydive)
for SkyDost on Windows. Keeps SkyDost completely free-tier / provider-agnostic
(no ChatGPT Pro or openai realtime/sd subscription required).
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math
import re
import time

# timing.json from Joyride/Skydive
TIMING = {
    "skydiveHoldMs": 10_000,       # max held modifier / drag / sleep watchdog
    "doubleTapGapMs": 60,
    "doubleTapLimitMs": 220,
    "skydiveHandshakeMs": 15_000,
    "skydiveCallMs": 600_000,      # 10 min max live session cap
    "announcementMs": 6_500,       # transient status pill duration
}

MAX_TEXT_CHARS = 8_192
MAX_INK_POINTS = 4_096
MAX_COMPLETED_IDS = 65_536
MAX_PENDING_IDS = 128

# Desktop Skydive sRGB color palette (from SkydiveInk.kt)
SKYDIVE_PALETTE: dict[str, str] = {
    "red": "#ff383c",
    "orange": "#ff8d28",
    "yellow": "#ffcc00",
    "green": "#34c759",
    "cyan": "#00c0e8",
    "blue": "#0088ff",
    "purple": "#cb30e0",
    "pink": "#ff2d55",
    "white": "#ffffff",
    "black": "#000000",
    "gray": "#8e8e93",
    "grey": "#8e8e93",
    "primary": "#272727",
    "secondary": "#808080",
    "placeholder": "#808080",
    "tertiary": "#bdbdbd",
    "quaternary": "#e6e6e6",
    "primaryfill": "#e6e6e6",
    "separator": "#e6e6e6",
    "secondaryfill": "#ebebeb",
    "tertiaryfill": "#f3f3f3",
    "quaternaryfill": "#f8f8f8",
    "accent": "#007aff",
    "link": "#0068da",
}

_HEX_COLOR_RE = re.compile(r"^#[\da-fA-F]{6}$")
_INK_TOOL_RE = re.compile(r"^pen[2-7]?$")
_INK_PT_RE = re.compile(r"^(\d{1,5}),(\d{1,5})$")
_KEY_OK_RE = re.compile(r"^[A-Za-z0-9_+]+$")


def ink_color(name: str | None, default: str = "blue") -> str:
    """Resolve a Skydive palette name or #RRGGBB hex string to sRGB hex."""
    raw = str(name or "").strip().lower()
    if _HEX_COLOR_RE.match(raw):
        return raw
    if raw in SKYDIVE_PALETTE:
        return SKYDIVE_PALETTE[raw]
    return SKYDIVE_PALETTE.get(default.lower(), "#0088ff")


# ------------------------------------------------------------------ InkMarks (from InkMarks.kt)
@dataclass(frozen=True)
class MarkBox:
    left: int
    top: int
    right: int
    bottom: int

    def intersects(self, other: "MarkBox") -> bool:
        return (
            self.left < other.right
            and other.left < self.right
            and self.top < other.bottom
            and other.top < self.bottom
        )


@dataclass
class _MarkEntry:
    value: object
    box: MarkBox | None
    expires_at: float


class InkMarks:
    """Keeps latest ink captions until cleared; expires older ones once a newer arrives."""
    DEFAULT_SUPERSEDED_S = 2.5
    DEFAULT_MAX_CAPTIONS = 2
    DEFAULT_MAX_MARKS = 64

    def __init__(
        self,
        superseded_s: float = DEFAULT_SUPERSEDED_S,
        max_captions: int = DEFAULT_MAX_CAPTIONS,
        max_marks: int = DEFAULT_MAX_MARKS,
    ) -> None:
        self.superseded_s = superseded_s
        self.max_captions = max_captions
        self.max_marks = max_marks
        self._entries: deque[_MarkEntry] = deque()

    def __len__(self) -> int:
        return len(self._entries)

    def items(self) -> list:
        return [e.value for e in self._entries]

    def clear(self) -> bool:
        if not self._entries:
            return False
        self._entries.clear()
        return True

    def prune(self, now: float) -> bool:
        before = len(self._entries)
        self._entries = deque(e for e in self._entries if e.expires_at > now)
        return len(self._entries) != before

    def next_expiry(self) -> float | None:
        finite = [e.expires_at for e in self._entries if math.isfinite(e.expires_at)]
        return min(finite) if finite else None

    def _trim_total(self) -> None:
        while len(self._entries) >= self.max_marks:
            self._entries.popleft()

    def add_stroke(self, value: object, now: float) -> None:
        self.prune(now)
        self._trim_total()
        self._entries.append(_MarkEntry(value, None, math.inf))

    def add_caption(self, value: object, box: MarkBox, now: float) -> None:
        self.prune(now)
        self._entries = deque(
            e for e in self._entries if not (e.box is not None and e.box.intersects(box))
        )
        limit = now + self.superseded_s
        for e in self._entries:
            if e.box is not None and e.expires_at > limit:
                e.expires_at = limit
        while sum(1 for e in self._entries if e.box is not None) >= self.max_captions:
            for idx, e in enumerate(self._entries):
                if e.box is not None:
                    del self._entries[idx]
                    break
            else:
                break
        self._trim_total()
        self._entries.append(_MarkEntry(value, box, math.inf))


# ------------------------------------------------------------------ CursorIdle (from CursorIdle.kt)
class CursorIdle:
    """Continuous gentle idle cursor rocking that eases out/in across pointer glides."""
    PERIOD_MS = 4800.0
    FADE_OUT_MS = 150.0
    REST_MS = 240.0
    FADE_IN_MS = 480.0

    def __init__(self) -> None:
        self.rise_at = 0.0
        self.fall_at = 0.0
        self.resume_at = 0.0

    def reset(self) -> None:
        self.rise_at = 0.0
        self.fall_at = 0.0
        self.resume_at = 0.0

    def move(self, now_ms: float, duration_ms: float) -> None:
        if now_ms >= self.resume_at:
            self.rise_at = self.resume_at
            self.fall_at = now_ms
        self.resume_at = max(self.resume_at, now_ms + duration_ms + self.REST_MS)

    @staticmethod
    def _ease(progress: float) -> float:
        x = max(0.0, min(1.0, progress))
        return x * x * (3.0 - 2.0 * x)

    def angle(self, now_ms: float) -> float:
        if now_ms >= self.resume_at:
            strength = self._ease((now_ms - self.resume_at) / self.FADE_IN_MS)
        else:
            strength = self._ease((now_ms - self.rise_at) / self.FADE_IN_MS) * (
                1.0 - self._ease((now_ms - self.fall_at) / self.FADE_OUT_MS)
            )
        phase = (now_ms % self.PERIOD_MS) * (2.0 * math.pi / self.PERIOD_MS)
        return float(strength * (-3.5 * math.sin(phase) - 0.75 * math.sin(2.0 * phase)))


# ------------------------------------------------------------------ Error categorizer (from SkydiveSignaling.java)
_SIGNAL_FIELDS = (
    "keyboard", "command_extensions", "timing", "reasoning_effort",
    "drawing", "previews", "model", "audio", "video", "transport",
    "computer", "input", "session",
)


def categorize_service_error(code: int, body: str = "") -> str:
    """Return only a safe local category constant; never echo raw response text or secrets."""
    if code in (401, 403):
        return "access"
    if code not in (400, 429):
        return ""
    if not body or not body.strip():
        return "empty" if code == 400 else ""
    low = body.lower()
    if "rate_limit_exceeded" in low or "usage_limit_reached" in low:
        return "usage_limit"
    if code == 429:
        return ""
    if "<html" in low:
        return "html"
    if any(w in low for w in ("platform", "macos", "android")):
        return "platform"
    words = low.replace("_", " ").replace("-", " ")
    if any(
        p in words
        for p in (
            "entitlement", "access denied", "no access", "not have access",
            "n't have access", "n’t have access", "skydive access required",
            "forbidden", "not entitled", "permission denied", "skydive not enabled",
            "skydive is not enabled",
        )
    ):
        return "entitlement"
    if any(w in low for w in ("permission", "access", "unauthorized", "not allowed", "unsupported client", "authorization")):
        return "access"
    if "sdp" in low or "webrtc" in low:
        return "transport"
    for field in _SIGNAL_FIELDS:
        if field in low:
            return field
    if any(w in low for w in ("missing", "required", "validation")):
        return "schema"
    return "json" if low.lstrip().startswith("{") else "other"


# ------------------------------------------------------------------ Skydive command & editor decoder (from commands.mjs)
class InvalidSkydiveCommand(ValueError):
    pass


SHORTCUTS: dict[str, tuple[str, ...]] = {
    "select_all": ("ctrl", "a"),
    "undo": ("ctrl", "z"),
    "redo": ("ctrl", "shift", "z"),
    "copy": ("ctrl", "c"),
    "cut": ("ctrl", "x"),
    "paste": ("ctrl", "v"),
    "paste_plain": ("ctrl", "shift", "v"),
    "save": ("ctrl", "s"),
    "find": ("ctrl", "f"),
    "replace": ("ctrl", "h"),
    "show_desktop": ("win", "d"),
    "task_view": ("win", "tab"),
    "task_manager": ("ctrl", "shift", "esc"),
    "quick_settings": ("win", "a"),
    "notification_center": ("win", "n"),
    "windows_search": ("win", "s"),
    "run_dialog": ("win", "r"),
    "power_user_menu": ("win", "x"),
    "clipboard_history": ("win", "v"),
    "emoji_panel": ("win", "."),
    "screenshot": ("win", "shift", "s"),
    "snap_left": ("win", "left"),
    "snap_right": ("win", "right"),
    "snap_layouts": ("win", "z"),
    "new_virtual_desktop": ("win", "ctrl", "d"),
    "prev_virtual_desktop": ("win", "ctrl", "left"),
    "next_virtual_desktop": ("win", "ctrl", "right"),
    "close_virtual_desktop": ("win", "ctrl", "f4"),
    "new_tab": ("ctrl", "t"),
    "close_tab": ("ctrl", "w"),
    "reopen_tab": ("ctrl", "shift", "t"),
    "new_window": ("ctrl", "n"),
    "incognito": ("ctrl", "shift", "n"),
    "address_bar": ("ctrl", "l"),
    "hard_reload": ("ctrl", "shift", "r"),
    "bookmark": ("ctrl", "d"),
    "history": ("ctrl", "h"),
    "downloads": ("ctrl", "j"),
    "devtools": ("ctrl", "shift", "i"),
    "fullscreen": ("f11",),
    "new_folder": ("ctrl", "shift", "n"),
    "rename": ("f2",),
    "properties": ("alt", "enter"),
    "folder_up": ("alt", "up"),
    "preview_pane": ("alt", "p"),
    "explorer_search": ("ctrl", "e"),
    "menu_bar": ("f10",),
    "context_menu": ("shift", "f10"),
    "delete_word_left": ("ctrl", "backspace"),
    "delete_word_right": ("ctrl", "delete"),
    "permanent_delete": ("shift", "delete"),
    "magnifier_in": ("win", "="),
    "magnifier_out": ("win", "-"),
    "magnifier_exit": ("win", "esc"),
    "narrator": ("win", "ctrl", "enter"),
    "voice_typing": ("win", "h"),
    "color_filters": ("win", "ctrl", "c"),
    "lock_pc": ("win", "l"),
    "close_window": ("alt", "f4"),
}


def _norm_mod(key: str | None) -> str | None:
    if not isinstance(key, str):
        return None
    name = re.sub(r"^(?:left|right)_?|_?(?:left|right)$", "", key.lower())
    if name == "shift":
        return "shift"
    if name in ("alt", "option"):
        return "option"
    if name in ("ctrl", "control"):
        return "ctrl"
    if name in ("cmd", "command", "meta", "super"):
        return "cmd"
    return None


def map_editor_chord(raw: str, held: tuple[str, ...] = ()) -> tuple[str, ...] | None:
    """Port of commands.mjs chord() targeting Windows key conventions."""
    parts = raw.lower().split("+")
    key = parts.pop()
    mods_list = list(held)
    for p in parts:
        m = _norm_mod(p)
        if m is None:
            return None
        mods_list.append(m)
    mods = set(mods_list)
    if len(mods) != len(held) + len(parts):
        return None
    has_shift = "shift" in mods
    mods.discard("shift")
    if len(mods) > 1:
        return None
    mod = next(iter(mods), None)
    if mod in ("ctrl", "cmd"):
        if key == "z":
            return ("ctrl", "shift", "z") if has_shift else ("ctrl", "z")
        if not has_shift and key in ("a", "c", "x", "v"):
            return ("ctrl", key)
        if not has_shift and key == "y":
            return ("ctrl", "shift", "z")
    if mod is None and not has_shift:
        if key in ("backspace", "delete"):
            return ("backspace",)
        if re.fullmatch(r"forward_?delete", key):
            return ("delete",)
    direction = re.sub(r"^arrow_?|_?arrow$", "", key)
    arrow = direction if direction in ("left", "right", "up", "down") else None
    if arrow and mod == "cmd":
        edge = "home" if arrow in ("left", "up") else "end"
        out: list[str] = []
        if arrow in ("up", "down"):
            out.append("ctrl")
        if has_shift:
            out.append("shift")
        out.append(edge)
        return tuple(out)
    if mod == "option" and arrow not in ("left", "right"):
        return None
    motion = arrow or (key if key in ("home", "end") else None)
    if not motion or mod == "cmd":
        return None
    out = []
    if mod:
        out.append("ctrl")
    if has_shift:
        out.append("shift")
    out.append(motion)
    return tuple(out)


def validate_ink(command: dict, frame_w: int, frame_h: int) -> dict:
    if command.get("type") == "computer.annotations.clear":
        return {"clear": True}
    tool = command.get("tool")
    points = command.get("points")
    text = command.get("text")
    color = command.get("color")
    gesture = command.get("gesture")
    size = command.get("size")
    writing = tool == "text1"
    if (
        (not writing and not (isinstance(tool, str) and _INK_TOOL_RE.match(tool)))
        or (gesture is not None and gesture != "stroke")
        or not isinstance(points, list)
        or not (1 <= len(points) <= MAX_INK_POINTS)
        or (size is not None and (not isinstance(size, (int, float)) or isinstance(size, bool) or not math.isfinite(size) or size <= 0))
    ):
        raise InvalidSkydiveCommand("Unsupported ink")
    if writing and (not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT_CHARS or len(points) != 1):
        raise InvalidSkydiveCommand("Invalid ink text")
    xy: list[int] = []
    for val in points:
        m = isinstance(val, str) and _INK_PT_RE.match(val)
        if not m:
            raise InvalidSkydiveCommand("Invalid ink point")
        px, py = int(m.group(1)), int(m.group(2))
        if not (0 <= px < frame_w and 0 <= py < frame_h):
            raise InvalidSkydiveCommand("Invalid ink point")
        xy.extend((px, py))
    resolved = ink_color(color, default="white" if writing else "blue")
    out: dict = {"xy": xy, "color": resolved, "size": float(size if size is not None else (24 if writing else 4))}
    if writing:
        out["text"] = text
    return out


class EditorGuard:
    """Prevents redundant double-deletion after Ctrl+A -> BackSpace/Delete (android.mjs pattern)."""
    def __init__(self) -> None:
        self.state: str = ""  # "" | "selected" | "deleted"

    def reset(self) -> None:
        self.state = ""

    def filter_keys(self, keys: tuple[str, ...]) -> tuple[str, ...] | None:
        kset = tuple(k.lower() for k in keys)
        if self.state == "deleted" and kset in (("backspace",), ("delete",)):
            return None  # safe noop: selection already consumed!
        return kset

    def record_keys(self, keys: tuple[str, ...]) -> None:
        kset = tuple(k.lower() for k in keys)
        if kset == ("ctrl", "a"):
            self.state = "selected"
        elif kset in (("backspace",), ("delete",)) and self.state == "selected":
            self.state = "deleted"
        elif kset in (("ctrl", "c"), ("ctrl", "x"), ("ctrl", "v"), ("ctrl", "z"), ("ctrl", "shift", "z"), ("ctrl", "y")):
            self.state = ""
        else:
            self.state = ""


class CommandTracker:
    """Tracks command IDs, batch sequence, wheel dedup, hold watchdog & safety pause."""
    def __init__(self, clock=time.monotonic) -> None:
        self._clock = clock
        self.completed: set[str] = set()
        self.wheel_stamps: set[int] = set()
        self.last_batch: int | None = None
        self.paused_check: str | None = None
        self.held_modifiers: list[str] = []
        self.hold_started_at: float | None = None
        self.editor = EditorGuard()
        self.revision = 0

    def interrupt(self) -> None:
        self.revision += 1
        self.held_modifiers.clear()
        self.hold_started_at = None
        self.editor.reset()

    def check_hold_expired(self) -> bool:
        if self.hold_started_at is not None and (self._clock() - self.hold_started_at) * 1000.0 >= TIMING["skydiveHoldMs"]:
            self.interrupt()
            return True
        return False

    def safety_event(self, event: dict) -> bool:
        etype = event.get("type")
        cid = event.get("check_id")
        if etype == "computer.safety.started":
            if self.paused_check or not isinstance(cid, str) or not cid:
                raise InvalidSkydiveCommand("Overlapping safety checks")
            self.paused_check = cid
            self.interrupt()
            return True
        if etype == "computer.safety.finished":
            if not self.paused_check or cid != self.paused_check or event.get("outcome") != "allowed":
                self.paused_check = None
                self.interrupt()
                raise InvalidSkydiveCommand("Safety check did not allow execution")
            self.paused_check = None
            return True
        return False

    def accept_id(self, command_id: str) -> None:
        if not isinstance(command_id, str) or not (1 <= len(command_id) <= 256):
            raise InvalidSkydiveCommand("Invalid command_id")
        if command_id in self.completed:
            raise InvalidSkydiveCommand("Command already ended")
        if len(self.completed) >= MAX_COMPLETED_IDS:
            raise InvalidSkydiveCommand("Command session limit reached")
        self.completed.add(command_id)

    def accept_scroll_stamp(self, stamp: int) -> bool:
        if stamp in self.wheel_stamps:
            return False
        self.wheel_stamps.add(stamp)
        return True


def _axis_val(val, origin: int | None) -> int:
    if not isinstance(val, dict):
        raise InvalidSkydiveCommand("Invalid move axis")
    has_abs = "absolute" in val and val["absolute"] is not None
    has_rel = "relative" in val and val["relative"] is not None
    if has_abs and not has_rel and type(val["absolute"]) is int and val["absolute"] >= 0:
        return val["absolute"]
    if has_rel and not has_abs and type(val["relative"]) is int and origin is not None:
        pos = origin + val["relative"]
        if pos >= 0:
            return pos
    raise InvalidSkydiveCommand("Invalid or unanchored move axis")


def translate_skydive_command(
    command: dict,
    *,
    cursor: tuple[int, int] | None = None,
    frame_w: int = 1920,
    frame_h: int = 1080,
    held: tuple[str, ...] = (),
) -> dict:
    """Decode one Desktop Skydive computer.* command into a validated SkyDost action dict."""
    if not isinstance(command, dict):
        raise InvalidSkydiveCommand("Command must be an object")
    ctype = command.get("type")
    if ctype in ("computer.stop", "computer.hangup"):
        return {"action": "stop" if ctype == "computer.stop" else "hangup", "terminal": True}
    if ctype == "computer.sleep":
        ms = command.get("ms")
        if type(ms) is not int or not (0 <= ms < TIMING["skydiveHoldMs"]):
            raise InvalidSkydiveCommand("Invalid sleep duration")
        return {"action": "sleep", "ms": ms}
    if ctype == "computer.move":
        x = _axis_val(command.get("x"), cursor[0] if cursor else None)
        y = _axis_val(command.get("y"), cursor[1] if cursor else None)
        if not (0 <= x < frame_w and 0 <= y < frame_h):
            raise InvalidSkydiveCommand("Move outside frame")
        return {"action": "move", "x": x, "y": y}
    if ctype in ("computer.click", "computer.double_click"):
        if "x" in command or "y" in command:
            raise InvalidSkydiveCommand("Click coordinates must come from prior move")
        btn = command.get("button", "left")
        if btn not in ("left", "right"):
            raise InvalidSkydiveCommand("Unsupported button")
        return {"action": "click", "button": "double" if ctype == "computer.double_click" else btn}
    if ctype == "computer.scroll":
        dx, dy = command.get("dx"), command.get("dy")
        if type(dx) is not int or type(dy) is not int:
            raise InvalidSkydiveCommand("Invalid scroll deltas")
        if dx == 0 and dy == 0:
            return {"action": "noop"}
        scale = max(1.0, abs(dx) / max(1, frame_w - 1), abs(dy) / max(1, frame_h - 1))
        return {"action": "scroll", "dx": round(dx / scale), "dy": round(dy / scale)}
    if ctype == "computer.hotkey":
        name = command.get("name")
        if name not in SHORTCUTS:
            raise InvalidSkydiveCommand("Unsupported hotkey")
        return {"action": "key", "keys": list(SHORTCUTS[name])}
    if ctype == "computer.press":
        key, char = command.get("key"), command.get("character")
        if (key is None) == (char is None) or command.get("button") is not None:
            raise InvalidSkydiveCommand("Ambiguous key command")
        raw = key if key is not None else char
        if not isinstance(raw, str) or not _KEY_OK_RE.match(raw):
            raise InvalidSkydiveCommand("Invalid key token")
        mapped = map_editor_chord(raw, held)
        if mapped is not None:
            return {"action": "key", "keys": list(mapped)}
        if "+" in raw:
            raise InvalidSkydiveCommand("Unsupported keyboard chord")
        return {"action": "key", "keys": [raw.lower()]}
    if ctype == "computer.text":
        text = command.get("text")
        if not isinstance(text, str) or not text or len(text) > MAX_TEXT_CHARS:
            raise InvalidSkydiveCommand("Invalid text payload")
        return {"action": "type", "text": text}
    if ctype == "computer.hold":
        m = _norm_mod(command.get("key"))
        if m is None or command.get("character") is not None or command.get("button") is not None:
            raise InvalidSkydiveCommand("Invalid modifier hold")
        return {"action": "hold", "modifier": m}
    if ctype == "computer.release":
        key = command.get("key")
        if key is None:
            return {"action": "release_all"}
        m = _norm_mod(key)
        if m is None:
            raise InvalidSkydiveCommand("Invalid modifier release")
        return {"action": "release", "modifier": m}
    if ctype == "computer.drag":
        if command.get("button", "left") != "left":
            raise InvalidSkydiveCommand("Only left drag supported")
        return {"action": "drag"}
    if ctype in ("computer.ink", "computer.annotations.clear"):
        return {"action": "ink", **validate_ink(command, frame_w, frame_h)}
    if ctype == "computer.label":
        text = command.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT_CHARS:
            raise InvalidSkydiveCommand("Invalid label text")
        return {"action": "label", "text": text.strip()}
    raise InvalidSkydiveCommand(f"Unsupported Skydive command: {ctype!r}")
