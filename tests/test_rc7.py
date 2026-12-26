from skydost import lang
from skydost.screen import ScreenState, surface_label
from skydost.universal import browser_kind, capability, editor_action, parse_universal


def test_rc7_intents():
    assert lang.parse("brave open chey")[0].args["app"] == "brave"
    assert lang.parse("firefox open chey")[0].kind == "open_app"
    assert lang.parse("save as notes.txt chey")[0].args["text"] == "notes.txt"
    assert lang.parse("25 plus 17 calculate chey")[0].kind == "universal"
    assert lang.parse("rectangle draw chey")[0].args["action"] == "draw"
    assert lang.parse("vaddu")[0].kind in ("no", "cancel")


def test_universal_logic():
    assert browser_kind("brave.exe") == "brave"
    assert browser_kind("msedge.exe") == "edge"
    assert capability("click_link", "notepad.exe")[0] is False
    assert capability("click_link", "brave.exe")[0] is True
    assert capability("editor_save", "notepad.exe")[0] is True
    assert editor_action("find hello chey")["target"] == "hello"
    assert parse_universal("rename a.txt to b.txt")["action"] == "rename_file"
    st = ScreenState(app="brave.exe", window_title="LinkedIn",
                     tab_url="https://www.linkedin.com/feed/", browser="brave")
    assert surface_label(st) == "LinkedIn (Brave tab)"
    st = ScreenState(app="notepad.exe", window_title="Untitled - Notepad")
    assert surface_label(st) == "Notepad (desktop app)"
