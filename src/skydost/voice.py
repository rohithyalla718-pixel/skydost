"""Microphone capture with silence detection.  Always bounded."""
from __future__ import annotations

import array
import io
import math
import threading
import time
import wave


class VoiceError(Exception):
    pass


class Recorder:
    RATE = 16000

    def __init__(self) -> None:
        self.finish = threading.Event()      # mic pressed again = stop listening now

    def record(self, cancel: threading.Event, max_seconds: float = 12.0,
               silence_s: float = 0.9, start_wait: float = 8.0) -> bytes:
        try:
            import sounddevice as sd
        except Exception:
            raise VoiceError("microphone support is not installed (run INSTALL_SKYDOST.bat)")
        self.finish.clear()
        frames: list[bytes] = []
        heard_speech = False
        last_voice = time.monotonic()
        t0 = time.monotonic()
        floor = None
        try:
            stream = sd.RawInputStream(samplerate=self.RATE, channels=1, dtype="int16",
                                       blocksize=1600)
            stream.start()
        except Exception as exc:
            raise VoiceError(f"cannot open the microphone: {exc}")
        try:
            while not cancel.is_set():
                data, _over = stream.read(1600)
                chunk = bytes(data)
                frames.append(chunk)
                a = array.array("h", chunk)
                rms = math.sqrt(sum(x * x for x in a) / max(1, len(a)))
                if floor is None:
                    floor = max(rms, 60.0)
                elif not heard_speech and rms < floor * 1.8:
                    floor = floor * 0.85 + rms * 0.15   # adapt to room noise
                thr = max(floor * 2.2, 240.0)           # normal speech counts
                now = time.monotonic()
                if rms > thr:
                    heard_speech, last_voice = True, now
                if heard_speech and (now - last_voice > silence_s or self.finish.is_set()):
                    break
                if self.finish.is_set() and not heard_speech:
                    raise VoiceError("I did not hear anything. Try again.")
                if not heard_speech and now - t0 > start_wait:
                    raise VoiceError("I did not hear anything. Try again.")
                if now - t0 > max_seconds:
                    break
        finally:
            try:
                stream.stop(); stream.close()
            except Exception:
                pass
        if cancel.is_set():
            raise VoiceError("Stopped.")
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(self.RATE)
            w.writeframes(b"".join(frames))
        return buf.getvalue()
