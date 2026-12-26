from skydost.lang import parse
from skydost.planner import local_plan
from skydost.screen import (Element, ScreenState, conversation_elements,
                            rank_links, surface_label)
from skydost.cdp import CDP


def test_rc6_intents():
    assert parse("new tab lo linkedin open chey")[0].kind == "tab_site"
    assert parse("go to system option")[0].kind == "settings_section"
    assert parse("messages open chey")[0].kind == "section"


def test_surface_labels():
    assert surface_label(ScreenState(app="linkedin.exe", window_title="LinkedIn")) == "LinkedIn (desktop app)"
    assert surface_label(ScreenState(app="chrome.exe", tab_url="https://www.linkedin.com/feed/")) == "LinkedIn (Chrome tab)"
    assert surface_label(ScreenState(app="systemsettings.exe", window_title="Settings")) == "Settings app"


def test_link_ranking_and_chats():
    els = [Element("Skip to main content", "Link", meta={"nav": True}),
           Element("Cricbuzz", "Link", meta={"href": "https://www.cricbuzz.com/", "main_result": True})]
    assert rank_links(els, "https://www.google.com/search?q=x")[0].label() == "Cricbuzz"
    chats = conversation_elements([
        Element("new feed updates notifications Home", "Link", meta={"nav": True}),
        Element("Abhiram Tanna", "ListItem", meta={"kind": "chat"})])
    assert [c.label() for c in chats] == ["Abhiram Tanna"]


def test_cdp_target_selection():
    pages = [{"title": "New Tab", "url": "chrome://newtab/", "type": "page"},
             {"title": "cricbuzz - Google Search", "url": "https://www.google.com/search?q=cricbuzz", "type": "page"}]
    cdp = CDP(9222); cdp.targets = lambda timeout=1.0: list(pages)
    assert "google.com/search" in cdp.active_target("cricbuzz - Google Search - Google Chrome")["url"]


def test_planner_site_context_no_google():
    st = ScreenState(app="chrome.exe", tab_url="https://www.cricbuzz.com/cricket-match/live-scores")
    steps = local_plan("cricbuzz lo india match score chudu", st)
    assert steps and all(s["do"] != "open_any" for s in steps)
    assert steps[0]["do"] == "click"
