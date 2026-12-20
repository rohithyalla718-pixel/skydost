"""Free-tier chat + speech-to-text over plain HTTPS (urllib, hard timeouts)."""
from __future__ import annotations

import base64
import json
import time
import urllib.error
import urllib.request
import uuid

SYSTEM = (
    "You are SkyDost, a precise voice assistant on a Windows laptop. The user may "
    "write English, Telugu script, Roman Telugu or Tanglish (Telugu+English). "
    "Understand the meaning, then reply in clear, professional English. Answer the "
    "question directly in the first sentence, then add at most two short "
    "supporting sentences. No greetings, no filler, no markdown. If you do not "
    "know, say so plainly. If the user asks for something that needs controlling "
    "the computer which you cannot do, say that briefly."
)

CHAT = {
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
               ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3-flash"]),
    "groq": ("https://api.groq.com/openai/v1/chat/completions",
             ["llama-3.1-8b-instant", "openai/gpt-oss-20b", "openai/gpt-oss-120b"]),
    "openrouter": ("https://openrouter.ai/api/v1/chat/completions",
                   ["meta-llama/llama-3.3-70b-instruct:free", "google/gemma-3-27b-it:free"]),
}
ORDER = ("gemini", "groq", "openrouter")


class LLMError(Exception):
    pass


UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) SkyDost/3.0 "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36")

def _post(url: str, headers: dict, body: bytes, timeout: float) -> dict:
    headers = {"User-Agent": UA, "Accept": "application/json", **headers}
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read(300).decode("utf-8", "replace")
        except Exception:
            pass
        raise LLMError(f"HTTP {exc.code} {detail[:120]}".strip())
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        raise LLMError(f"network: {getattr(exc, 'reason', exc)}")


class LLM:
    def __init__(self, keys) -> None:
        self.keys = keys

    def configured(self) -> bool:
        return any(self.keys.get(p) for p in ORDER)

    def ask(self, question: str, budget: float = 20.0) -> str:
        end = time.monotonic() + budget
        errors: list[str] = []
        for prov in ORDER:
            key = self.keys.get(prov)
            if not key:
                continue
            url, models = CHAT[prov]
            for model in models:
                left = end - time.monotonic()
                if left < 2:
                    raise LLMError("; ".join(errors) or "out of time")
                body = json.dumps({"model": model, "temperature": 0.2, "max_tokens": 300,
                                   "messages": [{"role": "system", "content": SYSTEM},
                                                {"role": "user", "content": question}]}).encode()
                try:
                    data = _post(url, {"Content-Type": "application/json",
                                       "Authorization": f"Bearer {key}"}, body, min(9.0, left))
                    text = (data["choices"][0]["message"]["content"] or "").strip()
                    if text:
                        return text
                    errors.append(f"{prov}/{model}: empty")
                except (LLMError, KeyError, IndexError) as exc:
                    errors.append(f"{prov}/{model}: {exc}")
                    if "HTTP 401" in str(exc) or "HTTP 403" in str(exc):
                        break          # bad key: skip this provider's other models
        if not errors:
            raise LLMError("no AI key saved - add a free Gemini or Groq key in Settings")
        raise LLMError("; ".join(errors)[-300:])


    def vision_elements(self, png: bytes, budget: float = 18.0):
        """Screenshot -> visible elements (vision fallback when UIA is empty).
        Password fields are masked before the screenshot is taken."""
        from .screen import Element
        prompt = ("List the visible clickable elements and headings in this screenshot, "
                  "one per line as: Role | Exact visible text. Roles: Button, Link, Edit, Text. "
                  "Only text you can actually read. No commentary.")
        b64 = base64.b64encode(png).decode()
        errors = []
        if self.keys.get("gemini"):
            for model in CHAT["gemini"][1]:
                body = json.dumps({"contents": [{"parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": "image/png", "data": b64}}]}]}).encode()
                try:
                    data = _post("https://generativelanguage.googleapis.com/v1beta/models/"
                                 f"{model}:generateContent",
                                 {"Content-Type": "application/json",
                                  "x-goog-api-key": self.keys.get("gemini")},
                                 body, min(12.0, budget))
                    text = data["candidates"][0]["content"]["parts"][0]["text"]
                    return _parse_vision(text)
                except Exception as exc:
                    errors.append(f"gemini/{model}: {exc}")
        if self.keys.get("openrouter"):
            body = json.dumps({"model": "google/gemini-3.1-flash-lite",
                               "messages": [{"role": "user", "content": [
                                   {"type": "text", "text": prompt},
                                   {"type": "image_url", "image_url": {
                                       "url": "data:image/png;base64," + b64}}]}]}).encode()
            try:
                data = _post(CHAT["openrouter"][0],
                             {"Content-Type": "application/json",
                              "Authorization": f"Bearer {self.keys.get('openrouter')}",
                              "HTTP-Referer": "https://github.com/rohithyalla718-pixel/skydost",
                              "X-Title": "SkyDost"}, body, min(12.0, budget))
                return _parse_vision(data["choices"][0]["message"]["content"])
            except Exception as exc:
                errors.append(f"openrouter: {exc}")
        raise LLMError("; ".join(errors) or "no vision key saved")


def _parse_vision(text: str):
    from .screen import Element
    out = []
    for line in (text or "").splitlines():
        line = line.strip(" -*")
        if "|" in line:
            role, name = [x.strip() for x in line.split("|", 1)]
        else:
            role, name = "Text", line
        if name and len(name) < 160:
            out.append(Element(name=name, role=role.title(), source="vision"))
    return out[:80]


