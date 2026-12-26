"""SkyDost RC40 — Exact skydost_v2_5_3 continuous Gemini Live voice engine.

Preserves the exact low-latency, high-accuracy voice workflow from skydost_v2_5_3:
- Model: models/gemini-live-1 over BidiGenerateContent WebSocket
- Exact minimal setup payload:
    responseModalities: ["AUDIO"]
    outputAudioTranscription: {}
    systemInstruction: {parts: [{text: ...}]}
  (NO 28-tool schema, NO custom_vocabulary, NO thinking_config,
   NO silence_duration_ms=300 mid-sentence clipping!)
- Continuous 16 kHz mono int16 raw PCM mic streaming (~100ms / 3200-byte chunks)
  with ZERO Focus spectral subtraction / review() / suspect() / pitch_shift /
  Turn.finish(3.8s) blocking gates.
- Non-blocking 24 kHz PCM16LE live playback (_TurnAudioPlayer) with ~100ms slicing
  for instant barge-in cancellation on serverContent.interrupted.
- 30s keepalive pings + exponential backoff reconnects (up to 3 transient drops).
- Exact CMD: extractor (..CMD:, CMD:., literal \n, glued multi-CMD, TCL noise strip),
  press_key -> press, quote stripping, dedup, Win+R -> notepad/calc/mspaint collapse.
- Feeds cleaned commands straight into RC39's Assistant (shortcuts.py, Keys-First ->
  Pointer-Navigate, CDP verified messaging, YouTube next-song check, Privacy Shield).
"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import queue
import re
import threading
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

WS_URL = (
    "wss://generativelanguage.googleapis.com/ws/"
    "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
)
DEFAULT_LIVE_MODEL = "gemini-live-1"
V253_MODEL_ID = "v253-gemini-live-1"

V253_SYSTEM_INSTRUCTION = (
    "You are SkyDost, a fast, natural Telugu/Tenglish/English Windows assistant. "
    "Speak briefly and naturally in the user's language — NEVER read raw CMD syntax or key names aloud. "
    "Output exact single lines starting with CMD: using only: "
    "open_app <any_app>, "
    "web_search <google|youtube|github|amazon|flipkart|bing> <query>, "
    "window <minimize|maximize|restore|focus|close> <name>, "
    'click_name "<label>", choose <number>, click <x> <y>, double_click <x> <y>, right_click <x> <y>, '
    'hotkey <combo>, focus "<title>", type "<text>", scroll <up|down> [n], press <key>, '
    'chat "<exact messaging/youtube command>", or done "<msg>". '
    "When asked to search/play on YouTube or Google, ALWAYS emit CMD: web_search youtube <query> "
    '(or google) — never bare type "<query>". '
    "Select text: CMD: hotkey ctrl+a. Delete text: CMD: hotkey ctrl+a then CMD: press backspace. "
    "Key aliases: snap win+left/right; desktops win+ctrl+d/left/right/f4; clipboard win+v; "
    "emoji win+.; snip win+shift+s; lock win+l; taskmgr ctrl+shift+esc; close alt+f4; "
    "perm-delete shift+delete; incognito ctrl+shift+n incognito; new-folder ctrl+shift+n explorer; "
    "history ctrl+h browser; replace ctrl+h replace; downloads ctrl+j; devtools ctrl+shift+i; "
    "hard-reload ctrl+shift+r; explorer alt+up/p/enter; plain-paste ctrl+shift+v. "
    'For WhatsApp/LinkedIn/Gmail drafts or YouTube next song, emit CMD: chat "<user request>". '
    "When click_name lists numbers, ask which number and emit CMD: choose <number>. Never emit taskkill."
)

# Same voice and model; only the way a command leaves the model differs. A spoken "CMD:" line
# is lost whenever the model words it differently, a function call arrives as data.
V253_TOOL_INSTRUCTION = (
    "You are SkyDost, a fast, natural Telugu/Tenglish/English Windows assistant. "
    "Speak briefly and naturally. Telugu or mixed speech gets a Telugu reply, English gets English. "
    "For EVERY action on the PC, call run_command at once, before speaking, with one short command "
    "exactly as the user would type it, in English or Tenglish, keeping names and message text as spoken. "
    "Examples: open chrome / search lofi songs on youtube / click Subscribe / type hello / "
    "scroll down / click 1st link / click 2nd link / show numbers / click 5 / Alex chat open chey / "
    "Alex ki hi pampu. For several steps, call once per step in order. "
    "Say it worked only if the result is done; otherwise ask the user to check the screen. "
    "Pass yes, send or press enter only when the user just said so. "
    "Answer general questions by speaking, without calling."
)

RUN_COMMAND_TOOL = [{"functionDeclarations": [{
    "name": "run_command",
    "description": "Run one typed SkyDost command on this PC: open, click, type, search, scroll, choose.",
    "parameters": {
        "type": "OBJECT",
        "properties": {"command": {"type": "STRING", "description": "The command, as it would be typed."}},
        "required": ["command"],
    },
}]}]


def needs_user(text: str, state) -> str:
    """A voice-model command must not deliver a chat message or press Send/Pay by itself."""
    t = text.strip()
    if re.match(r'(?i)^click(?:[_ ]name)?\b.*\b(send|pay|delete|purchase|transfer)\b', t):
        return "Please click that button yourself after checking the screen."
    if re.match(r'(?i)^(?:(?:press|hotkey|hit)\s+(?:[a-z]+\+)*)?(?:enter|return)[.!]*$', t):
        from .messaging import is_messaging_surface
        if is_messaging_surface(state):
            return "This is a chat window. Please check the message and press Enter yourself."
    return ""


# Matches CMD: / CMD:. / CMD. / CMD; / CMD- even after leading dots ("..CMD:") or inline splits
_CMD_MARKER_RE = re.compile(
    r"(?:^|[\n\r]+|\.{2,}\s*|(?<=\s))(CMD\s*[:.;\-]+(?:\s*[.\-])*\s*)",
    re.IGNORECASE,
)
_TCL_NOISE_RE = re.compile(
    r'(?:invalid command name|while executing|\("after"\))',
    re.IGNORECASE,
)

_APP_NORMALIZE = {
    "calc": "calculator",
    "calc.exe": "calculator",
    "mspaint": "paint",
    "mspaint.exe": "paint",
    "winword": "word",
    "winword.exe": "word",
    "powerpnt": "powerpoint",
    "powerpnt.exe": "powerpoint",
    "code": "vscode",
    "code.exe": "vscode",
    "msedge": "edge",
    "msedge.exe": "edge",
    "file explorer": "explorer",
    "task manager": "taskmgr",
    "command prompt": "cmd",
    "visual studio code": "vscode",
    "vs code": "vscode",
    "google chrome": "chrome",
}


def _safe_scrub(msg: str, secret: str = "") -> str:
    out = str(msg or "")
    if secret:
        out = out.replace(secret, "[REDACTED_KEY]")
    out = re.sub(r"([?&]key=)[^&\s\"']+", r"\1[REDACTED_KEY]", out)
    try:
        from .privacy import redact_text
        out = redact_text(out)
    except Exception:
        pass
    return out


def load_dotenv_value(var_name: str, env_path: Path | None = None) -> str:
    """Read one key from CWD/.env without mutating global env or logging secrets."""
    p = env_path or (Path.cwd() / ".env")
    if not p.is_file():
        return ""
    try:
        for raw in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.startswith("export "):
                line = line[len("export "):].strip()
            k, v = line.split("=", 1)
            if k.strip() == var_name:
                return v.strip().strip('"').strip("'")
    except OSError:
        return ""
    return ""


def resolve_gemini_key(keys=None, env_path: Path | None = None) -> str:
    """Resolve GEMINI_API_KEY from KeyStore/OS env first, then local .env."""
    if keys is not None and hasattr(keys, "get"):
        val = str(keys.get("gemini") or "").strip()
        if val:
            return val
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "SKYDOST_API_KEY"):
        val = os.environ.get(name, "").strip()
        if val:
            return val
    return load_dotenv_value("GEMINI_API_KEY", env_path)


def check_env_key_shadow(env_path: Path | None = None) -> str:
    """Warn safely (lengths only, never secret text) if OS env var shadows .env."""
    p = env_path or (Path.cwd() / ".env")
    sess = os.environ.get("GEMINI_API_KEY", "").strip()
    if not p.is_file() or not sess:
        return ""
    file_val = load_dotenv_value("GEMINI_API_KEY", p)
    if file_val and file_val != sess:
        return (
            f"Warning: OS env GEMINI_API_KEY (len={len(sess)}) shadows .env GEMINI_API_KEY "
            f"(len={len(file_val)}). Remove-Item Env:GEMINI_API_KEY to use .env."
        )
    return ""


def build_setup_payload(
    *,
    model: str = DEFAULT_LIVE_MODEL,
    system_instruction: str = V253_SYSTEM_INSTRUCTION,
) -> dict:
    """Exact minimal v2.5.3 BidiGenerateContent setup payload."""
    clean_model = str(model or DEFAULT_LIVE_MODEL).strip()
    if clean_model == V253_MODEL_ID:
        clean_model = DEFAULT_LIVE_MODEL
    if not clean_model.startswith("models/"):
        clean_model = f"models/{clean_model}"
    return {
        "setup": {
            "model": clean_model,
            "generationConfig": {"responseModalities": ["AUDIO"]},
            "outputAudioTranscription": {},
            "systemInstruction": {"parts": [{"text": system_instruction}]},
        }
    }


def build_audio_chunk_payload(pcm_bytes: bytes, sample_rate: int = 16000) -> dict:
    return {
        "realtimeInput": {
            "mediaChunks": [
                {
                    "mimeType": f"audio/pcm;rate={int(sample_rate)}",
                    "data": base64.b64encode(pcm_bytes).decode("ascii"),
                }
            ]
        }
    }


def build_audio_stream_end_payload() -> dict:
    return {"realtimeInput": {"audioStreamEnd": True}}


def extract_command_lines(text: str) -> list[str]:
    """Exact v2.5.3 CMD: extractor handling ..CMD:, CMD:., literal \\n, and glued lines."""
    clean = (text or "").replace("\\r\\n", "\n").replace("\\n", "\n").replace("\r\n", "\n").strip()
    clean = re.sub(r"\[BLANK_AUDIO\]|\([^)]*\)|[♪♫]+", " ", clean).strip()
    if not clean:
        return []
    matches = list(_CMD_MARKER_RE.finditer(clean))
    if not matches:
        return []
    out: list[str] = []
    for idx, m in enumerate(matches):
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(clean)
        segment = clean[start:end].splitlines()[0].strip().strip("`").strip()
        segment = _TCL_NOISE_RE.split(segment, maxsplit=1)[0].strip()
        # Strip trailing dot ONLY outside closing quote
        segment = re.sub(r'(["\u201d\'])\s*[.,;]+$', r"\1", segment)
        # Drop lone leading punctuation left by STT
        segment = re.sub(r"^[.:;\-\s]+", "", segment).strip()
        if segment:
            out.append(segment)
    return out


def extract_command_line(text: str) -> str:
    cmds = extract_command_lines(text)
    return cmds[0] if cmds else ""


@dataclass(frozen=True)
class LiveCmd:
    kind: str       # "dispatch" | "done" | "label" | "wait" | "stop" | "hangup"
    text: str       # clean RC39 command string, message text, or ms string
    raw: str
    wait_window: str = ""  # optional app title hint after open_app


def _strip_quotes(val: str) -> str:
    s = val.strip()
    if len(s) >= 2 and (s[0], s[-1]) in (('"', '"'), ("'", "'"), ("“", "”")):
        return s[1:-1]
    return s


def normalize_cmd_line(line: str) -> LiveCmd | None:
    """Normalize one extracted v2.5.3 CMD line into an RC39-ready LiveCmd."""
    s = re.sub(r"(?i)\s+then\s*$", "", str(line or "").strip()).strip()
    if not s:
        return None
    s = re.sub(r"(?i)^press_key\b", "press", s)

    # Terminal / HUD verbs
    if re.fullmatch(r"(?i)(?:stop|hangup)", s):
        return LiveCmd(kind=s.lower(), text="", raw=s)
    m = re.fullmatch(r'(?is)done(?:\s+(.+))?', s)
    if m:
        return LiveCmd(kind="done", text=_strip_quotes(m.group(1) or ""), raw=s)
    m = re.fullmatch(r'(?is)label\s+(.+)', s)
    if m:
        return LiveCmd(kind="label", text=_strip_quotes(m.group(1)), raw=s)
    m = re.fullmatch(r"(?i)wait\s+(\d{1,5})", s)
    if m:
        ms = max(0, min(5000, int(m.group(1))))
        return LiveCmd(kind="wait", text=str(ms), raw=s)
    m = re.fullmatch(r'(?is)chat\s+(.+)', s)
    if m:
        inner = _strip_quotes(m.group(1)).strip()
        return LiveCmd(kind="dispatch", text=inner, raw=s) if inner else None

    # type_exact -> type "..."
    m = re.fullmatch(r'(?is)type_exact\s+(.+)', s)
    if m:
        body = _strip_quotes(m.group(1))
        return LiveCmd(kind="dispatch", text=f'type "{body}"', raw=s)
    m = re.fullmatch(r'(?is)type\s+(.+)', s)
    if m:
        body = _strip_quotes(m.group(1))
        if not body:
            return None
        return LiveCmd(kind="dispatch", text=f'type "{body}"', raw=s)

    # press "Enter" / press Return -> press enter
    m = re.fullmatch(r"(?i)press\s+(.+)", s)
    if m:
        key = _strip_quotes(m.group(1)).strip().lower()
        key = {"return": "enter", "escape": "esc", "del": "delete"}.get(key, key)
        if not key:
            return None
        return LiveCmd(kind="dispatch", text=f"press {key}", raw=s)

    # focus "Notepad" -> window focus Notepad
    m = re.fullmatch(r'(?i)focus\s+(.+)', s)
    if m:
        title = _strip_quotes(m.group(1)).strip()
        return LiveCmd(kind="dispatch", text=f"window focus {title}", raw=s) if title else None

    # open_app <name> / open <name>
    m = re.fullmatch(r"(?i)(?:open_app|open)\s+([A-Za-z0-9_. -]{1,48})", s)
    if m:
        raw_app = m.group(1).strip()
        low = raw_app.lower()
        norm = _APP_NORMALIZE.get(low, low.removesuffix(".exe"))
        norm = _APP_NORMALIZE.get(norm, norm)
        hint = {
            "notepad": "Notepad",
            "calculator": "Calculator",
            "paint": "Paint",
            "explorer": "File Explorer",
            "settings": "Settings",
            "chrome": "Chrome",
            "brave": "Brave",
            "edge": "Edge",
            "vscode": "Visual Studio Code",
        }.get(norm, raw_app)
        return LiveCmd(kind="dispatch", text=f"open_app {norm}", raw=s, wait_window=hint)

    # click <x> <y> / double_click <x> <y> / right_click <x> <y>
    if re.fullmatch(r"(?i)(?:click|double_click|right_click)\s+-?\d{1,5}\s+-?\d{1,5}", s):
        return LiveCmd(kind="dispatch", text=s, raw=s)
    # click <label> (non-numeric) -> click_name "<label>"
    m = re.fullmatch(r'(?i)click\s+(.+)', s)
    if m:
        lbl = _strip_quotes(m.group(1)).strip()
        if lbl and not re.fullmatch(r"-?\d{1,5}\s+-?\d{1,5}", lbl):
            return LiveCmd(kind="dispatch", text=f'click_name "{lbl}"', raw=s)

    # Pass through click_name, web_search, window, choose, hotkey, scroll, and natural phrases
    if re.match(
        r"(?i)(?:click[_ ]name|web_search|window|choose|hotkey|scroll)\b",
        s,
    ):
        return LiveCmd(kind="dispatch", text=s, raw=s)

    # Allow direct shortcut/RC39 command phrases cleanly
    return LiveCmd(kind="dispatch", text=s, raw=s)


def plan_live_commands(raw_cmd_lines: list[str]) -> list[LiveCmd]:
    """Exact v2.5.3 normalization: dedup, guard repeated notepad, collapse Win+R->app."""
    parsed: list[LiveCmd] = []
    seen_notepad_type = False
    for line in raw_cmd_lines:
        cmd = normalize_cmd_line(line)
        if cmd is None:
            continue
        if parsed and cmd.kind == parsed[-1].kind and cmd.text.lower() == parsed[-1].text.lower():
            continue
        m_np = re.fullmatch(r'(?i)type\s+"(notepad(?:\.exe)?)"', cmd.text)
        if m_np:
            prev_texts = [c.text.lower() for c in parsed[-2:]]
            if seen_notepad_type or (not any("win+r" in p or p.startswith("open_app") for p in prev_texts)):
                if seen_notepad_type:
                    continue
            seen_notepad_type = True
        parsed.append(cmd)

    # Collapse exact Win+R -> type "notepad|calc|mspaint" -> press enter into open_app <target>
    optimized: list[LiveCmd] = []
    i = 0
    while i < len(parsed):
        c = parsed[i]
        if (
            c.kind == "dispatch"
            and c.text.lower() in ("hotkey win+r", "hotkey win + r")
            and i + 2 < len(parsed)
            and parsed[i + 2].kind == "dispatch"
            and parsed[i + 2].text.lower() == "press enter"
        ):
            m_run = re.fullmatch(
                r'(?i)type\s+"(notepad|notepad\.exe|calc|calc\.exe|mspaint|mspaint\.exe)"',
                parsed[i + 1].text,
            )
            if m_run:
                target = _APP_NORMALIZE.get(
                    m_run.group(1).lower(),
                    m_run.group(1).lower().removesuffix(".exe"),
                )
                hint = {"notepad": "Notepad", "calculator": "Calculator", "paint": "Paint"}.get(target, target.title())
                optimized.append(LiveCmd(kind="dispatch", text=f"open_app {target}", raw=f"open_app {target}", wait_window=hint))
                i += 3
                continue
        optimized.append(c)
        i += 1
    return optimized


def categorize_live_error(message: str) -> str:
    """Reuse skydive_compat static error categorization without leaking raw keys."""
    low = (message or "").lower()
    if "quota" in low or "1011" in low or "resource_exhausted" in low or "rate_limit" in low:
        return "usage_limit"
    try:
        from .skydive_compat import categorize_service_error
        if "401" in low or "403" in low or "invalid api key" in low or "api_key_invalid" in low:
            return "access"
        cat = categorize_service_error(400, low)
        if cat in ("access", "entitlement", "usage_limit"):
            return cat
    except Exception:
        pass
    return "transient"


class TurnAudioPlayer:
    """Non-blocking per-turn 24 kHz PCM16LE player with instant barge-in cancel."""

    def __init__(self, sample_rate: int = 24000, enabled: bool = True) -> None:
        self.sample_rate = sample_rate
        self.enabled = enabled
        self._q: "queue.Queue[tuple[int, bytes] | None]" = queue.Queue(maxsize=16)
        self._epoch = 0
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if not self.enabled or self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, daemon=True, name="SkyDostV253AudioOut")
        self._thread.start()

    def interrupt(self) -> None:
        with self._lock:
            self._epoch += 1
            while not self._q.empty():
                try:
                    self._q.get_nowait()
                except queue.Empty:
                    break

    def enqueue(self, pcm_bytes: bytes) -> None:
        if not self.enabled or not pcm_bytes:
            return
        with self._lock:
            ep = self._epoch
        try:
            self._q.put_nowait((ep, pcm_bytes))
        except queue.Full:
            pass

    def stop(self) -> None:
        self.interrupt()
        try:
            self._q.put_nowait(None)
        except queue.Full:
            pass
        self._thread = None

    def _run(self) -> None:
        while True:
            item = self._q.get()
            if item is None:
                return
            ep, pcm_bytes = item
            with self._lock:
                if ep != self._epoch:
                    continue
            self._play_chunk(ep, pcm_bytes)

    def _play_chunk(self, ep: int, pcm_bytes: bytes) -> None:
        try:
            import sounddevice as sd  # type: ignore

            step = 4800  # ~100ms slice at 24 kHz mono int16 for responsive barge-in
            with sd.RawOutputStream(samplerate=self.sample_rate, channels=1, dtype="int16") as stream:
                for pos in range(0, len(pcm_bytes), step):
                    with self._lock:
                        if ep != self._epoch:
                            return
                    stream.write(pcm_bytes[pos:pos + step])
            return
        except Exception:
            pass
        try:
            import winsound

            buf = io.BytesIO()
            with wave.open(buf, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(self.sample_rate)
                wf.writeframes(pcm_bytes)
            with self._lock:
                if ep != self._epoch:
                    return
            winsound.PlaySound(buf.getvalue(), winsound.SND_MEMORY)
        except Exception:
            pass


class V253LiveController:
    """Persistent continuous Gemini Live (v2.5.3) session controller for RC40.

    Streams raw 16 kHz mono PCM continuously over one BidiGenerateContent
    WebSocket, plays native 24 kHz PCM replies with barge-in, and routes every
    emitted CMD: line directly into RC39's Assistant without Focus/review/suspect
    rejection gates.
    """

    def __init__(
        self,
        *,
        get_api_key_fn: Callable[[], str],
        on_commands: Callable[[list[LiveCmd], str], None],
        on_event: Callable[[str, dict], None] | None = None,
        system_instruction: str = V253_SYSTEM_INSTRUCTION,
        model: str = DEFAULT_LIVE_MODEL,
        play_audio: bool = True,
        max_session_sec: int = 600,
        max_reconnects: int = 3,
        ws_connect: Callable | None = None,
        on_tool: Callable[[str], dict] | None = None,
    ) -> None:
        self.get_api_key_fn = get_api_key_fn
        self.on_commands = on_commands
        self.on_tool = on_tool
        self.on_event = on_event or (lambda _k, _d: None)
        self.system_instruction = system_instruction
        self.model = model
        self.play_audio = play_audio
        self.max_session_sec = max(30, int(max_session_sec))
        self.max_reconnects = max(0, int(max_reconnects))
        self._ws_connect = ws_connect
        self._stop_evt = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._player = TurnAudioPlayer(sample_rate=24000, enabled=play_audio)
        self.last_error: str = ""
        self.last_error_category: str = ""

    @property
    def active(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive() and not self._stop_evt.is_set()

    def start(self, *, mic: bool = True, audio_q: "queue.Queue[bytes | None] | None" = None) -> bool:
        with self._lock:
            if self._thread is not None and self._thread.is_alive() and not self._stop_evt.is_set():
                return False
            key = str(self.get_api_key_fn() or "").strip()
            if not key:
                self.last_error = "Missing GEMINI_API_KEY for continuous Gemini Live mode."
                self.last_error_category = "access"
                self.on_event("v253_error", {"category": "access", "message": self.last_error})
                return False
            self._stop_evt = threading.Event()
            self.last_error = ""
            self.last_error_category = ""
            self._player = TurnAudioPlayer(sample_rate=24000, enabled=self.play_audio)
            self._player.start()
            stop_evt = self._stop_evt
            self._thread = threading.Thread(
                target=self._run_thread,
                args=(key, stop_evt, mic, audio_q),
                daemon=True,
                name="SkyDost-v253-live",
            )
            self._thread.start()
        return True

    def stop(self) -> None:
        self._stop_evt.set()
        self._player.stop()
        with self._lock:
            th = self._thread
        if th is not None and th is not threading.current_thread():
            th.join(timeout=1.5)
        with self._lock:
            if self._thread is th:
                self._thread = None

    def interrupt_audio(self) -> None:
        self._player.interrupt()

    def _run_thread(
        self,
        key: str,
        stop_evt: threading.Event,
        mic: bool,
        external_audio_q: "queue.Queue[bytes | None] | None",
    ) -> None:
        try:
            asyncio.run(self._run_session(key, stop_evt, mic, external_audio_q))
        except Exception as exc:
            cat = categorize_live_error(str(exc))
            safe_msg = _safe_scrub(str(exc), key)
            self.last_error = safe_msg
            self.last_error_category = cat
            self.on_event("v253_error", {"category": cat, "message": safe_msg})
        finally:
            stop_evt.set()
            self._player.stop()
            self.on_event("v253_state", {"state": "Rest"})

    async def _run_session(
        self,
        key: str,
        stop_evt: threading.Event,
        mic: bool,
        external_audio_q: "queue.Queue[bytes | None] | None",
    ) -> None:
        ws_connect = self._ws_connect
        if ws_connect is None:
            import websockets  # type: ignore
            ws_connect = websockets.connect

        audio_q: "queue.Queue[bytes | None]" = external_audio_q or queue.Queue(maxsize=256)
        turn_buf: list[str] = []
        turn_pcm = bytearray()
        dispatch_lock = threading.Lock()
        dispatch_q: "queue.Queue[tuple[list[LiveCmd], str] | None]" = queue.Queue(maxsize=32)

        def _dispatch_worker() -> None:
            while True:
                item = dispatch_q.get()
                if item is None:
                    return
                cmds_w, raw_w = item
                with dispatch_lock:
                    self.on_event("v253_state", {"state": "Working"})
                    try:
                        self.on_commands(cmds_w, raw_w)
                    except Exception as exc:
                        self.on_event("sys", {"text": f"Dispatch error: {_safe_scrub(str(exc), key)}"})
                    finally:
                        if not stop_evt.is_set():
                            self.on_event("v253_state", {"state": "Listening"})
                if any(c.kind in ("stop", "hangup") for c in cmds_w):
                    stop_evt.set()

        dispatch_thread = threading.Thread(target=_dispatch_worker, daemon=True, name="SkyDostV253Dispatch")
        dispatch_thread.start()
        session_deadline = time.monotonic() + self.max_session_sec

        try:
            from .voice_meter import VoiceSpectrum
            spectrum = VoiceSpectrum(16_000)
        except Exception:
            spectrum = None

        if mic and external_audio_q is None:
            def mic_worker() -> None:
                try:
                    import sounddevice as sd  # type: ignore
                    with sd.RawInputStream(samplerate=16000, channels=1, dtype="int16", blocksize=1600) as stream:
                        while not stop_evt.is_set():
                            data, _ = stream.read(1600)
                            chunk = bytes(data)
                            if spectrum is not None:
                                try:
                                    bands = spectrum.add(chunk)
                                    if bands is not None:
                                        self.on_event("audio_levels", {"bands": bands})
                                except Exception:
                                    pass
                            try:
                                audio_q.put_nowait(chunk)
                            except queue.Full:
                                pass
                except Exception as exc:
                    self.on_event("sys", {"text": f"Mic warning: {_safe_scrub(str(exc), key)}"})

            threading.Thread(target=mic_worker, daemon=True, name="skydost-v253-mic-16k").start()

        url = f"{WS_URL}?key={key}"
        setup_msg = build_setup_payload(model=self.model, system_instruction=self.system_instruction)
        if self.on_tool is not None:
            setup_msg["setup"]["systemInstruction"] = {"parts": [{"text": V253_TOOL_INSTRUCTION}]}
            setup_msg["setup"]["tools"] = RUN_COMMAND_TOOL
        tool_used = [False]
        tool_tasks: set = set()
        tool_lock = asyncio.Lock()

        async def run_tools(ws, calls) -> None:
            replies = []
            async with tool_lock:  # steps of one request run in order
                failed = False
                for call in calls:
                    command = str((call.get("args") or {}).get("command") or "").strip()
                    if call.get("name") != "run_command" or not command:
                        result = {"outcome": "failed"}
                    elif failed or stop_evt.is_set():
                        result = {"outcome": "skipped"}
                    else:
                        try:
                            result = await asyncio.get_running_loop().run_in_executor(None, self.on_tool, command)
                        except Exception as exc:
                            result = {"outcome": "failed"}
                            self.on_event("sys", {"text": f"Dispatch error: {_safe_scrub(str(exc), key)}"})
                    failed = failed or result.get("outcome") != "done"
                    replies.append({"id": call.get("id", ""), "name": call.get("name", ""), "response": result})
            try:
                await ws.send(json.dumps({"toolResponse": {"functionResponses": replies}}))
            except Exception:
                pass

        def flush_turn() -> None:
            raw = "".join(turn_buf).strip()
            turn_buf.clear()
            if turn_pcm:
                self._player.enqueue(bytes(turn_pcm))
                turn_pcm.clear()
            used, tool_used[0] = tool_used[0], False
            if not raw or used:  # already run through the function call
                return
            lines = extract_command_lines(raw)
            if not lines:
                self.on_event("v253_transcript", {"text": raw, "has_cmd": False})
                return
            cmds = plan_live_commands(lines)
            if not cmds:
                return
            try:
                dispatch_q.put_nowait((cmds, raw))
            except queue.Full:
                self.on_event("sys", {"text": "Command queue busy; dropping duplicate turn."})

        async def send_loop(ws) -> None:
            while not stop_evt.is_set():
                try:
                    chunk = audio_q.get_nowait()
                except queue.Empty:
                    await asyncio.sleep(0.02)
                    continue
                if chunk is None:
                    try:
                        await ws.send(json.dumps(build_audio_stream_end_payload()))
                    except Exception:
                        pass
                    return
                try:
                    await ws.send(json.dumps(build_audio_chunk_payload(chunk, 16000)))
                except Exception:
                    return

        async def recv_loop(ws) -> None:
            while not stop_evt.is_set():
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=0.5)
                except asyncio.TimeoutError:
                    continue
                except Exception as exc:
                    if not stop_evt.is_set():
                        cat = categorize_live_error(str(exc))
                        safe_msg = _safe_scrub(str(exc), key)
                        self.last_error = safe_msg
                        self.last_error_category = cat
                        if cat in ("usage_limit", "access", "entitlement"):
                            self.on_event("v253_error", {"category": cat, "message": safe_msg})
                            stop_evt.set()
                    return
                try:
                    text_raw = raw.decode("utf-8", errors="replace") if isinstance(raw, (bytes, bytearray)) else raw
                    msg = json.loads(text_raw)
                except Exception:
                    continue
                if not isinstance(msg, dict):
                    continue
                if msg.get("error"):
                    err_s = _safe_scrub(json.dumps(msg["error"])[:300], key)
                    cat = categorize_live_error(err_s)
                    self.last_error = err_s
                    self.last_error_category = cat
                    self.on_event("v253_error", {"category": cat, "message": err_s})
                    if cat in ("usage_limit", "access", "entitlement"):
                        stop_evt.set()
                    return
                if msg.get("goAway"):
                    return
                calls = (msg.get("toolCall") or {}).get("functionCalls") or []
                if calls and self.on_tool is not None:
                    tool_used[0] = True
                    task = asyncio.create_task(run_tools(ws, list(calls)))
                    tool_tasks.add(task)
                    task.add_done_callback(tool_tasks.discard)
                    continue
                sc = msg.get("serverContent") or {}
                if sc.get("interrupted"):
                    turn_buf.clear()
                    turn_pcm.clear()
                    self._player.interrupt()
                    continue
                model_turn = sc.get("modelTurn") or {}
                for part in model_turn.get("parts") or []:
                    if not isinstance(part, dict) or part.get("thought"):
                        continue
                    if part.get("text"):
                        turn_buf.append(str(part["text"]))
                        self.on_event("v253_transcript", {"text": "".join(turn_buf).strip(), "streaming": True})
                    inline = part.get("inlineData") or {}
                    if inline.get("data"):
                        try:
                            turn_pcm.extend(base64.b64decode(inline["data"]))
                        except Exception:
                            pass
                out_tx = (sc.get("outputTranscription") or {}).get("text") or ""
                if out_tx:
                    turn_buf.append(str(out_tx))
                    self.on_event("v253_transcript", {"text": "".join(turn_buf).strip(), "streaming": True})
                if sc.get("turnComplete") and not stop_evt.is_set():
                    flush_turn()

        attempt = 0
        while not stop_evt.is_set() and time.monotonic() < session_deadline:
            should_retry = False
            try:
                connect_kwargs = {"ping_interval": 30, "ping_timeout": 20} if self._ws_connect is None else {}
                async with ws_connect(url, **connect_kwargs) as ws:
                    await ws.send(json.dumps(setup_msg))
                    attempt = 0
                    self.on_event("v253_state", {"state": "Listening"})
                    self.on_event("fallback", {"text": "Gemini Live (v2.5.3) active — speak now"})
                    tasks = [asyncio.create_task(send_loop(ws)), asyncio.create_task(recv_loop(ws))]
                    done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                    for t in pending:
                        t.cancel()
                    await asyncio.gather(*pending, return_exceptions=True)
                    for t in done:
                        if not t.cancelled():
                            exc = t.exception()
                            if exc is not None:
                                cat = categorize_live_error(str(exc))
                                safe_msg = _safe_scrub(str(exc), key)
                                self.last_error = safe_msg
                                self.last_error_category = cat
                                if cat in ("usage_limit", "access", "entitlement"):
                                    self.on_event("v253_error", {"category": cat, "message": safe_msg})
                                    stop_evt.set()
                                else:
                                    should_retry = True
                    # If recv_loop returned cleanly on goAway/drop while not stopped, retry cleanly
                    if not stop_evt.is_set() and self.last_error_category not in ("usage_limit", "access", "entitlement"):
                        should_retry = True
            except asyncio.CancelledError:
                break
            except Exception as exc:
                cat = categorize_live_error(str(exc))
                safe_msg = _safe_scrub(str(exc), key)
                self.last_error = safe_msg
                self.last_error_category = cat
                if cat in ("usage_limit", "access", "entitlement"):
                    self.on_event("v253_error", {"category": cat, "message": safe_msg})
                    break
                should_retry = True
            if should_retry and not stop_evt.is_set() and attempt < self.max_reconnects and time.monotonic() < session_deadline:
                attempt += 1
                wait_s = float(2 ** (attempt - 1))
                self.on_event("sys", {"text": f"Gemini Live reconnecting in {wait_s:g}s ({attempt}/{self.max_reconnects})…"})
                await asyncio.sleep(wait_s)
                continue
            break
        try:
            dispatch_q.put_nowait(None)
        except queue.Full:
            pass
