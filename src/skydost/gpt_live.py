"""OpenAI GPT-Live 1.2 primary WebSocket client (wss://api.openai.com/v1/live/sessions).

Grounded against OpenAI API specs documented in the session:
- Model ID: gpt-live-1.2 (full-duplex voice & WebRTC video; WebSocket carries audio).
- Primary WebSocket endpoint: wss://api.openai.com/v1/live/sessions (no query parameters).
- Auth header: Authorization: Bearer $OPENAI_API_KEY
- Startup handshake: send session.start -> wait for session.started -> stream
  raw base64 PCM16LE audio via session.input_audio.append (24 kHz default).
- Supports speech_eagerness ("low" | "medium" | "high") and client delegation
  (delegation: null).
- Mute / unmute: session.input_audio.mute / session.input_audio.unmute.
- Billing note: OpenAI Free API tier does not support Live sessions; active audio
  is $0.05/min, video $0.07/min, standby $0.02/min billed per second (backend
  models billed separately).
"""
from __future__ import annotations

import array
import asyncio
import base64
import json
import ssl
from dataclasses import dataclass, field
from typing import Any, Callable

GPT_LIVE_MODEL = "gpt-live-1.2"
GPT_LIVE_WS_URL = "wss://api.openai.com/v1/live/sessions"
GPT_LIVE_SAMPLE_RATE = 24_000
VALID_EAGERNESS = ("low", "medium", "high")

# Per-second billed USD/minute reference rates
GPT_LIVE_PRICING = {
    "audio_per_min": 0.05,
    "video_per_min": 0.07,
    "standby_per_min": 0.02,
}


def normalize_eagerness(value: str | None) -> str:
    s = str(value or "high").strip().lower()
    return s if s in VALID_EAGERNESS else "high"


def estimate_live_cost(audio_s: float = 0.0, video_s: float = 0.0, standby_s: float = 0.0) -> float:
    return (
        max(0.0, audio_s) * GPT_LIVE_PRICING["audio_per_min"]
        + max(0.0, video_s) * GPT_LIVE_PRICING["video_per_min"]
        + max(0.0, standby_s) * GPT_LIVE_PRICING["standby_per_min"]
    ) / 60.0


def resample_pcm16(pcm: bytes, src_rate: int, dst_rate: int = GPT_LIVE_SAMPLE_RATE) -> bytes:
    """Linear-interpolation mono PCM16LE resampler (no numpy/scipy required)."""
    if not pcm or src_rate == dst_rate or src_rate <= 0 or dst_rate <= 0:
        return pcm
    trim = len(pcm) - (len(pcm) % 2)
    if trim < 4:
        return pcm
    src = array.array("h")
    src.frombytes(pcm[:trim])
    n_in = len(src)
    n_out = max(1, round(n_in * dst_rate / src_rate))
    ratio = (n_in - 1) / max(1, n_out - 1) if n_out > 1 else 0.0
    dst = array.array("h", [0] * n_out)
    for i in range(n_out):
        pos = i * ratio
        idx = int(pos)
        frac = pos - idx
        if idx + 1 < n_in:
            val = src[idx] + (src[idx + 1] - src[idx]) * frac
        else:
            val = src[idx]
        dst[i] = max(-32768, min(32767, round(val)))
    return dst.tobytes()


def build_session_start(
    instructions: str,
    *,
    model: str = GPT_LIVE_MODEL,
    speech_eagerness: str = "high",
    sample_rate: int = GPT_LIVE_SAMPLE_RATE,
    client_delegation: bool = True,
    minimal: bool = False,
) -> dict[str, Any]:
    """Construct the initial `session.start` JSON event for /v1/live/sessions."""
    session: dict[str, Any] = {
        "model": model or GPT_LIVE_MODEL,
        "instructions": instructions,
    }
    if not minimal:
        session["speech_eagerness"] = normalize_eagerness(speech_eagerness)
        session["audio"] = {
            "input": {"format": {"type": "audio/pcm", "rate": int(sample_rate)}},
            "output": {"format": {"type": "audio/pcm", "rate": int(sample_rate)}},
        }
        if client_delegation:
            session["delegation"] = None
    return {"type": "session.start", "session": session}


def build_audio_append(pcm16_bytes: bytes, event_id: str | None = None) -> dict[str, Any]:
    msg: dict[str, Any] = {
        "type": "session.input_audio.append",
        "audio": base64.b64encode(pcm16_bytes).decode("ascii"),
    }
    if event_id:
        msg["event_id"] = event_id
    return msg


@dataclass
class GPTLiveEvent:
    kind: str  # started | transcript_in | transcript_out | audio_out | usage | error | closed
    text: str = ""
    audio: bytes = b""
    final: bool = False
    usage: dict[str, Any] = field(default_factory=dict)
    code: str = ""


