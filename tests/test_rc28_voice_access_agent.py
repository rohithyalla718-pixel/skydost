"""RC28 comprehensive tests mapped to user's video_1.mp4 Voice Access reference & requests:
- File Explorer duplicate folders (Sidebar / Quick access / Folder list) + location labels + ±px jitter tolerance + mouse click
- 'close all' & 'close all tabs'
- Multi-step Telugu 'chesi' chaining: 'chrome close chesi brave lo whatsapp open chey' (even when Chrome is background!)
- Inline Voice Access edits ('delete that', 'clear that', 'adi teesey')
- Voice & Video calls (WhatsApp/messengers) with safe Yes/No confirmation
- Universal File / Photo / Video / PDF / Document Upload (messengers + AI web/desktop) + executable blocking
- Multi-AI prompt surface detection (ChatGPT, Claude, Gemini, Perplexity, DeepSeek, Copilot, Grok)
"""
import os, tempfile, runpy
from pathlib import Path
from unittest.mock import patch
from skydost import lang, access
from skydost.live_voice import review, revised, tool_to_intent
from skydost.person_flow import ai_name, gpt, find_local_files, Flow, Request
from skydost.screen import Element, ScreenState
from skydost.selftest import Rig

Surface = runpy.run_path(str(Path(__file__).with_name("rc14_gate.py")))["Surface"]


def test_rc28_explorer_duplicates_with_locations_and_jitter():
    st = ScreenState(app="explorer.exe", window_title="Home - File Explorer", elements=[
        Element("Downloads", "TreeItem", rect=(18, 220, 175, 250)),
        Element("Downloads, Stored locally", "ListItem", rect=(290, 190, 440, 250)),
        Element("Downloads", "ListItem", rect=(310, 620, 490, 660)),
    ])
    st.hwnd = 50
    rows = access.matched(st, "Downloads")
    assert len(rows) == 3, rows
    assert access.location_label(rows[0], st) == "Sidebar"
    assert access.location_label(rows[1], st) == "Quick access"
    assert access.location_label(rows[2], st) == "Recent/Main"

    r = Rig(); f = r.fake
    clicked = []
    def ss(*a):
        return st
    def clk(e, button="left"):
        clicked.append((e.rect, button))
        st.window_title = "Downloads - File Explorer"
        return True
    f.screen_state = ss
    f.click_element = clk
    try:
        res1, _, _ = r.say("go to Downloads", voice=True)
        assert res1["outcome"] == "question" and "Sidebar" in res1["message"] and "Quick access" in res1["message"], res1
        # Simulate slight 4px layout jitter before user answers "2"
        st.elements[1].rect = (292, 192, 442, 252)
        res2, _, _ = r.say("2", voice=True)
        assert res2["outcome"] == "done" and len(clicked) == 1 and clicked[0][1] == "double", (res2, clicked)
    finally:
        r.runner.shutdown()


def test_rc28_close_all_windows_and_tabs():
    for cmd in ("close all", "close all windows", "anni close chey", "అన్నీ మూసెయ్"):
        it, _ = lang.parse(cmd)
        assert it.kind == "close_all" and not it.args["tabs_only"], (cmd, it)
    assert lang.parse("close all tabs")[0].args["tabs_only"] is True
    assert tool_to_intent("close_all", {"tabs_only": False}, "close all").kind == "close_all"

    r = Rig(); f = r.fake
    try:
        r.say("notepad open chey")
        r.say("chrome open chey")
        r.say("brave open chey")
        res, _, _ = r.say("close all")
        assert res["outcome"] == "done" and "Closed" in res["message"] and not f.chrome_running(), res
    finally:
        r.runner.shutdown()


def test_rc28_chrome_close_chesi_brave_lo_whatsapp():
    cmd = "chrome close chesi brave lo whatsapp open chey"
    it, _ = lang.parse(cmd)
    assert it.kind == "sequence" and len(it.args["steps"]) == 2, it
    assert review(cmd) == "ok"

    r = Rig(); f = r.fake
    f.installed_apps["WhatsApp"] = r"C:\fake\WhatsApp.exe"
    try:
        # Chrome is open first, THEN another app (notepad) is in front -> Chrome is background!
        r.say("chrome open chey")
        r.say("notepad open chey")
        assert f.focused_app == "notepad.exe" and f.chrome_running()
        res, _, _ = r.say(cmd, voice=True)
        assert res["outcome"] == "done", res
        assert not f.chrome_running(), "Chrome should have been focused and closed!"
        assert f.focused_app == "brave.exe", f.focused_app
        assert "web.whatsapp.com" in f.browsers["brave"]["tabs"][0]["url"], f.browsers["brave"]
        assert not f.launched_installed, "Must open WhatsApp IN Brave, not launch desktop app!"
    finally:
        r.runner.shutdown()


def test_rc28_voice_access_aliases_and_inline_delete():
    assert lang.parse("open vs gold")[0].args["app"] == "vscode"
    assert lang.parse("open vs kod")[0].args["app"] == "vscode"
    assert lang.parse("open power point")[0].args["app"] == "powerpoint"
    assert revised("Open Edge delete that") == ""
    assert revised("File Explorer open adi teesey") == ""
    assert revised("Open Edge delete last word Chrome") == "Open Chrome"


