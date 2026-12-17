"""Voice input for SkyDost (optional: SpeechRecognition + sounddevice).

Restored to the exact recording path that was verified on the owner's
laptop on 2026-12-16 (terminal voice test, mic level 1053/32767,
Telugu 'Notepad open chey' transcribed): ONE default-device
RawInputStream at 16000 Hz, te-IN first, then en-IN. The later
multi-device / WASAPI experiments are removed on purpose -- they are
what broke the pill (peak 0/1 on every device).
A small mic-diag.txt is written next to the working directory on
every recording so the next screenshot is decisive, not a guess.
"""
from __future__ import annotations


def _diag(lines: list[str]) -> None:
    try:
        with open("mic-diag.txt", "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n---\n")
    except Exception:
        pass


def listen(language: str = "te-IN", seconds: int = 5) -> str:
    try:
        import sounddevice as sd
        import speech_recognition as sr
    except ImportError as exc:
        raise RuntimeError(
            "Voice ki SpeechRecognition + sounddevice kavali mowa."
        ) from exc
    import time
    from array import array

    diag: list[str] = []
    try:
        default_in = sd.default.device[0]
        info = sd.query_devices(default_in)
        diag.append(f"default_input_device={default_in} name={info.get('name')!r} "
                    f"native_rate={info.get('default_samplerate')} "
                    f"channels={info.get('max_input_channels')}")
    except Exception as exc:  # diag only, recording may still work
        diag.append(f"default_device_query_failed={exc!r}")

    print(f"Matladu mowa... ({seconds} seconds recording)", flush=True)
    try:
        import winsound
        winsound.Beep(880, 150)
    except Exception:
        pass
    chunks = bytearray()

    def callback(indata, frames, time_info, status):
        chunks.extend(bytes(indata))

    with sd.RawInputStream(samplerate=16000, channels=1, dtype="int16",
                           callback=callback):
        time.sleep(seconds)
    samples = array("h")
    samples.frombytes(bytes(chunks[: len(chunks) // 2 * 2]))
    peak = max((abs(s) for s in samples), default=0)
    diag.append(f"samples={len(samples)} peak={peak}/32767")
    _diag(diag)
    print(f"Mic level: {peak}/32767", flush=True)
    if peak < 300:
        raise RuntimeError(
            f"Mic sound chala takkuva mowa (level {peak}). "
            "mic-diag.txt screenshot pampu, dani batti exact ga cheptha.")
    gain = min(20000 / peak, 8.0)
    if gain > 1.2:
        samples = array("h", [max(-32767, min(32767, int(s * gain)))
                              for s in samples])
    print("Voice ardham cheskuntunna...", flush=True)
    audio = sr.AudioData(samples.tobytes(), 16000, 2)
    recognizer = sr.Recognizer()
    for lang in (language, "en-IN"):
        try:
            text = recognizer.recognize_google(audio, language=lang)
            if text.strip():
                return text.strip()
        except sr.UnknownValueError:
            continue
    raise RuntimeError("Voice ardham kaaledu mowa, malli try chey.")
