"""Real Windows implementation.  Every call here is short and bounded; the
Runner additionally wraps each one in a hard timeout."""
from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from ctypes import wintypes

from .catalog import APPS
from .platform_base import Platform, PlatformError

CREATE_NO_WINDOW = 0x08000000
DETACHED = 0x00000008 | 0x00000200      # DETACHED_PROCESS | NEW_PROCESS_GROUP
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
INPUT_KEYBOARD = 1
VK = {"volume_up": 0xAF, "volume_down": 0xAE, "mute": 0xAD, "play_pause": 0xB3,
      "ctrl": 0x11, "alt": 0x12, "l": 0x4C, "enter": 0x0D, "delete": 0x2E,
      "a": 0x41}


class WindowsPlatform(Platform):
    def __init__(self) -> None:
        if not sys.platform.startswith("win"):
            raise PlatformError("WindowsPlatform only runs on Windows")
        self.user32 = ctypes.windll.user32
        self.kernel32 = ctypes.windll.kernel32
        self.user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self._chrome_cache: str | None = None
        self._cdp_port = self._load_cdp_port()
        self._installed_cache: dict | None = None
        u = self.user32
        u.GetForegroundWindow.restype = wintypes.HWND
        for fn in (u.IsWindowVisible, u.IsIconic, u.GetWindowTextLengthW,
                   u.SetForegroundWindow):
            fn.argtypes = [wintypes.HWND]
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.SendInput.argtypes = [wintypes.UINT, ctypes.c_void_p, ctypes.c_int]

    # ---------------------------------------------------------- processes
    def find_app(self, key: str) -> str | None:
        if key == "chrome":
            return self.chrome_path()
        if key == "settings":
            cand = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                                "System32", "SystemSettings.exe")
            return cand if os.path.exists(cand) else "ms-settings:"
        names = APPS[key][0]
        for n in names:
            p = shutil.which(n)
            if p:
                return p
        if key == "calculator":
            return "calc.exe"
        for env in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData"):
            base = os.environ.get(env)
            if not base:
                continue
            for root, _dirs, files in os.walk(base):
                depth = root[len(base):].count(os.sep)
                if depth > 3:
                    _dirs[:] = []
                    continue
                for n in names:
                    if n in files:
                        return os.path.join(root, n)
        return None

    def launch(self, path: str, args: list[str] | None = None) -> None:
        if path.startswith("ms-settings"):
            os.startfile(path)  # noqa: S606 - Windows shell protocol
            return
        try:
            subprocess.Popen([path, *(args or [])], close_fds=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, creationflags=DETACHED)
        except OSError as exc:
            raise PlatformError(f"could not start {os.path.basename(path)}: {exc}")

    def process_running(self, image: str) -> bool:
        try:
            out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {image}", "/NH", "/FO", "CSV"],
                                 capture_output=True, text=True, timeout=4,
                                 creationflags=CREATE_NO_WINDOW).stdout
        except (subprocess.TimeoutExpired, OSError):
            return False
        return image.lower() in out.lower()

    def close_app(self, image: str) -> bool:
        r = subprocess.run(["taskkill", "/IM", image], capture_output=True, text=True,
                           timeout=6, creationflags=CREATE_NO_WINDOW)
        return r.returncode == 0

    # ------------------------------------------------------------- chrome
    def _cdp_state_file(self) -> str:
        base = os.environ.get("LocalAppData", "")
        return os.path.join(base, "SkyDost", "cdp-port.txt") if base else ""

    def _load_cdp_port(self) -> int:
        from .cdp import pick_free_port
        try:
            with open(self._cdp_state_file(), encoding="utf-8") as fh:
                return pick_free_port(int(fh.read().strip() or 9222))
        except Exception:
            return pick_free_port(9222)

    def _save_cdp_port(self) -> None:
        try:
            path = self._cdp_state_file()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(str(self._cdp_port))
        except Exception:
            pass

    def _cdp(self):
        from .cdp import CDP
        return CDP(self._cdp_port)

    def cdp_available(self) -> bool:
        return self._cdp().alive()

    def chrome_path(self) -> str | None:
        if self._chrome_cache and os.path.exists(self._chrome_cache):
            return self._chrome_cache
        cands = []
        for env in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData"):
            b = os.environ.get(env)
            if b:
                cands.append(os.path.join(b, "Google", "Chrome", "Application", "chrome.exe"))
        try:
            import winreg
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe") as k:
                        cands.append(winreg.QueryValue(k, None))
                except OSError:
                    pass
        except ImportError:
            pass
        w = shutil.which("chrome")
        if w:
            cands.append(w)
        for c in cands:
            if c and os.path.exists(c):
                self._chrome_cache = c
                return c
        return None

    def chrome_running(self) -> bool:
        # A visible Chrome WINDOW, not just a background chrome.exe process.
        return bool(self._chrome_windows())

    def _chrome_windows(self) -> list[int]:
        found: list[int] = []
        buf_cls = ctypes.create_unicode_buffer(256)

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb(hwnd, _lp):
            if self.user32.IsWindowVisible(hwnd):
                self.user32.GetClassNameW(hwnd, buf_cls, 256)
                if buf_cls.value == "Chrome_WidgetWin_1" and \
                        "google chrome" in self._title(hwnd).lower():
                    found.append(hwnd)        # class is shared with Edge/VS Code/Discord
            return True

        self.user32.EnumWindows(cb, 0)
        return found                      # EnumWindows order = top-most first

    def _fg(self) -> int:
        return self.user32.GetForegroundWindow() or 0

    def focus_app(self, image: str) -> bool:
        if image.lower() == "chrome.exe":
            return self.focus_chrome()
        found = []
        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb(hwnd, _lp):
            if self.user32.IsWindowVisible(hwnd) and \
                    self._proc_image(hwnd) == image.lower() and self._title(hwnd):
                found.append(hwnd)
            return True
        self.user32.EnumWindows(cb, 0)
        if not found:
            return False
        hwnd = found[0]
        if self.user32.IsIconic(hwnd):
            self.user32.ShowWindow(hwnd, 9)
        self.user32.keybd_event(VK["alt"], 0, 0, 0)
        self.user32.keybd_event(VK["alt"], 0, KEYEVENTF_KEYUP, 0)
        self.user32.SetForegroundWindow(hwnd)
        for _ in range(20):
            if self._fg() == hwnd:
                return True
            time.sleep(0.05)
        return False

    def _target_hwnd(self) -> int:
        """Foreground window, but never the SkyDost panel itself: if the
        panel is in front, target the top Chrome window behind it."""
        fg = self._fg()
        if fg and "skydost" in self._title(fg).lower():
            wins = self._chrome_windows()
            if wins:
                return wins[0]
        return fg

    def _title(self, hwnd) -> str:
        n = self.user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        self.user32.GetWindowTextW(hwnd, buf, n + 1)
        return buf.value

    def chrome_title(self) -> str:
        fg = self._fg()
        wins = self._chrome_windows()
        if fg in wins:
            return self._title(fg)
        return self._title(wins[0]) if wins else ""

    def focus_chrome(self) -> bool:
        wins = self._chrome_windows()
        if not wins:
            return False
        hwnd = wins[0]
        if self.user32.IsIconic(hwnd):
            self.user32.ShowWindow(hwnd, 9)           # SW_RESTORE
        # Windows only lets the foreground process steal focus; tapping Alt
        # first is the standard, harmless way to be allowed to.
        self.user32.keybd_event(VK["alt"], 0, 0, 0)
        self.user32.keybd_event(VK["alt"], 0, KEYEVENTF_KEYUP, 0)
        self.user32.SetForegroundWindow(hwnd)
        for _ in range(20):
            if self._fg() == hwnd:
                return True
            time.sleep(0.05)
        return False

    # ------------------------------------------------------------ keyboard
    class _KI(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                    ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]

    class _MI(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG),
                    ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD),
                    ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]

    def _send(self, vk: int = 0, char: str | None = None, up: bool = False) -> None:
        KI, MI = WindowsPlatform._KI, WindowsPlatform._MI

        class U(ctypes.Union):
            _fields_ = [("ki", KI), ("mi", MI)]

        class INPUT(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("u", U)]

        flags = KEYEVENTF_KEYUP if up else 0
        scan = 0
        if char is not None:
            vk, scan, flags = 0, ord(char), flags | KEYEVENTF_UNICODE
        inp = INPUT(INPUT_KEYBOARD, U(ki=KI(vk, scan, flags, 0, None)))
        self.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))

    def _tap(self, vk: int) -> None:
        self._send(vk); self._send(vk, up=True)

    def navigate_current_tab(self, url: str) -> bool:
        """Ctrl+L, type URL, remove inline autocomplete, Enter - in the tab
        that is already open.  Refuses to type unless Chrome is foreground."""
        if self._cdp().navigate(url, self.chrome_title()):
            return True
        fg = self._fg()
        if fg not in self._chrome_windows():
            return False
        self._send(VK["ctrl"]); self._tap(VK["l"]); self._send(VK["ctrl"], up=True)
        time.sleep(0.12)
        if self._fg() != fg:
            return False
        for ch in url:
            self._send(char=ch); self._send(char=ch, up=True)
        time.sleep(0.1)
        self._tap(VK["delete"])        # drop Chrome's inline autocompletion
        self._tap(VK["enter"])
        return True

    # --------------------------------------------------------------- audio
    def volume_keys(self, key: str, presses: int) -> None:
        for _ in range(max(0, presses)):
            self.user32.keybd_event(VK[key], 0, 0, 0)
            self.user32.keybd_event(VK[key], 0, KEYEVENTF_KEYUP, 0)
            time.sleep(0.01)

    def media_play_pause(self) -> None:
        self.volume_keys("play_pause", 1)

    def _com(self):
        import comtypes
        comtypes.CoInitialize()
        return comtypes

    def master_volume(self) -> int | None:
        try:
            comtypes = self._com()
        except Exception:
            return None
        try:
            from ctypes import POINTER, cast
            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
            dev = AudioUtilities.GetSpeakers()
            ep = getattr(dev, "EndpointVolume", None)
            if ep is None:
                iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
                ep = cast(iface, POINTER(IAudioEndpointVolume))
            return round(ep.GetMasterVolumeLevelScalar() * 100)
        except Exception:
            return None
        finally:
            try:
                comtypes.CoUninitialize()
            except Exception:
                pass

    def chrome_audio_active(self) -> bool | None:
        try:
            comtypes = self._com()
            from pycaw.pycaw import AudioUtilities, IAudioMeterInformation
        except Exception:
            return None
        try:
            for s in AudioUtilities.GetAllSessions():
                proc = getattr(s, "Process", None)
                if proc is None or proc.name().lower() != "chrome.exe":
                    continue
                meter = s._ctl.QueryInterface(IAudioMeterInformation)
                if meter.GetPeakValue() > 0.001:
                    return True
            return False
        except Exception:
            return None
        finally:
            try:
                comtypes.CoUninitialize()
            except Exception:
                pass

    # ------------------------------------------------- RC3 screen / Jarvis
    def _proc_image(self, hwnd) -> str:
        try:
            pid = wintypes.DWORD()
            self.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            h = self.kernel32.OpenProcess(0x1000, False, pid.value)
            if not h:
                return ""
            buf = ctypes.create_unicode_buffer(512)
            size = wintypes.DWORD(512)
            ok = self.kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
            self.kernel32.CloseHandle(h)
            return os.path.basename(buf.value).lower() if ok else ""
        except Exception:
            return ""

    def _chrome_user_data(self) -> str:
        base = os.environ.get("LocalAppData", "")
        return os.path.join(base, "Google", "Chrome", "User Data") if base else ""

    def chrome_profiles(self):
        from .screen import parse_local_state
        try:
            import json
            path = os.path.join(self._chrome_user_data(), "Local State")
            with open(path, encoding="utf-8") as fh:
                return parse_local_state(json.load(fh))
        except Exception:
            return []

    def _uia_root(self):
        """UI Automation root for the foreground window, or None.
        Uses the `uiautomation` package when installed; never raises."""
        try:
            import uiautomation as auto
            hwnd = self._target_hwnd()
            if not hwnd:
                return None, None
            return auto, auto.ControlFromHandle(hwnd)
        except Exception:
            return None, None

    def _uia_elements(self, limit: int = 220):
        from .screen import Element
        auto, root = self._uia_root()
        if root is None:
            return [], "title"
        out, stack, seen = [], [root], 0
        try:
            while stack and seen < 900 and len(out) < limit:
                ctl = stack.pop()
                seen += 1
                try:
                    name = (ctl.Name or "").strip()
                    role = str(getattr(ctl, "ControlTypeName", "") or "").replace("Control", "")
                    rect = ()
                    try:
                        r = ctl.BoundingRectangle
                        rect = (int(r.left), int(r.top), int(r.right), int(r.bottom))
                    except Exception:
                        pass
                    is_pw = bool(getattr(ctl, "IsPassword", False))
                    value = ""
                    if role in ("Edit", "Document") and not is_pw:
                        try:
                            value = str(ctl.GetValuePattern().Value or "")[:200]
                        except Exception:
                            value = ""
                    if name or value:
                        out.append(Element(name=name[:160], role=role, value=value,
                                           rect=rect, is_password=is_pw))
                    kids = ctl.GetChildren()
                    stack.extend(reversed(kids[:60]))
                except Exception:
                    continue
        except Exception:
            return out, "uia" if out else "title"
        return out, "uia" if out else "title"

    def _tab_url_from_uia(self, elements) -> str:
        for e in elements:
            v = (e.value or "").strip()
            if v.startswith(("http://", "https://")) or (
                    "." in v and " " not in v and "/" in v and e.role == "Edit"):
                return v if "://" in v else "https://" + v
        return ""

    def _cdp_elements(self, title_hint=""):
        """Live DOM elements via CDP (page only, no window controls)."""
        from .screen import Element
        snap = self._cdp().snapshot(title_hint)
        if not snap:
            return None
        els = []
        for e in snap.get("elements", []):
            els.append(Element(
                name=str(e.get("label") or "")[:160],
                role=str(e.get("role") or ""), value=str(e.get("value") or ""),
                rect=tuple(e.get("rect") or ()), is_password=bool(e.get("is_password")),
                source="cdp",
                meta={"id": e.get("id", ""), "href": e.get("href", ""),
                      "placeholder": e.get("placeholder", ""),
                      "aria": e.get("aria", ""), "tag": e.get("tag", ""),
                      "type": e.get("type", "")}))
        return snap, els

    def dom_click(self, element) -> bool:
        eid = str(getattr(element, "meta", {}).get("id") or "")
        if eid and self._cdp().click(eid, self.chrome_title()):
            return True
        rect = getattr(element, "rect", ()) or ()
        if eid and len(rect) == 4:
            # viewport coords from DOM rect (window offset unknown: DOM
            # click above is primary; xy is a bounded fallback)
            return self._cdp().click_xy((rect[0] + rect[2]) // 2,
                                         (rect[1] + rect[3]) // 2,
                                         self.chrome_title())
        return False

    def dom_type(self, element, text: str) -> bool:
        eid = str(getattr(element, "meta", {}).get("id") or "")
        return bool(eid and self._cdp().type_into(eid, text, self.chrome_title()))

    def screen_state(self, with_elements: bool = False):
        from .screen import ScreenState, is_profile_picker, page_elements
        fg = self._target_hwnd()
        title = self._title(fg) if fg else ""
        app = self._proc_image(fg) if fg else ""
        elements, source = ([], "title")
        cdp_snap = None
        is_chrome = app == "chrome.exe" or fg in self._chrome_windows()
        if is_chrome:
            got = self._cdp_elements(title)
            if got:
                cdp_snap, elements = got
                source = "cdp"
                if not with_elements:
                    elements = []
        if with_elements and not elements:
            elements, source = self._uia_elements()
            elements = page_elements(elements)   # never window controls
        st = ScreenState(app=app, window_title=title, tab_title=title,
                         elements=elements, source=source)
        if app == "chrome.exe" or fg in self._chrome_windows():
            st.app = "chrome.exe"
            if cdp_snap:
                st.tab_url = str(cdp_snap.get("url") or "")
                if cdp_snap.get("title"):
                    st.tab_title = str(cdp_snap["title"]) + " - Google Chrome"
            else:
                st.tab_url = self._tab_url_from_uia(elements)
            # profile name: UIA exposes the profile button ("Profile Alex...")
            for e in elements:
                low = e.label().lower()
                if low.startswith("profile") or "profile:" in low:
                    st.chrome_profile_name = e.label().split(":", 1)[-1].strip()
                    break
            if not st.chrome_profile_name:
                profs = self.chrome_profiles()
                if len(profs) == 1:
                    st.chrome_profile, st.chrome_profile_name = profs[0].directory, profs[0].name
        st.picker_visible = is_profile_picker(st)
        return st

    def launch_chrome(self, profile_dir: str, url: str = "", restore: bool = False) -> bool:
        path = self.chrome_path()
        if not path:
            return False
        args = []
        if profile_dir:
            args.append(f"--profile-directory={profile_dir}")
        if restore:
            args.append("--restore-last-session")
        args += ["--no-first-run", "--force-renderer-accessibility",
                 f"--remote-debugging-port={self._cdp_port}",
                 "--remote-debugging-address=127.0.0.1"]
        self._save_cdp_port()
        if url:
            args.append(url)
        self.launch(path, args)
        return True

    def select_chrome_profile(self, profile) -> bool:
        """Profile picker is showing: click the exact profile tile via UIA,
        falling back to keyboard search.  Never Guest."""
        if profile is None:
            return False
        self.focus_chrome()
        time.sleep(0.3)
        elements, _ = self._uia_elements()
        from .screen import find_element
        el = find_element(elements, profile.name) or find_element(elements, profile.email)
        if el is not None and self.click_element(el):
            return True
        # keyboard: type the profile name and press Enter (picker filters)
        if profile.name:
            self.type_text(profile.name)
            time.sleep(0.4)
            self._tap(VK["enter"])
            return True
        return False

    def close_chrome(self) -> bool:
        """Close Chrome windows gracefully (WM_CLOSE), verify fast, then
        taskkill only if still alive.  No 9s blind wait."""
        wins = self._chrome_windows()
        for hwnd in wins:
            self.user32.PostMessageW(hwnd, 0x0010, 0, 0)   # WM_CLOSE
        for _ in range(20):                                  # up to ~2s
            if not self._chrome_windows():
                return True
            time.sleep(0.1)
        subprocess.run(["taskkill", "/IM", "chrome.exe"], capture_output=True,
                       text=True, timeout=5, creationflags=CREATE_NO_WINDOW)
        for _ in range(20):
            if not self._chrome_windows():
                return True
            time.sleep(0.1)
        return not self._chrome_windows()

    # ------------------------------------------------------- in-page actions
    def click_element(self, element) -> bool:
        if element is None:
            return False
        if getattr(element, "source", "") == "cdp" and self.dom_click(element):
            return True
        auto, root = self._uia_root()
        if root is not None and element.label():
            try:
                ctl = root
                # find by name+role in the live tree, invoke/click it
                stack, seen = [root], 0
                while stack and seen < 900:
                    c = stack.pop(); seen += 1
                    try:
                        if (c.Name or "").strip() == element.label():
                            try:
                                c.GetInvokePattern().Invoke()
                                return True
                            except Exception:
                                c.Click()
                                return True
                        stack.extend(reversed(c.GetChildren()[:60]))
                    except Exception:
                        continue
            except Exception:
                pass
        if len(getattr(element, "rect", ()) or ()) == 4:
            l, t, r, b = element.rect
            x, y = (l + r) // 2, (t + b) // 2
            if x > 0 and y > 0:
                self.user32.SetCursorPos(x, y)
                self.user32.mouse_event(0x0002, 0, 0, 0, 0)   # LEFTDOWN
                self.user32.mouse_event(0x0004, 0, 0, 0, 0)   # LEFTUP
                return True
        return False

    def click_text(self, text: str) -> bool:
        from .screen import find_element
        elements, _ = self._uia_elements()
        el = find_element(elements, text)
        return bool(el and self.click_element(el))

    def type_text(self, text: str) -> bool:
        for ch in text or "":
            self._send(char=ch); self._send(char=ch, up=True)
        return True

    def press_keys(self, keys) -> bool:
        vkmap = {"enter": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B,
                 "ctrl": 0x11, "alt": 0x12, "shift": 0x10, "space": 0x20,
                 "backspace": 0x08, "delete": 0x2E, "down": 0x28, "up": 0x26,
                 "pagedown": 0x22, "pageup": 0x21, "home": 0x24, "end": 0x23,
                 "f5": 0x74, "left": 0x25, "right": 0x27, "t": 0x54, "w": 0x57,
                 "l": 0x4C, "f": 0x46, "r": 0x52}
        seq = [str(k).lower() for k in keys]
        mods = [k for k in seq if k in ("ctrl", "alt", "shift")]
        rest = [k for k in seq if k not in mods]
        for m in mods:
            self._send(vkmap[m])
        for k in rest:
            vk = vkmap.get(k) or (ord(k.upper()) if len(k) == 1 else None)
            if vk:
                self._tap(vk)
        for m in reversed(mods):
            self._send(vkmap[m], up=True)
        return True

    def scroll(self, direction: str, amount: int = 3) -> bool:
        delta = -120 * max(1, amount) if direction == "down" else 120 * max(1, amount)
        self.user32.mouse_event(0x0800, 0, 0, delta, 0)       # MOUSEEVENTF_WHEEL
        return True

    def screenshot_png(self) -> bytes | None:
        """Foreground screenshot via Pillow ImageGrab; password fields are
        blacked out using UIA rects before it can leave the PC."""
        try:
            from PIL import ImageGrab, ImageDraw
            import io
            img = ImageGrab.grab()
            try:
                elements, _ = self._uia_elements()
                from .screen import mask_note
                draw = ImageDraw.Draw(img)
                for (l, t, r, b) in mask_note(elements):
                    draw.rectangle([l, t, r, b], fill=(0, 0, 0))
            except Exception:
                pass
            img.thumbnail((1280, 1280))
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            return buf.getvalue()
        except Exception:
            return None

    # ------------------------------------------- RC5 app-first + Settings
    def installed_app(self, name: str):
        """Desktop-app discovery: Start Menu/Desktop shortcuts, App Paths
        and Uninstall registry, UWP Start apps. Returns (label, launch)
        where launch is a path or 'shell:AppsFolder\\<id>', else None.
        Cached; bounded scans only."""
        want = "".join(ch for ch in (name or "").lower() if ch.isalnum())
        if not want:
            return None
        if self._installed_cache is None:
            self._installed_cache = self._scan_installed()
        best = None
        for label, launch in self._installed_cache.items():
            key = "".join(ch for ch in label.lower() if ch.isalnum())
            if key == want:
                return (label, launch)
            if want in key or key in want:
                best = best or (label, launch)
        return best

    def _scan_installed(self) -> dict:
        found: dict[str, str] = {}
        roots = []
        for env in ("ProgramData", "AppData"):
            base = os.environ.get(env, "")
            if base:
                roots.append(os.path.join(base, "Microsoft", "Windows",
                                          "Start Menu", "Programs"))
        home = os.path.expanduser("~")
        roots += [os.path.join(home, "Desktop"),
                  os.path.join(os.environ.get("Public", r"C:\Users\Public"),
                               "Desktop")]
        for root in roots:
            try:
                for dirpath, _dirs, files in os.walk(root):
                    for fn in files:
                        if fn.lower().endswith((".lnk", ".url")):
                            found.setdefault(fn.rsplit(".", 1)[0],
                                             os.path.join(dirpath, fn))
            except Exception:
                continue
        try:
            import winreg
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                for sub in (r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths",
                            r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths"):
                    try:
                        with winreg.OpenKey(hive, sub) as k:
                            i = 0
                            while True:
                                exe = winreg.EnumKey(k, i); i += 1
                                try:
                                    with winreg.OpenKey(k, exe) as ek:
                                        path = winreg.QueryValue(ek, None)
                                    if path and os.path.exists(path):
                                        found.setdefault(
                                            exe.rsplit(".", 1)[0].title(), path)
                                except OSError:
                                    continue
                    except OSError:
                        continue
                try:
                    with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall") as k:
                        i = 0
                        while True:
                            sub = winreg.EnumKey(k, i); i += 1
                            try:
                                with winreg.OpenKey(k, sub) as ek:
                                    label = winreg.QueryValueEx(ek, "DisplayName")[0]
                                    loc = ""
                                    try:
                                        loc = winreg.QueryValueEx(ek, "InstallLocation")[0]
                                    except OSError:
                                        pass
                                    if label and loc and os.path.isdir(loc):
                                        found.setdefault(str(label), loc)
                            except OSError:
                                continue
                except OSError:
                    continue
        except Exception:
            pass
        try:  # UWP / Store apps (LinkedIn, WhatsApp, Spotify...)
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "Get-StartApps | ForEach-Object { $_.Name + '|' + $_.AppID }"],
                capture_output=True, text=True, timeout=8,
                creationflags=CREATE_NO_WINDOW).stdout
            for line in out.splitlines():
                if "|" in line:
                    label, appid = line.split("|", 1)
                    if label.strip() and appid.strip():
                        found.setdefault(label.strip(),
                                         "shell:AppsFolder\\" + appid.strip())
        except Exception:
            pass
        return found

    def launch_installed(self, launch: str) -> bool:
        try:
            if launch.startswith("shell:") or launch.endswith((".lnk", ".url")) \
                    or os.path.isdir(launch):
                os.startfile(launch)  # noqa: S606 - Windows shell
                return True
            self.launch(launch)
            return True
        except Exception:
            return False

    def open_settings(self, page: str = "") -> bool:
        try:
            os.startfile("ms-settings:" + page)  # noqa: S606
            return True
        except Exception:
            return False

    def wifi_state(self):
        try:
            out = subprocess.run(["netsh", "wlan", "show", "interfaces"],
                                 capture_output=True, text=True, timeout=5,
                                 creationflags=CREATE_NO_WINDOW).stdout.lower()
            if "state" in out and "connected" in out:
                return True
            if "disconnected" in out or "no wireless" in out:
                return False
        except Exception:
            pass
        return None

    def tab_count(self) -> int:
        return len(self._cdp().targets())

    # ------------------------------------------------------------- network
    def fetch(self, url: str, timeout: float) -> str:
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
            "Accept-Language": "en-US,en;q=0.9", "Cookie": "CONSENT=YES+1"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(3_000_000).decode("utf-8", "replace")