def test_rc28_voice_and_video_calls_with_confirmation():
    it_v, _ = lang.parse("Kiran ki video call chey")
    assert it_v.kind == "video_call" and it_v.args["name"] == "Kiran", it_v
    it_a, _ = lang.parse("call Nikhil")
    assert it_a.kind == "voice_call" and it_a.args["name"] == "Nikhil", it_a
    assert tool_to_intent("video_call", {"name": "Kiran", "site": "whatsapp"}, "video call Kiran").kind == "video_call"

    f = Surface(("WhatsApp", "web.whatsapp.com", "Kiran Kumar", "hi", "Search or start a new chat", "Type a message"))
    f.who = "Kiran Kumar"
    called = []
    orig_ss = f.screen_state
    def ss(with_elements=False):
        s = orig_ss(with_elements)
        s.elements.append(Element("Voice call", "Button", rect=(1400, 30, 1440, 70), meta={"kind": "voice_call", "hwnd": 55}))
        s.elements.append(Element("Video call", "Button", rect=(1460, 30, 1500, 70), meta={"kind": "video_call", "hwnd": 55}))
        return s
    orig_clk = f.click_element
    def clk(e, button="left"):
        if e.name in ("Voice call", "Video call"):
            assert e.meta.get("reviewed_send")
            called.append(e.name)
            return True
        return orig_clk(e, button)
    f.screen_state = ss
    f.click_element = clk
    r = Rig(fake=f)
    try:
        res1, _, _ = r.say("video call chey", voice=True)
        assert res1["outcome"] == "question" and "Video call Kiran Kumar?" in res1["message"] and not called, res1
        res2, _, _ = r.say("avunu", voice=True)
        assert res2["outcome"] == "done" and called == ["Video call"], (res2, called)
    finally:
        r.runner.shutdown()


def test_rc28_universal_upload_and_exe_blocked():
    assert lang.parse("photo upload chey")[0].kind == "upload_file"
    assert lang.parse("upload report.pdf from Downloads")[0].args["filename"] == "report.pdf"
    assert lang.parse("pdf upload chey")[0].args["media"] == "pdf"
    assert tool_to_intent("upload_file", {"media": "file", "filename": "virus.exe"}, "upload virus.exe") is None

    with tempfile.TemporaryDirectory() as tmp:
        pdf_path = os.path.join(tmp, "report.pdf")
        exe_path = os.path.join(tmp, "setup.exe")
        open(pdf_path, "wb").close()
        open(exe_path, "wb").close()
        with patch("os.path.expanduser", return_value=tmp):
            dl = os.path.join(tmp, "Downloads"); os.makedirs(dl, exist_ok=True)
            real_pdf = os.path.join(dl, "report.pdf")
            open(real_pdf, "wb").close()
            open(os.path.join(dl, "report.exe"), "wb").close()
            assert find_local_files("report.pdf", "downloads") == [real_pdf]
            assert find_local_files("report.exe", "downloads") == []

    # Live upload flow inside WhatsApp Web
    f = Surface(("WhatsApp", "web.whatsapp.com", "Kiran Kumar", "hi", "Search or start a new chat", "Type a message"))
    f.who = "Kiran Kumar"
    menu_open = [False]
    orig_ss = f.screen_state
    def ss(with_elements=False):
        s = orig_ss(with_elements)
        s.elements.append(Element("Attach", "Button", rect=(500, 900, 540, 940), meta={"kind": "attach", "hwnd": 55}))
        if menu_open[0]:
            s.elements.append(Element("Photos & videos", "MenuItem", rect=(500, 760, 660, 800), meta={"hwnd": 55}))
            s.elements.append(Element("Document", "MenuItem", rect=(500, 810, 660, 850), meta={"hwnd": 55}))
        return s
    orig_clk = f.click_element
    clicks = []
    def clk(e, button="left"):
        clicks.append(e.name)
        if e.name == "Attach":
            menu_open[0] = True; return True
        if e.name in ("Photos & videos", "Document"):
            menu_open[0] = False; return True
        return orig_clk(e, button)
    f.screen_state = ss
    f.click_element = clk
    r = Rig(fake=f)
    try:
        res, _, _ = r.say("photo upload chey", voice=True)
        assert res["outcome"] == "done" and clicks == ["Attach", "Photos & videos"], (res, clicks)
    finally:
        r.runner.shutdown()


def test_rc28_all_ai_web_and_desktop_surfaces():
    for url, expected in [
        ("https://chatgpt.com/", "ChatGPT"),
        ("https://claude.ai/new", "Claude"),
        ("https://gemini.google.com/app", "Gemini"),
        ("https://www.perplexity.ai/", "Perplexity"),
        ("https://chat.deepseek.com/", "DeepSeek"),
        ("https://copilot.microsoft.com/", "Copilot"),
        ("https://grok.com/", "Grok"),
    ]:
        st = ScreenState(app="brave.exe", tab_url=url)
        assert gpt(st) and ai_name(st) == expected, (url, ai_name(st))
    st_desk = ScreenState(app="claude.exe", tab_url="")
    assert gpt(st_desk) and ai_name(st_desk) == "Claude"
    assert tool_to_intent("ai_prompt", {"prompt": "Explain OOP", "site": "claude"}, "ask Claude explain OOP").kind == "ai_prompt"
