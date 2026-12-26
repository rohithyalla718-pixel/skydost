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
               silence_s: float = 0.65, start_wait: float = 8.0, on_pcm=None, on_meter=None) -> bytes:
        try:
            import sounddevice as sd
        except Exception:
            raise VoiceError("microphone support is not installed (run INSTALL_SKYDOST.bat)")
        self.finish.clear()
        self.stats={'frames':0,'peak_rms':0,'speech_frames':0,'overflows':0,'early_finish':0,'end':'opening'}
        focus=None
        if getattr(self,'focus',False):
            from .focus_audio import Focus
            focus=Focus()
        frames: list[bytes] = []
        meter = None
        if on_meter:
            try:
                from .voice_meter import VoiceSpectrum
                meter = VoiceSpectrum(self.RATE)
            except Exception:
                meter = None
        heard_speech = False
        last_voice = time.monotonic()
        t0 = time.monotonic()
        floor = None
        try:
            stream = sd.RawInputStream(samplerate=self.RATE, channels=1, dtype="int16",
                                       blocksize=1600)
            stream.start()
            self.stats['startup_ms']=round(1000*(time.monotonic()-t0))
            t0=time.monotonic()
            self.stats.update(end='recording',device=str(getattr(stream,'device','default'))[:20])
        except Exception as exc:
            raise VoiceError(f"cannot open the microphone: {exc}")
        try:
            while not cancel.is_set():
                data, _over = stream.read(1600)
                chunk = bytes(data)
                if focus:
                    chunk,active=focus.process(chunk)
                    self.stats.update(calibration_frames=len(focus.levels),pitch_shift=focus.changed)
                frames.append(chunk)
                if meter:
                    try:
                        _bands = meter.add(chunk)
                        if _bands is not None: on_meter(_bands)
                    except Exception:
                        pass
                if on_pcm and (not focus or len(frames)>3):on_pcm(chunk)
                a = array.array("h", chunk)
                rms = math.sqrt(sum(x * x for x in a) / max(1, len(a)))
                self.stats['frames']+=1
                self.stats['peak_rms']=max(self.stats['peak_rms'],round(rms))
                self.stats['overflows']+=int(bool(_over))
                if floor is None:
                    floor = min(140.,max(rms,60.))
                elif not heard_speech and rms < floor * 1.8:
                    floor = floor * 0.85 + rms * 0.15   # adapt to room noise
                thr = max(min(floor * 2.1,300.), 130.)           # normal speech counts
                now = time.monotonic()
                self.stats['threshold']=round(thr)
                if focus:
                    med=sorted(focus.levels)[len(focus.levels)//2]
                    thr_f=max(95,min(650,med*.25)) if getattr(focus,'speech_polluted',False) else max(95,min(3500,med*.85))
                    self.stats['threshold']=round(thr_f)
                    if getattr(focus,'speech_polluted',False):self.stats['speech_on_start']=True
                    if self.stats['peak_rms']>22000:self.stats['clipping']=True
                if (active if focus else rms > thr):
                    self.stats['speech_frames']+=1
                    heard_speech, last_voice = True, now
                if self.finish.is_set() and not heard_speech:
                    self.stats['early_finish']+=1
                    self.finish.clear()
                if heard_speech and (now - last_voice > silence_s or self.finish.is_set()):
                    if self.stats['speech_frames']<2 and not self.finish.is_set():
                        heard_speech=False
                        self.stats['speech_frames']=0
                    else:
                        self.stats['end']='manual' if self.finish.is_set() else 'silence'
                        break
                if not heard_speech and now - t0 > start_wait:
                    self.stats['end']='no speech'
                    raise VoiceError("No clear speech detected. Check the Windows input device and microphone level.")
                if now - t0 > max_seconds:
                    self.stats['end']='limit'
                    if getattr(self,'captions',False):break
                    raise VoiceError("Still hearing audio. Please speak after the cue and double-click when finished.")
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
            w.writeframes(b"".join(frames[3:] if focus else frames))
        wav = buf.getvalue()
        from .instant_ff import heard_speech as _hs
        if not _hs(wav, self.RATE):
            self.stats['end'] = 'silence_skip'
            raise VoiceError("No clear speech detected. Check the Windows input device and microphone level.")
        return wav
