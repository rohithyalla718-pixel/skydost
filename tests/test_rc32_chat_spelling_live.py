"""RC32 regression tests mapped directly to user screenshots (10:17 & 10:19):
- image_39a56e.jpg: 'okati' picking Sam with duplicate/overlapping DOM nodes & Groups-in-common subtitles MUST open chat cleanly (never 'These people cannot be distinguished reliably')
- image_3a23dc.jpg: 'Gautam chat open chey' while 'Sam' is in searchbox (even with multiple/wrapper searchboxes or missing aria-label) MUST clear 'Sam' and search 'Gautam' (never 'I could not verify a unique control in this window')
- image_3ba149.jpg: 'screen meeda unna chat ki hi ani pettu' AND 'స్క్రీన్ మీద కనిపిస్తున్న చాట్ కి ఏం చేస్తున్నావ్ అని మెసేజ్ పంపించు.' MUST draft straight into the live open chat ('Nikhil') and ask Yes/No (never fall through to LLM)
- Phonetic & fuzzy contact spelling flexibility: Gautam<->Gowtham/Goutham, Toshara<->Tushara, Keeran<->Kiran, Abhiram Thanna<->Abhiram Tanna
- Exact spelling is ALWAYS tried first before any variant; unrelated names never false-match!
- cdp.py DOM_SNAPSHOT_JS explicitly tags #side searchbox, X clear_search button, #main footer composer, and filters out 'are also in this group' subtitle spans.
"""
import runpy
from pathlib import Path
from skydost import cdp, lang
from skydost.person_flow import (
    parse_request, is_current_chat_ref, clickable_people,
    prefix_people, fuzzy_people, _phonetic_key, _spelling_variants,
)
from skydost.screen import Element, ScreenState
from skydost.selftest import Rig

Surface = runpy.run_path(str(Path(__file__).with_name("rc14_gate.py")))["Surface"]


def test_rc32_cdp_markers_and_group_filter():
    js = cdp.DOM_SNAPSHOT_JS
    assert "isWaSearch" in js and "isWaComposer" in js and "else if (isWaSearch) kind = 'search';" in js
    assert "are|is) also in this group" in js
    assert "data-testid=\"cell-frame-secondary\"" in js
    assert "dupRow" in js


def test_rc32_live_screen_chat_phrases_te_tenglish_en():
    # Exact sentence from image_3ba149.jpg (10:19 screenshot!)
    te_cmd = "స్క్రీన్ మీద కనిపిస్తున్న చాట్ కి ఏం చేస్తున్నావ్ అని మెసేజ్ పంపించు."
    r1 = parse_request(te_cmd)
    assert r1 and r1.mode == "current" and r1.text == "ఏం చేస్తున్నావ్", r1

    # Exact Tenglish prompt from user message
    t_cmd = "screen meeda unna chat ki hi ani pettu"
    r2 = parse_request(t_cmd)
    assert r2 and r2.mode == "current" and r2.text == "hi", r2

    for q, exp_body in [
        ("screen meeda kanipistunna chat ki hello ani message pampinchu", "hello"),
        ("screen lo unna chat ki ela unnav ani pampu", "ela unnav"),
        ("live lo unna chat ki ok ani pettu", "ok"),
        ("స్క్రీన్ మీద ఉన్న చాట్ కి హాయ్ అని పెట్టు", "హాయ్"),
        ("current chat lo good morning ani send chey", "good morning"),
    ]:
        req = parse_request(q)
        assert req and req.mode == "current" and req.text == exp_body, (q, req)

    # End-to-end inside live WhatsApp with Nikhil open on screen!
    f = Surface(("WhatsApp", "web.whatsapp.com", "Nikhil", "hi", "Search or start a new chat", "Type a message"))
    f.who = "Nikhil"
    r = Rig(fake=f)
    try:
        res, _, _ = r.say(te_cmd, voice=True)
        assert res["outcome"] == "question" and "Nikhil" in res["message"] and "ఏం చేస్తున్నావ్" in res["message"], res
        assert f.draft == "ఏం చేస్తున్నావ్" and f.sent == 0, f.draft
        r2_rig = Rig(fake=Surface(("WhatsApp", "web.whatsapp.com", "Nikhil", "hi", "Search or start a new chat", "Type a message")))
        r2_rig.fake.who = "Nikhil"
        try:
            res2, _, _ = r2_rig.say(t_cmd, voice=True)
            assert res2["outcome"] == "question" and "Nikhil" in res2["message"] and r2_rig.fake.draft == "hi", res2
        finally:
            r2_rig.runner.shutdown()
    finally:
        r.runner.shutdown()


