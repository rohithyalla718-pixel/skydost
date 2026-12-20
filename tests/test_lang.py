import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from skydost.lang import parse

CASES = [
 ("Chrome open chey", "open_app", False), ("Chrome open cheyaku", "open_app", True),
 ("chrome open cheyyaku", "open_app", True), ("క్రోమ్ ఓపెన్ చేయకు", "open_app", True),
 ("Telugu songs play chey", "play", False), ("third song pettu", "play_nth", False),
 ("మూడో సాంగ్ పెట్టు", "play_nth", False), ("LinkedIn open chey", "open_site", False),
 ("andulo messages open chey", "section", False), ("volume penchu", "volume", False),
 ("వాల్యూమ్ పెంచు", "volume", False), ("Java ante enti", "ask", False),
 ("జావా అంటే ఏంటి", "ask", False), ("vaddu", "cancel", False), ("next song", "music_step", False),
 ("what is python", "ask", False), ("krome open chey", "open_app", False),
]
def test_cases():
    for text, kind, neg in CASES:
        it, _ = parse(text)
        assert (it.kind, it.negated) == (kind, neg), (text, it)
