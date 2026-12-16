"""Voice input for SkyDost (optional: SpeechRecognition + sounddevice).

Records 5 seconds from the microphone and transcribes with Google's free
web speech recognition (no API key), te-IN first, then en-IN. Audio goes
to Google for transcription only when you record.
"""
from __future__ import annotations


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

    for count in (3, 2, 1):
        print(f"{count}...", flush=True)
        time.sleep(0.7)
    print(f"Matladu mowa... ({seconds} seconds recording)", flush=True)
    chunks = bytearray()

    def callback(indata, frames, time_info, status):
        chunks.extend(bytes(indata))

    with sd.RawInputStream(samplerate=16000, channels=1, dtype="int16",
                           callback=callback):
        time.sleep(seconds)
    samples = array("h")
    samples.frombytes(bytes(chunks[: len(chunks) // 2 * 2]))
    peak = max((abs(s) for s in samples), default=0)
    print(f"Mic level: {peak}/32767", flush=True)
    if peak < 300:
        raise RuntimeError(
            "Mic sound chala takkuva mowa. Mic daggaraga matladu, "
            "Windows mic permission/volume check chey.")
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