def test_rc32_vamsi_okati_with_overlapping_duplicate_nodes():
    # Simulates image_39a56e.jpg: Sam search returns overlapping row nodes + group + Hostel + Clg!
    f = Surface(("WhatsApp", "web.whatsapp.com", "Sam", "hi", "Search or start a new chat", "Type a message"))
    search_val = ["Sam"]
    def ss(with_elements=False):
        els = [
            Element("Search or start a new chat", "Textbox", value=search_val[0], rect=(45, 110, 320, 145), meta={"kind": "search", "hwnd": 55, "id": "s1"}),
            Element("Clear", "Button", rect=(322, 112, 348, 142), meta={"kind": "clear_search", "hwnd": 55}),
        ]
        if search_val[0] == "Sam":
            # Overlapping duplicate DOM nodes for the exact same visual row!
            els.extend([
                Element("Sam 🖤", "ListItem", rect=(20, 200, 350, 260), meta={"kind": "chat", "hwnd": 55}),
                Element("Sam 🖤", "ListItem", rect=(25, 204, 345, 256), meta={"kind": "chat", "hwnd": 55}),
                Element("Shiva & Sam", "ListItem", rect=(20, 265, 350, 325), meta={"kind": "chat", "hwnd": 55}),
                Element("Sam Hostel", "ListItem", rect=(20, 330, 350, 390), meta={"kind": "chat", "hwnd": 55}),
                Element("Sam Clg!", "ListItem", rect=(20, 410, 350, 470), meta={"kind": "chat", "hwnd": 55}),
            ])
        if f.who:
            els.extend([
                Element(f.who, "Heading", rect=(400, 30, 700, 70), meta={"kind": "header", "hwnd": 55}),
                Element("Type a message", "Textbox", value=f.draft, rect=(400, 800, 900, 840), meta={"kind": "composer", "hwnd": 55}),
            ])
        st = ScreenState(app="brave.exe", browser="brave", window_title="(51) WhatsApp - Brave", tab_url="https://web.whatsapp.com/", elements=els if with_elements else [])
        st.hwnd = 55; st.tab_id = "wa"
        return st
    f.screen_state = ss
    f.click_element = lambda e, *a: (setattr(f, "who", "Sam") or True) if "Sam 🖤" in e.name else True
    f.dom_type = lambda e, txt: (search_val.__setitem__(0, txt) or True)
    # Check dedup removes overlapping duplicate Sam 🖤
    rows = clickable_people(ss(True), "Sam")
    assert len(rows) == 1, rows
    r = Rig(fake=f)
    try:
        res1, _, _ = r.say("Sam chat open chey", voice=True)
        # Either opens unique Sam 🖤 directly OR presents clean non-duplicate numbered choices
        if res1["outcome"] == "question" and "Which person?" in res1["message"]:
            res2, _, _ = r.say("okati", voice=True)
            assert res2["outcome"] == "question" and "Sam" in res2["message"] and "cannot be distinguished" not in res2["message"], res2
        else:
            assert res1["outcome"] == "question" and "Sam" in res1["message"] and "cannot be distinguished" not in res1["message"], res1
    finally:
        r.runner.shutdown()


