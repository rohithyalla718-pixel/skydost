import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from skydost.lang import parse, clean_query
from skydost.planner import local_plan, parse_plan
from skydost.screen import ScreenState, Element

def test_rc4_intents():
    assert parse("ninna crciket score chupi")[0].args["query"] == "yesterday cricket score"
    assert parse("open cricbuzz and open the india matches")[0].kind == "sequence"
    assert parse("open the cricbuzz")[0].kind == "open_site"
    assert parse("yes 1st link click chey")[0].args["n"] == 1
    assert parse("open chrome with sam profile")[0].kind == "chrome_profile"
    assert parse("open chromi with sam profile")[0].kind == "chrome_profile"
    assert parse("now search for youtube")[0].kind == "open_site"
    assert parse("youtube close chey")[0].kind == "close_site"
    assert parse("open new tab")[0].kind == "tab"
    it = parse("now send hi message to the 1st chat")[0]
    assert it.kind == "draft_message" and it.args["n"] == 1 and it.args["text"] == "hi"
    it = parse("send hi message to abhiram tanna")[0]
    assert it.args["name"] == "Abhiram Tanna"
    assert parse("cricbuzz lo india match score chudu")[0].kind == "plan"
    assert parse("settings lo wifi on chey")[0].kind == "settings_wifi"  # RC5 direct
    assert clean_query("ninna crciket score chupi") == "yesterday cricket score"

def test_planner():
    st = ScreenState(app="chrome.exe", tab_title="Google Search",
                     elements=[Element("Cricbuzz", "Link")])
    assert local_plan("settings lo wifi on chey", st)[0]["do"] == "open_app"
    assert local_plan("cricbuzz lo india match score chudu", st)[0]["do"] == "open_site"
    steps = parse_plan('[{"do":"click","target":"Cricbuzz"},{"do":"delete","target":"x"}]')
    assert steps[0]["do"] == "click" and len(steps) == 1
    steps = parse_plan('[{"do":"click","target":"pay now"}]')
    assert steps[0]["do"] == "ask"
