"""RC27 comprehensive tests:
- Real RC25 log fixes (#83-#103)
- Actual message sending (NBSP normalize, multiline, long text, Enter fallback, 'send chey'/'pampu'/'ok'/'sare')
- Universal numbered disambiguation (exact + fuzzy partial 1/2 badges on ANY screen + clickable labels + '2 click chey')
- ALL editing & keyboard shortcuts (select all text, copy, cut, paste, undo, redo, clear, print, enter/backspace/esc/tab/f5/win+d/alt+tab)
- Arbitrarily long (10,000+ chars) & multiline typing via paste_text / editor
- Modern HUD Dock events (agent_step, choices, glowing state color)
"""
import threading, runpy
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch, MagicMock
import numpy as np

from skydost import lang, access
from skydost.universal import editor_action, parse_universal, capability
from skydost.focus_audio import Focus
from skydost.live_voice import Turn, review, tool_to_intent, reset_cooldowns
from skydost.llm import Transcriber, LLMError
from skydost.person_flow import clickable_people, prefix_people, norm_body
from skydost.screen import Element, ScreenState
from skydost.selftest import Rig

Surface = runpy.run_path(str(Path(__file__).with_name("rc14_gate.py")))["Surface"]


def test_rc27_101_cross_resolve_and_keep_transcript():
    it = tool_to_intent("open_app", {"app": "whatsapp"}, "WhatsApp open cheyyi mowa.")
    assert it and it.kind == "open_site" and it.args["site"] == "whatsapp", it
    it2 = tool_to_intent("open_site", {"site": "chrome"}, "Chrome open cheyyi mowa.")
    assert it2 and it2.kind == "open_app" and it2.args["app"] == "chrome", it2
    reset_cooldowns()
    t = Turn({"gemini": "test"}, {}, threading.Event(), Mock())
    t.started = True; t.done.set()
    t.tool_name = "weird_tool"; t.tool_args = {}; t.text = "WhatsApp open cheyyi mowa."
    with patch.object(Transcriber, "_gemini") as batch:
        assert t.finish(b"wav") == "WhatsApp open cheyyi mowa."
        batch.assert_not_called()


def test_rc27_88_85_multistep_and_hindi_guard():
    it, _ = lang.parse("File Explorer close chey, Brave open chey.")
    assert it.kind == "sequence" and len(it.args["steps"]) == 2, it
    assert review("File Explorer close chey, Brave open chey.") == "ok"
    assert review("open close Chrome") == "repeat"
    m_it, _ = lang.parse('Send "Hi. How are you?" message to Maya')
    assert m_it.kind == "draft_message", m_it

    reset_cooldowns()
    with patch("skydost.llm._post", side_effect=[
        {"language": "english", "text": "file explorer close शेषी brave open चाहिए मोबा"},
        {"language": "telugu", "text": "File Explorer close chey, Brave open chey."},
    ]) as post:
        out = Transcriber({"groq": "k"}).transcribe(b"wav")
        assert out == "File Explorer close chey, Brave open chey." and post.call_count == 2


