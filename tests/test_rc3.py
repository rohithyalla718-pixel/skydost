import sys
sys.path.insert(0, "src")
from skydost.lang import parse
from skydost.screen import (Element, ScreenState, choose_profile, describe_screen,
                            find_element, linkedin_state, parse_local_state)

def test_jarvis_intents():
    assert parse("alex example profile open chey")[0].kind == "open_profile"
    assert parse("search for linkedin")[0].kind == "open_site"
    assert parse("do you see the linkedin page")[0].kind == "screen"
    assert parse("linkedin signin chey")[0].kind == "signin"
    it = parse("arun kumar ki hi bro ani message pampu")[0]
    assert it.kind == "draft_message" and it.args["text"] == "hi bro"
    assert parse("Chrome open cheyaku")[0].negated

def test_profile_choice():
    profs = parse_local_state({"profile": {"info_cache": {
        "Default": {"name": "Alex Personal", "user_name": "alex.personal@example.com"},
        "Profile 1": {"name": "Alex", "user_name": "alex@example.com"}}}})
    assert choose_profile(profs, preferred="Profile 1").directory == "Profile 1"
    assert choose_profile(profs, preferred="Alex").directory == "Profile 1"

def test_screen_logic():
    login = ScreenState(tab_title="LinkedIn Login, Sign in",
                        tab_url="https://www.linkedin.com/login",
                        elements=[Element("Sign in", "Button")])
    assert linkedin_state(login) == "login"
    assert "LinkedIn" in describe_screen(login, "do you see the linkedin page")
    assert find_element([Element("Alex Example", "Link")], "Alex Example") is not None
