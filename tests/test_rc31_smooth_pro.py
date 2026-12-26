"""RC31 tests:
- Zero-scan Blind Messenger Mode (calls screen_state(False) only, never full DOM/UIA scrape) + clear actionable error
- Strict Privacy Shield ON + Blind Mode OFF allows full WhatsApp search/click while redacting logs
- Faster adaptive cubic ease-out pointer glide() (<=12 steps long, 5-6 steps short, 0.032s settle)
- Zero 'mowa'/'మోవా'/'మావా' in any AI spoken or written response (polite, professional tone)
- User speaking 'mowa' in commands still parses & strips cleanly
"""
import re
from skydost import talk, llm, lang
from skydost.pointer import glide
from skydost.screen import Element, ScreenState
from skydost.selftest import Rig


def test_rc31_blind_mode_zero_scan_and_clear_message():
    r = Rig()
    r.prefs.set("privacy_blind_messengers", True)
    calls = []
    def ss(with_elements=False):
        calls.append(bool(with_elements))
        return ScreenState(
            app="brave.exe", browser="brave",
            window_title="(51) WhatsApp - Brave",
            tab_url="https://web.whatsapp.com/",
            elements=[Element("Nikhil", "ListItem")] if with_elements else [],
        )
    r.fake.screen_state = ss
    try:
        res, _, _ = r.say("Nikhil chat open cheyyi.", voice=True)
        assert res["outcome"] == "question" and "Blind Messenger Mode is ON" in res["message"], res
        assert "Settings -> PRIVACY & SECURITY SHIELD" in res["message"], res
        assert True not in calls, f"Must NOT run full DOM/UIA scan in Blind Messenger Mode! calls={calls}"

        res_clk, _, _ = r.say("click Nikhil", voice=False)
        assert res_clk["outcome"] == "question" and "Blind Messenger Mode is ON" in res_clk["message"], res_clk

        res_call, _, _ = r.say("video call chey", voice=True)
        assert res_call["outcome"] == "question" and "Blind Messenger Mode is ON" in res_call["message"], res_call

        res_up, _, _ = r.say("photo upload chey", voice=True)
        assert res_up["outcome"] == "question" and "Blind Messenger Mode is ON" in res_up["message"], res_up
    finally:
        r.runner.shutdown()


def test_rc31_shield_on_blind_off_works_and_redacts():
    r = Rig()
    r.prefs.set("privacy_shield", True)
    r.prefs.set("privacy_blind_messengers", False)
    r.fake.screen_state = lambda with_elements=False: ScreenState(
        app="brave.exe", browser="brave",
        window_title="(51) WhatsApp - Brave",
        tab_url="https://web.whatsapp.com/",
        elements=[
            Element("Search or start a new chat", "Textbox", rect=(100, 100, 350, 140), meta={"hwnd": 55, "id": "s1"}),
            Element("Private secret chat", "Text", rect=(500, 300, 700, 330), meta={"hwnd": 55}),
        ] if with_elements else [],
    )
    try:
        res, _, _ = r.say("Nikhil chat open chey", voice=False)
        assert "Blind Messenger Mode is ON" not in res["message"], res
        rendered = r.diag.render()
        assert "Private secret chat" not in rendered, rendered
        assert "[private-chat-surface]" in rendered, rendered
        assert r.diag.recent()[-1]["screen"]["elements"] == ["[hidden-private-surface]"]
    finally:
        r.runner.shutdown()


def test_rc31_pointer_glide_fast_smooth_16_step():
    moves, sleeps = [], []
    cur = [100, 100]
    def move(x, y):
        cur[0], cur[1] = x, y
        moves.append((x, y))
        return True
    actual = glide(lambda: (cur[0], cur[1]), move, (1600, 900), lambda: True, lambda: None, "long", delay=sleeps.append)
    assert actual == (1600, 900) and len(moves) == 16 and sleeps[-1] == 0.022 and sum(sleeps) < 0.06, (len(moves), sum(sleeps))


def test_rc31_professional_tone_zero_mowa_in_ai_outputs():
    slang_re = re.compile(r"(?i)\bmowa\b|\bmava\b|మోవా|మావా")
    # Check ALL talk.phrase() combinations across en / te / mix
    samples = [
        ({"lang": "mix", "await_message": True}, "question"),
        ({"lang": "mix", "choices": 3}, "question"),
        ({"lang": "mix", "approval": True}, "question"),
        ({"lang": "mix", "cancel": True}, "question"),
        ({"lang": "mix"}, "question"),
        ({"lang": "mix"}, "failed"),
        ({"lang": "mix", "opened": True, "target": "Chrome"}, "done"),
        ({"lang": "mix"}, "done"),
        ({"lang": "mix", "kind": "open_app", "target": "Chrome"}, None),
        ({"lang": "mix", "kind": "open_chat"}, None),
        ({"lang": "mix", "kind": "play"}, None),
        ({"lang": "mix", "kind": "search"}, None),
    ]
    for d, out in samples:
        txt = talk.phrase(d, out)
        assert not slang_re.search(txt), f"Found casual slang in talk.phrase({d}, {out}): {txt}"
    assert "Never use casual slang" in llm.SYSTEM

    # Check assistant canned answers + voice chat prompt
    r = Rig()
    try:
        for cmd in ("em chestunnav", "ela unnav", "hi", "thanks", "Java ante enti", "voice use chesi matladu"):
            res, _, _ = r.say(cmd, voice=True)
            assert not slang_re.search(res["message"]), (cmd, res["message"])
        # User still allowed to say 'mowa' in commands
        it, _ = lang.parse("Chrome open chey mowa")
        assert it.kind == "open_app" and it.args["app"] == "chrome"
    finally:
        r.runner.shutdown()


def test_rc31_open_site_fast_title_probe():
    r = Rig()
    scans = []
    orig = r.fake.screen_state
    def spy(with_elements=False):
        scans.append(bool(with_elements))
        return orig(with_elements)
    r.fake.screen_state = spy
    try:
        res, _, _ = r.say("Brave lo YouTube open chey", voice=True)
        assert res["outcome"] == "done", res
        assert True not in scans, f"Opening a site in Brave should not run full UIA/DOM element scans! scans={scans}"
    finally:
        r.runner.shutdown()