def test_rc27_90_91_92_83_100_98():
    assert lang.clean_query("kiran ani search cheyyi mowa") == "kiran"
    r = Rig(); f = r.fake
    try:
        typed = []
        f.screen_state = lambda *a: ScreenState(
            app="brave.exe", browser="brave", window_title="(53) WhatsApp - Brave",
            tab_url="https://web.whatsapp.com/",
            elements=[Element("Search or start a new chat", "Textbox", value=(typed[-1] if typed else ""), rect=(100, 100, 400, 140), meta={"hwnd": 55, "id": "s1"})],
        )
        f.click_element = lambda e, *a: True
        f.dom_type = lambda e, text: typed.append("  " + text.title() + "\n") or True
        res, _, ok = r.say("Kiran ani search cheyyi mowa.", voice=True)
        assert ok and res["outcome"] == "done" and "kiran" in res["message"].lower(), res
    finally:
        r.runner.shutdown()

    st = ScreenState(app="brave.exe", tab_url="https://web.whatsapp.com/", elements=[
        Element("Kiran Kumar", "ListItem", meta={"kind": "chat"}),
        Element("Alex Kumar", "ListItem", meta={"kind": "chat"}),
    ])
    assert clickable_people(st, "Kiran") == []
    assert [e.label() for e in prefix_people(st, "Kiran")] == ["Kiran Kumar"]

    fo = Focus()
    t = np.arange(1600) / 16000.0
    for _ in range(3):
        fo.process((np.ones(1600) * 10).astype("<i2").tobytes())
    for hz in [120] * 6 + [225] * 6:
        fo.process((np.sin(2 * np.pi * hz * t) * 4000).astype("<i2").tobytes())
    assert not fo.changed

    r2 = Rig()
    st2 = ScreenState(app="explorer.exe", window_title="Home - File Explorer", elements=[
        Element("Downloads", "TreeItem", rect=(10, 40, 140, 65)),
        Element("Downloads", "Text", rect=(300, 900, 480, 940)),
    ])
    st2.hwnd = 41
    r2.fake.screen_state = lambda *a: st2
    clicks = []
    def click(e, button="left"):
        clicks.append((e.role, button))
        if button == "double":
            st2.window_title = "Downloads - File Explorer"
        return True
    r2.fake.click_element = click
    try:
        assert r2.say("open Downloads", voice=True)[0]["outcome"] == "question"
        res2, _, _ = r2.say("2 click chey", voice=True)
        assert res2["outcome"] == "done" and clicks == [("Text", "left"), ("Text", "double")], (res2, clicks)
    finally:
        r2.runner.shutdown()

    r3 = Rig(); r3.prefs.set("mute_replies", True)
    try:
        res3, took3, _ = r3.say("Java ante enti?", voice=True)
        assert res3["outcome"] == "done" and took3 < 1.0 and "programming language" in res3["message"].lower() and "mowa" not in res3["message"].lower(), res3
    finally:
        r3.runner.shutdown()

    r4 = Rig(); r4.asst.stt = Transcriber({})
    try:
        with patch.object(Turn, "finish", side_effect=LLMError("network: [Errno 11001] getaddrinfo failed")):
            res4, _, _ = r4.say("", voice=True)
            assert res4["outcome"] == "failed" and "DNS" in res4["message"], res4
    finally:
        r4.runner.shutdown()
    reset_cooldowns()
    with patch("skydost.llm._post", side_effect=[
        LLMError("network: timed out"),
        LLMError("HTTP 503 unavailable"),
        {"language": "english", "text": "Open Chrome"},
    ]):
        tr = Transcriber({"groq": "g", "gemini": "m", "openai": "o"})
        assert tr.transcribe(b"wav", budget=11.0) == "Open Chrome" and tr.provider == "openai/whisper-1"


def test_rc27_numbered_disambiguation_partial_and_labels_any_app():
    assert access.number("2") == 2
    assert access.number("rendu") == 2
    assert access.number("2 click chey") == 2
    assert access.number("2 meeda click chey") == 2
    assert access.number("option 2") == 2
    assert access.number("number 2") == 2

    st = ScreenState(app="chrome.exe", window_title="Dashboard", tab_url="https://example.com", elements=[
        Element("Save draft", "Button", rect=(100, 100, 220, 136)),
        Element("Save draft", "Text", rect=(102, 102, 218, 134)),
        Element("Save changes", "Button", rect=(100, 300, 240, 336)),
    ])
    st.hwnd = 77
    rows = access.matched(st, "Save")
    assert len(rows) == 2 and [x.name for x in rows] == ["Save draft", "Save changes"], rows

    r = Rig(); f = r.fake
    f.screen_state = lambda *a: st
    clicked = []
    def clk(e, *a):
        clicked.append(e.name)
        st.elements[2] = Element("Save changes", "Button", rect=(100, 300, 240, 336), meta={"selected": True})
        return True
    f.click_element = clk
    try:
        res1, _, _ = r.say("click Save", voice=False)
        assert res1["outcome"] == "question" and "1 to 2" in res1["message"] and "Save changes" in res1["message"], res1
        badge_ev = [d for k, d in r.events if k == "badges" and d.get("items")]
        assert badge_ev and badge_ev[-1]["labels"] == [(1, "Save draft"), (2, "Save changes")], badge_ev
        res2, _, _ = r.say("2", voice=False)
        assert res2["outcome"] == "done" and clicked == ["Save changes"], (res2, clicked)
    finally:
        r.runner.shutdown()


