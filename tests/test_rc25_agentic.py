"""RC25 verification: Telugu + Tenglish + English ONLY, real log fixes,
speech-safe Focus calibration, live transcript display, Gemini 4 Live primary
+ 1011 failover, two-phase Agentic Messenger flow, and multi-provider LLM."""
import asyncio, io, re, threading, wave
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch, MagicMock
import numpy as np
import runpy
from pathlib import Path

from skydost import lang, talk, planner
from skydost.access import blocked, adapt, number
from skydost.focus_audio import Focus
from skydost.live_voice import Turn, MODELS, review, suspect, tool_to_intent, revised, reset_cooldowns
from skydost.llm import LLM, Transcriber, _trim_wav, LLMError
from skydost.person_flow import parse_request
from skydost.selftest import Rig

Surface = runpy.run_path(str(Path(__file__).with_name("rc14_gate.py")))["Surface"]


def test_strictly_telugu_tenglish_english_only():
    for ok in ("Chrome open chey", "క్రోమ్ ఓపెన్ చేయి", "Open YouTube", "YouTube close chey",
               "Em chestunnav?", "Telugu songs play chey", "moodu song pettu", "Alex ki hi pampu"):
        assert review(ok) in ("ok", "cancel"), ok
    for bad in ("YouTube Close चाहिए", "குரோம் திற", "Au revoir.", "인지", "chrome thira", "settings open pannu"):
        assert review(bad) == "repeat" or suspect(bad), (bad, review(bad))
    assert tool_to_intent("close_app", {"app": "youtube"}, "YouTube Close चाहिए") is None
    assert tool_to_intent("open_app", {"app": "chrome"}, "குரோம் திற") is None
    assert number("moodu") == 3
    assert lang.parse("moodu song pettu")[0].kind == "play_nth"
    assert lang.parse("moodu song pettu")[0].args["n"] == 3


def test_models_default_and_1011_retry_and_live_salvage():
    reset_cooldowns()
    assert MODELS[0] == "gemini-4-live"
    t = Turn({"gemini": "test"}, {}, threading.Event(), Mock())
    t.started = True
    t.live_text = "YouTube close chey"
    with patch.object(t.done, "wait", return_value=False):
        assert t.finish(b"wav") == "YouTube close chey"
        assert "(stream)" in t.provider
    it = tool_to_intent("open_chat", {"name": "Nikhil", "site": "whatsapp"}, "WhatsApp open chesi Nikhil ki message chey")
    assert it and it.kind == "open_chat" and it.args["name"] == "Nikhil" and it.args["site"] == "whatsapp"

    class ToolSession:
        def __init__(self):
            self.end = asyncio.Event()
        async def send_realtime_input(self, **kw):
            if kw.get("audio_stream_end"):
                self.end.set()
        async def receive(self):
            yield NS(tool_call=NS(function_calls=[NS(name="open_app", args={"app": "chrome"})]),
                     server_content=NS(input_transcription=NS(text="Chrome open "), turn_complete=False))
            await self.end.wait()
            yield NS(server_content=NS(input_transcription=NS(text="cheyaku"), turn_complete=True))

    t2 = Turn({"gemini": "test"}, {}, threading.Event(), Mock())
    t2.audio.put(b"abc"); t2.audio.put(None)
    asyncio.run(t2.stream(ToolSession(), NS(Blob=NS)))
    assert tool_to_intent(t2.tool_name, t2.tool_args, t2.text).kind == "cancel"
    assert revised("Open Edge delete last word Chrome") == "Open Chrome"


def test_focus_audio_protects_early_speech_and_kills_low_hum():
    f = Focus()
    t = np.arange(1600) / 16000.0
    speech = (2500 * np.sin(2 * np.pi * 450 * t) + 2500 * np.sin(2 * np.pi * 1200 * t) + 1800 * np.sin(2 * np.pi * 2400 * t)).astype("<i2")
    for _ in range(3):
        f.process(speech.tobytes())
    assert f.speech_polluted
    out, active = f.process(speech.tobytes())
    assert active
    assert np.std(np.frombuffer(out, dtype="<i2")) > 0.9 * np.std(speech)

    f2 = Focus()
    fan = (4200 * np.sin(2 * np.pi * 80 * t)).astype("<i2")
    for _ in range(3):
        f2.process(fan.tobytes())
    assert not f2.speech_polluted
    quiet, active2 = f2.process(fan.tobytes())
    assert not active2 and np.std(np.frombuffer(quiet, dtype="<i2")) < 0.5 * np.std(fan)


