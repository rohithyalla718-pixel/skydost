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
        import threading
        self._uia_local = threading.local()
        self.user32 = ctypes.windll.user32
        self.kernel32 = ctypes.windll.kernel32
        self.user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self._chrome_cache: str | None = None
        # Import comtypes on the panel thread before initializing MTA readers.
        import comtypes
        from .pointer import Pointer
        self.pointer=Pointer(self)
        self._chrome_port=self._cdp_port = self._load_cdp_port()
        self.kernel32.OpenProcess.restype=wintypes.HANDLE
        self.kernel32.CloseHandle.argtypes=[wintypes.HANDLE]
        self.kernel32.QueryFullProcessImageNameW.argtypes=[wintypes.HANDLE,wintypes.DWORD,wintypes.LPWSTR,ctypes.POINTER(wintypes.DWORD)]
        self._installed_cache: dict | None = None
        self._installed_refreshing = False
        self._profiles_cache = None
        self._profiles_at = 0.0

        self._load_installed_disk_cache()
        self._refresh_installed_async()
        # RC41: Pre-warm UIAutomationCore.dll Python wrapper off-thread so first click_name avoids ~1.0s cold hit
        def _warm_uia():
            try:
                import comtypes.client
                comtypes.client.GetModule('UIAutomationCore.dll')
            except Exception:
                pass
        import threading as _th_w
        _th_w.Thread(target=_warm_uia, daemon=True, name="skydost-uia-warm").start()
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
        # Check registered executables and Office Click-to-Run before a disk walk.
        for n in names:
            try:
                import winreg
                for hive in (winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE):
                    for view in (winreg.KEY_WOW64_64KEY,winreg.KEY_WOW64_32KEY):
                        try:
                            with winreg.OpenKey(hive,r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"+"\\"+n,0,winreg.KEY_READ|view) as handle:
                                value=winreg.QueryValueEx(handle,None)[0]
                            path=os.path.expandvars(value.strip('"'))
                            if os.path.basename(path).casefold()==n.casefold() and os.path.isfile(path):return path
                        except OSError:continue
            except ImportError:pass
            if n.casefold() in ('excel.exe','winword.exe','powerpnt.exe','outlook.exe'):
                for var in ('ProgramFiles','ProgramFiles(x86)','ProgramW6432'):
                    base=os.environ.get(var)
                    if not base:continue
                    for folder in ('root/Office16','Office16','Office15','Office14'):
                        path=os.path.join(base,'Microsoft Office',folder,n)
                        if os.path.isfile(path):return path
            p = shutil.which(n)
            if p:
                return p
        if key=="zoom":
            for var in ("APPDATA","LOCALAPPDATA","ProgramFiles","ProgramFiles(x86)"):
                if not os.environ.get(var):continue
                for sub in ("Zoom","Zoom Workplace"):
                    path=os.path.join(os.environ[var],sub,"bin","Zoom.exe")
                    if os.path.isfile(path):return path
            return None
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
                    match=next((f for f in files if f.casefold()==n.casefold()),None)
                    if match:return os.path.join(root,match)
        return None

    def launch(self, path: str, args: list[str] | None = None) -> None:
        if path.startswith("ms-settings"):
            from .pointer import check
            check()
            os.startfile(path)  # noqa: S606 - Windows shell protocol
            return
        try:
            from .pointer import check
            check()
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
        h=self._target_hwnd()
        if not h or self._proc_image(h)!=image.lower():return False
        self.activate(h)
        return bool(self.user32.PostMessageW(wintypes.HWND(h),0x0010,0,0))

    def close_all_windows(self) -> tuple[int, list[str]]:
        """Request normal WM_CLOSE on all visible user windows (never force-kill).
        Excludes SkyDost itself, desktop shell, taskbar, and Windows system hosts."""
        skip_imgs = {
            '', 'dwm.exe', 'shellexperiencehost.exe', 'searchhost.exe',
            'startmenuexperiencehost.exe', 'textinputhost.exe', 'lockapp.exe',
            'nvidia overlay.exe', 'gameoverlayui.exe',
        }
        skip_cls = {'Progman', 'WorkerW', 'Shell_TrayWnd', 'Shell_SecondaryTrayWnd', 'Windows.UI.Core.CoreWindow'}
        targets = []
        buf_cls = ctypes.create_unicode_buffer(128)
        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb(hwnd, _lp):
            if not self.user32.IsWindowVisible(hwnd) or self._own(hwnd):
                return True
            title = self._title(hwnd).strip()
            if not title:
                return True
            self.user32.GetClassNameW(hwnd, buf_cls, 128)
            if buf_cls.value in skip_cls:
                return True
            img = self._proc_image(hwnd).lower()
            if img in skip_imgs:
                return True
            # Explorer: close only real folder windows, never desktop/taskbar
            if img == 'explorer.exe' and not self.folder_handle(hwnd):
                return True
            # Skip cloaked (DWMWA_CLOAKED: other virtual desktop / suspended UWP) & owned tool windows
            if self._is_cloaked(hwnd) or self.user32.GetWindow(wintypes.HWND(hwnd), 4):
                return True
            targets.append((hwnd, title, img))
            return True
        self.user32.EnumWindows(cb, 0)
        closed = 0
        remaining = []
        self.user32.IsWindow.argtypes = [wintypes.HWND]
        for hwnd, title, img in targets:
            try:
                self.user32.PostMessageW(wintypes.HWND(hwnd), 0x0010, 0, 0)
            except Exception:
                remaining.append(title)
        if targets:
            deadline = time.monotonic() + 2.2
            while time.monotonic() < deadline:
                still = [t for t in targets if self.user32.IsWindow(wintypes.HWND(t[0]))]
                if not still: break
                time.sleep(0.12)
            for hwnd, title, _img in targets:
                if not self.user32.IsWindow(wintypes.HWND(hwnd)): closed += 1
                else: remaining.append(title[:40])
        return closed, remaining

    def fill_file_dialog(self, filepath: str) -> bool:
        """Wait for Windows Open File dialog, put verified path in File name box, and press Enter."""
        import uiautomation as auto
        if not filepath or not os.path.isfile(filepath):
            return False
        ext = os.path.splitext(filepath)[1].lower()
        if ext in ('.exe', '.bat', '.cmd', '.ps1', '.msi', '.vbs', '.js', '.scr', '.com', '.lnk'):
            raise PlatformError('Executable files cannot be uploaded automatically.')
        dlg_hwnd = 0
        for _ in range(16):
            h = self._fg()
            buf = ctypes.create_unicode_buffer(64)
            if h:
                self.user32.GetClassNameW(wintypes.HWND(h), buf, 64)
                if buf.value == '#32770' or any(k in self._title(h).lower() for k in ('open', 'select file', 'choose file', 'upload')):
                    dlg_hwnd = h; break
            time.sleep(0.12)
        if not dlg_hwnd:
            return False
        root = auto.ControlFromHandle(dlg_hwnd)
        if not root: return False
        edit = root.EditControl(Name='File name:', searchDepth=8)
        if not edit.Exists(0.6):
            edit = root.ComboBoxControl(Name='File name:', searchDepth=8).EditControl()
        if not edit.Exists(0.5) or edit.IsPassword or not edit.IsEnabled:
            return False
        edit.SetFocus()
        time.sleep(0.06)
        self._send(0x11)
        try: self._tap(0x41)
        finally: self._send(0x11, up=True)
        if not self.paste_text(filepath):
            self.type_text(filepath)
        time.sleep(0.12)
        self.pointer.guard(dlg_hwnd)
        self._tap(VK['enter'])
        return True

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
            if self.user32.IsWindowVisible(hwnd) and not self._is_cloaked(hwnd):
                self.user32.GetClassNameW(hwnd, buf_cls, 256)
                if buf_cls.value == "Chrome_WidgetWin_1" and \
                        "google chrome" in self._title(hwnd).lower():
                    found.append(hwnd)        # class is shared with Edge/VS Code/Discord
            return True

        self.user32.EnumWindows(cb, 0)
        return found                      # EnumWindows order = top-most first

    def _fg(self) -> int:
        return self.user32.GetForegroundWindow() or 0

    def folder_handle(self,h):
        u=self.user32
        if not h or not u.IsWindowVisible(h) or self._proc_image(h).casefold()!='explorer.exe':return False
        buf=ctypes.create_unicode_buffer(128)
        u.GetClassNameW(wintypes.HWND(h),buf,len(buf))
        return buf.value in ('CabinetWClass','ExploreWClass')

    def folder_in_front(self):
        h=self._fg()
        return h if (self.folder_handle(h) and not self.user32.IsIconic(h)
                     and self._title(h).strip() and self._fg()==h) else 0

    def start_folder(self):
        path=os.path.join(os.environ.get('SystemRoot',r'C:\Windows'),'explorer.exe')
        self.launch(path)
        return True

    def focus_app(self, image: str) -> bool:
        current=self._target_hwnd()
        def eligible(h):
            if image.lower()=='explorer.exe':return self.folder_handle(h)
            return self._proc_image(h)==image.lower() and (image.lower()!='msedge.exe' or 'Microsoft Edge' in self._title(h))
        if current and image.lower()=='msedge.exe' and self._proc_image(current)=='msedge.exe':
            if self.edge_browser(current):
                self.activate(current)
                return self._fg()==current and not self.user32.IsIconic(current)
            return False
        if current and eligible(current):
            self.activate(current)
            return self._fg()==current and not self.user32.IsIconic(current)
        if image.lower() == "chrome.exe":
            return self.focus_chrome()
        found = []
        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb(hwnd, _lp):
            if self.user32.IsWindowVisible(hwnd) and \
                    eligible(hwnd) and self._title(hwnd):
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

    def _is_cloaked(self, hwnd) -> bool:
        """Freefall winlist.rs pattern: DWMWA_CLOAKED=14 ignores suspended UWP/other-desktop windows."""
        try:
            dwm = ctypes.windll.dwmapi
            val = wintypes.DWORD(0)
            hr = dwm.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(val), ctypes.sizeof(val))
            return hr == 0 and val.value != 0
        except Exception:
            return False

    def _own(self,h):
        pid=wintypes.DWORD()
        self.user32.GetWindowThreadProcessId(wintypes.HWND(h),ctypes.byref(pid))
        return pid.value==os.getpid()

    def _target_hwnd(self):
        h=self._fg()
        if not h:
            for _ in range(2):
                time.sleep(0.03)
                h=self._fg()
                if h: break
        if not h or not self._own(h):return h
        for _ in range(100):
            h=self.user32.GetWindow(h,2)
            if not h:return 0
            if (self.user32.IsWindowVisible(h) and not self.user32.IsIconic(h)
                and not self._own(h) and not self._is_cloaked(h) and self._title(h).strip()):return h
        return 0

    def activate(self,h):
        from .pointer import check
        check()
        if not h or self._target_hwnd()!=h:raise PlatformError('The live window changed. Please select it again.')
        if self._fg()!=h:
            self.user32.SetForegroundWindow(h)
            time.sleep(.09)
        self.pointer.guard(h)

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
        front=self._target_hwnd()
        hwnd = front if front in wins else wins[0]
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
        from .pointer import check
        if not up:check()
        KI, MI = WindowsPlatform._KI, WindowsPlatform._MI

        class U(ctypes.Union):
            _fields_ = [("ki", KI), ("mi", MI)]

        class INPUT(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("u", U)]

        extra = ctypes.c_ulong(0x534B5944)  # 'SKYD' (Freefall EVENT_TAG pattern)
        flags = KEYEVENTF_KEYUP if up else 0
        scan = 0
        if char is not None:
            vk, scan, flags = 0, ord(char), flags | KEYEVENTF_UNICODE
        inp = INPUT(INPUT_KEYBOARD, U(ki=KI(vk, scan, flags, 0, ctypes.pointer(extra))))
        if self.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))!=1:raise PlatformError("Windows blocked keyboard input.")

    def _tap(self, vk: int) -> None:
        self._send(vk); self._send(vk, up=True)

    def navigate_current_tab(self, url: str) -> bool:
        """Ctrl+L, type URL, remove inline autocomplete, Enter - in the tab
        that is already open.  Refuses to type unless Chrome is foreground."""
        fg = self._fg()
        if fg not in self._chrome_windows():return False
        self._cdp_port=self._chrome_port
        if self._cdp().navigate(url, self._title(fg)):
            return True
        if fg not in self._chrome_windows():
            return False
        return self.address_navigation(fg,url)

    def address_navigation(self,h,url):
        from urllib.parse import urlsplit
        from .pointer import check
        from .universal import browser_kind
        import uiautomation as auto
        if not browser_kind(self._proc_image(h)) or urlsplit(url).scheme!='https' or any(ord(c)<32 for c in url):return False
        def address():
            check()
            self.pointer.guard(h)
            field=auto.GetFocusedControl()
            if not field or field.IsPassword or not field.IsEnabled or field.ControlTypeName not in ('EditControl','ComboBoxControl'):return
            if not any(v in (field.Name or '').casefold() for v in ('address','url bar','search or enter')):return
            parent=field
            for _ in range(20):
                if not parent or parent.ControlTypeName=='DocumentControl':return
                if parent.NativeWindowHandle==h:return field
                parent=parent.GetParentControl()
        for key in (ord('L'),0x75):
            self.pointer.guard(h)
            if key==0x75:self._tap(key)
            else:
                self._send(0x11)
                try:self._tap(key)
                finally:self._send(0x11,up=True)
            for _ in range(5):
                time.sleep(.065)
                if address():break
            else:continue
            break
        else:raise PlatformError('The browser address bar did not receive focus. Nothing was typed.')
        if not address():return False
        self._send(0x11)
        try:self._tap(ord('A'))
        finally:self._send(0x11,up=True)
        # RC25: avoid ~70ms UIA parent-walk per character (was 3.4s for one URL)
        for idx, ch in enumerate(url):
            self.pointer.guard(h)
            if idx % 20 == 0 and not address():return False
            for i in range(0,len(data:=ch.encode('utf-16-le')),2):
                unit=chr(int.from_bytes(data[i:i+2],'little'))
                self._send(char=unit);self._send(char=unit,up=True)
        time.sleep(.04)
        if not address():return False
        self._tap(VK['delete'])
        time.sleep(.02)
        field=address()
        if not field or field.GetValuePattern().Value.rstrip('/')!=url.rstrip('/'):
            raise PlatformError('The address did not match. I did not press Enter.')
        if not address():return False
        self._tap(VK['enter'])
        return True

    # --------------------------------------------------------------- audio
    def volume_keys(self, key: str, presses: int) -> None:
        from .pointer import check
        for _ in range(max(0, presses)):
            check()
            self.user32.keybd_event(VK[key], 0, 0, 0)
            self.user32.keybd_event(VK[key], 0, KEYEVENTF_KEYUP, 0)
            time.sleep(0.01)

    def media_play_pause(self) -> None:
        self.volume_keys("play_pause", 1)

    def _com(self):
        import comtypes
        comtypes.CoInitialize()
        return comtypes

    def set_mute(self,muted):
        from .pointer import check
        from pycaw.pycaw import AudioUtilities
        ep=AudioUtilities.GetSpeakers().EndpointVolume
        check()
        ep.SetMute(int(muted),None)
        return bool(ep.GetMute())==muted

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
            self.user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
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
        if self._profiles_cache is not None and time.monotonic() - self._profiles_at < 60:
            return self._profiles_cache
        try:
            import json
            path = os.path.join(self._chrome_user_data(), "Local State")
            with open(path, encoding="utf-8") as fh:
                self._profiles_cache = parse_local_state(json.load(fh))
                self._profiles_at = time.monotonic()
                return self._profiles_cache
        except Exception:
            return self._profiles_cache or []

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

    def _uia_elements_cached(self, hwnd: int, limit: int = 380, toolbar: bool = False):
        """Freefall single-request UIA cache (ElementFromHandleBuildCache via comtypes).
        Fetches control tree properties in ONE cross-process COM roundtrip instead of
        6-10 calls per node. ValuePattern.Value is deliberately excluded from the cache
        request and read afterwards ONLY for non-password Edit/ComboBox (never under a
        password field). Returns None if comtypes UIA typelib is unavailable."""
        try:
            import comtypes.client
            from collections import deque
            import re as _re
            from .screen import Element
            from .pointer import check
            import threading
            if not hasattr(self,'_uia_local'):self._uia_local=threading.local()
            state=self._uia_local
            if not hasattr(state, 'com'):
                mod = comtypes.client.GetModule('UIAutomationCore.dll')
                state.mod = mod
                state.com = comtypes.client.CreateObject(mod.CUIAutomation, interface=mod.IUIAutomation)
                cr = state.com.CreateCacheRequest()
                for pid in (30001, 30002, 30003, 30005, 30008, 30010, 30011, 30012, 30013, 30019, 30020, 30022):
                    cr.AddProperty(pid)
                for opt_pid in (30077, 30174):
                    try: cr.AddProperty(opt_pid)
                    except Exception: pass
                cr.TreeScope = 7  # TreeScope_Subtree
                cr.TreeFilter = state.com.ControlViewCondition
                state.cache_req = cr
            root = state.com.ElementFromHandleBuildCache(wintypes.HWND(hwnd), state.cache_req)
            if not root:
                return None
        except Exception:
            return None
        role_map = {
            50000: 'Button', 50002: 'CheckBox', 50003: 'ComboBox', 50004: 'Edit',
            50005: 'Hyperlink', 50006: 'Image', 50007: 'ListItem', 50011: 'MenuItem',
            50013: 'RadioButton', 50015: 'Slider', 50016: 'Spinner', 50019: 'TabItem',
            50020: 'Text', 50024: 'TreeItem', 50025: 'Custom', 50026: 'Group',
            50029: 'DataItem', 50030: 'Document', 50031: 'SplitButton', 50032: 'Window',
            50033: 'Pane', 50021: 'ToolBar', 50008: 'List', 50023: 'Tree', 50018: 'Tab',
        }
        proc_img = self._proc_image(hwnd).lower()
        explorer_win = proc_img == 'explorer.exe'
        notepad_win = proc_img == 'notepad.exe'
        chat_page = 'whatsapp' in self._title(hwnd).lower()
        _re_vcall = _re.compile(r'(?i)\b(?:voice|audio) call\b')
        _re_vidcall = _re.compile(r'(?i)\bvideo call\b')
        _re_attach = _re.compile(r'(?i)\b(?:attach|add file|upload|paperclip)\b')
        _re_person = _re.compile(r"(.+?)\s*(?:, |\n| <)(@[\w.-]+|[\w.+-]+@[\w.-]+)>?")
        out, stack, seen = [], deque([(root, None, False)]), 0
        deadline = time.monotonic() + (0.45 if toolbar else 1.5)
        try:
            while stack and seen < 1200 and len(out) < limit and time.monotonic() < deadline:
                check()
                ctl, parent_row, under_pw = stack.popleft()
                seen += 1
                try:
                    ctype = int(ctl.CachedControlType or 0)
                    role = role_map.get(ctype, 'Group')
                    if toolbar and ctype == 50030:
                        continue
                    is_pw = bool(ctl.CachedIsPassword) or under_pw
                    offscreen = bool(ctl.CachedIsOffscreen)
                    if offscreen and ctype not in (50032, 50033, 50030, 50026, 50008, 50023, 50018):
                        continue
                    name = str(ctl.CachedName or '').strip()
                    rect = ()
                    if not offscreen:
                        try:
                            rr = ctl.CachedBoundingRectangle
                            rect = (int(rr.left), int(rr.top), int(rr.right), int(rr.bottom))
                        except Exception:
                            pass
                    value, readable = '', False
                    if not is_pw and not offscreen and (ctype in (50003, 50004) or (ctype == 50030 and notepad_win)):
                        try:
                            pat = ctl.GetCurrentPattern(10002)  # UIA_ValuePatternId
                            if pat:
                                vp = pat.QueryInterface(state.mod.IUIAutomationValuePattern)
                                value = str(vp.CurrentValue or '')[:2001]
                                readable = True
                        except Exception:
                            value = ''
                    if (name or value or (ctype == 50030 and readable) or ctype in (50004, 50007, 50029, 50024) or ((chat_page or explorer_win) and ctype == 50026 and name)) and not is_pw and not offscreen:
                        aid = str(ctl.CachedAutomationId or '').lower()
                        meta = {'hwnd': hwnd, 'focused': bool(ctl.CachedHasKeyboardFocus), 'disabled': not bool(ctl.CachedIsEnabled)}
                        if ctype in (50007,50029,50024) and (chat_page or "linkedin" in self._title(hwnd).lower()):
                            try:
                                sel=ctl.GetCurrentPattern(10010)
                                if sel:meta['selected']=bool(sel.QueryInterface(state.mod.IUIAutomationSelectionItemPattern).CurrentIsSelected)
                            except Exception:pass
                        if ctype in (50004, 50030): meta['readable'] = readable
                        if ctype in (50003, 50004) and not readable: meta['unreadable'] = True
                        if ctype == 50020 and any(x in aid for x in ('chatheader','conversationtitle','recipientname','chat_title','chatnameheader')): meta['kind'] = 'header'
                        if ctype == 50020 and any(x in aid for x in ('outgoingmessage','sentmessagebody')): meta['kind'] = 'outgoing'
                        if ctype == 50000 and name:
                            if _re_vidcall.search(name): meta['kind'] = 'video_call'
                            elif _re_vcall.search(name): meta['kind'] = 'voice_call'
                            elif _re_attach.search(name): meta['kind'] = 'attach'
                        if ctype in (50007, 50029, 50000, 50024, 50020) and name:
                            mm = _re_person.fullmatch(name)
                            if mm: meta.update(person=mm[1], identity=mm[2])
                        try: meta['runtime'] = tuple(ctl.GetRuntimeId())
                        except Exception: pass
                        el = Element(name=name[:2048], role=role, value=value, rect=rect, is_password=is_pw, meta=meta)
                        out.append(el)
                        if chat_page and ctype == 50020 and any(t in aid for t in ('conversation-info-header-chat-title','chat-title')): el.meta['kind'] = 'header'
                        if chat_page and ctype == 50004 and 'search' in aid: el.meta['kind'] = 'search'
                        if (ctype in (50007, 50029, 50024) or (chat_page and ctype == 50026 and 'cell-frame-container' in aid)) and parent_row is None:
                            parent_row = el
                            if chat_page and 'cell-frame-container' in aid: el.meta['whatsapp_chat'] = True
                        elif parent_row and ctype == 50020 and name and not parent_row.meta.get('person'):
                            first = name.splitlines()[0].strip()
                            parent = parent_row.name.strip()
                            if not parent or parent == first or parent.startswith((first + ',', first + '\n', first + ' ')):
                                parent_row.meta.update(person=first, kind='person')
                    if chat_page and parent_row and ctype == 50020 and parent_row.meta.get('person') and parent_row.meta.get('whatsapp_chat'):
                        parent_row.meta['kind'] = 'chat'
                    kids = ctl.GetCachedChildren()
                    if kids:
                        kn = min(int(kids.Length), 200)
                        if ctype == 50030 and not toolbar:
                            for idx in range(kn - 1, -1, -1):
                                stack.appendleft((kids.GetElement(idx), parent_row, is_pw))
                        else:
                            for idx in range(kn):
                                stack.append((kids.GetElement(idx), parent_row, is_pw))
                except Exception:
                    continue
        except Exception:
            return (out, 'uia-cache') if out else None
        return (out, 'uia-cache') if out else None

    def _uia_elements(self, limit: int = 380, toolbar=False):
        import re as _re
        from .screen import Element
        h_cache = self._target_hwnd()
        if h_cache:
            cached = self._uia_elements_cached(h_cache, limit=limit, toolbar=toolbar)
            if cached:
                return cached
        auto, root = self._uia_root()
        if root is None:
            return [], "title"
        h=self._target_hwnd()
        from collections import deque
        from .pointer import check
        proc_img=self._proc_image(h).lower()
        explorer_win=proc_img=='explorer.exe'
        settings_win=proc_img in ('systemsettings.exe','applicationframehost.exe')
        notepad_win=proc_img=='notepad.exe'
        chat_page='whatsapp' in self._title(h).lower()
        _re_vcall=_re.compile(r'(?i)\b(?:voice|audio) call\b')
        _re_vidcall=_re.compile(r'(?i)\bvideo call\b')
        _re_attach=_re.compile(r'(?i)\b(?:attach|add file|upload|paperclip)\b')
        _re_person=_re.compile(r"(.+?)\s*(?:, |\n| <)(@[\w.-]+|[\w.+-]+@[\w.-]+)>?")
        out, stack, seen = [], deque([(root,None)]), 0
        deadline=time.monotonic()+(0.45 if toolbar else 1.85)
        try:
            while stack and seen < 900 and len(out)<limit and time.monotonic()<deadline:
                check()
                ctl,parent_row=stack.popleft()
                seen += 1
                try:
                    role = str(getattr(ctl, "ControlTypeName", "") or "").replace("Control", "")
                    if toolbar and role=="Document":continue
                    offscreen = bool(getattr(ctl, "IsOffscreen", False))
                    if offscreen and role not in ('Window','Pane','Document','Group','List','Tree','Tab'):
                        continue
                    name = (ctl.Name or "").strip()
                    is_pw = bool(getattr(ctl, "IsPassword", False))
                    rect = ()
                    if not offscreen:
                        try:
                            r = ctl.BoundingRectangle
                            rect = (int(r.left), int(r.top), int(r.right), int(r.bottom))
                        except Exception:
                            pass
                    value = ""
                    readable=False
                    if role in ("Edit","ComboBox","Document") and not is_pw and not offscreen:
                        try:
                            value = str(ctl.GetValuePattern().Value or "")[:2001]
                            readable=True
                        except Exception:
                            value = ""
                        if not readable and (role in ("Edit","ComboBox") or notepad_win):
                            try:
                                value=ctl.GetTextPattern().DocumentRange.GetText(2001).rstrip("\r\n")
                                readable=True
                            except Exception:pass
                    if (name or value or (role=="Document" and readable) or role in ('Edit','ListItem','DataItem','TreeItem') or ((chat_page or explorer_win) and role=='Group' and name)) and not is_pw and not offscreen:
                        meta={"hwnd":h,"focused":bool(getattr(ctl,"HasKeyboardFocus",False)),"disabled":not ctl.IsEnabled}
                        if role in ("Edit","Document"):meta["readable"]=readable
                        if role in ("Edit","ComboBox") and not readable:meta["unreadable"]=True
                        aid=(getattr(ctl,"AutomationId","") or "").lower()
                        if role=="Text" and any(x in aid for x in ("chatheader","conversationtitle","recipientname","chat_title","chatnameheader")):meta["kind"]="header"
                        if role=="Text" and any(x in aid for x in ("outgoingmessage","sentmessagebody")):meta["kind"]="outgoing"
                        if role=="Button" and name:
                            if _re_vidcall.search(name):meta["kind"]="video_call"
                            elif _re_vcall.search(name):meta["kind"]="voice_call"
                            elif _re_attach.search(name):meta["kind"]="attach"
                        if role in ("ListItem","DataItem","Button","TreeItem","Text","Heading") and name:
                            match=_re_person.fullmatch(name)
                            if match:meta.update(person=match[1],identity=match[2])
                        try:meta["runtime"]=tuple(ctl.Element.GetRuntimeId())
                        except Exception:pass
                        if role in ("TabItem","ListItem","RadioButton") and (settings_win or explorer_win):
                            try:meta["selected"]=bool(ctl.GetSelectionItemPattern().IsSelected)
                            except Exception:pass
                        out.append(Element(name=name[:2048], role=role, value=value,
                                           rect=rect, is_password=is_pw,meta=meta))
                        item=out[-1]
                        if chat_page and role=='Text' and any(t in aid for t in ('conversation-info-header-chat-title','chat-title')):item.meta['kind']='header'
                        if chat_page and role=='Edit' and 'search' in aid:item.meta['kind']='search'
                        if (role in ('ListItem','DataItem','TreeItem') or (chat_page and role=='Group' and 'cell-frame-container' in aid)) and parent_row is None:
                            parent_row=item
                            if chat_page and 'cell-frame-container' in aid:item.meta['whatsapp_chat']=True
                        elif parent_row and role=='Text' and name and not parent_row.meta.get('person'):
                            first=name.splitlines()[0].strip()
                            parent=parent_row.name.strip()
                            if not parent or parent==first or parent.startswith((first+',',first+'\n',first+' ')):
                                parent_row.meta.update(person=first,kind='person')
                    if chat_page and parent_row and role=='Text' and parent_row.meta.get('person') and parent_row.meta.get('whatsapp_chat'):
                        parent_row.meta['kind']='chat'
                    if role in ('Window','Pane','Document','Group','List','Tree','Tab','ToolBar','MenuBar','Menu','DataGrid','Custom','Table','ListItem','TreeItem','Header'):
                        kids=ctl.GetChildren()
                        if role=='Document' and not toolbar:
                            stack.extendleft((k,parent_row) for k in reversed(kids[:180]))
                        else:stack.extend((k,parent_row) for k in kids[:180])
                except Exception:
                    continue
        except Exception:
            return out, "uia" if out else "title"
        return out, "uia" if out else "title"

    def _tab_url_from_uia(self, elements) -> str:
        for e in elements:
            v = (e.value or "").strip()
            if e.role in ("Edit","ComboBox") and any(x in e.name.lower() for x in ("address","url bar","search or enter")) and "." in v and " " not in v:
                return v if "://" in v else "https://" + v
        return ""

    def _cdp_elements(self, title_hint="", url_hint=""):
        """Read a fresh, tab-bound DOM snapshot."""
        from .screen import Element
        now = time.monotonic()
        snap = self._cdp().snapshot(title_hint, url_hint)
        if not snap:
            return None
        els = []
        for e in snap.get("elements", []):
            els.append(Element(
                name=str(e.get("label") or "")[:2048],
                role=str(e.get("role") or ""), value=str(e.get("value") or ""),
                rect=tuple(e.get("rect") or ()), is_password=bool(e.get("is_password")),
                source="cdp",
                meta={"target":snap["target"],"url":snap["url"],"title":snap["title"],"id": e.get("id", ""), "href": e.get("href", ""),
                      "placeholder": e.get("placeholder", ""),
                      "aria": e.get("aria", ""), "tag": e.get("tag", ""),
                      "type": e.get("type", ""), "kind": e.get("kind", ""),
                      "identity":e.get("identity",""),"person":e.get("person",""),"disabled":e.get("disabled",False),
                      "focused":e.get("focused"),"selected":e.get("selected"),
                      "nav": bool(e.get("nav")),
                      "main_result": bool(e.get("main_result"))}))
        if snap.get('viewport') and self.user32:
            w,height,scale=snap['viewport']
            origins=[]
            u=self.user32
            @ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)
            def child(hwnd,_):
                buf=ctypes.create_unicode_buffer(120)
                u.GetClassNameW(hwnd,buf,120)
                if u.IsWindowVisible(hwnd) and buf.value=='Chrome_RenderWidgetHostHWND':
                    l,t,r,b=self.pointer.bounds(hwnd)
                    if abs(r-l-w*scale)<30 and abs(b-t-height*scale)<30:origins.append((l,t))
                return True
            u.EnumChildWindows(wintypes.HWND(self._target_hwnd()),child,0)
            for el in els:
                el.meta['badge_rect']=tuple(round(origins[0][i%2]+x*scale) for i,x in enumerate(el.rect)) if len(origins)==1 else ()
        return snap, els

    def dom_click(self,element):
        return self.click_element(element)

    def fresh_bounds(self,e,point):
        from .pointer import inside
        h=e.meta.get("hwnd")
        self.pointer.guard(h)
        if not self.pointer.owner(h) or (not e.name and e.role!="Edit"):return False
        items,_=self._uia_elements(toolbar=bool(e.meta.get('title_action')))
        matches=[x for x in items if x.role==e.role and x.name==e.name and inside(x.rect,point)
                 and not x.is_password and not x.meta.get('disabled')]
        if len(matches)!=1:return False
        for x in items:
            if x is matches[0] or x.role not in ('Button','Hyperlink','Edit','CheckBox','MenuItem'):continue
            if inside(x.rect,point) and x.name!=e.name:return False
        return self._fg()==h and self.pointer.owner(h)

    def field_ready(self,e):
        self.pointer.guard(e.meta.get('hwnd'))
        if e.is_password:return False
        if e.source=='cdp':return self.pointer.dom(e,'focus') is True
        return self.pointer.uia_hit(e,True)

    def _get_clipboard(self):
        u, k = self.user32, self.kernel32
        u.GetClipboardData.restype = ctypes.c_void_p
        k.GlobalLock.argtypes = [ctypes.c_void_p]
        k.GlobalLock.restype = ctypes.c_void_p
        k.GlobalUnlock.argtypes = [ctypes.c_void_p]
        if not u.OpenClipboard(None): return None
        try:
            if not u.IsClipboardFormatAvailable(13): return None
            h = u.GetClipboardData(13)
            if not h: return None
            ptr = k.GlobalLock(h)
            if not ptr: return None
            try: return ctypes.wstring_at(ptr)
            finally: k.GlobalUnlock(h)
        finally:
            u.CloseClipboard()

    def _set_clipboard(self, text: str) -> bool:
        u, k = self.user32, self.kernel32
        k.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
        k.GlobalAlloc.restype = ctypes.c_void_p
        k.GlobalLock.argtypes = [ctypes.c_void_p]
        k.GlobalLock.restype = ctypes.c_void_p
        k.GlobalUnlock.argtypes = [ctypes.c_void_p]
        k.GlobalFree.argtypes = [ctypes.c_void_p]
        u.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
        u.SetClipboardData.restype = ctypes.c_void_p
        data = (text + '\x00').encode('utf-16-le')
        hmem = k.GlobalAlloc(0x0002, len(data))
        if not hmem: return False
        ptr = k.GlobalLock(hmem)
        if not ptr:
            k.GlobalFree(hmem); return False
        ctypes.memmove(ptr, data, len(data))
        k.GlobalUnlock(hmem)
        for _ in range(6):
            if u.OpenClipboard(None): break
            time.sleep(0.03)
        else:
            k.GlobalFree(hmem); return False
        try:
            u.EmptyClipboard()
            if not u.SetClipboardData(13, hmem):
                k.GlobalFree(hmem); return False
            return True
        finally:
            u.CloseClipboard()

    def paste_text(self, text: str) -> bool:
        """Instant, lossless paste for arbitrarily long/multiline/Unicode text."""
        h = self._target_hwnd()
        self.activate(h)
        old_clip = self._get_clipboard()
        if not self._set_clipboard(text):
            return False
        try:
            self.pointer.guard(h)
            self._send(0x11)
            try: self._tap(0x56)
            finally: self._send(0x11, up=True)
            time.sleep(0.14)
            return True
        finally:
            if old_clip is not None:
                try: self._set_clipboard(old_clip)
                except Exception: pass

    def dom_type(self,element,text):
        for attempt in range(7):
            if self.field_ready(element):break
            if attempt==1 and not element.is_password and self.pointer.owner(element.meta['hwnd']):
                if element.source=='cdp' and self.pointer.dom(element,'hit') is True:
                    self.pointer.dom(element,'refocus')
                elif element.source!='cdp' and self.pointer.uia_hit(element):
                    import uiautomation as auto
                    node=auto.ControlFromPoint(*self.pointer.read())
                    if node and not node.IsPassword and node.ControlTypeName=='EditControl' and node.Name==element.name:
                        node.SetFocus()
            time.sleep(.065)
        else:raise PlatformError("The requested field did not receive focus. Nothing typed.")
        h=element.meta['hwnd']
        if len(text) > 55 or '\n' in text or '\r' in text or '\t' in text:
            self.pointer.guard(h)
            if self.paste_text(text.replace('\r\n', '\n')):
                return True
        for i,ch in enumerate(text):
            self.pointer.guard(h)
            if i%32==0 and not self.field_ready(element):raise PlatformError("Input focus changed. Inspect the field before retrying.")
            data=ch.encode('utf-16-le')
            for pos in range(0,len(data),2):
                unit=chr(int.from_bytes(data[pos:pos+2],'little'))
                self._send(char=unit)
                self._send(char=unit,up=True)
        return True

    def verify_message_at_click(self,expected):
        from .person_flow import active,box,surface,same,norm_body
        lock,url,who,body,mail=expected
        current=self.screen_state(True)
        cur_box=box(current)
        return (surface(current)==lock and current.tab_url.rstrip('/')==url.rstrip('/') and same(active(current,mail),who)
                and cur_box is not None and norm_body(cur_box.value)==norm_body(body))

    def focused_value(self,e):
        if not self.field_ready(e):return None
        if e.source=="cdp":return self.pointer.dom(e,"value")
        import uiautomation as auto
        node=auto.GetFocusedControl()
        if not node or node.IsPassword:return None
        try:return node.GetValuePattern().Value
        except Exception:
            try:return node.GetTextPattern().DocumentRange.GetText(-1).rstrip("\r\n")
            except Exception:return None

    def replace_person_query(self,e,name):
        from .person_flow import searchbox, norm_body
        if not searchbox(e) or not self.field_ready(e):return False
        cur=self.focused_value(e)
        if cur is not None and e.value and norm_body(cur)!=norm_body(e.value):return False
        h=e.meta["hwnd"]
        self.pointer.guard(h)
        self._send(0x11)
        try:
            if not self.field_ready(e):return False
            self._tap(0x41)
        finally:self._send(0x11,up=True)
        time.sleep(0.05)
        self.pointer.guard(h)
        self._tap(0x08)
        time.sleep(0.06)
        after_clr=self.focused_value(e)
        if after_clr and norm_body(after_clr):
            self._send(0x11)
            try: self._tap(0x41)
            finally: self._send(0x11,up=True)
            self._tap(0x2E)
            time.sleep(0.05)
        return self.dom_type(e,name)

    def submit_search(self,e,query):
        if not self.field_ready(e):return False
        if self.focused_value(e)!=query:return False
        self.pointer.guard(e.meta['hwnd'])
        self._tap(13)
        return True

    def screen_state(self, with_elements: bool = False):
        from .screen import ScreenState, is_profile_picker, page_elements
        fg = self._target_hwnd()
        title = self._title(fg) if fg else ""
        app = self._proc_image(fg) if fg else ""
        elements, source = ([], "title")
        cdp_snap = None
        is_chrome = app == "chrome.exe" or (not app and bool(fg) and fg in self._chrome_windows())
        if app=="chrome.exe":self._cdp_port=self._chrome_port
        if app in ("brave.exe", "msedge.exe"):
            # Chromium: same CDP DOM control, per-browser port
            self._cdp_port = self._browser_port(
                "brave" if app == "brave.exe" else "edge")
            is_chrome = True
        if is_chrome and with_elements:
            got = self._cdp_elements(title)
            if got:
                cdp_snap, elements = got
                source = "cdp"
        elif is_chrome:
            # title/URL only: one fast /json/list, no DOM snapshot, no UIA
            tgt = self._cdp().active_target(title)
            if tgt:
                cdp_snap = {"target":tgt,"url": tgt.get("url", ""), "title": tgt.get("title", "")}
                source = "cdp"
        if with_elements and not elements:
            elements, source = self._uia_elements()
            url_hint=self._tab_url_from_uia(elements)
            if is_chrome:elements=page_elements(elements)
        else:url_hint=""
        if self._target_hwnd()!=fg:raise PlatformError("Window changed during inspection.")
        for element in elements:element.meta["hwnd"]=fg
        st = ScreenState(app=app, window_title=title, tab_title=title,
                         elements=elements, source=source)
        if url_hint and url_hint.split('/')[2].lower() in ('chatgpt.com','chat.openai.com'):
            for el in elements:
                if el.role=='Edit' and el.name.casefold() in ('ask anything','message chatgpt','prompt'):el.meta['kind']='composer'
        st.hwnd=fg
        st.scroll_y=(cdp_snap or {}).get("scrollY")
        st.tab_id=((cdp_snap or {}).get("target") or {}).get("id","")
        if is_chrome:
            st.app = app or "chrome.exe"
            if cdp_snap:
                st.tab_url = str(cdp_snap.get("url") or "")
                if cdp_snap.get("title"):
                    st.tab_title = str(cdp_snap["title"])
            else:
                st.tab_url = url_hint
            # A web page's profile button cannot identify a browser profile.
            for e in elements if source=="uia" else ():
                if e.role=="Document":break
                if e.role!="Button":continue
                low = e.label().lower()
                if low.startswith("profile") or "profile:" in low:
                    st.chrome_profile_name = e.label().split(":", 1)[-1].strip()
                    break
            if app=="chrome.exe" and not st.chrome_profile_name:
                profs = self.chrome_profiles()
                if len(profs) == 1:
                    st.chrome_profile, st.chrome_profile_name = profs[0].directory, profs[0].name
        from .universal import browser_kind
        st.browser = browser_kind(st.app)
        if st.browser and st.browser != "chrome":
            st.tab_url = st.tab_url or self._tab_url_from_uia(elements)
        for e in elements:
            if e.role in ("Edit", "Document") and e.value and not e.is_password:
                st.doc_text = e.value
                break
        st.picker_visible = is_profile_picker(st)
        return st

    def launch_chrome(self, profile_dir: str, url: str = "", restore: bool = False) -> bool:
        self._cdp_port=self._chrome_port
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
        """Only click one exact profile tile using its accessibility identity."""
        if profile is None:
            return False
        self.focus_chrome()
        time.sleep(0.3)
        elements, _ = self._uia_elements()
        from .screen import find_element
        matches=[e for e in elements if e.name and e.name.casefold() in {profile.name.casefold(),profile.email.casefold()}]
        el=matches[0] if len(matches)==1 else None
        if el is not None and self.click_element(el):
            return True
        return False

    def close_chrome(self) -> bool:
        """Close only the foreground Chrome window. Never force-terminate a browser."""
        from .pointer import check
        hwnd=self._target_hwnd()
        if not hwnd or hwnd not in self._chrome_windows():return False
        self.activate(hwnd)
        check()
        return bool(self.user32.PostMessageW(wintypes.HWND(hwnd),0x0010,0,0))

    # ------------------------------------------------------- in-page actions
    def video_playing(self,video):
        import json
        h=self._target_hwnd()
        self.activate(h)
        c=self._cdp()
        target=c.active_target(self._title(h))
        if target:
            js="document.hasFocus() && location.hostname.endsWith('.youtube.com') && new URL(location.href).searchParams.get('v')==="+json.dumps(video)+" && [...document.querySelectorAll('video')].some(v=>!v.paused && !v.ended && v.currentTime>0 && v.readyState>=2)"
            return c.evaluate(target,js,timeout=.75) is True
        els, _ = self._uia_elements(limit=120)
        url_hint = self._tab_url_from_uia(els)
        if video in url_hint and any(e.role=="Button" and e.name.lower().startswith("pause") for e in els):
            return True
        if video in url_hint and self.chrome_audio_active() is True:
            return True
        return False

    def verify_installed(self,label):
        import re
        h=self._target_hwnd()
        if not h or h!=self._fg():return False
        from .targeting import appname as norm
        image=self._proc_image(h)
        if image in ("chrome.exe","brave.exe","msedge.exe","firefox.exe") and self._title(h).endswith((" - Google Chrome"," - Microsoft Edge"," - Brave"," - Mozilla Firefox")):return False
        return bool(norm(label) and norm(label) in norm(self._title(h)+" "+image))

    def verify_app(self,key,profile):
        h=self._fg()
        if key=="settings" and h:
            from .targeting import settings_window
            return settings_window(self._proc_image(h),self._title(h))
        if not h or self._proc_image(h)!=APPS[key][1].lower():return False
        if key=='explorer':return bool(self.folder_in_front())
        if not self.user32.IsWindowVisible(h) or self.user32.IsIconic(h):return False
        if key=="edge":return not self.user32.IsIconic(h) and self.edge_browser(h)
        if key!="chrome":return True
        if "who's using" in self._title(h).lower():return False
        if not profile:return not self.chrome_profiles()
        if len(self.chrome_profiles())==1:return True
        import re
        other=self.chrome_profiles()
        for e in self._uia_elements(150,toolbar=True)[0]:
            if e.role=="Document":break
            if e.role!="Button":continue
            name=e.name.lower().strip()
            if any(x.directory!=profile.directory and x.name and x.name.lower() in name for x in other):continue
            if ("profile" in name or "person" in name or "signed in" in name or "google account" in name or name==profile.name.lower() or name.startswith(profile.name.lower()+" (")) and any(
                v and re.search(r"(?<!\w)"+re.escape(v.lower())+r"(?!\w)",name) for v in (profile.name,profile.email)):
                return True
        return False

    def uncover(self,point):
        from .pointer import log
        leaf=self.user32.WindowFromPoint(wintypes.POINT(*point))
        root=self.user32.GetAncestor(leaf,2) if leaf else 0
        if root and self._own(root) and self._title(root).startswith("SkyDost "):
            if self._title(root).lower().endswith("settings"):return
            log("Moving SkyDost behind the target for this step.")
            self.user32.SetWindowPos(wintypes.HWND(root),wintypes.HWND(1),0,0,0,0,0x13)
            time.sleep(.08)

    def caption_action(self,st,action):
        from .caption import operate
        return operate(self,st,action)

    def close_surface(self,st):
        h=st.hwnd
        if not h or self._proc_image(h)!=st.app or st.app in ("explorer.exe","dwm.exe","shellexperiencehost.exe",""):return False
        self.activate(h)
        self.user32.IsWindow.argtypes=[wintypes.HWND]
        self.pointer.guard(h)
        if not self.user32.PostMessageW(wintypes.HWND(h),16,0,0):return False
        for _ in range(24):
            if not self.user32.IsWindow(h):return True
            time.sleep(.1)
        return False

    def editor_insert(self,st,text):
        from .editor import edit
        return edit(self,st,text)

    def pointer_test(self):
        return self.pointer.test()

    def move_pointer(self,element):
        return self.pointer.route(element)

    def click_element(self,element,button="left"):
        return self.pointer.route(element,button)

    def click_text(self, text: str) -> bool:
        from .screen import find_element
        elements, _ = self._uia_elements()
        el = find_element(elements, text)
        return bool(el and self.click_element(el))

    def require_field(self,kind="text"):
        import uiautomation as auto
        ctl=auto.GetFocusedControl()
        if not ctl or ctl.IsPassword or not ctl.IsEnabled:
            raise PlatformError("No safe focused field. Nothing typed.")
        role=ctl.ControlTypeName.replace("Control","")
        name=(ctl.Name or "").lower()
        if role not in ("Edit","Document","ComboBox") or (kind!="text" and not any(
             word in name for word in {"address":("address","url bar"),"save":("file name","filename"),"find":("find","search"),"replace":("replace",)}[kind])):
            raise PlatformError("The intended field could not be verified. Nothing typed.")

    def type_text(self, text: str) -> bool:
        from .pointer import check
        h=self._target_hwnd()
        self.activate(h)
        self.require_field()
        text = text or ""
        if len(text) > 55 or '\n' in text or '\r' in text or '\t' in text:
            check()
            if self.paste_text(text.replace('\r\n', '\n')):
                return True
        for ch in text:
            check()
            self.pointer.guard(h)
            if ch == '\n':
                self._tap(0x0D); continue
            if ch == '\t':
                self._tap(0x09); continue
            data=ch.encode("utf-16-le")
            for i in range(0,len(data),2):
                unit=chr(int.from_bytes(data[i:i+2],"little"))
                self._send(char=unit);self._send(char=unit,up=True)
        return True

    def fresh_note(self):
        h=self._fg()
        if not h or self._proc_image(h).casefold()!='notepad.exe':return False
        before=self._uia_elements()[0]
        old={e.meta.get('runtime') for e in before if e.role=='TabItem'}
        if self._fg()!=h:return False
        self.pointer.guard(h)
        self._send(0x11)
        try:
            self.pointer.guard(h)
            self._tap(ord('N'))
        finally:self._send(0x11,up=True)
        for delay in (.18,.32,.5):
            time.sleep(delay)
            now=self._fg()
            if not now or self._proc_image(now).casefold()!='notepad.exe':return False
            items=self._uia_elements()[0]
            if self._fg()!=now:return False
            new=now!=h or any(e.role=='TabItem' and e.meta.get('selected') and e.meta.get('runtime') and e.meta.get('runtime') not in old for e in items)
            if new and any(e.role in ('Document','Edit') and e.meta.get('focused') and e.meta.get('readable') and not e.value for e in items):return True
        return False

    def press_keys(self, keys) -> bool:
        h=self._target_hwnd()
        self.activate(h)
        vkmap = {
            "ctrl": 0x11, "control": 0x11, "alt": 0x12, "option": 0x12, "shift": 0x10,
            "win": 0x5B, "windows": 0x5B, "meta": 0x5B, "super": 0x5B, "cmd": 0x5B, "command": 0x5B,
            "enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B,
            "space": 0x20, "backspace": 0x08, "delete": 0x2E, "del": 0x2E, "forward_delete": 0x2E,
            "insert": 0x2D, "ins": 0x2D, "capslock": 0x14, "numlock": 0x90,
            "scrolllock": 0x91, "printscreen": 0x2C, "prtsc": 0x2C, "prtscr": 0x2C,
            "prtscrn": 0x2C, "prntscrn": 0x2C, "pause": 0x13, "break": 0x13,
            "spacebar": 0x20, "escape": 0x1B, "return": 0x0D,
            "apps": 0x5D, "menu": 0x5D,
            "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
            "pageup": 0x21, "pgup": 0x21, "pagedown": 0x22, "pgdn": 0x22,
            "home": 0x24, "end": 0x23,
            "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73, "f5": 0x74, "f6": 0x75,
            "f7": 0x76, "f8": 0x77, "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B,
            "volume_up": 0xAF, "volume_down": 0xAE, "mute": 0xAD,
            "play_pause": 0xB3, "next_track": 0xB0, "prev_track": 0xB1,
            "backtick": 0xC0, "`": 0xC0, "=": 0xBB, "plus": 0xBB, "+": 0xBB, "equals": 0xBB,
            "-": 0xBD, "minus": 0xBD,
            ",": 0xBC, "comma": 0xBC, ".": 0xBE, "period": 0xBE, "dot": 0xBE,
            "/": 0xBF, "slash": 0xBF, ";": 0xBA, "semicolon": 0xBA, "'": 0xDE,
            "[": 0xDB, "]": 0xDD, "\\": 0xDC, "backslash": 0xDC,
        }
        seq = [str(k).lower().strip() for k in keys if str(k).strip()]
        mods = [k for k in seq if k in ("ctrl", "control", "alt", "option", "shift", "win", "windows", "meta", "super", "cmd", "command")]
        rest = [k for k in seq if k not in mods]
        norm_mods = {"ctrl" if m in ("ctrl", "control") else "alt" if m in ("alt", "option") else "win" if m in ("win", "windows", "meta", "super", "cmd", "command") else m for m in mods}
        # RC39: Allow all PDF shortcuts directly — use native LockWorkStation() for Win+L
        # because Windows intercepts user-mode SendInput Win+L.
        if norm_mods == {"win"} and rest == ["l"]:
            from .pointer import check
            check()
            return bool(self.user32.LockWorkStation())
        # Ctrl+Alt+Delete (SAS) is reserved by Windows kernel for physical keyboards
        if norm_mods == {"ctrl", "alt"} and rest in (["delete"], ["del"]):
            return False
        try:
            if mods and not rest:
                for m in mods:
                    self._tap(vkmap[m])
                return True
            for m in mods:
                self._send(vkmap[m])
            for k in rest:
                self.pointer.guard(h)
                vk = vkmap.get(k)
                if vk is None and len(k) == 1 and k.isascii():
                    vk = ord(k.upper())
                if vk:
                    self._tap(vk)
        finally:
            if rest:
                for m in reversed(mods):
                    self._send(vkmap[m], up=True)
        return True

    def release_modifiers(self) -> None:
        """Joyride/Skydive safety: release all modifier VKs so stop/cancel never leaves stuck keys."""
        for vk in (0x11, 0x12, 0x10, 0x5B, 0x5C, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5):
            try:
                self._send(vk, up=True)
            except Exception:
                pass

    def scroll_content(self,h,direction):
        from .pointer import glide
        self.activate(h)
        l,t,r,b=self.pointer.bounds(h)
        point=(l+(r-l)*2//3,t+(b-t)*3//5)
        self.uncover(point)
        glide(self.pointer.read,self.user32.SetCursorPos,point,lambda:self.pointer.owner(h),lambda:self.pointer.guard(h),"scroll content")
        self.pointer.guard(h)
        if not self.pointer.owner(h):return False
        self.user32.mouse_event(0x800,0,0,-360 if direction=="down" else 360,0)
        return True

    def scroll(self, direction: str, amount: int = 3) -> bool:
        from .pointer import center,glide
        h=self._target_hwnd()
        self.activate(h)
        if not self.pointer.owner(h):
            glide(self.pointer.read,self.user32.SetCursorPos,center(self.pointer.bounds(h)),
                  lambda:self.pointer.owner(h),lambda:self.pointer.guard(h),"scroll area")
        self.pointer.guard(h)
        delta = -120 * max(1, amount) if direction == "down" else 120 * max(1, amount)
        self.user32.mouse_event(0x0800, 0, 0, delta, 0)       # MOUSEEVENTF_WHEEL
        return True

    def screenshot_png(self) -> bytes | None:
        """Foreground screenshot via Pillow ImageGrab; refused on private
        messaging, banking, auth, or incognito windows; password rects masked."""
        try:
            from .privacy import is_sensitive_surface
            from .screen import ScreenState
            fg = self._fg()
            if fg:
                probe = ScreenState(app=self._proc_image(fg), window_title=self._title(fg))
                if is_sensitive_surface(probe):
                    return None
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
            # RC5 log: installed_check TIMEOUT 8s (Get-StartApps scan).
            # Never scan inside a command: use disk cache, refresh async.
            self._refresh_installed_async()
            for _ in range(125):
                if self._installed_cache is not None:break
                time.sleep(.02)
            if self._installed_cache is None:return None
        elif not self._installed_cache:
            self._refresh_installed_async()
        from .targeting import resolve_app
        valid={label:path for label,path in (self._installed_cache or {}).items()
               if path.startswith("shell:AppsFolder") or (os.path.isfile(path) and path.lower().endswith((".lnk",".exe")))}
        return resolve_app(name,valid)

    def _installed_cache_file(self) -> str:
        base = os.environ.get("LocalAppData", "")
        return os.path.join(base, "SkyDost", "installed-apps.json") if base else ""

    def _load_installed_disk_cache(self) -> None:
        try:
            import json
            path = self._installed_cache_file()
            if path and os.path.exists(path):
                with open(path, encoding="utf-8") as fh:
                    data = json.load(fh)
                self._installed_cache = dict(data.get("apps") or {})
                if time.time() - float(data.get("at") or 0) > 86400:
                    self._refresh_installed_async()
                return
        except Exception:
            pass
        self._refresh_installed_async()

    def _refresh_installed_async(self) -> None:
        if self._installed_refreshing:
            return
        self._installed_refreshing = True
        def work():
            try:
                apps = self._scan_installed()
                if apps:
                    self._installed_cache = apps
                    try:
                        import json
                        path = self._installed_cache_file()
                        os.makedirs(os.path.dirname(path), exist_ok=True)
                        with open(path, "w", encoding="utf-8") as fh:
                            json.dump({"at": time.time(), "apps": apps}, fh)
                    except Exception:
                        pass
            finally:
                self._installed_refreshing = False
        import threading
        threading.Thread(target=work, daemon=True,
                         name="skydost-installed-scan").start()

    def chrome_tabs(self) -> list:
        return self._cdp().targets(timeout=0.8)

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
        for env in ("OneDrive","OneDriveCommercial"):
            if os.environ.get(env):roots.append(os.path.join(os.environ[env],"Desktop"))
        for root in roots:
            try:
                for dirpath, _dirs, files in os.walk(root):
                    for fn in files:
                        if fn.lower().endswith((".lnk", ".exe")):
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
                                        pass  # an install directory is not an executable
                            except OSError:
                                continue
                except OSError:
                    continue
        except Exception:
            pass
        try:  # UWP / Store apps (LinkedIn, WhatsApp, Spotify...)
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ForEach-Object { $_.Name + '|' + $_.AppID }"],
                capture_output=True, encoding="utf-8", errors="replace", timeout=8,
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
                from .pointer import check
                check()
                os.startfile(launch)  # noqa: S606 - Windows shell
                return True
            self.launch(launch)
            return True
        except Exception:
            return False

    def open_settings(self, page: str = "") -> bool:
        try:
            from .pointer import check
            check()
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

    # ------------------------------------------------- RC7 universal
    def _browser_port(self, kind):
        from .cdp import pick_free_port
        from .universal import BROWSERS
        base = os.environ.get("LocalAppData", "")
        path = os.path.join(base, "SkyDost", BROWSERS[kind]["port_file"]) if base else ""
        try:
            with open(path, encoding="utf-8") as fh:
                return pick_free_port(int(fh.read().strip() or 9223))
        except Exception:
            port = pick_free_port(9223 if kind == "brave" else 9224)
            try:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as fh: fh.write(str(port))
            except Exception: pass
            return port

    def discover_apps(self):
        """All installed apps: Start Menu/Desktop/App Paths/Uninstall/UWP
        (the installed scan) + catalog apps."""
        out = {}
        try:
            out.update(self._scan_installed())
        except Exception:
            pass
        for k, v in APPS.items():
            out.setdefault(v[2], v[0][0])
        return out

    def browser_path(self, kind):
        if kind == "chrome": return self.chrome_path()
        rel = {"brave": os.path.join("BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
               "edge": os.path.join("Microsoft", "Edge", "Application", "msedge.exe"),
               "firefox": os.path.join("Mozilla Firefox", "firefox.exe")}.get(kind, "")
        exe = {"brave": "brave.exe", "edge": "msedge.exe", "firefox": "firefox.exe"}.get(kind, "")
        for env in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData"):
            b = os.environ.get(env)
            if b and os.path.exists(os.path.join(b, rel)):
                return os.path.join(b, rel)
        try:
            import winreg
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(hive, "SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths\\" + exe) as k:
                        p = winreg.QueryValue(k, None)
                        if p and os.path.exists(p): return p
                except OSError: pass
        except ImportError: pass
        return shutil.which(exe.replace(".exe", ""))

    def browser_running(self, kind):
        if kind == "chrome": return self.chrome_running()
        from .universal import BROWSERS
        return self.process_running(BROWSERS[kind]["exe"])

    def edge_browser(self,h):
        if not h or self._target_hwnd()!=h or self._proc_image(h)!='msedge.exe':return False
        if 'Microsoft Edge' in self._title(h):return True
        return any(e.role in ('Edit','ComboBox') and any(v in e.name.lower() for v in ('address','url bar','web address')) for e in self._uia_elements(170,toolbar=True)[0]) and self._target_hwnd()==h

    def focus_browser(self, kind):
        if kind == "chrome": return self.focus_chrome()
        from .universal import BROWSERS
        return self.focus_app(BROWSERS[kind]["exe"])

    def browser_title(self, kind):
        if kind == "chrome": return self.chrome_title()
        self.focus_browser(kind)
        fg = self._target_hwnd()
        return self._title(fg) if fg else ""

    def browser_profiles(self, kind):
        if kind == "chrome": return self.chrome_profiles()
        cache = getattr(self, '_bprof_cache', None)
        if cache is None: cache = self._bprof_cache = {}
        hit = cache.get(kind)
        if hit and time.monotonic() - hit[0] < 60:
            return hit[1]
        from .screen import parse_local_state
        from .universal import BROWSERS
        base = os.environ.get("LocalAppData", "")
        if not base or kind == "firefox": return []
        try:
            import json
            path = os.path.join(base, BROWSERS[kind]["user_data"], "Local State")
            with open(path, encoding="utf-8") as fh:
                out = parse_local_state(json.load(fh))
            cache[kind] = (time.monotonic(), out)
            return out
        except Exception:
            return hit[1] if hit else []

    def launch_browser(self, kind, profile_dir="", url=""):
        if kind == "chrome": return self.launch_chrome(profile_dir, url)
        path = self.browser_path(kind)
        if not path: return False
        from .universal import BROWSERS
        args = []
        if BROWSERS[kind]["chromium"]:
            if profile_dir: args.append(f"--profile-directory={profile_dir}")
            self._cdp_port = self._browser_port(kind)
            args += ["--no-first-run", "--force-renderer-accessibility",
                     f"--remote-debugging-port={self._cdp_port}",
                     "--remote-debugging-address=127.0.0.1"]
        elif profile_dir:
            args += ["-P", profile_dir]
        if url: args.append(url)
        self.launch(path, args)
        return True

    def navigate_browser(self, kind, url):
        if kind == "chrome": return self.navigate_current_tab(url)
        from .universal import BROWSERS
        h=self._target_hwnd()
        if not h or self._proc_image(h)!=BROWSERS[kind]['exe']:return False
        self.activate(h)
        if BROWSERS[kind]['chromium']:
            self._cdp_port=self._browser_port(kind)
            try:
                if self._cdp().navigate(url,self._title(h)):return True
            except Exception:pass
        return self.address_navigation(h,url)

    def pointer_click(self, x: int, y: int, button: str = "left", count: int = 1) -> bool:
        """Smooth cubic glide (virtual desktop coords) followed by mouse click(s)."""
        from .pointer import glide, check
        h = self._target_hwnd()
        if h:
            self.activate(h)
        target = (int(x), int(y))
        def _guard():
            check()
        glide(self.pointer.read, self.user32.SetCursorPos, target, lambda: True, _guard,
              f"pointer_click {target}")
        down, up = (8, 16) if button == "right" else (2, 4)
        for i in range(max(1, min(2, int(count or 1)))):
            if i:
                time.sleep(0.06)
            check()
            try:
                self.user32.mouse_event(down, 0, 0, 0, 0)
            finally:
                self.user32.mouse_event(up, 0, 0, 0, 0)
        return True

    def focus_window_by_name(self, name: str) -> bool:
        """Bring any visible window matching app key or title substring to front."""
        want = str(name or "").strip().lower()
        if not want:
            return bool(self._target_hwnd())
        if want in APPS:
            if want == "chrome":
                return self.focus_chrome()
            if want in ("brave", "edge", "firefox"):
                return self.focus_browser(want)
            return self.focus_app(APPS[want][1])
        found = []
        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb(hwnd, _lp):
            if self.user32.IsWindowVisible(hwnd) and not self._own(hwnd) and not self._is_cloaked(hwnd):
                ttl = self._title(hwnd).lower()
                img = self._proc_image(hwnd).lower()
                if want in ttl or want in img:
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

    def drag(self,*args):
        raise PlatformError('A safe drag path could not be verified. Please drag manually.')

    def universal_action(self,action,state=None):
        st=state or self.screen_state(True)
        self.activate(st.hwnd)
        a=action.get("action")
        if a in ("draw","drag","copy_file"):
            return False,"I cannot verify a safe drag or drop destination. Please complete this manually."
        seq=self.user32.GetClipboardSequenceNumber()
        ok,msg=self._perform_action(action,st)
        if not ok:return False,msg
        if a in ("copy","editor_cut"):
            time.sleep(.08)
            if self.user32.GetClipboardSequenceNumber()!=seq:return True,msg
            return True,"Sent "+("Ctrl+C" if a=="copy" else "Ctrl+X")+" to the active window."
        if a in ("editor_select_all","paste","editor_undo","editor_redo","editor_clear",
                 "editor_print","editor_zoom","editor_new","format","media_toggle","key",
                 "shortcut","pointer_click","window_focus"):
            return True,msg
        time.sleep(.17)
        now=self.screen_state(True)
        if now.hwnd!=st.hwnd:return False,"The window changed. Please check the active app."
        changed=now.text_blob()!=st.text_blob() or now.doc_text!=st.doc_text
        if a=="editor_save_as":changed=action["text"].lower() in now.window_title.lower()
        if a=="editor_save":changed=st.window_title.startswith("*") and not now.window_title.startswith("*")
        if a=="editor_replace":changed=st.doc_text!=now.doc_text and action["text"] in now.doc_text
        return (True,msg) if changed else (False,"I could not verify the requested change. Check the screen before repeating.")

    def _perform_action(self, action, state=None):
        """Generic primitives on ANY live window: UIA element click,
        keyboard shortcuts, typing, pointer/drag. Verify by re-reading."""
        act = action.get("action", "")
        st = state or self.screen_state(True)
        from .screen import find_element, page_elements
        els = page_elements(st.elements)
        def click_named(name):
            el = find_element(els, name)
            return bool(el and self.click_element(el))
        if act == "calculate":
            for tok in (action["a"], action["op"], action["b"], "="):
                click_named(str(tok)) or self.type_text(str(tok))
            time.sleep(0.4)
            st2 = self.screen_state(True)
            return (True, f"Calculated in Calculator: {st2.text_blob()[:120]}")
        if act == "draw":
            click_named(action.get("shape", "line").title())
            fg = self._target_hwnd()
            class RECT(ctypes.Structure):
                _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long),
                            ("r", ctypes.c_long), ("b", ctypes.c_long)]
            rc = RECT(); self.user32.GetWindowRect(fg, ctypes.byref(rc))
            ok = self.drag(rc.l+180, rc.t+220, rc.l+420, rc.t+420)
            return (ok, f"Drew a {action.get('shape','line')} on the canvas.")
        if act in ("rename_file", "copy_file"):
            el = find_element(els, action.get("target", ""))
            if el is None:
                return (False, f"I could not see '{action.get('target','')}' in File Explorer.")
            self.click_element(el)
            if act == "rename_file":
                self.press_keys(["f2"]); time.sleep(0.3)
                self.type_text(action.get("text", "")); self._tap(VK["enter"])
                return (True, f"Renamed to '{action.get('text','')}' in File Explorer.")
            self.press_keys(["ctrl", "c"])
            dest = find_element(els, action.get("text", ""))
            if dest is not None:
                self.click_element(dest); time.sleep(0.4)
            self.press_keys(["ctrl", "v"])
            return (True, f"Copied '{action.get('target','')}' to {action.get('text','')}.")
        if act == "meeting":
            names = {"mute": "Mute", "unmute": "Unmute", "join": "Join",
                     "leave": "Leave", "share": "Share", "camera": "Camera"}
            ok = click_named(names.get(action.get("target",""), "Mute"))
            return (ok, f"Meeting {action.get('target','')} "
                        + ("done in the live meeting app." if ok else "button not found."))
        if act == "format":
            keys = {"bold": ["ctrl","b"], "italic": ["ctrl","i"],
                    "underline": ["ctrl","u"]}.get(action.get("target","bold"))
            if keys: self.press_keys(keys)
            else: click_named("Font")
            return (True, f"{action.get('target','bold').title()} applied to the selection.")
        if act == "media_toggle":
            self.media_play_pause()
            return (True, "Media play/pause toggled in the live app.")
        if act == "key":
            keys = list(action.get("keys") or ())
            if not keys: return (False, "No keys specified.")
            ok = self.press_keys(keys)
            if not ok and [k.lower() for k in keys] in (["ctrl", "alt", "delete"], ["ctrl", "alt", "del"]):
                return (False, "Windows reserves Ctrl+Alt+Delete for physical keyboards (blocked by OS SendInput security).")
            return (ok, f"Pressed {'+'.join(k.title() for k in keys)}." if ok else f"Could not press {'+'.join(k.title() for k in keys)}.")
        if act == "shortcut":
            keys = list(action.get("keys") or ())
            if not keys:
                return (False, "No shortcut keys specified.")
            if action.get("os_note") == "SAS_BLOCKED":
                return (False, "Windows reserves Ctrl+Alt+Delete (Security Options) for physical keyboards; use Task Manager (Ctrl+Shift+Esc) or Lock PC (Win+L) directly.")
            ok = self.press_keys(keys)
            if not ok:
                return (False, f"Shortcut {'+'.join(k.title() for k in keys)} was not accepted.")
            return (True, f"Ran {action.get('label') or '+'.join(k.title() for k in keys)} ({'+'.join(k.title() for k in keys)}).")
        if act == "pointer_click":
            ok = self.pointer_click(int(action["x"]), int(action["y"]), action.get("button", "left"), int(action.get("count", 1)))
            return (ok, f"Clicked at ({action['x']}, {action['y']}).")
        if act == "window_focus":
            ok = self.focus_window_by_name(action.get("app", ""))
            return (ok, f"Focused {action.get('app') or 'active window'}." if ok else f"Could not find window '{action.get('app','')}'.")
        if act.startswith("editor_") or act in ("copy", "paste"):
            return self._editor_action(action, st)
        if act == "click":
            el = find_element(els, action.get("target", ""))
            if el is None:
                return (False, f"I could not see '{action.get('target','')}' on screen.")
            ok=self.click_element(el,action.get("button") or "left")
            time.sleep(.35)
            after=self.screen_state(True)
            changed=state and (after.tab_url!=state.tab_url or after.window_title!=state.window_title or after.text_blob()!=state.text_blob())
            return (True,"The visible control changed.") if ok and changed else (False,"The click had no verifiable effect.")
        if act == "drag":
            a = find_element(els, action.get("target", ""))
            b = find_element(els, action.get("text", ""))
            if a is None or b is None or len(a.rect) != 4 or len(b.rect) != 4:
                return (False, "I could not see both drag points on screen.")
            ok = self.drag((a.rect[0]+a.rect[2])//2, (a.rect[1]+a.rect[3])//2,
                           (b.rect[0]+b.rect[2])//2, (b.rect[1]+b.rect[3])//2)
            return (ok, "Dragged in the live app.")
        return (False, f"'{act}' is not available in the live app.")

    def _editor_action(self, action, st):
        act = action.get("action", "")
        if act == "editor_save":
            self.press_keys(["ctrl", "s"]); time.sleep(0.6)
            st2 = self.screen_state(True)
            if "save as" in st2.text_blob().lower():
                return (False, "untitled: ask filename")
            return (True, "Saved the document.")
        if act == "editor_save_as":
            self.press_keys(["ctrl", "shift", "s"]); time.sleep(0.7)
            self.require_field("save")
            self.type_text(action.get("text", "notes.txt")); self._tap(VK["enter"])
            time.sleep(0.5)
            return (True, f"Saved as {action.get('text','notes.txt')}.")
        if act == "editor_find":
            if st.app.lower()!="notepad.exe":return False,"Use the active app's search field."
            self.press_keys(["ctrl", "f"]); time.sleep(0.4)
            self.require_field("find")
            self.type_text(action.get("target", "")); self._tap(VK["enter"])
            time.sleep(0.4)
            found = action.get("target","").lower() in (st.doc_text or "").lower()
            return (found, f"Found '{action.get('target','')}' in the document."
                    if found else f"'{action.get('target','')}' was not found in the document.")
        if act == "editor_replace":
            self.press_keys(["ctrl", "h"]); time.sleep(0.5)
            self.require_field("find")
            self.type_text(action.get("target", ""))
            self.press_keys(["tab"]); self.require_field("replace"); self.type_text(action.get("text", ""))
            self.press_keys(["alt", "a"]); time.sleep(0.5)
            return (True, "Replace all done in the document.")
        if act == "editor_select_all":
            self.press_keys(["ctrl", "a"]); return (True, "Selected all text.")
        if act == "copy":
            self.press_keys(["ctrl", "c"]); return (True, "Copied the selected text.")
        if act == "editor_cut":
            self.press_keys(["ctrl", "x"]); return (True, "Cut the selected text.")
        if act == "editor_clear":
            self.press_keys(["ctrl", "a"]); time.sleep(0.05); self.press_keys(["backspace"]); return (True, "Cleared the text field.")
        if act == "editor_print":
            self.press_keys(["ctrl", "p"]); return (True, "Opened Print dialog.")
        if act == "paste":
            self.press_keys(["ctrl", "v"]); return (True, "Pasted from the clipboard.")
        if act == "editor_new":
            self.press_keys(["ctrl", "n"]); return (True, "New file is open.")
        if act == "editor_wrap":
            click = None
            from .screen import find_element, page_elements
            el = find_element(page_elements(st.elements), "word wrap")
            if el is not None: self.click_element(el)
            return (True, "Word wrap toggled.")
        if act == "editor_zoom":
            d = action.get("dir", "in")
            self.press_keys(["ctrl", "0"] if d == "reset" else
                            ["ctrl", "="] if d == "in" else ["ctrl", "-"])
            return (True, "Zoom changed.")
        if act == "editor_undo":
            self.press_keys(["ctrl", "z"]); return (True, "Undone.")
        if act == "editor_redo":
            self.press_keys(["ctrl", "y"]); return (True, "Redone.")
        return (False, "not available in the live app")

    def fetch(self, url: str, timeout: float) -> str:
        import gzip
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
            "Accept-Encoding": "gzip",
            "Accept-Language": "en-US,en;q=0.9", "Cookie": "CONSENT=YES+1"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read(1_800_000)
            if (r.headers.get("Content-Encoding") or "").lower() == "gzip":
                try: raw = gzip.decompress(raw)
                except Exception: pass
            return raw.decode("utf-8", "replace")
