"""RC40 offline verification: exact skydost_v2_5_3 continuous Gemini Live voice engine
integrated cleanly onto RC39 (shortcuts, Keys-First -> Pointer, CDP messaging, Privacy Shield)."""
from __future__ import annotations

import asyncio
import base64
import json
import os
import queue
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import Mock

from skydost import lang, live_voice, shortcuts, v253_voice
from skydost.selftest import Rig


# 1. Exact minimal setup payload from v2.5.3 (NO tool schema, NO thinking_config, NO 300ms clip)
payload = v253_voice.build_setup_payload(model="v253-gemini-live-1")
setup = payload["setup"]
assert setup["model"] == "models/gemini-live-1", setup
assert setup["generationConfig"] == {"responseModalities": ["AUDIO"]}, setup
assert setup["outputAudioTranscription"] == {}, setup
assert "tools" not in setup and "thinkingConfig" not in setup and "realtimeInputConfig" not in setup, setup
assert setup["systemInstruction"]["parts"][0]["text"]
print("PASS exact v2.5.3 minimal setup payload")

# 2. MODELS backward compat (RC25 asserts MODELS[0] == 'gemini-4-live') + v253 option present
assert live_voice.MODELS[0] == "gemini-4-live"
assert v253_voice.V253_MODEL_ID in live_voice.MODELS
t_map = live_voice.Turn({"gemini": "AIza-fake"}, {"voice_model": v253_voice.V253_MODEL_ID}, threading.Event(), Mock())
assert t_map.model == "gemini-live-1"
print("PASS MODELS backward compat & v253 Turn mapping")

# 3. Robust CMD: extraction quirks (from v2.5.1 / v2.5.3 real logs)
assert v253_voice.extract_command_lines('..CMD: hotkey win+r') == ['hotkey win+r']
assert v253_voice.extract_command_lines('CMD:. type "hi".') == ['type "hi"']
assert v253_voice.extract_command_lines('CMD: press enter CMD:. type "hi"') == ['press enter', 'type "hi"']
assert v253_voice.extract_command_lines(r'CMD: type "Bytedance" \nCMD: press "Return"') == ['type "Bytedance"', 'press "Return"']
assert v253_voice.extract_command_lines(r'CMD: open_app WhatsApp\nCMD: type "Gautam"\nCMD: press "Return"') == ['open_app WhatsApp', 'type "Gautam"', 'press "Return"']
assert v253_voice.extract_command_lines('CMD: done "Notepad లో hi టైప్ చేశాను". invalid command name "123"') == ['done "Notepad లో hi టైప్ చేశాను"']
assert v253_voice.extract_command_lines('[BLANK_AUDIO] ♪ CMD: scroll down 2') == ['scroll down 2']
print("PASS v2.5.3 CMD: extractor quirks")

# 4. Plan normalization, press_key/then/dedup, Win+R -> notepad collapse, safe app routing
cmds = v253_voice.plan_live_commands([
    'hotkey win+r then',
    'type "notepad"',
    'type "notepad"',
    'press_key "Enter"',
    'type_exact "hi"',
    'press_key Tab',
    'press_key Tab',
    'focus "Notepad"',
    'click Downloads',
    'click 400 300',
    'chat "Nikhil ki hi pampu"',
    'done "Done."',
])
assert [(c.kind, c.text) for c in cmds] == [
    ("dispatch", "open_app notepad"),
    ("dispatch", 'type "hi"'),
    ("dispatch", "press tab"),
    ("dispatch", "window focus Notepad"),
    ("dispatch", 'click_name "Downloads"'),
    ("dispatch", "click 400 300"),
    ("dispatch", "Nikhil ki hi pampu"),
    ("done", "Done."),
], cmds

cmds_calc = v253_voice.plan_live_commands(['hotkey win+r', 'type "calc"', 'press enter'])
assert len(cmds_calc) == 1 and cmds_calc[0].text == "open_app calculator", cmds_calc
cmds_paint = v253_voice.plan_live_commands(['hotkey win+r', 'type "mspaint.exe"', 'press enter'])
assert len(cmds_paint) == 1 and cmds_paint[0].text == "open_app paint", cmds_paint
print("PASS plan_live_commands collapse, dedup, press_key & aliases")

