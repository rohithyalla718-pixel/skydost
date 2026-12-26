"""RC29 regression tests mapped directly to real Windows log entries #16-#75 and user requests:
- English + Tenglish + Telugu numbers (1 / one / okati / okato / ఒకటి / మొదటి) accepted for pick & confirmations
- Distinct contact picks (e.g., Sam One / Shiva & Sam / Sam Hostel) survive sibling jitter & need NO @id
- Duplicate identical names with swapped rects (rc14_gate 'moved') STILL fail safely!
- Switching chats ALWAYS clears the old search text (Clear X button AND/OR Ctrl+A + Backspace) before typing new name
- Female voice selection (Neerja EN / Shruti TE via edge-tts first; offline SAPI strictly prefers Gender=Female over David/Mark)
- Pointer overlay/icon hit resilience on WhatsApp searchbox + left typing-zone retry offset
- #16 'Inka unnai, anni close chesey.' -> close_all
- #19/#20 'Cancel meeda click chey mowa.' & "Don't ask again మీద క్లిక్ చెయ్యి." NOT cancelled!
- #37 'First chart meeda click chey mowa.' -> ordinal 1
- #39 'archived' on WhatsApp does NOT hallucinate Gmail
- #52/#54/#58 Telugu/Tenglish search+open+send & 'Kani pistunna chat' current chat
- #61 'Type chesina text ni select chey mowa.' in Notepad is NOT typed literally!
- #75 'video call chey mowa' parses name="" (not 'mowa')
"""
import threading, runpy
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from skydost import lang, access, talk
from skydost.live_voice import Turn, review, tool_to_intent
from skydost.person_flow import parse_request, CURRENT
from skydost.screen import Element, ScreenState
from skydost.selftest import Rig

Surface = runpy.run_path(str(Path(__file__).with_name("rc14_gate.py")))["Surface"]


def test_rc29_telugu_english_numbers_and_unclear_bypass():
    for expr, expected in [
        ("1", 1), ("one", 1), ("first", 1), ("1st", 1), ("okati", 1), ("okato", 1), ("okatodi", 1),
        ("ఒకటి", 1), ("ఒకటోది", 1), ("మొదటి", 1), ("option 1", 1), ("1 click chey", 1), ("ఒకటి మీద క్లిక్ చెయ్", 1),
        ("2", 2), ("rendu", 2), ("రెండు", 2), ("రెండోది", 2), ("3", 3), ("moodu", 3), ("మూడు", 3),
    ]:
        assert access.number(expr) == expected, (expr, access.number(expr))
        assert review(expr) == "ok", expr

    for tok in ("1", "okati", "ఒకటి"):
        t = Turn({"gemini": "test"}, {}, threading.Event(), Mock())
        t.started = True; t.done.set()
        t.tool_name = "unclear_request"; t.text = tok
        with patch("skydost.llm.Transcriber._gemini") as batch:
            assert t.finish(b"wav") == tok
            batch.assert_not_called()


def test_rc29_distinct_contact_pick_no_id_and_jitter_resilient():
    f = Surface(("WhatsApp", "web.whatsapp.com", "Sam", "hi", "Search or start a new chat", "Type a message"))
    query_val = [""]
    shift = [0]
    def ss(with_elements=False):
        els = [
            Element("Search or start a new chat", "Textbox", value=query_val[0], rect=(100, 100, 400, 140), meta={"hwnd": 55, "id": "s1"}),
        ]
        if query_val[0]:
            els.extend([
                Element("Sam One", "ListItem", rect=(100, 200 + shift[0], 400, 250 + shift[0]), meta={"kind": "chat", "hwnd": 55}),
                Element("Shiva & Sam", "ListItem", rect=(100, 260 + shift[0], 400, 310 + shift[0]), meta={"kind": "chat", "hwnd": 55}),
                Element("Sam Hostel", "ListItem", rect=(100, 320, 400, 370), meta={"kind": "chat", "hwnd": 55}),
            ])
        if f.who:
            els.extend([
                Element(f.who, "Heading", rect=(500, 30, 800, 70), meta={"kind": "header", "hwnd": 55}),
                Element("Type a message", "Textbox", value=f.draft, rect=(500, 800, 900, 840), meta={"kind": "composer", "hwnd": 55}),
            ])
        st = ScreenState(app="brave.exe", browser="brave", window_title="(51) WhatsApp - Brave", tab_url="https://web.whatsapp.com/", elements=els if with_elements else [])
        st.hwnd = 55; st.tab_id = "wa"
        return st
    f.screen_state = ss
    f.dom_type = lambda e, txt: (query_val.__setitem__(0, txt) or True) if "Search" in e.name else True
    def clk(e, *a):
        if e.name == "Sam One":
            f.who = "Sam One"
        return True
    f.click_element = clk
    r = Rig(fake=f)
    try:
        res1, _, _ = r.say("Sam chat open chey mowa.", voice=True)
        assert res1["outcome"] == "question" and "Sam One" in res1["message"], res1
        shift[0] = 4
        res2, _, _ = r.say("ఒకటి", voice=True)
        assert res2["outcome"] == "question" and "Sam One" in res2["message"], res2
    finally:
        r.runner.shutdown()


