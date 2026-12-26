"""RC36 tests: Unified Freefall + Joyride + OpenAI GPT-Live 1.2 (offline, simulated sockets/audio/UI only)."""
import asyncio, base64, json, math, struct, threading
from unittest.mock import patch, Mock

from PIL import Image
from skydost import gpt_live, freefall_core, interrupt_guard, voice_meter, live_voice


def test_rc36_gpt_live_1_2_protocol_and_resampler():
    assert gpt_live.GPT_LIVE_MODEL == "gpt-live-1.2"
    assert gpt_live.GPT_LIVE_WS_URL == "wss://api.openai.com/v1/live/sessions"
    assert "gpt-live-1.2" in live_voice.MODELS
    t_gem = live_voice.Turn({"gemini": "AIza-fake-key-123456"}, {"voice_model": "gemini-live-1"}, threading.Event(), Mock())
    assert t_gem.is_gemini_live and not t_gem.is_gpt_live and t_gem.key == "AIza-fake-key-123456"

    ev = gpt_live.build_session_start("Be concise.", speech_eagerness="low", client_delegation=True)
    assert ev["type"] == "session.start"
    sess = ev["session"]
    assert sess["model"] == "gpt-live-1.2"
    assert sess["speech_eagerness"] == "low"
    assert sess["delegation"] is None
    assert sess["audio"]["input"]["format"] == {"type": "audio/pcm", "rate": 24000}

    assert abs(gpt_live.estimate_live_cost(audio_s=60.0) - 0.05) < 1e-9
    assert abs(gpt_live.estimate_live_cost(video_s=60.0) - 0.07) < 1e-9
    assert abs(gpt_live.estimate_live_cost(standby_s=60.0) - 0.02) < 1e-9

    pcm16 = b"".join(struct.pack("<h", int(4000 * math.sin(2 * math.pi * 440 * i / 16000))) for i in range(1600))
    pcm24 = gpt_live.resample_pcm16(pcm16, 16000, 24000)
    assert len(pcm24) == 4800, len(pcm24)

    sent = []
    inbox = [
        json.dumps({"type": "session.started", "session": {"id": "live_test_123", "status": "active"}}),
        json.dumps({"type": "session.input_transcript.delta", "delta": "Open "}),
        json.dumps({"type": "session.input_transcript.completed", "transcript": "Open Chrome"}),
    ]
    class FakeWS:
        def __init__(self): self.i = 0
        async def send(self, raw): sent.append(json.loads(raw))
        async def recv(self):
            v = inbox[self.i]; self.i += 1
            return v
        async def close(self): pass

    async def _run():
        s = gpt_live.GPTLiveSession("sk-test-key", instructions="Test", speech_eagerness="high")
        sid = await s.connect(ws_override=FakeWS())
        assert sid == "live_test_123"
        assert sent[0]["type"] == "session.start" and sent[0]["session"]["model"] == "gpt-live-1.2"
        await s.send_audio(pcm16, 16000)
        assert sent[1]["type"] == "session.input_audio.append"
        assert len(base64.b64decode(sent[1]["audio"])) == 4800
        await s.set_muted(True)
        assert sent[2]["type"] == "session.input_audio.mute"
        e1 = await s.recv_event()
        e2 = await s.recv_event()
        assert e1.kind == "transcript_in" and e1.text == "Open "
        assert e2.kind == "transcript_in" and e2.final and e2.text == "Open Chrome"
        await s.close()
    asyncio.run(_run())


def test_rc36_gpt_live_turn_integration_and_fallback():
    live_voice.reset_cooldowns()
    t1 = live_voice.Turn({"gemini": "AIza-gem"}, {"voice_model": "gpt-live-1.2"}, threading.Event(), Mock())
    assert t1.model == "gemini-4-live" and not t1.is_gpt_live
    assert any("OpenAI key missing" in e for e in t1.errors)

    with patch("skydost.gpt_live.stream_turn_sync", side_effect=gpt_live.GPTLiveError("no access", category="entitlement")):
        t2 = live_voice.Turn({"openai": "sk-fake-paid"}, {"voice_model": "gpt-live-1.2"}, threading.Event(), Mock())
        assert t2.is_gpt_live and t2.key == "sk-fake-paid"
        t2._run()
        assert any("entitlement" in e for e in t2.errors), t2.errors
    assert live_voice._cooldown.get("gpt-live-1.2", 0) > 0
    live_voice.reset_cooldowns()