# 5. parse_cmd_verb hardened against unknown/site apps (never KeyError in APPS!)
assert lang.parse("open_app notepad")[0].kind == "open_app"
assert lang.parse("open_app calc.exe")[0].args == {"app": "calculator"}
assert lang.parse("open_app whatsapp")[0].kind == "open_site"
assert lang.parse("open_app snippingtool")[0].kind == "open_any"
assert lang.parse('press_key "Return"')[0].args["keys"] == ["enter"]
assert lang.parse('type_exact "నమస్కారం"')[0].args == {"text": "నమస్కారం"}
print("PASS parse_cmd_verb safe open_app/open_site/open_any & quotes")

# 6. .env loader & env-shadow warning (lengths only, NEVER leaks secret value!)
with tempfile.TemporaryDirectory() as td:
    ep = Path(td) / ".env"
    file_secret = "REDACTED_TEST_FIXTURE_FILE"
    env_secret = "REDACTED_TEST_FIXTURE_ENV_LONGER"
    ep.write_text(f'GEMINI_API_KEY="{file_secret}"\n', encoding="utf-8")
    assert v253_voice.load_dotenv_value("GEMINI_API_KEY", ep) == file_secret
    old_env = os.environ.get("GEMINI_API_KEY")
    try:
        os.environ["GEMINI_API_KEY"] = env_secret
        warn = v253_voice.check_env_key_shadow(ep)
        assert "shadows .env" in warn and f"len={len(env_secret)}" in warn and f"len={len(file_secret)}" in warn, warn
        assert file_secret not in warn and env_secret not in warn, "Secret leaked in shadow warning!"
    finally:
        if old_env is None:
            os.environ.pop("GEMINI_API_KEY", None)
        else:
            os.environ["GEMINI_API_KEY"] = old_env
print("PASS .env fallback & secret-free env-shadow warning")

# 7. TurnAudioPlayer barge-in interrupt
pl = v253_voice.TurnAudioPlayer(sample_rate=24000, enabled=True)
pl.enqueue(b"\x01\x02" * 100)
ep0 = pl._epoch
pl.interrupt()
assert pl._epoch == ep0 + 1 and pl._q.empty()
pl.stop()
print("PASS TurnAudioPlayer barge-in epoch cancel")

