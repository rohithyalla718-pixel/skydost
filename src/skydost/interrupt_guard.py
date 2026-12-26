"""Freefall-style Esc x2 KillSwitch + listen-only Win32 user takeover hook.

Never blocks or modifies user input (always calls CallNextHookEx).
Ignores SkyDost's own injected SendInput events tagged with EVENT_TAG = 0x534B5944.
"""
from __future__ import annotations

import ctypes
import sys
import threading
import time
from typing import Callable

EVENT_TAG = 0x534B5944  # 'SKYD' (matches platform_win.py _send)


class KillSwitch:
    """Esc pressed twice within window_s (default 1.0s) triggers emergency stop."""

    def __init__(self, window_s: float = 1.0) -> None:
        self.window_s = window_s
        self._last_esc: float | None = None
        self._stopped = threading.Event()
        self.reason: str | None = None

    def on_escape(self, t: float | None = None) -> bool:
        now = time.monotonic() if t is None else t
        if self._last_esc is not None and 0.0 <= now - self._last_esc <= self.window_s:
            self.trigger("Esc pressed twice")
            self._last_esc = None
            return True
        self._last_esc = now
        return False

    def trigger(self, reason: str) -> None:
        if not self._stopped.is_set():
            self.reason = reason
            self._stopped.set()

    def reset(self) -> None:
        self._last_esc = None
        self.reason = None
        self._stopped.clear()

    @property
    def stopped(self) -> bool:
        return self._stopped.is_set()


class UserInputMonitor:
    """Tracks real user keyboard/mouse activity while SkyDost acts; ignores tagged events."""

    def __init__(
        self,
        *,
        on_takeover: Callable[[str], None] | None = None,
        on_kill: Callable[[str], None] | None = None,
        enabled: bool = True,
    ) -> None:
        self.on_takeover = on_takeover
        self.on_kill = on_kill
        self.enabled = enabled
        self.kill = KillSwitch()
        self.armed = False
        self.error: str = ""
        self._thread: threading.Thread | None = None
        self._hook_tid: int | None = None
        self._ready = threading.Event()

    def handle(self, kind: str, vk: int | None, tagged: bool, t: float | None = None) -> str:
        """Pure event router (testable on any OS). Returns '' | 'ignored' | 'kill' | 'takeover'."""
        if tagged:
            return "ignored"
        if kind == "key_down" and vk == 0x1B:  # VK_ESCAPE
            if self.kill.on_escape(t):
                if self.on_kill:
                    self.on_kill(self.kill.reason or "Esc pressed twice")
                return "kill"
            return ""
        if self.enabled and self.armed and kind in ("key_down", "mouse_down", "scroll"):
            if self.on_takeover:
                self.on_takeover(f"user {kind}")
            return "takeover"
        return ""

    def start(self) -> bool:
        if not sys.platform.startswith("win") or self._thread is not None:
            return False
        self._ready.clear()
        self._thread = threading.Thread(target=self._run_win32, daemon=True, name="SkyDost-input-tap")
        self._thread.start()
        self._ready.wait(timeout=1.0)
        return not self.error

    def stop(self) -> None:
        tid = self._hook_tid
        if not tid or not sys.platform.startswith("win"):
            return
        try:
            ctypes.windll.user32.PostThreadMessageW(int(tid), 0x0012, 0, 0)  # WM_QUIT
        except Exception:
            pass
        if self._thread is not None:
            self._thread.join(timeout=1.0)
        self._thread = None

    def _run_win32(self) -> None:
        try:
            from ctypes import wintypes
            WH_KEYBOARD_LL, WH_MOUSE_LL = 13, 14
            WM_KEYDOWN, WM_SYSKEYDOWN = 0x0100, 0x0104
            MOUSE_MAP = {
                0x0201: "mouse_down", 0x0204: "mouse_down", 0x0207: "mouse_down",
                0x020B: "mouse_down", 0x020A: "scroll", 0x020E: "scroll",
            }
            ULONG_PTR = ctypes.c_size_t

            class KBD(ctypes.Structure):
                _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD),
                            ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                            ("dwExtraInfo", ULONG_PTR)]

            class MSL(ctypes.Structure):
                _fields_ = [("pt", wintypes.POINT), ("mouseData", wintypes.DWORD),
                            ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                            ("dwExtraInfo", ULONG_PTR)]

            HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
            u32 = ctypes.WinDLL("user32", use_last_error=True)
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            msg = wintypes.MSG()
            u32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)

            def kb(n_code, wparam, lparam):
                if n_code >= 0 and int(wparam) in (WM_KEYDOWN, WM_SYSKEYDOWN):
                    try:
                        info = KBD.from_address(int(lparam))
                        self.handle("key_down", int(info.vkCode), int(info.dwExtraInfo) == EVENT_TAG)
                    except Exception:
                        pass
                return u32.CallNextHookEx(None, n_code, wparam, lparam)

            def ms(n_code, wparam, lparam):
                if n_code >= 0 and int(wparam) in MOUSE_MAP:
                    try:
                        info = MSL.from_address(int(lparam))
                        self.handle(MOUSE_MAP[int(wparam)], None, int(info.dwExtraInfo) == EVENT_TAG)
                    except Exception:
                        pass
                return u32.CallNextHookEx(None, n_code, wparam, lparam)

            kb_cb, ms_cb = HOOKPROC(kb), HOOKPROC(ms)
            hmod = k32.GetModuleHandleW(None)
            hk = u32.SetWindowsHookExW(WH_KEYBOARD_LL, kb_cb, hmod, 0)
            if not hk:
                self.error = "keyboard hook failed"
                self._ready.set()
                return
            hm = u32.SetWindowsHookExW(WH_MOUSE_LL, ms_cb, hmod, 0)
            if not hm:
                u32.UnhookWindowsHookEx(hk)
                self.error = "mouse hook failed"
                self._ready.set()
                return
            self._hook_tid = int(k32.GetCurrentThreadId())
            self._ready.set()
            try:
                while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                    pass
            finally:
                u32.UnhookWindowsHookEx(hk)
                u32.UnhookWindowsHookEx(hm)
                self._hook_tid = None
        except Exception as exc:
            self.error = str(exc)
            self._ready.set()