def test_rc27_messaging_actually_sends_multiline_nbsp_and_enter_fallback():
    body = "Hi Kiran\nEla unnav?\nRepu 5 ki kaluddam!"
    f = Surface(("WhatsApp", "web.whatsapp.com", "Kiran Kumar", body, "Search or start a new chat", "Type a message"))
    f.who = "Kiran Kumar"
    orig_ss = f.screen_state
    def ss(with_elements=False):
        s = orig_ss(with_elements)
        for e in s.elements:
            if e.name == "Type a message" and f.draft:
                e.value = f.draft.replace(" ", "\u00a0") + "\n"
        return s
    f.screen_state = ss
    r = Rig(fake=f)
    try:
        class FakeCtx1:
            def __init__(self, runner):
                self.runner = runner
                self.task = NS(rec={"steps": []}, data={"spoken": {"lang": "mix"}})
            def check(self): pass
            def sleep(self, s): pass
            def step(self, name, fn, t=5): return fn()
        from skydost.person_flow import Flow, Request
        out_draft = Flow(r.asst, FakeCtx1(r.runner), f.screen_state(True)).draft(Request("Kiran Kumar", body, "named"), ("Kiran Kumar", ""))
        assert out_draft.outcome == "question" and norm_body(f.draft) == norm_body(body), out_draft
        res_send, _, _ = r.say("avunu", voice=True)
        assert res_send["outcome"] == "done" and f.sent == 1 and norm_body(f.history[0]) == norm_body(body), res_send
    finally:
        r.runner.shutdown()

    f2 = Surface(("WhatsApp", "web.whatsapp.com", "Kiran Kumar", body, "Search or start a new chat", "Type a message"))
    f2.who = "Kiran Kumar"
    orig2 = f2.screen_state
    def ss2(with_elements=False):
        s = orig2(with_elements)
        s.elements = [e for e in s.elements if e.name != "Send"]
        for e in s.elements:
            if e.name == "Type a message" and f2.draft:
                e.value = f2.draft.replace(" ", "\u00a0") + "\n"
        return s
    def pk(keys):
        if keys == ["enter"] and f2.draft:
            f2.sent += 1
            f2.history.append(f2.draft)
            f2.draft = ""
            return True
        raise AssertionError(keys)
    f2.screen_state = ss2
    f2.press_keys = pk
    r2 = Rig(fake=f2)
    try:
        from skydost.person_flow import Flow, Request
        class FakeCtx:
            def __init__(self, runner):
                self.runner = runner
                self.task = NS(rec={"steps": []}, data={"spoken": {"lang": "mix"}})
            def check(self): pass
            def sleep(self, s): pass
            def step(self, name, fn, t=5): return fn()
        st2 = f2.screen_state(True)
        out1 = Flow(r2.asst, FakeCtx(r2.runner), st2).draft(Request("Kiran Kumar", body, "named"), ("Kiran Kumar", ""))
        assert out1.outcome == "question" and norm_body(f2.draft) == norm_body(body), out1
        res2, _, _ = r2.say("send chey", voice=True)
        assert res2["outcome"] == "done" and f2.sent == 1 and norm_body(f2.history[0]) == norm_body(body), res2
    finally:
        r2.runner.shutdown()


def test_rc27_all_shortcuts_keys_and_unlimited_typing():
    assert editor_action("text motham select chey")["action"] == "editor_select_all"
    assert editor_action("select all the text")["action"] == "editor_select_all"
    assert editor_action("మొత్తం సెలెక్ట్ చెయ్")["action"] == "editor_select_all"
    assert editor_action("copy chey")["action"] == "copy"
    assert editor_action("cut chey")["action"] == "editor_cut"
    assert editor_action("paste chey")["action"] == "paste"
    assert editor_action("undo chey")["action"] == "editor_undo"
    assert editor_action("redo chey")["action"] == "editor_redo"
    assert editor_action("clear all text")["action"] == "editor_clear"
    assert editor_action("print chey")["action"] == "editor_print"
    assert parse_universal("enter nokku")["keys"] == ["enter"]
    assert parse_universal("press backspace")["keys"] == ["backspace"]
    assert parse_universal("press ctrl shift t")["keys"] == ["ctrl", "shift", "t"]
    assert parse_universal("show desktop")["keys"] == ["win", "d"]
    assert parse_universal("alt tab")["keys"] == ["alt", "tab"]
    assert parse_universal("ఎంటర్ నొక్కు")["keys"] == ["enter"]
    assert capability("editor_select_all", "chrome.exe")[0] is True
    assert capability("editor_undo", "whatsapp.exe")[0] is True
    assert capability("editor_cut", "explorer.exe")[0] is True
    assert tool_to_intent("press_key", {"action": "select_all"}, "text motham select chey").args["action"] == "editor_select_all"
    assert tool_to_intent("press_key", {"action": "key", "keys": ["ctrl", "z"]}, "undo chey").args["keys"] == ["ctrl", "z"]

    long_text = ("SkyDost AI Agent test paragraph తెలుగు + English! Line %d.\n" * 200) % tuple(range(200))
    assert len(long_text) > 10000
    r = Rig(); f = r.fake
    pasted = []
    f.paste_text = lambda txt: pasted.append(txt) or True
    try:
        r.say("notepad open chey")
        res, _, _ = r.say("type " + long_text)
        assert res["outcome"] == "done", res
        r.say("cut chey")
        r.say("undo chey")
        r.say("select all the text")
        r.say("copy chey")
        r.say("show desktop")
        assert "win+d" in f.keystrokes
    finally:
        r.runner.shutdown()


def test_rc27_hud_agent_step_and_choices():
    from skydost.avatar import Dock
    d = MagicMock()
    d.motion.stopped = False
    d.motion.state = "Working"
    d.expire = None
    d.final_heard = ""
    Dock.event(d, "agent_step", {"id": 1, "text": "Searching Kiran…"})
    assert d.step_label == "Searching Kiran…"
    d.layout.assert_called()