# 8. End-to-end simulated continuous WebSocket -> direct RC39 Rig execution (NO RC39 Speaker!)
r = Rig()
try:
    f = r.fake
    f.simulate_window_keys = True
    r.asst.speaker = r.runner.speaker = Mock()
    dispatched = []
    events = []
    received_pcm = []
    sent_frames = []
    done_turn = threading.Event()
    pcm_sample = base64.b64encode(b"\x00\x05" * 120).decode("ascii")

    server_msgs = [
        # Interrupted partial turn must clear buffers!
        json.dumps({"serverContent": {"outputTranscription": {"text": "CMD: open_app paint"}, "interrupted": True}}),
        # Real turn with ..CMD:, literal \n, Win+R->notepad collapse, Telugu done + 24kHz PCM audio
        json.dumps({"serverContent": {
            "modelTurn": {"parts": [{"inlineData": {"mimeType": "audio/pcm;rate=24000", "data": pcm_sample}}]},
            "outputTranscription": {"text": '..CMD: hotkey win+r \\nCMD: type "notepad"\\nCMD: press_key "Enter"\\nCMD: type "hi"\\n'},
        }}),
        json.dumps({"serverContent": {
            "outputTranscription": {"text": 'CMD: hotkey win+left\\nCMD: done "Notepad లో hi టైప్ చేశాను".'},
            "turnComplete": True,
        }}),
    ]

    class FakeWS:
        def __init__(self, url):
            self.url = url
            self.i = 0
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass
        async def send(self, raw):
            sent_frames.append(json.loads(raw))
        async def recv(self):
            if self.i < len(server_msgs):
                v = server_msgs[self.i]
                self.i += 1
                await asyncio.sleep(0.01)
                return v
            await asyncio.sleep(0.05)
            raise asyncio.TimeoutError

    def on_cmds(cmd_list, raw_text):
        for c in cmd_list:
            dispatched.append((c.kind, c.text))
            if c.kind == "dispatch":
                t = r.runner.submit(c.text, "v253_live")
                t.data["v253_live"] = True
                assert r.runner.wait_idle(10)
        done_turn.set()

    ext_q = queue.Queue()
    ext_q.put(b"\x00\x02" * 1600)  # one 100ms 16kHz chunk

    ctrl = v253_voice.V253LiveController(
        get_api_key_fn=lambda: "REDACTED_TEST_FIXTURE",
        on_commands=on_cmds,
        on_event=lambda k, d: events.append((k, d)),
        play_audio=False,
        max_reconnects=0,
        ws_connect=lambda url, **kw: FakeWS(url),
    )
    orig_enq = ctrl._player.enqueue
    ctrl._player.enqueue = lambda b: (received_pcm.append(b), orig_enq(b))
    # Keep our spy across start() by wrapping TurnAudioPlayer
    assert ctrl.start(mic=False, audio_q=ext_q)
    assert done_turn.wait(5), f"Turn never completed! events={events}"
    ctrl.stop()

    # Exact setup frame sent first, then 16kHz PCM audio chunk
    assert sent_frames[0]["setup"]["model"] == "models/gemini-live-1", sent_frames[0]
    assert sent_frames[0]["setup"]["generationConfig"]["responseModalities"] == ["AUDIO"]
    assert any("realtimeInput" in fr and fr["realtimeInput"]["mediaChunks"][0]["mimeType"] == "audio/pcm;rate=16000" for fr in sent_frames), sent_frames
    # Interrupted turn paint command was NOT executed!
    assert all("paint" not in txt for _, txt in dispatched), dispatched
    # Win+R->notepad collapsed, hi typed, Win+Left snapped!
    assert ("dispatch", "open_app notepad") in dispatched, dispatched
    assert ("dispatch", 'type "hi"') in dispatched, dispatched
    assert ("dispatch", "hotkey win+left") in dispatched, dispatched
    assert ("done", "Notepad లో hi టైప్ చేశాను") in dispatched, dispatched
    assert f.doc_text == "hi", repr(f.doc_text)
    assert f.window_snapped == "left", f.window_snapped
    # RC39 edge-tts/SAPI Speaker was NEVER called during v253_live!
    r.asst.speaker.say.assert_not_called()
    print("PASS continuous v2.5.3 WS -> direct RC39 Rig (zero gates, zero double-TTS)")

    # Unknown app via open_app inside live CMD must NOT crash with KeyError
    t_unk = r.runner.submit("open_app snippingtool", "v253_live")
    t_unk.data["v253_live"] = True
    assert r.runner.wait_idle(10)
    assert r.runner.status == "Ready"
    # Label-first shortcut inside Explorer via v253_live
    t_exp = r.runner.submit("open_app explorer", "v253_live")
    t_exp.data["v253_live"] = True
    assert r.runner.wait_idle(10)
    t_inc = r.runner.submit("hotkey ctrl+shift+n incognito", "v253_live")
    t_inc.data["v253_live"] = True
    assert r.runner.wait_idle(10)
    assert any("Incognito" in e[1].get("message", "") for e in r.events if e[0] == "result")
    print("PASS open_app unknown & label-first shortcut over v253_live")
finally:
    r.runner.shutdown()

# 9. Quota / 1011 error stops cleanly, categorizes as usage_limit, redacts secret key!
err_events = []
secret_key = "REDACTED_TEST_FIXTURE"
class QuotaWS:
    def __init__(self, url): pass
    async def __aenter__(self): return self
    async def __aexit__(self, *a): pass
    async def send(self, raw): pass
    async def recv(self):
        return json.dumps({"error": {"code": 1011, "message": f"quota exceeded for key {secret_key}"}})

ctrl_q = v253_voice.V253LiveController(
    get_api_key_fn=lambda: secret_key,
    on_commands=lambda c, r: None,
    on_event=lambda k, d: err_events.append((k, d)),
    play_audio=False,
    max_reconnects=2,
    ws_connect=lambda url, **kw: QuotaWS(url),
)
assert ctrl_q.start(mic=False, audio_q=queue.Queue())
time.sleep(0.4)
ctrl_q.stop()
ve = [d for k, d in err_events if k == "v253_error"]
assert ve and ve[0]["category"] == "usage_limit", err_events
assert secret_key not in json.dumps(err_events), "API key leaked in error event!"
print("PASS 1011/quota error handling & key redaction")

# 10. Avatar Dock hooks compatibility
from skydost.avatar import Dock
fake_dock = Mock()
fake_dock.v253_toggle = Mock(return_value=True)
fake_dock.runner.status = "Ready"
Dock.mic(fake_dock)
fake_dock.v253_toggle.assert_called_once()
fake_dock.submit.assert_not_called()
print("PASS Avatar Dock v253_toggle hook")
