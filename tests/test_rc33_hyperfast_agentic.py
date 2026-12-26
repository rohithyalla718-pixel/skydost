"""RC33 regression tests mapped directly to user's 2026-12-23 17:57-18:16 screenshots."""
import runpy
from pathlib import Path
from skydost import cdp, lang, targeting, live_voice
from skydost.messaging import is_composer
from skydost.person_flow import active, box, ai_name, gpt
from skydost.runner import StepTimeout
from skydost.screen import Element, ScreenState
from skydost.selftest import Rig

Surface = runpy.run_path(str(Path(__file__).with_name("rc14_gate.py")))["Surface"]


def test_rc33_whatsapp_active_chat_header_uia_fallback_and_emoji():
    assert "_txtWithEmoji" in cdp.DOM_SNAPSHOT_JS and "nd.alt" in cdp.DOM_SNAPSHOT_JS
    assert "budget=1800" in cdp.DOM_SNAPSHOT_JS and "out.length >= 420" in cdp.DOM_SNAPSHOT_JS
    st = ScreenState(
        app="brave.exe", browser="brave",
        window_title="(53) WhatsApp - Brave",
        tab_url="https://web.whatsapp.com/",
        elements=[
            Element("Search or start a new chat", "Edit", rect=(45, 110, 310, 145)),
            Element("Alex", "Text", rect=(380, 52, 490, 82)),
            Element("Type a message", "Edit", rect=(390, 800, 900, 845)),
        ],
    )
    assert box(st) is not None and active(st) == ("Alex", ""), (box(st), active(st))
    f = Surface(("WhatsApp", "web.whatsapp.com", "Alex 💞", "Hi", "Search or start a new chat", "Type a message"))
    f.who = "Alex 💞"
    r = Rig(fake=f)
    try:
        res, _, _ = r.say("Hi ani message pampu..", voice=True)
        assert res["outcome"] == "question" and "Alex" in res["message"] and f.draft == "Hi", res
    finally:
        r.runner.shutdown()


def test_rc33_muse_composer_and_chatgpt_telugu_open_send():
    assert is_composer(Element("+ Message", "Edit"))
    st_muse = ScreenState(app="muse.exe", window_title="Muse", elements=[Element("+ Message", "Edit")])
    assert gpt(st_muse) and ai_name(st_muse) == "Muse" and active(st_muse) == ("Muse", "")

    cmd = "ChatGPT ఓపెన్ చేసి హాయ్ అని మెసేజ్ సెండ్ చెయ్యి."
    it_l, _ = lang.parse(cmd)
    assert it_l.kind != "section", it_l

    f = Surface(("ChatGPT", "chatgpt.com", "ChatGPT", "హాయ్", "Search", "Type a message"))
    f.who = "ChatGPT"
    r = Rig(fake=f)
    try:
        res, _, _ = r.say(cmd, voice=True)
        assert res["outcome"] == "question" and "ChatGPT" in res["message"] and "హాయ్" in res["message"], res
        assert f.draft == "హాయ్" and f.sent == 0, (f.draft, f.sent)
    finally:
        r.runner.shutdown()


def test_rc33_apps_loki_vellu_and_settings_aliases():
    for phrase, want_target in [
        ("Apps loki vellu.", "apps"),
        ("Bluetooth loki vellu", "bluetooth"),
        ("Downloads loki vellu", "downloads"),
        ("Display లోకి వెళ్ళు", "display"),
    ]:
        t = targeting.command(phrase)
        assert t and t[0] == "click" and t[1]["target"] == want_target, (phrase, t)
        assert live_voice.review(phrase) == "ok", (phrase, live_voice.review(phrase))

    assert targeting.command("laptop settings open chey") == ("open_app", {"app": "settings", "force_desktop": True})
    assert targeting.command("system settings open chey") == ("open_app", {"app": "settings", "force_desktop": True})


def test_rc33_brave_minimize_autofocus_even_from_background():
    r = Rig(); f = r.fake
    f.browsers["brave"]["running"] = True
    f.focused_app = "notepad.exe"
    minimized = []
    f.caption_action = lambda st, act: (minimized.append((st.app, act)) or True)
    try:
        res, _, _ = r.say("Brave ni minimize cheyi.", voice=True)
        assert res["outcome"] == "done" and "minimized" in res["message"].lower(), res
        assert minimized == [("brave.exe", "minimize")], minimized
    finally:
        r.runner.shutdown()


def test_rc33_screen_recording_timeout_graceful_fallback():
    r = Rig(); f = r.fake
    f.browsers["brave"]["running"] = True
    f.focused_app = "brave.exe"
    calls = []
    orig_ss = f.screen_state
    def slow_uia(with_elements=False):
        calls.append(bool(with_elements))
        if with_elements:
            raise StepTimeout("screen_state", 7)
        return orig_ss(False)
    f.screen_state = slow_uia
    try:
        res, _, _ = r.say("Brave ni minimize cheyi.", voice=True)
        assert res["outcome"] == "done", res
        assert False in calls
        from skydost.runner import Ctx, Task
        t = Task(99, "test", "typed", {"steps": []}, 1e12)
        t.deadline = 1e12
        st = r.asst._screen(Ctx(t, r.runner), elements=True, force=True)
        assert st.app == "brave.exe"
        assert any(s["step"] == "screen_fallback" for s in t.rec["steps"]), t.rec["steps"]
    finally:
        r.runner.shutdown()
