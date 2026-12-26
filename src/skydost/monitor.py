"""Live laptop monitor: continuously track what is in front of the user.

Lightweight background thread (poll ~0.7s, elements only when the window/
tab changed or every ~3s), pauses while a command executes, local only.
Password fields are never read (platform layer masks them); screenshots /
vision are never taken by the monitor - only on demand by a command when
UIA is insufficient.  Settings toggle: prefs rc4_monitor = False pauses it.
"""
from __future__ import annotations

import threading
import time


class LiveMonitor:
    def __init__(self, platform, prefs=None, on_change=None, interval=0.7):
        self.p = platform
        self.prefs = prefs
        self.on_change = on_change
        self.interval = interval
        self._lock = threading.Lock()
        self._state = None          # ScreenState
        self._ts = 0.0
        self._sig = ""
        self._stop = threading.Event()
        self._paused = threading.Event()   # set while a command runs
        self._thread = None
        self.changes = 0

    # ------------------------------------------------------------- control
    def enabled(self) -> bool:
        try:
            return bool(self.prefs.get("rc4_monitor", True)) if self.prefs else True
        except Exception:
            return True

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True,
                                        name="skydost-monitor")
        self._thread.start()

    def stop(self):
        self._stop.set()

    def pause(self):
        self._paused.set()

    def resume(self):
        self._paused.clear()

    # --------------------------------------------------------------- state
    def _signature(self, st) -> str:
        return "|".join([st.app or "", st.window_title or "", st.tab_url or "",
                         st.chrome_profile or ""])

    def snapshot(self):
        """(ScreenState|None, age_seconds) from cache, no OS call."""
        with self._lock:
            return self._state, (time.monotonic() - self._ts if self._ts else 999.0)

    def refresh(self, elements=True):
        """Immediate fresh read (used before every action: never stale)."""
        try:
            st = self.p.screen_state(elements)
        except Exception:
            return None
        self._store(st)
        return st

    def _store(self, st):
        sig = self._signature(st)
        with self._lock:
            changed = sig != self._sig
            self._state, self._ts, self._sig = st, time.monotonic(), sig
            if changed:
                self.changes += 1
        if changed and self.on_change:
            try:
                self.on_change(st)
            except Exception:
                pass
        return changed

    def _loop(self):
        import sys
        if sys.platform=="win32":
            import ctypes
            ctypes.windll.ole32.CoInitializeEx(None,0)
            try:ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
            except Exception:pass
        last_elements = 0.0
        while not self._stop.wait(self.interval):
            if self._paused.is_set() or not self.enabled():
                continue
            try:
                st = self.p.screen_state(False)          # cheap: title/app/tab
                sig = self._signature(st)
                now = time.monotonic()
                if sig != self._sig or now - last_elements > 3.0:
                    st = self.p.screen_state(True)       # elements on change
                    last_elements = now
                else:
                    with self._lock:
                        if self._state is not None:
                            st.elements = self._state.elements
                            st.source = self._state.source
                self._store(st)
            except Exception:
                continue

    def context_line(self) -> str:
        st, age = self.snapshot()
        if st is None:
            return "Live: waiting for the active window"
        from .screen import surface_label
        prof = f" ({st.chrome_profile_name})" if st.chrome_profile_name \
            and "Chrome" in surface_label(st) else ""
        if not st.app:return "Live: foreground unavailable"
        return f"Live: {surface_label(st)}{prof}"