def test_rc36_freefall_stream_guard_change_gate_and_risk():
    sg = freefall_core.StreamGuard()
    assert sg.feed(freefall_core.Delta("Chrome\n", 5, 0)) == ""
    assert sg.missing == 1
    out = sg.feed(freefall_core.Delta("Open ", 0, 0))
    assert out == "Open Chrome\n" and sg.missing == 0
    assert sg.feed(freefall_core.Delta("Open ", 0, 0)) == "" and sg.repeats == 1
    assert sg.feed(freefall_core.Delta("Close Chrome\n", 0, 1)) == ""
    assert sg.diverged is not None

    cg = freefall_core.ChangeGate(threshold=1.5, heartbeat_s=2.0)
    black = Image.new("RGB", (320, 200), (0, 0, 0))
    white = Image.new("RGB", (320, 200), (255, 255, 255))
    assert cg.check(black, 0.0)[0] is True
    assert cg.check(black, 0.5)[0] is False
    assert cg.check(white, 0.8)[0] is True
    assert cg.check(white, 3.0)[0] is True

    assert freefall_core.is_risky_action("Cancel", dialog_context="Delete Report 12? This cannot be undone.") is False
    assert freefall_core.is_risky_action("వద్దు", dialog_context="డిలీట్ చేయాలా?") is False
    assert freefall_core.is_risky_action("Delete", dialog_context="Delete Report 12?") is True
    assert freefall_core.is_risky_action("Cancel subscription") is True
    assert freefall_core.is_risky_action("చెల్లించు") is True
    assert freefall_core.is_risky_action("Send\u200b message") is True


def test_rc36_interrupt_guard_killswitch_and_takeover():
    kills, takeovers = [], []
    mon = interrupt_guard.UserInputMonitor(on_takeover=takeovers.append, on_kill=kills.append, enabled=True)
    mon.armed = True
    assert mon.handle("mouse_down", None, tagged=True, t=1.0) == "ignored"
    assert mon.handle("key_down", 0x1B, tagged=True, t=1.1) == "ignored"
    assert mon.handle("key_down", 0x1B, tagged=False, t=2.0) == ""
    assert mon.handle("key_down", 0x1B, tagged=False, t=2.6) == "kill"
    assert len(kills) == 1
    assert mon.handle("mouse_down", None, tagged=False, t=3.0) == "takeover"
    assert len(takeovers) == 1
    mon.armed = False
    assert mon.handle("mouse_down", None, tagged=False, t=3.5) == ""


def test_rc36_joyride_voice_spectrum_bars_controls_wait_and_nav():
    spec = voice_meter.VoiceSpectrum(16000)
    tone = b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 800 * i / 16000))) for i in range(1600))
    bands = spec.add(tone)
    assert bands is not None and len(bands) == 5 and max(bands) > 0.3, bands
    silence = bytes(3200)
    sb = spec.add(silence)
    assert sb is None or all(v <= max(bands) for v in sb)

    bars = voice_meter.VoiceBars()
    assert bars.level(bands, 0.0) is True
    assert bars.advance(52.0) is True
    assert max(bars.heights) > 0.05
    bars.reset()
    assert all(h == 0.0 for h in bars.heights)

    cw = voice_meter.ControlsWait()
    assert cw.advance(100, True, True) == "IDLE"
    cw.begin(1000)
    assert cw.advance(2000, False, True) == "WAIT"
    assert cw.advance(2500, True, True) == "READY"
    assert cw.advance(3000, True, True) == "IDLE"
    cw.begin(4000)
    assert cw.advance(9500, False, True) == "TIMEOUT"

    assert voice_meter.editor_navigation_safe("tab", "next") is True
    assert voice_meter.editor_navigation_safe("enter", "next") is True
    assert voice_meter.editor_navigation_safe("enter", "send") is False
    assert voice_meter.editor_navigation_safe("tab", "submit") is False