def parse_server_event(raw: str | bytes | dict) -> GPTLiveEvent | None:
    """Normalize a JSON event from OpenAI /v1/live/sessions into a GPTLiveEvent."""
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8", "replace")
    ev = json.loads(raw) if isinstance(raw, str) else raw
    if not isinstance(ev, dict):
        return None
    kind = str(ev.get("type") or "")
    if kind == "session.started":
        sid = str((ev.get("session") or {}).get("id") or "")
        return GPTLiveEvent("started", text=sid)
    if kind in ("session.input_transcript.delta", "conversation.item.input_audio_transcription.delta"):
        return GPTLiveEvent("transcript_in", text=str(ev.get("delta") or ""), final=False)
    if kind in ("session.input_transcript.completed", "conversation.item.input_audio_transcription.completed"):
        return GPTLiveEvent("transcript_in", text=str(ev.get("transcript") or ev.get("text") or ""), final=True)
    if kind in ("session.output_transcript.delta", "response.output_audio_transcript.delta", "response.output_text.delta"):
        return GPTLiveEvent("transcript_out", text=str(ev.get("delta") or ""), final=False)
    if kind in ("session.output_audio.delta", "response.output_audio.delta"):
        b64 = ev.get("delta") or ev.get("audio") or ""
        try:
            data = base64.b64decode(b64) if b64 else b""
        except Exception:
            data = b""
        return GPTLiveEvent("audio_out", audio=data)
    if kind == "session.usage.updated":
        return GPTLiveEvent("usage", usage=dict(ev.get("usage") or {}))
    if kind == "session.closed":
        return GPTLiveEvent("closed", text=str(ev.get("reason") or ""))
    if kind == "error":
        err = ev.get("error") or ev
        code = str(err.get("code") or err.get("status") or "error")
        msg = str(err.get("message") or code)
        return GPTLiveEvent("error", text=msg, code=code)
    return None


class GPTLiveError(RuntimeError):
    def __init__(self, message: str, category: str = "") -> None:
        super().__init__(message)
        self.category = category


class GPTLiveSession:
    """Async session wrapper for wss://api.openai.com/v1/live/sessions."""

    def __init__(
        self,
        api_key: str,
        *,
        model: str = GPT_LIVE_MODEL,
        instructions: str = "",
        speech_eagerness: str = "high",
        ws_url: str = GPT_LIVE_WS_URL,
        connect_timeout_s: float = 8.0,
        client_delegation: bool = True,
    ) -> None:
        if not api_key:
            raise GPTLiveError("no OpenAI API key saved", category="access")
        self._key = api_key
        self.model = model or GPT_LIVE_MODEL
        self.instructions = instructions
        self.speech_eagerness = normalize_eagerness(speech_eagerness)
        self.ws_url = ws_url
        self.connect_timeout_s = connect_timeout_s
        self.client_delegation = client_delegation
        self._cm: Any = None
        self._ws: Any = None
        self.session_id: str = ""
        self.muted: bool = False

    async def connect(self, ws_override: Any = None, *, minimal: bool = False) -> str:
        """Open WebSocket (or attach test socket), send session.start, await session.started."""
        if ws_override is not None:
            self._ws = ws_override
        else:
            try:
                from websockets.asyncio.client import connect as ws_connect
            except Exception:
                try:
                    from websockets import connect as ws_connect  # type: ignore
                except Exception as exc:
                    raise GPTLiveError("websockets package not installed (run INSTALL_SKYDOST.bat)", category="transport") from exc
            ssl_ctx = ssl.create_default_context() if self.ws_url.startswith("wss://") else None
            headers = {"Authorization": f"Bearer {self._key}"}
            try:
                self._cm = ws_connect(self.ws_url, ssl=ssl_ctx, additional_headers=headers, open_timeout=self.connect_timeout_s)
            except TypeError:
                self._cm = ws_connect(self.ws_url, ssl=ssl_ctx, extra_headers=headers, open_timeout=self.connect_timeout_s)
            self._ws = await self._cm.__aenter__()
        start_ev = build_session_start(
            self.instructions,
            model=self.model,
            speech_eagerness=self.speech_eagerness,
            sample_rate=GPT_LIVE_SAMPLE_RATE,
            client_delegation=self.client_delegation,
            minimal=minimal,
        )
        await self._ws.send(json.dumps(start_ev))
        deadline = asyncio.get_running_loop().time() + self.connect_timeout_s
        while True:
            rem = deadline - asyncio.get_running_loop().time()
            if rem <= 0:
                raise GPTLiveError("GPT-Live session.start timed out", category="timing")
            raw = await asyncio.wait_for(self._ws.recv(), timeout=rem)
            ev = parse_server_event(raw)
            if ev is None:
                continue
            if ev.kind == "started":
                self.session_id = ev.text
                return self.session_id
            if ev.kind == "error":
                from .skydive_compat import categorize_service_error
                cat = categorize_service_error(400, ev.text) or ev.code
                raise GPTLiveError(f"GPT-Live error ({cat})", category=cat)

    async def send_audio(self, pcm: bytes, sample_rate: int = 16_000) -> None:
        if self._ws is None or not pcm:
            return
        pcm24 = resample_pcm16(pcm, sample_rate, GPT_LIVE_SAMPLE_RATE)
        await self._ws.send(json.dumps(build_audio_append(pcm24)))

    async def set_muted(self, muted: bool) -> None:
        if self._ws is None:
            return
        self.muted = bool(muted)
        ev_type = "session.input_audio.mute" if self.muted else "session.input_audio.unmute"
        await self._ws.send(json.dumps({"type": ev_type}))

    async def recv_event(self, timeout: float = 15.0) -> GPTLiveEvent | None:
        if self._ws is None:
            return GPTLiveEvent("closed")
        raw = await asyncio.wait_for(self._ws.recv(), timeout=timeout)
        return parse_server_event(raw)

    async def close(self) -> None:
        ws, cm = self._ws, self._cm
        self._ws = None
        self._cm = None
        if cm is not None:
            try:
                await cm.__aexit__(None, None, None)
            except Exception:
                pass
        elif ws is not None and hasattr(ws, "close"):
            try:
                await ws.close()
            except Exception:
                pass


