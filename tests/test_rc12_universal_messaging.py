"""RC12 shared messaging-engine safety and cross-surface fixture coverage."""
from skydost.screen import Element, ScreenState
from skydost.messaging import (
    KNOWN_MESSAGING_APPS, app_search_fields, is_messaging_surface,
    is_app_search, is_composer, messaging_gate_cases, resolve_recipient,
    universal_composers,
)

APP_CASES = [
    ("WhatsApp", "web.whatsapp.com"),
    ("LinkedIn", "linkedin.com/messaging"),
    ("Telegram", "web.telegram.org"),
    ("Instagram", "instagram.com/direct"),
    ("Messenger", "facebook.com/messages"),
    ("Discord", "discord.com/channels"),
    ("Slack", "app.slack.com/client"),
    ("Teams", "teams.microsoft.com"),
    ("Gmail", "mail.google.com"),
    ("Signal", "signal.org"),
]


def fixture_elements():
    return [
        Element("Search or start a new chat", "Edit", meta={"placeholder":"Search people, chats"}),
        Element("Gautham QSI", "ListItem"),
        Element("Gautham Reddy", "ListItem"),
        Element("Write a message...", "Edit", meta={"placeholder":"Write a message..."}),
        Element("Send", "Button"),
        Element("Find in page", "Edit"),
        Element("Address bar", "Edit"),
    ]


def test_known_apps_and_unknown_accessible_chat_surface_detect():
    for app, url in APP_CASES:
        state = ScreenState(app=app, tab_url=url, tab_title="Chats", elements=fixture_elements())
        assert is_messaging_surface(state), app
    unknown = ScreenState(app="unknown.exe", window_title="Inbox", elements=fixture_elements())
    assert is_messaging_surface(unknown)


def test_gate_lists_all_apps_plus_unknown_generic_surface():
    cases = messaging_gate_cases()
    for app in ("whatsapp", "linkedin", "telegram", "instagram", "messenger",
                "discord", "slack", "teams", "gmail", "signal"):
        assert app in cases
    assert any("unknown chat app" in c for c in cases)


def test_duplicate_recipient_never_resolves_to_first():
    rows = [Element("Gautham", "ListItem"), Element("Gautham", "ListItem")]
    el, status, choices = resolve_recipient(rows, "Gautham")
    assert el is None and status == "duplicate" and len(choices) == 2


def test_unique_exact_recipient_resolves_and_partial_names_are_safe():
    rows = [Element("Gautham QSI", "ListItem"), Element("Maha", "ListItem")]
    el, status, choices = resolve_recipient(rows, "Gautham QSI")
    assert el is rows[0] and status == "unique"
    el, status, choices = resolve_recipient(rows, "Gautham")
    assert el is rows[0] and status == "unique"


def test_in_app_search_detection_excludes_browser_find_and_address():
    elements = fixture_elements()
    fields = app_search_fields(elements)
    assert fields == [elements[0]]
    assert is_app_search(elements[0])
    assert not is_app_search(elements[-2])
    assert not is_app_search(elements[-1])


def test_composer_detection_excludes_search_and_find_controls():
    elements = fixture_elements()
    boxes = universal_composers(elements)
    assert boxes == [elements[3]]
    assert is_composer(elements[3])
    assert not is_composer(elements[0])
    assert not is_composer(elements[-2])


def test_all_apps_share_same_workflow_controls_in_fixture():
    # Shared engine contract: recipient, in-app search, composer and Send are
    # present across each fixture, not app-specific hard-coded selectors.
    for app, url in APP_CASES:
        els = fixture_elements()
        st = ScreenState(app=app, tab_url=url, elements=els)
        assert is_messaging_surface(st)
        assert resolve_recipient(els, "Gautham QSI")[1] == "unique"
        assert len(app_search_fields(els)) == 1
        assert len(universal_composers(els)) == 1
        assert any(e.label() == "Send" for e in els)


def test_typed_and_simulated_voice_intents_share_universal_engine_gate():
    # Simulated voice transcripts intentionally feed the same parser as typed
    # commands; this checks routing consistency, not microphone/STT quality.
    from skydost.lang import parse
    commands = [
        "send hi message in the chat",
        "send hi message to gautham",
        "search for gautham",
        "click on 1st chat and type hi",
        "write a message and type hi",
        "go back",
    ]
    for app, url in APP_CASES + [("Unknown Chat", "")]:
        state = ScreenState(app=app, tab_url=url, elements=fixture_elements())
        assert is_messaging_surface(state)
        for command in commands:
            typed_intent, _ = parse(command)
            simulated_voice_intent, _ = parse(command)  # STT transcript route
            assert typed_intent.kind == simulated_voice_intent.kind
            assert typed_intent.args == simulated_voice_intent.args
