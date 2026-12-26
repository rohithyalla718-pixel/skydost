"""New Tab with a chat shortcut is not a chat app; typing and searching must work there."""
import types
from skydost.messaging import is_messaging_surface
from skydost.screen import Element, ScreenState

def page(title, url, *els):
    return ScreenState(app="chrome.exe", window_title=title, tab_url=url,
                       elements=[Element(name=n, role=r, rect=(0, 0, 9, 9)) for n, r in els])

tile = ("Chat \u2014 Muse", "Hyperlink")
assert not is_messaging_surface(page("New Tab - Google Chrome", "", tile, ("Gmail", "Hyperlink")))
assert not is_messaging_surface(page("x - Google Search", "https://google.com/search?q=chat", tile))
assert not is_messaging_surface(page("Docs", "https://example.com", ("Live chat", "Hyperlink")))
assert is_messaging_surface(page("WhatsApp", "https://web.whatsapp.com/"))
assert is_messaging_surface(page("Acme", "https://acme.example", ("Type a message", "Edit")))
print("PASS chat-app detection")
