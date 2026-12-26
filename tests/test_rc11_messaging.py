"""RC11 regression tests for live messaging/search intent safety."""
from skydost.lang import parse
from skydost.universal import editor_action


def test_current_chat_message_is_not_a_fake_recipient():
    intent, _ = parse("send hi message in the chat")
    assert intent.kind == "draft_message"
    assert intent.args["name"] == ""
    assert intent.args["text"] == "hi"


def test_compound_first_chat_type_becomes_message_draft():
    intent, _ = parse("click on 1st chat and type hi")
    assert intent.kind == "draft_message"
    assert intent.args["n"] == 1
    assert intent.args["text"] == "hi"


def test_write_message_type_current_chat_draft():
    intent, _ = parse("write a message and type hi")
    assert intent.kind == "draft_message"
    assert intent.args["name"] == ""
    assert intent.args["text"] == "hi"


def test_bare_search_never_routes_to_editor_find():
    for phrase in ("search for gautham", "search for telugu songs", "search for famous songs"):
        assert editor_action(phrase) is None


def test_youtube_search_routes_to_youtube_not_editor_find():
    intent, _ = parse("search for telugu songs on youtube")
    assert intent.kind == "site_search"
    assert intent.args["site"] == "youtube"
    assert intent.args["query"] == "telugu songs"


def test_explicit_page_find_remains_editor_find():
    action = editor_action("find in page famous songs")
    assert action and action["action"] == "editor_find"
    assert action["target"] == "famous songs"


def test_back_navigation_and_window_controls_are_parsed():
    assert parse("go back")[0].kind == "tab"
    assert parse("maximize window")[0].kind in ("caption", "universal")
    assert parse("minimize window")[0].kind in ("caption", "universal")


def test_tanglish_search_is_a_search_intent_not_document_find():
    intent, _ = parse("go and search for gautham")
    assert intent.kind == "search"
    assert intent.args["query"] == "gautham"


def test_back_from_named_messaging_app_is_navigation():
    intent, _ = parse("go back from whatsapp")
    assert intent.kind == "tab"
    assert intent.args["action"] == "back"
