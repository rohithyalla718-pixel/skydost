"""Nth link, link by name, and number badges over a simulated screen."""
from skydost import access
from skydost.screen import Element, ScreenState, rank_links

def el(name, role, y):
    return Element(name=name, role=role, rect=(100, y, 600, y + 30))

links = [el("Merry Christmas 2026", "Hyperlink", 100),
         el("CodeTantra Teach & Learn Anywhere CodeTantra https://auth.codetantra.com", "Hyperlink", 200),
         el("Read more", "Hyperlink", 260),
         el("byteXL \u2013 Apps on Google Play Google Play https://play.google.com \u203a store \u203a apps \u203a details", "Hyperlink", 300),
         el("byteXL \u2013 Apps on Google Play", "Text", 305)]
url = "https://google.com/search?q=x"
got = [e.name[:6] for e in rank_links(links, url)]
assert got == ["CodeTa", "byteXL"], got
st = ScreenState(app="chrome.exe", window_title="x", tab_url=url, elements=links)
rows = access.matched(st, "byteXL apps on google play")
assert [r.role for r in rows] == ["Hyperlink"], rows
assert len(access.matched(st, "*")) == 4
assert access.SHOW_NUMBERS.fullmatch("show numbers") and access.SHOW_NUMBERS.fullmatch("numbers chupinchu")
print("PASS nth link, link by name, show numbers")