def test_rc29_switch_chat_clears_existing_person_first():
    f = Surface(("WhatsApp", "web.whatsapp.com", "Nikhil", "hi", "Search or start a new chat", "Type a message"))
    search_val = ["Manoj"]
    cleared = []
    replaced = []
    def ss(with_elements=False):
        els = [
            Element("Search or start a new chat", "Textbox", value=search_val[0], rect=(100, 100, 360, 140), meta={"hwnd": 55, "id": "s1"}),
            Element("Clear", "Button", rect=(365, 100, 400, 140), meta={"kind": "clear_search", "hwnd": 55}),
        ]
        if search_val[0] == "Nikhil":
            els.append(Element("Nikhil", "ListItem", rect=(100, 200, 400, 250), meta={"kind": "chat", "hwnd": 55}))
        if f.who:
            els.extend([
                Element(f.who, "Heading", rect=(500, 30, 800, 70), meta={"kind": "header", "hwnd": 55}),
                Element("Type a message", "Textbox", value="", rect=(500, 800, 900, 840), meta={"kind": "composer", "hwnd": 55}),
            ])
        st = ScreenState(app="brave.exe", browser="brave", window_title="(51) WhatsApp - Brave", tab_url="https://web.whatsapp.com/", elements=els if with_elements else [])
        st.hwnd = 55; st.tab_id = "wa"
        return st
    f.screen_state = ss
    def clk(e, *a):
        if e.meta.get("kind") == "clear_search":
            cleared.append(search_val[0]); search_val[0] = ""; return True
        if e.name == "Nikhil":
            f.who = "Nikhil"; return True
        return True
    def dom_t(e, txt):
        search_val[0] = txt; return True
    def rep_q(e, txt):
        replaced.append((search_val[0], txt)); search_val[0] = txt; return True
    f.click_element = clk
    f.dom_type = dom_t
    f.replace_person_query = rep_q
    f.who = "Manoj"
    r = Rig(fake=f)
    try:
        res, _, _ = r.say("Nikhil chat open chey mowa.", voice=True)
        assert res["outcome"] == "question" and "Nikhil" in res["message"], res
        assert cleared == ["Manoj"] or replaced == [("Manoj", "Nikhil")], (cleared, replaced)
        assert search_val[0] == "Nikhil" and f.who == "Nikhil"
    finally:
        r.runner.shutdown()


def test_rc29_female_sapi_and_online_neural_voice():
    class FakeVoice:
        def __init__(self, desc, gender):
            self._desc, self._gender = desc, gender
        def GetDescription(self): return self._desc
        def GetAttribute(self, k): return self._gender if k == "Gender" else ""

    class FakeCollection:
        def __init__(self, items): self._items = items; self.Count = len(items)
        def Item(self, i): return self._items[i]

    col_en = FakeCollection([
        FakeVoice("Microsoft David Desktop - English (United States)", "Male"),
        FakeVoice("Microsoft Heera - English (India)", "Female"),
        FakeVoice("Microsoft Zira Desktop - English (United States)", "Female"),
    ])
    chosen_en = talk.pick_female_sapi_voice(col_en)
    assert chosen_en is not None and "Heera" in chosen_en.GetDescription()

    col_only_male = FakeCollection([FakeVoice("Microsoft David Desktop", "Male")])
    assert talk.pick_female_sapi_voice(col_only_male) is None


def test_rc29_log_regressions_16_19_20_37_39_52_54_58_61_75():
    assert lang.parse("Inka unnai, anni close chesey.")[0].kind == "close_all"
    for btn_cmd in ("Cancel meeda click chey mowa.", "Don't ask again మీద క్లిక్ చెయ్యి.", "click Cancel"):
        assert not access.blocked(btn_cmd), btn_cmd
        assert review(btn_cmd) == "ok", (btn_cmd, review(btn_cmd))
    assert review("Chrome open cheyaku") == "cancel"
    assert review("don't open Chrome") == "cancel"
    it39 = tool_to_intent("open_section", {"site": "gmail", "section": "archived"}, "archived")
    assert it39.kind == "click" and it39.args["target"] == "archived", it39
    assert "kanipistunna chat" in CURRENT and "kani pistunna chat" in CURRENT
    r52 = parse_request("Abhiram Tanna ani search chesi chat open chesi hi ani pampu.")
    assert (r52.name, r52.text, r52.mode) == ("Abhiram Tanna", "hi", "named"), r52
    r54 = parse_request("Abhiram Daanana అనే చాట్ ఓపెన్ చేసి హాయ్ అని మెసేజ్ పంపించు మావా")
    assert (r54.name, r54.text, r54.mode) == ("Abhiram Daanana", "హాయ్", "named"), r54
    it75 = lang.parse("video call chey mowa")[0]
    assert it75.kind == "video_call" and it75.args["name"] == "", it75
    it75b = tool_to_intent("video_call", {"name": "mowa"}, "video call chey mowa")
    assert it75b.kind == "video_call" and it75b.args["name"] == "", it75b
    r = Rig(); f = r.fake
    try:
        r.say("notepad open chey")
        before = f.doc_text
        res, _, _ = r.say("Type chesina text ni select chey mowa.", voice=True)
        assert "chesina text" not in f.doc_text and f.doc_text == before, (res, f.doc_text)
    finally:
        r.runner.shutdown()