def stream_turn_sync(
    api_key: str,
    audio_q,
    *,
    instructions: str,
    speech_eagerness: str,
    cancel,
    on_partial: Callable[[str], None] | None = None,
    model: str = GPT_LIVE_MODEL,
) -> tuple[str, str, list[str]]:
    """Run one voice turn on GPT-Live 1.2 in a worker thread. Returns (transcript, label, errors)."""
    async def _go() -> tuple[str, str, list[str]]:
        errs: list[str] = []
        sess = GPTLiveSession(
            api_key,
            model=model,
            instructions=instructions,
            speech_eagerness=speech_eagerness,
        )
        try:
            try:
                await sess.connect(minimal=False)
            except GPTLiveError as exc:
                if exc.category in ("unsupported_session_config", "schema", "session", "invalid_value"):
                    errs.append(f"GPT-Live full cfg -> minimal ({exc.category})")
                    await sess.close()
                    await sess.connect(minimal=True)
                else:
                    raise
            pieces: list[str] = []
            out_pieces: list[str] = []
            ended = asyncio.Event()

            async def _tx():
                while not cancel.is_set():
                    try:
                        chunk = audio_q.get_nowait()
                    except Exception:
                        await asyncio.sleep(0.01)
                        continue
                    if chunk is None:
                        ended.set()
                        await sess.send_audio(bytes(9600), 16_000)
                        return
                    await sess.send_audio(chunk, 16_000)

            async def _rx():
                while not cancel.is_set():
                    try:
                        ev = await sess.recv_event(timeout=1.6 if ended.is_set() else 12.0)
                    except asyncio.TimeoutError:
                        if ended.is_set():
                            return
                        continue
                    if ev is None:
                        continue
                    if ev.kind == "transcript_in":
                        if ev.final and ev.text:
                            pieces[:] = [ev.text]
                        elif ev.text:
                            pieces.append(ev.text)
                        cur = "".join(pieces).strip()
                        if cur and on_partial:
                            on_partial(cur)
                        if ev.final and ended.is_set():
                            return
                    elif ev.kind == "transcript_out" and ev.text:
                        out_pieces.append(ev.text)
                    elif ev.kind == "closed":
                        return
                    elif ev.kind == "error":
                        errs.append(f"GPT-Live {ev.code or 'error'}")
                        return

            tx = asyncio.create_task(_tx())
            rx = asyncio.create_task(_rx())
            done, pending = await asyncio.wait({tx, rx}, return_when=asyncio.FIRST_COMPLETED)
            if tx in done and rx in pending:
                try:
                    await asyncio.wait_for(rx, timeout=2.2)
                except asyncio.TimeoutError:
                    pass
            for t in (tx, rx):
                if not t.done():
                    t.cancel()
            await asyncio.gather(tx, rx, return_exceptions=True)
            return "".join(pieces).strip(), "".join(out_pieces).strip().casefold(), errs
        finally:
            await sess.close()

    return asyncio.run(_go())