WHISPER_HINT = ("Chrome open chey. Telugu songs play chey. third song pettu. LinkedIn open chey. "
                "andulo messages open chey. volume penchu. Java ante enti. cheyaku. vaddu.")


class Transcriber:
    """Speech chain: Groq Whisper -> Gemini (current models, 404 failover)
    -> OpenRouter -> local Whisper if installed.  One provider failing
    never kills voice; raw errors go to the log, not the panel."""

    def __init__(self, keys) -> None:
        self.keys = keys
        self.last_errors: list[str] = []

    def transcribe(self, wav: bytes, budget: float = 18.0) -> str:
        end = time.monotonic() + budget
        errors: list[str] = []

        def left(cap):
            return max(2.0, min(cap, end - time.monotonic()))

        if self.keys.get("groq"):
            for model in ("whisper-large-v3-turbo", "whisper-large-v3"):
                try:
                    text = self._groq(wav, model, left(8.0))
                    if text:
                        self.last_errors = errors
                        return text
                    errors.append(f"groq/{model}: empty transcript")
                except LLMError as exc:
                    errors.append(f"groq/{model}: {exc}")
                    if "HTTP 401" in str(exc):
                        break          # bad key: do not retry same provider
        if self.keys.get("gemini"):
            for model in CHAT["gemini"][1]:
                try:
                    text = self._gemini(wav, model, left(10.0))
                    if text:
                        self.last_errors = errors
                        return text
                    errors.append(f"gemini/{model}: empty transcript")
                except LLMError as exc:
                    errors.append(f"gemini/{model}: {exc}")
                    if "HTTP 401" in str(exc) or "HTTP 403" in str(exc):
                        break
        if self.keys.get("openrouter"):
            try:
                text = self._openrouter(wav, left(10.0))
                if text:
                    self.last_errors = errors
                    return text
                errors.append("openrouter: empty transcript")
            except LLMError as exc:
                errors.append(f"openrouter: {exc}")
        try:
            text = self._local(wav)
            if text:
                self.last_errors = errors
                return text
        except LLMError as exc:
            errors.append(f"local: {exc}")
        self.last_errors = errors
        raise LLMError("; ".join(errors) or
                       "no speech key - add a free Groq or Gemini key in Settings")

    def _groq(self, wav: bytes, model: str, timeout: float) -> str:
        b = uuid.uuid4().hex
        parts = []
        for k, v in (("model", model), ("response_format", "json"),
                     ("temperature", "0"), ("prompt", WHISPER_HINT)):
            parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
        parts.append((f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\n'
                      "Content-Type: audio/wav\r\n\r\n").encode() + wav + b"\r\n")
        parts.append(f"--{b}--\r\n".encode())
        data = _post("https://api.groq.com/openai/v1/audio/transcriptions",
                     {"Authorization": f"Bearer {self.keys.get('groq')}",
                      "Content-Type": f"multipart/form-data; boundary={b}"},
                     b"".join(parts), timeout)
        return (data.get("text") or "").strip()

    def _gemini(self, wav: bytes, model: str, timeout: float) -> str:
        key = self.keys.get("gemini")
        url = ("https://generativelanguage.googleapis.com/v1beta/models/"
               f"{model}:generateContent")
        body = json.dumps({"contents": [{"parts": [
            {"text": "Transcribe this short voice command exactly as spoken. The speaker may "
                     "mix English, Telugu and Roman Telugu (e.g. 'Chrome open chey'). Output "
                     "only the transcript text."},
            {"inline_data": {"mime_type": "audio/wav",
                             "data": base64.b64encode(wav).decode()}}]}]}).encode()
        data = _post(url, {"Content-Type": "application/json", "x-goog-api-key": key}, body, timeout)
        try:
            return data["candidates"][0]["content"]["parts"][0]["text"].strip()
        except (KeyError, IndexError):
            raise LLMError("empty transcript")

    def _openrouter(self, wav: bytes, timeout: float) -> str:
        body = json.dumps({"model": "google/gemini-3.1-flash-lite",
                           "messages": [{"role": "user", "content": [
                               {"type": "text", "text":
                                "Transcribe this short voice command exactly as spoken "
                                "(English/Telugu/Roman Telugu mix). Output only the transcript."},
                               {"type": "input_audio", "input_audio": {
                                   "data": base64.b64encode(wav).decode(),
                                   "format": "wav"}}]}]}).encode()
        data = _post(CHAT["openrouter"][0],
                     {"Content-Type": "application/json",
                      "Authorization": f"Bearer {self.keys.get('openrouter')}",
                      "HTTP-Referer": "https://github.com/rohithyalla718-pixel/skydost",
                      "X-Title": "SkyDost"}, body, timeout)
        try:
            return (data["choices"][0]["message"]["content"] or "").strip()
        except (KeyError, IndexError):
            raise LLMError("empty transcript")

    def _local(self, wav: bytes) -> str:
        try:
            from faster_whisper import WhisperModel
        except Exception:
            raise LLMError("local Whisper not installed")
        import io as _io
        model = WhisperModel("base", device="cpu", compute_type="int8")
        segments, _info = model.transcribe(_io.BytesIO(wav), beam_size=1)
        return " ".join(s.text for s in segments).strip()