def test_rc32_switch_from_vamsi_with_multiple_search_wrappers():
    # Simulates image_3a23dc.jpg: 'Sam' in search + outer wrapper + header Search button + Clear X!
    f = Surface(("WhatsApp", "web.whatsapp.com", "Gautam", "hi", "Search or start a new chat", "Type a message"))
    search_val = ["Sam"]
    typed = []
    def ss(with_elements=False):
        els = [
            # Outer wrapper + inner real searchbox -> field() must pick inner without returning None!
            Element("Search or start a new chat", "Textbox", value=search_val[0], rect=(40, 108, 355, 148), meta={"hwnd": 55}),
            Element("Search or start a new chat", "Textbox", value=search_val[0], rect=(45, 110, 320, 145), meta={"kind": "search", "hwnd": 55, "id": "inner"}),
            Element("Clear", "Button", rect=(322, 112, 348, 142), meta={"kind": "clear_search", "hwnd": 55}),
            Element("New chat", "Button", rect=(300, 30, 340, 70), meta={"hwnd": 55}),
            Element("Search", "Button", rect=(900, 30, 940, 70), meta={"hwnd": 55}),
        ]
        if search_val[0].lower() in ("gautam", "gowtham", "goutham"):
            els.append(Element("Gowtham Kumar", "ListItem", rect=(20, 200, 350, 260), meta={"kind": "chat", "hwnd": 55}))
        if f.who:
            els.extend([
                Element(f.who, "Heading", rect=(400, 30, 700, 70), meta={"kind": "header", "hwnd": 55}),
                Element("Type a message", "Textbox", value="", rect=(400, 800, 900, 840), meta={"kind": "composer", "hwnd": 55}),
            ])
        st = ScreenState(app="brave.exe", browser="brave", window_title="(51) WhatsApp - Brave", tab_url="https://web.whatsapp.com/", elements=els if with_elements else [])
        st.hwnd = 55; st.tab_id = "wa"
        return st
    f.screen_state = ss
    def clk(e, *a):
        if e.meta.get("kind") == "clear_search":
            search_val[0] = ""; return True
        if "Gowtham" in e.name:
            f.who = "Gowtham Kumar"; return True
        return True
    def dom_t(e, txt):
        typed.append(txt); search_val[0] = txt; return True
    f.click_element = clk
    f.dom_type = dom_t
    f.replace_person_query = dom_t
    f.who = "Nikhil"
    r = Rig(fake=f)
    try:
        res, _, _ = r.say("Gautam chat open chey mowa.", voice=True)
        assert res["outcome"] == "question" and "Gowtham Kumar" in res["message"], res
        assert typed[0] == "Gautam", f"Must try user's exact spelling first! typed={typed}"
    finally:
        r.runner.shutdown()


def test_rc32_phonetic_and_fuzzy_spelling_variants():
    assert _phonetic_key("Gautam") == _phonetic_key("Gowtham") == _phonetic_key("Goutham") == _phonetic_key("Gautham")
    assert _phonetic_key("Abhiram Thanna") == _phonetic_key("Abhiram Tanna")
    assert _phonetic_key("Keeran") == _phonetic_key("Kiran")
    assert "Gowtham" in _spelling_variants("Gautam") or "Goutham" in _spelling_variants("Gautam")
    assert "Tushara" in _spelling_variants("Toshara")

    st = ScreenState(app="brave.exe", tab_url="https://web.whatsapp.com/", elements=[
        Element("Gowtham", "ListItem", rect=(20, 100, 300, 150), meta={"kind": "chat"}),
        Element("Tushara", "ListItem", rect=(20, 160, 300, 210), meta={"kind": "chat"}),
        Element("Abhiram Tanna", "ListItem", rect=(20, 220, 300, 270), meta={"kind": "chat"}),
        Element("Alex Kumar", "ListItem", rect=(20, 280, 300, 330), meta={"kind": "chat"}),
    ])
    assert [e.label() for e in fuzzy_people(st, "Gautam")] == ["Gowtham"]
    assert [e.label() for e in fuzzy_people(st, "Toshara")] == ["Tushara"]
    assert [e.label() for e in fuzzy_people(st, "Abhiram Thanna")] == ["Abhiram Tanna"]
    assert fuzzy_people(st, "Zxyqwe") == []