def test_trim_wav_and_groq_retry_close_site_and_openai_fallback():
    reset_cooldowns()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        tone = (np.sin(2 * np.pi * 440 * np.arange(8000) / 16000) * 5000).astype("<i2").tobytes()
        w.writeframes(bytes(64000) + tone + bytes(64000))
    raw = buf.getvalue()
    trimmed = _trim_wav(raw)
    assert len(trimmed) < len(raw) * 0.45

    with patch("skydost.llm._post", side_effect=[
        {"language": "hindi", "text": "YouTube Close चाहिए"},
        {"language": "telugu", "text": "YouTube close chey"},
    ]) as post:
        out = Transcriber({"groq": "k"}).transcribe(b"wav")
        assert out == "YouTube close chey" and post.call_count == 2

    reset_cooldowns()
    with patch("skydost.llm._post", side_effect=[
        LLMError("HTTP 429 limit"),
        {"choices": [{"message": {"content": "Hello from OpenAI"}}]},
    ]):
        ans = LLM({"gemini": "g", "openai": "o"}).ask("hi", budget=10)
        assert ans == "Hello from OpenAI"


def test_two_phase_agentic_messaging_open_search_wait_send():
    f = Surface(("WhatsApp", "web.whatsapp.com", "Nikhil", "hi bro", "Search or start a new chat", "Type a message"))
    r = Rig(fake=f)
    try:
        res1, _, ok1 = r.say("Nikhil ki message chey", voice=True)
        assert ok1 and res1["outcome"] == "question", res1
        assert f.who == "Nikhil" and not f.draft and not f.sent
        assert ("click", "Search or start a new chat") in f.log and ("click", "Nikhil") in f.log
        res2, _, ok2 = r.say("hi bro", voice=True)
        assert ok2 and res2["outcome"] == "question" and f.draft == "hi bro" and not f.sent, res2
        res3, _, ok3 = r.say("avunu", voice=True)
        assert ok3 and res3["outcome"] == "done" and f.sent == 1 and f.history == ["hi bro"], res3
    finally:
        r.runner.shutdown()

    steps = planner.local_plan("WhatsApp open chesi Nikhil ki message chey", None)
    assert steps == [{"do": "open_site", "target": "whatsapp"}, {"do": "open_chat", "target": "Nikhil"}], steps
    assert parse_request("Alex ki message chey").wait_for_message is True


def test_fast_smalltalk_in_tenglish_telugu_english():
    r = Rig()
    try:
        res_te_mix, took1, _ = r.say("Em chestunnav?", voice=True)
        assert res_te_mix["outcome"] == "done" and took1 < 1.0
        assert "mowa" in res_te_mix["message"].lower() or "ready" in res_te_mix["message"].lower(), res_te_mix
        res_te, took2, _ = r.say("ఏం చేస్తున్నావు?", voice=True)
        assert res_te["outcome"] == "done" and "నేను" in res_te["message"], res_te
        res_en, took3, _ = r.say("What are you doing?", voice=True)
        assert res_en["outcome"] == "done" and "ready" in res_en["message"].lower(), res_en
    finally:
        r.runner.shutdown()


def test_avatar_displays_command_before_and_with_result():
    from skydost.avatar import Dock
    d = MagicMock()
    d.motion.stopped = False
    d.motion.state = "Working"
    d.expire = None
    d.final_heard = ""
    Dock.event(d, "transcript", {"id": 1, "text": "YouTube open chey"})
    assert d.answer == "You: YouTube open chey\nWorking…"
    d.root.update_idletasks.assert_called()
    Dock.event(d, "result", {"outcome": "done", "message": "YouTube is open."})
    assert d.notice.call_args.args[0] == "You: YouTube open chey\n\nYouTube is open."
