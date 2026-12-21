import sys, os
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from skydost.lang import parse, clean_query, is_complaint
from skydost.screen import Element, page_elements, is_message_box, is_search_box
from skydost.cdp import DOM_SNAPSHOT_JS, pick_free_port


def test_rc5_intents():
    assert parse("open avvaledu")[0].kind == "complaint"
    assert parse("work avvatledu mowa")[0].kind == "complaint"
    assert is_complaint("errors vastunnayi mowa")
    assert clean_query("ninna cricket score chuupi") == "yesterday cricket score"
    it = parse("open circkbuzz and check the live score")[0]
    assert it.kind == "sequence" and it.args["steps"][0] == "open cricbuzz"
    it = parse("ippudu 1st chat ki hi message ani send chey")[0]
    assert it.kind == "draft_message" and it.args["n"] == 1
    assert it.args["text"] == "hi"
    assert parse("settings lo wifi on chey")[0].kind == "settings_wifi"
    assert parse("scorecard open chey")[0].args["target"] == "scorecard"
    it = parse("kanipistunna chrome lo score card open chey mowa")[0]
    assert it.kind == "click" and it.args["target"] == "scorecard"
    assert parse("from open chey")[0].args["app"] == "chrome"


@pytest.mark.parametrize("phrase, kind, args", [
    ("open the first link", "click", {"target": "", "n": 1, "kind": "link"}),
    ("open the 1st link", "click", {"target": "", "n": 1, "kind": "link"}),
    ("2nd link click chey", "click", {"target": "", "n": 2, "kind": "link"}),
    ("3rd tab lo linkedin open chey", "tab_site", {"n": 3, "site": "linkedin"}),
])
def test_numbered_links_and_tabs(phrase, kind, args):
    intent, _ = parse(phrase)
    assert intent.kind == kind
    assert intent.args == args


def test_unknown_voice_site_waits_for_confirmation(tmp_path, monkeypatch):
    from skydost.runner import DONE, QUESTION
    from skydost.selftest import Rig

    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    rig = Rig()
    try:
        result, _, idle = rig.say("xyzqq open chey", voice=True, wait=5)
        assert idle and result["outcome"] == QUESTION
        assert not rig.fake.launches
        result, _, idle = rig.say("no", wait=5)
        assert idle and result["outcome"] == DONE
        assert "cancelled" in result["message"].lower()
        assert not rig.fake.launches
    finally:
        rig.runner.shutdown()


def test_page_elements_exclude_window_controls():
    els = [Element("Minimize", "Button"), Element("Maximize", "Button"),
           Element("Back", "Button"), Element("Forward", "Button"),
           Element("Priya Sharma", "ListItem", meta={"kind": "chat"}),
           Element("Live Cricket Score | Cricbuzz", "Link")]
    labels = [e.label() for e in page_elements(els)]
    assert labels == ["Priya Sharma", "Live Cricket Score | Cricbuzz"]


def test_message_box_never_search_box():
    search = Element("Search messages", "Edit",
                     meta={"placeholder": "Search messages"})
    compose = Element("Write a message", "Edit",
                      meta={"placeholder": "Write a message…"})
    assert is_search_box(search) and not is_message_box(search)
    assert is_message_box(compose) and not is_search_box(compose)


def test_cdp_snapshot_js_tags_elements():
    assert "data-skydost-id" in DOM_SNAPSHOT_JS
    assert "contenteditable" in DOM_SNAPSHOT_JS
    assert pick_free_port(9222) >= 9222
