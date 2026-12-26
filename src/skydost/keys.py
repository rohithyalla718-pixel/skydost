"""Reads the keys and settings you already saved with earlier SkyDost versions
(Windows Credential Manager service 'SkyDost', or the DPAPI file under
~/.skydost).  Nothing is ever written next to the code, logged or echoed."""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path

HOME = Path.home() / ".skydost"
SERVICE = "SkyDost"
PROVIDERS = ("gemini", "groq", "openrouter", "openai", "sarvam")
ENV = {"sarvam": ("SARVAM_API_KEY",), "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY", "SKYDOST_API_KEY"),
       "groq": ("GROQ_API_KEY",), "openrouter": ("OPENROUTER_API_KEY",),
       "openai": ("OPENAI_API_KEY",)}


def clean_key(key: str | None) -> str:
    t = str(key or "").strip()
    if t.lower().startswith("bearer "):
        t = t[7:]
    return "".join(t.strip(" \t\r\n\"'`").split())


def detect_provider(key: str) -> str:
    key = clean_key(key)
    if key.startswith("gsk_"): return "groq"
    if key.startswith("AIza"): return "gemini"
    if key.startswith("sk-or-"): return "openrouter"
    if key.startswith("sk-"): return "openai"
    return ""


def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]

    buf = ctypes.create_string_buffer(data, len(data))
    src = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte)))
    dst = Blob()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    ok = fn(ctypes.byref(src), "SkyDost" if protect else None, None, None, None, 0, ctypes.byref(dst))
    if not ok:
        raise OSError("DPAPI failed")
    try:
        return ctypes.string_at(dst.pbData, dst.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(dst.pbData)


class KeyStore:
    def __init__(self, home: Path | None = None) -> None:
        self.home = Path(home) if home else HOME
        self._lock = threading.Lock()
        self._mem: dict[str, str] = {}

    def _dpapi_file(self) -> Path:
        return self.home / "secrets.dpapi"

    def get(self, provider: str) -> str:
        if provider in self._mem:
            return self._mem[provider]
        for name in ENV.get(provider, ()):
            if os.environ.get(name):
                return clean_key(os.environ[name])
        try:
            import keyring
            v = keyring.get_password(SERVICE, provider)
            if v:
                return clean_key(v)
        except Exception:
            pass
        if sys.platform.startswith("win"):
            try:
                raw = self._dpapi_file().read_bytes()
                data = json.loads(_dpapi(raw, False).decode("utf-8"))
                if data.get(provider):
                    return clean_key(data[provider])
            except Exception:
                pass
        return ""

    def set(self, provider: str, key: str) -> str:
        key = clean_key(key)
        with self._lock:
            try:
                import keyring
                keyring.set_password(SERVICE, provider, key)
                if keyring.get_password(SERVICE, provider) == key:
                    return "Windows Credential Manager"
            except Exception:
                pass
            if sys.platform.startswith("win"):
                try:
                    try:
                        data = json.loads(_dpapi(self._dpapi_file().read_bytes(), False))
                    except Exception:
                        data = {}
                    data[provider] = key
                    self.home.mkdir(parents=True, exist_ok=True)
                    self._dpapi_file().write_bytes(_dpapi(json.dumps(data).encode(), True))
                    return "encrypted file"
                except Exception:
                    pass
            self._mem[provider] = key
            return "memory (this session only)"

    def available(self) -> list[str]:
        return [p for p in PROVIDERS if self.get(p)]


class Prefs:
    """Plain JSON at ~/.skydost/settings.json.  Only our own keys are touched
    (prefixed rc2_), so your existing settings survive untouched."""
    DEFAULTS = {"rc2_same_tab": True, "rc2_topmost": True, "rc3_chrome_profile": ""}

    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else HOME / "settings.json"
        self.data: dict = {}
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}

    def get(self, key: str, default=None):
        return self.data.get(key, self.DEFAULTS.get(key, default))

    def set(self, key: str, value) -> None:
        self.data[key] = value
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=1, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            pass
