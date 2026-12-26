"""RC34 Freefall-architecture tests (offline, simulated UI/audio/HTTP only)."""
import io, json, math, struct, threading, wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer as HTTPServer
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from skydost import access, instant_ff, live_voice, llm, planner, privacy
from skydost.screen import Element, ScreenState
from skydost.selftest import Rig


def _make_wav(amplitude: int, frames: int = 1600, rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        pcm = b"".join(struct.pack("<h", int(amplitude * math.sin(2 * math.pi * 440 * i / rate))) for i in range(frames))
        w.writeframes(pcm)
    return buf.getvalue()


def test_rc34_clean_label_and_cf_safety_defense():
    # Unicode Cf zero-width chars cannot sneak past blocked() or RISKY or sensitive checks
    assert instant_ff.clean_label("Se\u200bnd\u200c Now") == "Send Now"
    assert access.blocked("pamp\u200baku") is True
    assert privacy.is_sensitive_text("pass\u200bword 1234") is True
    # Planner element table strips Cf chars and hides risky controls in compact Freefall format
    els = [
        Element("Search", "Button", rect=(10, 20, 110, 60)),
        Element("Se\u200bnd", "Button", rect=(100, 100, 200, 140)),
        Element("Pass\u200bword", "Button", rect=(10, 200, 110, 240)),
        Element("Home", "Link", rect=(0, 0, 80, 40)),
    ]
    tbl = planner._elements_text(els)
    assert '#1 button "Search" @60,40' in tbl, tbl
    assert '#4 link "Home" @40,20' in tbl, tbl
    assert "Password" not in tbl and "Pass\u200bword" not in tbl, tbl
    assert "Send" not in tbl and "Se\u200bnd" not in tbl, tbl


def test_rc34_clean_transcript_and_heard_speech_gate():
    assert instant_ff.clean_transcript("[BLANK_AUDIO] (coughing) ♪") == ""
    assert instant_ff.clean_transcript("[BLANK_AUDIO] Open Chrome (laughs)") == "Open Chrome"
    assert live_voice.review("[BLANK_AUDIO] ♪") == "repeat"
    assert instant_ff.heard_speech(_make_wav(0)) is False
    assert instant_ff.heard_speech(_make_wav(10)) is False  # ~-70 dBFS
    assert instant_ff.heard_speech(_make_wav(4000)) is True  # ~-21 dBFS


def test_rc34_instant_grammar_browser_guard_and_scroll_repeat():
    # Browser-only shortcuts blocked outside browsers
    for cmd in ("find", "go back", "go forward", "reload", "new tab"):
        assert instant_ff.match_instant(cmd, app="notepad.exe") is None, cmd
        assert instant_ff.match_instant(cmd, app="chrome.exe") is not None, cmd
    # Undo works globally
    assert instant_ff.match_instant("undo", app="notepad.exe").args == {"action": "editor_undo"}
    # Page & repeat scroll
    p = instant_ff.match_instant("scroll down 2 pages", app="chrome.exe")
    assert p and p.kind == "scroll" and p.args == {"direction": "down", "amount": 14}, p
    h = instant_ff.match_instant("scroll up half a page", app="chrome.exe")
    assert h and h.kind == "scroll" and h.args == {"direction": "up", "amount": 3}, h
    rep = instant_ff.match_instant("malli", last_scroll=(100.0, "down", 8), now=105.0)
    assert rep and rep.args == {"direction": "down", "amount": 8}, rep
    half = instant_ff.match_instant("inkonchem", last_scroll=(100.0, "down", 8), now=105.0)
    assert half and half.args == {"direction": "down", "amount": 4}, half
    # Expired repeat (>15s) returns None
    assert instant_ff.match_instant("again", last_scroll=(100.0, "down", 8), now=120.0) is None

    # End-to-end inside Rig
    r = Rig()
    scrolls = []
    orig_scroll = r.fake.scroll
    def spy_scroll(direction, amount=3):
        scrolls.append((direction, amount))
        return orig_scroll(direction, amount)
    r.fake.scroll = spy_scroll
    try:
        r.say("chrome open chey")
        r1, _, _ = r.say("scroll down 2 pages")
        assert r1["outcome"] == "done" and scrolls[-1] == ("down", 14), (r1, scrolls)
        r2, _, _ = r.say("inkonchem")
        assert r2["outcome"] == "done" and scrolls[-1] == ("down", 7), (r2, scrolls)
        r3, _, _ = r.say("malli")
        assert r3["outcome"] == "done" and scrolls[-1] == ("down", 7), (r3, scrolls)
        r4, _, _ = r.say("new tab")
        assert r4["outcome"] == "done", r4
    finally:
        r.runner.shutdown()


def test_rc34_http_keepalive_pool_and_stale_socket_retry():
    calls = {"n": 0, "conns": set()}
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        def do_POST(self):
            ln = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(ln)
            calls["n"] += 1
            calls["conns"].add(self.client_address)
            payload = json.dumps({"ok": True, "n": calls["n"]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        def log_message(self, *args): pass

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        url = f"http://127.0.0.1:{port}/v1/test"
        r1 = llm._post(url, {}, b"{}", 3.0)
        r2 = llm._post(url, {}, b"{}", 3.0)
        assert r1["n"] == 1 and r2["n"] == 2
        assert len(calls["conns"]) == 1, f"Expected keep-alive socket reuse, got {calls['conns']}"
    finally:
        with llm._CONN_LOCK:
            for _k, _bucket in list(llm._CONN_POOL.items()):
                for _c in _bucket:
                    try: _c.close()
                    except Exception: pass
            llm._CONN_POOL.clear()
        srv.shutdown()
        srv.server_close()


def test_rc34_live_voice_300ms_silence_and_password_managers():
    t = live_voice.Turn({"gemini": "test"}, {}, threading.Event(), Mock())
    cfg = t._build_config(NS(), minimal=False)
    assert cfg["realtime_input_config"]["automatic_activity_detection"]["silence_duration_ms"] == 300
    for pm in ("protonpass", "proton pass", "credentialuibroker", "credential manager", "keepassxc", "dashlane"):
        assert privacy.is_blocked_app(pm), pm
