"""Simulated Windows + Chrome + YouTube for the release gate.

It behaves like the real thing in the ways that broke RC1: Chrome is a
long-lived process that never 'finishes', page titles change only after a
delay, autoplay can be blocked, and any single call can be made to HANG."""
from __future__ import annotations

import json
import threading
import time

from .catalog import APPS
from .platform_base import Platform

SONGS = ["Naatu Naatu - Full Video Song", "Butta Bomma Full Video Song",
         "Ramuloo Ramulaa Video Song", "Samajavaragamana Lyrical", "Inkem Inkem Inkem Kaavaale",
         "Pushpa Srivalli Video Song", "Oo Antava Oo Oo Antava", "Saami Saami Full Song"]


def _results_html(query: str) -> str:
    vids = [{"videoRenderer": {"videoId": f"vid{i:08d}", "title": {"runs": [{"text": t}]}}}
            for i, t in enumerate(SONGS)]
    vids.insert(2, {"adSlotRenderer": {"x": 1}})
    data = {"contents": {"items": vids}}
    return f"<html><script>var ytInitialData = {json.dumps(data)};</script></html>"


class FakePlatform(Platform):
    def __init__(self, load_delay: float = 0.6, launch_delay: float = 0.8) -> None:
        self.load_delay, self.launch_delay = load_delay, launch_delay
        self.chrome_installed = True
        self.autoplay_blocked = False
        self.media_key_dead = False
        self.network_up = True
        self.foreground_ok = True
        self.volume = 40
        self.hang: set[str] = set()
        self.release = threading.Event()
        self.launches: list[tuple] = []
        self.keystrokes: list[str] = []
        self._started_at: float | None = None
        self.tabs: list[dict] = []          # {"url","title_at":(t,title), ...}
        self.active = 0
        self.playing = False
        self.media_presses = 0
        self.procs: set[str] = set()
        self.closed: list[str] = []
        # RC3 state: wrong profile by default, like the real log
        self.profile_dir = "Default"
        self.signed_in_profiles = {"Profile 1"}
        self.picker_visible = False
        self.picker_on_launch = False
        self._picker_done = False
        self._pending_profile_url = ""
        self.uia_fail = False
        self.clicked: list[str] = []
        self.typed: list[str] = []
        self.scrolled: list[tuple] = []
        self.thread_open = ""
        # RC4 state
        self.foreground_panel = False
        self.compose_text = ""
        self.compose_focus = False
        self.search_focus = False
        self.address_focus = False
        self.find_mode = False
        self.sent_messages = []
        self.closed_tabs = []
        self.scrolled_down = 0
        self.focused_app = ""
        self.wifi_on = False
        # RC5 state: fake CDP DOM + app-first + settings
        self.cdp_on = True
        self.installed_apps = {}        # name -> launch label (desktop apps)
        self.launched_installed = []
        self.settings_page = ""
        self.dom_typed_into = []        # element labels typed via DOM
        self.route_log = []
        self.cdp_restarts = 0
        self.preserved_url = ""
        self.settings_section = ""
        self.pointer_moves = []      # labels in order
        self.desktop_site = ""       # linkedin/whatsapp desktop live
        self.desktop_messages = False
        self.screen_calls = 0
        # RC7 universal: other browsers, editor doc, generic windows
        self.browsers = {k: {"tabs": [], "active": 0, "running": False,
                             "profile": "Default", "profile_name": "Alex"}
                         for k in ("brave", "edge", "firefox")}
        self.doc_text = ""; self.doc_name = ""; self.doc_saved = False
        self.clipboard = ""; self.selection = ""; self.wrap = False
        self.zoom = 100; self.find_found = None; self.undo_stack = []
        self.generic = {
            "mspaint.exe": {"title": "Untitled - Paint", "state": {"shapes": [], "saved": False},
                "elements": [("Pencil","Button"),("Rectangle","Button"),("Circle","Button"),
                             ("Fill","Button"),("File","Button"),("Save","Button"),("Canvas","Pane")]},
            "calculatorapp.exe": {"title": "Calculator", "state": {"display": "0"},
                "elements": [(x,"Button") for x in ("7","8","9","4","5","6","1","2","3","0","+","-","=","Clear")]},
            "winword.exe": {"title": "Document1 - Word", "state": {"text": "", "bold": False, "saved": False},
                "elements": [("Bold","Button"),("Italic","Button"),("Underline","Button"),
                             ("File","Button"),("Save","Button"),("Document","Edit")]},
            "excel.exe": {"title": "Book1 - Excel", "state": {"cells": {}, "saved": False},
                "elements": [("Bold","Button"),("Formula Bar","Edit"),("A1","Edit"),("File","Button"),("Save","Button")]},
            "explorer.exe": {"title": "Downloads - File Explorer",
                "state": {"files": {"report.txt": "Downloads", "photo.png": "Downloads"}, "renamed": {}, "copied": []},
                "elements": [("report.txt","ListItem"),("photo.png","ListItem"),("Downloads","Link"),
                             ("Documents","Link"),("Desktop","Link"),("Search","Edit")]},
            "spotify.exe": {"title": "Spotify", "state": {"playing": False, "track": "Naatu Naatu"},
                "elements": [("Play","Button"),("Pause","Button"),("Next","Button"),("Search","Edit")]},
            "zoom.exe": {"title": "Zoom Meeting", "state": {"joined": False, "muted": False, "camera": False, "sharing": False},
                "elements": [("Join","Button"),("Mute","Button"),("Unmute","Button"),
                             ("Start Video","Button"),("Share Screen","Button"),("Leave","Button")]},
            "ms-teams.exe": {"title": "Teams Meeting", "state": {"joined": False, "muted": False, "camera": False, "sharing": False},
                "elements": [("Join now","Button"),("Mute","Button"),("Unmute","Button"),
                             ("Turn camera on","Button"),("Share","Button"),("Leave","Button")]},
            "unknownapp.exe": {"title": "Acme Studio", "state": {"clicked": [], "text": ""},
                "elements": [("File","Button"),("Edit","Button"),("Export","Button"),
                             ("Project Name","Edit"),("Render","Button"),("Settings","Button")]},
        }
        self.generic_actions = []
        self.simulate_window_keys = False
        self.simulate_shortcut_fail: set[str] = set()
        self.pointer_clicks: list[tuple] = []
        self.virtual_desktops = 1
        self.current_desktop = 0
        self.window_snapped = ""
        self.locked = False
        self.clipboard_history_open = False
        self.emoji_open = False
        self.magnifier_zoom = 100
        self.narrator_on = False
        self.color_filters_on = False
        self.voice_typing_on = False
        self.browser_state = {"incognito": 0, "bookmarks": 0, "history": 0, "downloads": 0, "devtools": False, "fullscreen": False, "hard_reloads": 0, "zoom": 100}
        self.explorer_state = {"new_folders": 0, "properties": 0, "up": 0, "preview": False, "search_focus": False, "view": 6}
        self.caption_state = "normal"

    # -- helpers -----------------------------------------------------------
    def _maybe_hang(self, name: str) -> None:
        if name in self.hang:
            self.release.wait(3600)

    def _title_for(self, url: str) -> str:
        if "linkedin.com" in url and not self._linkedin_signed():
            return "LinkedIn Login, Sign in | LinkedIn"
        if "linkedin.com/messaging" in url: return "Messaging | LinkedIn"
        if "/in/alex-example" in url: return "Alex Example | LinkedIn"
        if "linkedin.com/search" in url: return "Search | LinkedIn"
        if "linkedin.com" in url: return "(3) Feed | LinkedIn"
        if "youtube.com/watch" in url:
            vid = url.split("v=")[1].split("&")[0]
            n = int(vid[3:])
            return f"{SONGS[n]} - YouTube"
        if "youtube.com/results" in url: return "results - YouTube"
        if "google.com/maps/search/" in url:
            from urllib.parse import unquote_plus
            return unquote_plus(url.split("/search/")[1])+" - Google Maps"
        if "google.com/search" in url:
            from urllib.parse import unquote_plus
            q = unquote_plus(url.split("q=",1)[1].split("&")[0]) if "q=" in url else ""
            return f"{q} - Google Search"
        if "scorecard" in url: return "Scorecard - Cricbuzz"
        if "cricbuzz.com" in url and "india" in url: return "India Matches - Cricbuzz"
        if "cricbuzz.com" in url: return "Live Cricket Score - Cricbuzz"
        if "web.whatsapp.com" in url: return "WhatsApp"
        if url.startswith("http"):
            from urllib.parse import urlparse
            host = urlparse(url).netloc.replace("www.","")
            return host.split(".")[0].title() + " - " + host
        if "mail.google.com" in url: return "Inbox (4) - Gmail"
        return url

    def _set_page(self, idx: int, url: str) -> None:
        tab = self.tabs[idx]
        if tab.get("url") and tab["url"] != url and not tab.get("_hist_nav"):
            tab.setdefault("history", []).append(tab["url"])
            tab["future"] = []
        tab["url"] = url
        tab["pending"] = (time.monotonic() + self.load_delay, self._title_for(url))
        if "youtube.com/watch" in url:
            tab["autoplay"] = True
        else:
            tab["autoplay"] = False

    def _settle(self) -> None:
        for t in self.tabs:
            if t.get("pending") and time.monotonic() >= t["pending"][0]:
                t["title"] = self._title_for(t["url"]) if t["url"].startswith("http") else t["pending"][1]
                t["pending"] = None
                t["playing"] = bool(t.get("autoplay")) and not self.autoplay_blocked
                t["autoplay"] = False

    # -- apps --------------------------------------------------------------
    def find_app(self, key):
        self._maybe_hang("find_app")
        if key == "chrome":
            return self.chrome_path()
        return f"C:\\fake\\{APPS[key][0][0]}"

    def launch(self, path, args=None):
        self._maybe_hang("launch")
        self.launches.append((path, tuple(args or [])))
        if path.lower().endswith("chrome.exe"):
            if self._started_at is None:
                self._started_at = time.monotonic()
                self.tabs = [{"url": "chrome://newtab", "title": "", "pending": None}]
                self.tabs[0]["pending"] = (self._started_at + self.launch_delay, "New Tab")
                self.active = 0
                if args:
                    self._set_page(0, args[0])
                    self.tabs[0]["pending"] = (self._started_at + self.launch_delay + self.load_delay,
                                               self._title_for(args[0]))
            elif args:
                self.tabs.append({"url": "", "title": "", "pending": None})
                self.active = len(self.tabs) - 1
                self._set_page(self.active, args[0])
            else:
                self.tabs.append({"url": "chrome://newtab", "title": "New Tab", "pending": None})
        elif path.lower().endswith(("brave.exe","msedge.exe","firefox.exe")):
            kind = {"brave.exe":"brave","msedge.exe":"edge","firefox.exe":"firefox"}[path.split("\\")[-1].lower()]
            b = self.browsers[kind]; b["running"] = True
            if not b["tabs"]:
                b["tabs"] = [{"url": (args[0] if args else "about:newtab"),
                              "title": "New Tab", "pending": None}]
            elif args:
                b["tabs"][b["active"]]["url"] = args[0]
            self.focused_app = path.split("\\")[-1].lower()
            self.foreground_panel = False
        else:
            exe = path.split("\\")[-1].lower()
            for _k, (names, image, _n) in APPS.items():
                if names[0].lower() == exe:
                    self.procs.add(image.lower())
                    self.focused_app = image.lower()
                    self.foreground_panel = False
                    self.compose_focus = False

    def process_running(self, image):
        self._maybe_hang("process_running")
        if image.lower() == "chrome.exe":
            return self._started_at is not None
        from .universal import BROWSER_BY_EXE
        if image.lower() in BROWSER_BY_EXE:
            k = BROWSER_BY_EXE[image.lower()]
            return self.chrome_running() if k == "chrome" else self.browsers[k]["running"]
        return image.lower() in self.procs

    def close_app(self, image):
        self.closed.append(image)
        self.procs.discard(image.lower())
        if image.lower() == "chrome.exe":
            self._started_at, self.tabs, self.playing = None, [], False
        return True

    # -- chrome ------------------------------------------------------------
    def chrome_path(self):
        return "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe" if self.chrome_installed else None

    def chrome_running(self):
        self._maybe_hang("chrome_running")
        return self._started_at is not None and time.monotonic() >= self._started_at + 0.05

    def focus_chrome(self):
        self._maybe_hang("focus_chrome")
        ok = self.foreground_ok and self._started_at is not None
        if ok:
            self.foreground_panel = False
            self.focused_app = "chrome.exe"
            # NOTE: desktop_site stays recorded; context lock decides
            # surface from screen_state app, cleared by tests manually
        return ok

    def focus_app(self, image):
        if image.lower() == "chrome.exe":
            return self.focus_chrome()
        from .universal import BROWSER_BY_EXE
        if image.lower() in BROWSER_BY_EXE:
            return self.focus_browser(BROWSER_BY_EXE[image.lower()])
        if image.lower() in self.procs:
            self.foreground_panel = False
            self.focused_app = image.lower()
            return True
        return False

    def chrome_title(self):
        self._maybe_hang("chrome_title")
        if not self.tabs:
            return ""
        self._settle()
        t = self.tabs[self.active]
        return f"{t.get('title', '')} - Google Chrome" if t.get("title") else ""

    def navigate_current_tab(self, url):
        self._maybe_hang("navigate_current_tab")
        if not self.foreground_ok or not self.tabs:
            return False
        self.keystrokes.append(url)
        self._set_page(self.active, url)
        return True

    def chrome_audio_active(self):
        self._maybe_hang("chrome_audio_active")
        if not self.tabs:
            return False
        self._settle()
        t = self.tabs[self.active]
        return bool(t.get("playing"))

    # ------------------------------------------------- RC3 screen / Jarvis
    def chrome_profiles(self):
        from .screen import ChromeProfile
        return [ChromeProfile("Default", "user", "user@example.com"),
                ChromeProfile("Profile 1", "Alex", "alex@example.com"),
                ChromeProfile("Profile 2", "Work", "work@example.com"),
                ChromeProfile("Profile 3", "Sam", "sam@example.com")]

    def _profile_name(self):
        for p in self.chrome_profiles():
            if p.directory == self.profile_dir:
                return p.name
        return ""

    def _linkedin_signed(self):
        return self.profile_dir in self.signed_in_profiles

    def launch_chrome(self, profile_dir, url="", restore=False):
        self._maybe_hang("launch_chrome")
        self.launches.append(("chrome.exe", (f"--profile-directory={profile_dir}", url,
                                             "--remote-debugging-port=9222",
                                             "--force-renderer-accessibility")))
        self.cdp_on = True
        if self.picker_on_launch and not self._picker_done:
            self.picker_visible = True
            self._picker_done = True
            if self._started_at is None:
                self._started_at = time.monotonic()
                self.tabs = [{"url": "chrome://profile-picker", "title": "Who's using Chrome?",
                              "pending": None}]
                self.active = 0
            self._pending_profile_url = url
            return True
        self.profile_dir = profile_dir or self.profile_dir
        self.picker_visible = False
        if restore and getattr(self, "_saved_tabs", None):
            self.cdp_restarts += 1
            self.tabs = self._saved_tabs
            self.active = min(self._saved_active, len(self.tabs) - 1)
            self._started_at = time.monotonic() - 1
            self.preserved_url = self.tabs[self.active].get("url", "")
            if url:
                self._set_page(self.active, url)
            return True
        if self._started_at is None:
            self._started_at = time.monotonic()
            self.tabs = [{"url": url or "chrome://newtab", "title": "", "pending": None}]
            self.active = 0
            if url:
                self._set_page(0, url)
                self.tabs[0]["pending"] = (self._started_at + self.launch_delay + self.load_delay,
                                           self._title_for(url))
            else:
                self.tabs[0]["pending"] = (self._started_at + self.launch_delay, "New Tab")
        elif url:
            # exact-profile window: reuse current tab like same-tab navigation
            self._set_page(self.active, url)
        return True

    def select_chrome_profile(self, profile):
        self._maybe_hang("select_chrome_profile")
        if profile is None:
            return False
        self.profile_dir = profile.directory
        self.picker_visible = False
        url = getattr(self, "_pending_profile_url", "") or "chrome://newtab"
        if not self.tabs:
            self.tabs = [{"url": url, "title": "", "pending": None}]; self.active = 0
        self._set_page(self.active, url)
        return True

    def close_chrome(self):
        self._maybe_hang("close_chrome")
        self.closed.append("chrome.exe")
        self._saved_tabs = [dict(x) for x in self.tabs]
        self._saved_active = self.active
        self._started_at, self.tabs, self.playing = None, [], False
        self.picker_visible = False
        return True

    def chrome_tab_urls(self):
        return [x.get("url", "") for x in self.tabs]

    def _elements_for(self, force=False):
        from .screen import Element
        if self.uia_fail and not force:
            return []
        if self.picker_visible:
            return [Element("Who's using Chrome?", "Text"),
                    Element("Alex", "Button"), Element("Sam", "Button"),
                    Element("user", "Button"), Element("Guest mode", "Button")]
        if self.desktop_site:
            site = self.desktop_site
            els = [Element(site.title(), "Text"),
                   Element("Home", "Button"), Element("Messaging", "Button"),
                   Element("Notifications", "Button"),
                   Element("Settings", "Button"), Element("Search", "Edit")]
            if self.settings_section=="app-settings":els.append(Element("Account preferences","Text"))
            if self.desktop_messages:
                els += [Element("Search messages", "Edit",
                                meta={"placeholder": "Search messages"}),
                        Element("Abhiram Tanna", "ListItem", meta={"kind": "chat"}),
                        Element("Ravi Kumar", "ListItem", meta={"kind": "chat"})]
                if self.thread_open:
                    els += [Element(self.thread_open, "Heading",meta={"kind":"header"}),
                            Element("Write a message", "Edit",
                                    value=self.compose_text,
                                    meta={"placeholder": "Write a message…"}),
                            Element("Send", "Button")]
                    for m in self.sent_messages:
                        els.append(Element(m["text"], "Text",meta={"kind":"outgoing"}))
            return els
        from .universal import BROWSER_BY_EXE
        if self.focused_app in BROWSER_BY_EXE and self.focused_app != "chrome.exe":
            kind = BROWSER_BY_EXE[self.focused_app]
            b = self.browsers[kind]
            tab = b["tabs"][b["active"]] if b["tabs"] else {"url": "", "title": ""}
            return self._page_elements(tab.get("url",""), tab.get("title",""))
        if self.focused_app in getattr(self, "generic", {}):
            g = self.generic[self.focused_app]
            els = [Element(n, r, value=(g["state"].get("text","") if r == "Edit" else ""))
                   for n, r in g["elements"]]
            if self.focused_app == "calculatorapp.exe":
                els.append(Element(str(g["state"].get("display","0")), "Text"))
            if self.focused_app == "explorer.exe":
                els += [Element(n, "ListItem") for n in g["state"].get("renamed", {}).values()]
            return els
        if self.focused_app and self.focused_app != "chrome.exe":
            app = self.focused_app
            if "systemsettings" in app:
                return [Element("System", "Button"), Element("Bluetooth & devices", "Button"),
                        Element("Network & internet", "Button"), Element("Apps", "Button"),
                        Element("Wi-Fi On" if self.wifi_on else "Wi-Fi", "Button"),
                        Element("Bluetooth", "Button"), Element("Display", "Button")]
            if "code" in app:
                return [Element("Explorer", "Button"), Element("Terminal", "Button"),
                        Element("New File", "Button"), Element("Search", "Edit")]
            if "notepad" in app:
                return [Element((self.doc_name or "Untitled") + " - Notepad", "Text"),
                        Element("File", "Button"), Element("Edit", "Button"),
                        Element("Text editor", "Edit", value=self.doc_text)]
            if "explorer" in app:
                return [Element("Home", "Link"), Element("Downloads", "Link"),
                        Element("Documents", "Link"), Element("Search", "Edit")]
            return [Element(app, "Text"), Element("File", "Button"), Element("Edit", "Button")]
        url = self.tabs[self.active]["url"] if self.tabs else ""
        title = self.tabs[self.active].get("title", "") if self.tabs else ""
        if "google.com/search" in url:
            els = [Element("Skip to main content", "Link", meta={"nav": True}),
                   Element("Accessibility help", "Link", meta={"nav": True}),
                   Element("AI Mode", "Link", meta={"nav": True}),
                   Element("All", "Link", meta={"nav": True}),
                   Element("News", "Link", meta={"nav": True}),
                   Element("Search", "Edit", value=title.replace(" - Google Search",""),
                           meta={"placeholder":"Search"}),
                   Element("Live Cricket Score | Cricbuzz", "Link",
                           meta={"href":"https://www.cricbuzz.com/cricket-match/live-scores",
                                 "main_result": True}),
                   Element("ESPNcricinfo Live Scores", "Link",
                           meta={"href":"https://www.espncricinfo.com/live-cricket-score",
                                 "main_result": True}),
                   Element("Cricbuzz India Matches", "Link",
                           meta={"href":"https://www.cricbuzz.com/cricket-team/india/2/matches",
                                 "main_result": True}),
                   Element("Scorecard", "Link",
                           meta={"href":"https://www.cricbuzz.com/live-cricket-scorecard/1",
                                 "main_result": True})]
            if self.scrolled_down:
                els.append(Element("India Tour Schedule", "Link"))
            return els
        if "cricbuzz.com" in url:
            els = [Element("Cricbuzz", "Text"), Element("Live Scores", "Link"),
                   Element("India Matches", "Link"), Element("Schedule", "Link"),
                   Element("India vs Australia - Live", "Link"),
                   Element("Scorecard", "Link"),
                   Element("India 314/1 beat Sri Lanka 311/5", "Text")]
            if self.scrolled_down:
                els.append(Element("Points Table", "Link"))
            return els
        if "linkedin.com" in url:
            if not self._linkedin_signed() or "/login" in url:
                return [Element("LinkedIn", "Text"), Element("Sign in", "Button"),
                        Element("Sign in with Google", "Button"),
                        Element("Email or phone", "Edit"),
                        Element("Password", "Edit", is_password=True)]
            if "/search/results/people" in url:
                return [Element("Search", "Edit", value="Alex Example"),
                        Element("Alex Example", "Link"),
                        Element("Alex Kumar", "Link"), Element("Messaging", "Link")]
            if "/in/" in url:
                return [Element("Alex Example", "Text"), Element("Message", "Button"),
                        Element("Connect", "Button"), Element("Messaging", "Link")]
            if "/messaging" in url:
                els = [Element("LinkedIn", "Link", meta={"nav": True}),
                       Element("new feed updates notifications Home", "Link",
                               meta={"nav": True}),
                       Element("My Network", "Link", meta={"nav": True}),
                       Element("Jobs", "Link", meta={"nav": True}),
                       Element("Messaging", "Text"),
                       Element("Search messages", "Edit",
                               meta={"placeholder":"Search messages"}),
                       Element("Abhiram Tanna", "ListItem", meta={"kind":"chat"}),
                       Element("Ravi Kumar", "ListItem", meta={"kind":"chat"}),
                       Element("Sai Kumar", "ListItem", meta={"kind":"chat"})]
                if self.thread_open:
                    els += [Element(self.thread_open, "Heading",meta={"kind":"header"}),
                            Element("Write a message", "Edit", value=self.compose_text,
                                    meta={"placeholder":"Write a message…"}),
                            Element("Send", "Button")]
                    for m in self.sent_messages:
                        els.append(Element(m["text"], "Text",meta={"kind":"outgoing"}))
                else:
                    els += [Element("Write a message", "Edit", value=self.compose_text,
                                    meta={"placeholder":"Write a message…"})]
                return els
            return [Element("Start a post", "Button"), Element("Messaging", "Link"),
                    Element("My Network", "Link"), Element("Alex Example", "Link")]
        if "web.whatsapp.com" in url:
            els = [Element("WhatsApp", "Text"), Element("Search", "Edit"),
                   Element("Abhiram Tanna", "Link"), Element("Ravi Kumar", "Link")]
            if self.thread_open:
                els += [Element(self.thread_open, "Heading",meta={"kind":"header"}),
                        Element("Type a message", "Edit", value=self.compose_text),
                        Element("Send", "Button")]
            return els
        if "mail.google.com" in url:
            return [Element("Inbox", "Text"), Element("Compose", "Button"),
                    Element("Search mail", "Edit")]
        if "youtube.com/watch" in url:
            return [Element(title, "Text"), Element("Play", "Button"),
                    Element("Subscribe", "Button")]
        if "youtube.com" in url:
            return [Element("YouTube", "Text"), Element("Search", "Edit"),
                    Element("Trending", "Link"), Element("Subscriptions", "Link")]
        if url.startswith("http"):
            from urllib.parse import urlparse
            host = urlparse(url).netloc.replace("www.", "")
            name = host.split(".")[0].title()
            return [Element(name, "Text"), Element("Home", "Link"),
                    Element("Search", "Edit"), Element("Login", "Link")]
        return [Element(title or "New Tab", "Text"), Element("Search Google", "Edit")]

    def screen_state(self, with_elements=False):
        from .screen import ScreenState
        self.screen_calls += 1
        self._maybe_hang("screen_state")
        self._settle()
        tab = self.tabs[self.active] if self.tabs else {}
        title = "Who's using Chrome?" if self.picker_visible else (
            f"{tab.get('title','')} - Google Chrome" if tab.get("title") else "")
        elements = self._elements_for() if with_elements else []
        for i,e in enumerate(elements):
            if e.name=="Search messages":e.value=getattr(self,"people_query","")
            if not e.rect:
                e.rect = (100, 100 + i * 40, 420, 136 + i * 40)
        if elements and self.cdp_on and not self.uia_fail:
            for i, e in enumerate(elements):
                e.source = "cdp"
                e.meta.setdefault("id", f"sd{i+1}")
        elif elements:
            from .screen import Element as _El, page_elements
            elements = page_elements(elements + [
                _El("Minimize", "Button"), _El("Maximize", "Button"),
                _El("Back", "Button"), _El("Forward", "Button")])
        # Like WindowsPlatform._target_hwnd, read the top non-panel window.
        from .universal import BROWSER_BY_EXE
        if self.focused_app in BROWSER_BY_EXE and self.focused_app != "chrome.exe":
            kind = BROWSER_BY_EXE[self.focused_app]; b = self.browsers[kind]
            tab = b["tabs"][b["active"]] if b["tabs"] else {}
            ttl = tab.get("title") or self._title_for(tab.get("url",""))
            return ScreenState(app=self.focused_app, window_title=ttl,
                               tab_title=ttl, tab_url=tab.get("url",""),
                               chrome_profile=b["profile"],
                               chrome_profile_name=b["profile_name"],
                               browser=kind, elements=elements,
                               source=("cdp" if kind in ("brave","edge") and elements
                                       else "uia" if elements else "title"))
        if self.focused_app=="code.exe":
            if with_elements and getattr(self,"terminal_visible",False):
                from .screen import Element
                elements.append(Element("Terminal input","Edit"))
            return ScreenState(app="code.exe",window_title="Visual Studio Code",elements=elements)
        if self.focused_app in getattr(self, "generic", {}):
            g = self.generic[self.focused_app]
            return ScreenState(app=self.focused_app, window_title=g["title"],
                               tab_title=g["title"], elements=elements,
                               doc_text=g["state"].get("text",""),
                               source="uia" if elements else "title")
        if "notepad" in (self.focused_app or ""):
            ttl = (self.doc_name or "Untitled") + " - Notepad"
            return ScreenState(app=self.focused_app, window_title=ttl,
                               tab_title=ttl, elements=elements,
                               doc_text=self.doc_text,
                               source="uia" if elements else "title")
        if self.desktop_site:
            return ScreenState(app=self.desktop_site + ".exe",
                               window_title=self.desktop_site.title(),
                               tab_title=self.desktop_site.title(), tab_url="",
                               chrome_profile="", chrome_profile_name="",
                               elements=elements,
                               source="uia" if elements else "title")
        return ScreenState(app=self.focused_app or ("chrome.exe" if self._started_at else ""),
                           window_title=title, tab_title=title,
                           tab_url=tab.get("url", ""),
                           chrome_profile=self.profile_dir,
                           chrome_profile_name=self._profile_name(),
                           picker_visible=self.picker_visible,
                           elements=elements,
                           source=("cdp" if elements and self.cdp_on
                                   and not self.uia_fail else
                                   "uia" if elements else "title"))

    def caption_action(self,st,action):
        # Match the screen_state fallback for an implicitly foreground simulated browser.
        if not self.focused_app and self._started_at and not self.desktop_site and st.app=="chrome.exe":self.focused_app=st.app
        from .screen import Element
        if st.app!=self.focused_app:return False
        self.move_pointer(Element(action.title(),"Button",rect=(700,0,750,40)))
        self.clicked.append(action.title())
        self.caption_state=action
        if action=="close" and st.app.lower()=="chrome.exe":self.close_app(st.app)
        return self.close_surface(st) if action=="close" else True

    def close_surface(self,st):
        if st.app!=self.focused_app:return False
        self.desktop_site=self.focused_app=""
        return True

    def close_all_windows(self):
        count = len(self.procs) + (1 if self._started_at else 0) + sum(1 for b in self.browsers.values() if b['running'])
        self.closed.extend(sorted(self.procs))
        self.procs.clear()
        if self._started_at:
            self.close_chrome()
        for k, b in self.browsers.items():
            if b['running']:
                b['running'] = False; b['tabs'] = []
        self.focused_app = self.desktop_site = ""
        return count, []

    def fill_file_dialog(self, filepath: str) -> bool:
        self.generic_actions.append(('upload_file', filepath))
        return True

    def pointer_test(self):
        self.pointer_moves.append(("test",100,100))
        return 100,100

    def move_pointer(self, element):
        if element is None:
            return False
        rect = element.rect or (0, 0, 0, 0)
        self.pointer_moves.append(
            (element.label(), (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2))
        return True

    def click_element(self, element):
        self._maybe_hang("click_element")
        if element is None:
            return False
        label = element.label()
        self.clicked.append(label)
        from .universal import BROWSER_BY_EXE as _BBE
        if self.focused_app in _BBE and self.focused_app != "chrome.exe":
            href = str(element.meta.get("href", ""))
            kind = _BBE[self.focused_app]
            if href:
                self.navigate_browser(kind, href)
            elif label == "Messaging":
                self.navigate_browser(kind, "https://www.linkedin.com/messaging/")
            elif label in ("Abhiram Tanna", "Ravi Kumar", "Sai Kumar"):
                self.thread_open = label; self.people_query=""
            elif label in ("Write a message", "Type a message"):
                self.compose_focus = True
            elif label == "Send" and self.compose_text:
                self.sent_messages.append({"to": self.thread_open, "text": self.compose_text})
                self.compose_text = ""
            return True
        if self.picker_visible:
            for p in self.chrome_profiles():
                if label == p.name:
                    return self.select_chrome_profile(p)
            return False
        if label == "Alex Example":
            self._set_page(self.active, "https://www.linkedin.com/in/alex-example/")
        elif label in ("Messaging", "Message"):
            if self.desktop_site:
                self.desktop_messages = True
            else:
                self._set_page(self.active, "https://www.linkedin.com/messaging/")
        elif label == "Settings" and self.desktop_site:
            self.settings_section = "app-settings"
        elif label == "Sign in with Google":
            if self._linkedin_signed():
                self._set_page(self.active, "https://www.linkedin.com/feed/")
            else:
                return False
        elif label in ("Abhiram Tanna", "Ravi Kumar", "Sai Kumar"):
            self.thread_open = label; self.people_query=""
        elif "Cricbuzz India" in label or label == "India Matches":
            self._set_page(self.active, "https://www.cricbuzz.com/cricket-team/india/2/matches")
        elif "Cricbuzz" in label or label == "Live Scores":
            self._set_page(self.active, "https://www.cricbuzz.com/cricket-match/live-scores")
        elif "ESPNcricinfo" in label:
            self._set_page(self.active, "https://www.espncricinfo.com/live-cricket-score")
        elif label == "Scorecard":
            self._set_page(self.active,
                           "https://www.cricbuzz.com/live-cricket-scorecard/1")
        elif label in ("Write a message", "Type a message"):
            self.compose_focus = True
        elif label == "Send":
            if self.compose_text:
                self.sent_messages.append({"to": self.thread_open, "text": self.compose_text})
                self.compose_text = ""
            self.compose_focus = False
        elif label in ("Search", "Search messages", "Search mail", "Search Google"):
            self.search_focus = True
        elif label in ("System", "Network & internet", "Apps",
                       "Bluetooth & devices", "Display"):
            self.settings_section = label
        elif label.startswith("Wi-Fi"):
            self.wifi_on = True
        elif label == "Home" and self.tabs and self.tabs[self.active]["url"].startswith("http"):
            from urllib.parse import urlparse
            u = urlparse(self.tabs[self.active]["url"])
            self._set_page(self.active, f"{u.scheme}://{u.netloc}/home")
        elif label == "Login" and self.tabs:
            self._set_page(self.active, self.tabs[self.active]["url"].rstrip("/") + "/login")
        elif label in ("Explorer", "Terminal", "New File", "Downloads", "Documents", "Home"):
            self.clicked.append("app:" + label)
        # RC7: generic window + other-browser page clicks
        g = self.generic.get(self.focused_app or "")
        if g is not None:
            g["state"].setdefault("clicked", []).append(label)
            if label=="Export":g["title"]="Export dialog"
            if label in ("Play",): g["state"]["playing"] = True
            if label in ("Pause",): g["state"]["playing"] = False
            if label in ("Save",): g["state"]["saved"] = True
            if label in ("Mute",): g["state"]["muted"] = True
            if label in ("Unmute",): g["state"]["muted"] = False
            if label in ("Join", "Join now"): g["state"]["joined"] = True
            if label in ("Leave",): g["state"]["joined"] = False
            if label in ("Bold", "Italic", "Underline"):
                g["state"][label.lower()] = True
        from .universal import BROWSER_BY_EXE
        if self.focused_app in BROWSER_BY_EXE and self.focused_app != "chrome.exe":
            href = str(element.meta.get("href", ""))
            if href:
                kind = BROWSER_BY_EXE[self.focused_app]
                self.navigate_browser(kind, href)
            elif label == "Messaging":
                kind = BROWSER_BY_EXE[self.focused_app]
                self.navigate_browser(kind, "https://www.linkedin.com/messaging/")
            elif label in ("Abhiram Tanna", "Ravi Kumar", "Sai Kumar"):
                self.thread_open = label; self.people_query=""
            elif label in ("Write a message", "Type a message"):
                self.compose_focus = True
            elif label == "Send":
                if self.compose_text:
                    self.sent_messages.append({"to": self.thread_open, "text": self.compose_text})
                    self.compose_text = ""
        return True

    def click_text(self, text):
        from .screen import find_element
        el = find_element(self._elements_for(), text)
        return bool(el and self.click_element(el))

    def type_text(self, text):
        self.keystrokes.append(text)
        self.typed.append(text)
        if self.compose_focus:
            self.compose_text += text
        elif "notepad" in (self.focused_app or "") or \
                (self.focused_app or "") in ("code.exe",):
            self.undo_stack.append(self.doc_text); self.doc_text += text
            self.doc_saved = False
        elif self.focused_app in getattr(self, "generic", {}):
            g = self.generic[self.focused_app]
            g["state"]["text"] = g["state"].get("text", "") + text
        return True

    def press_keys(self, keys):
        seq = [str(k).lower() for k in keys]
        self.keystrokes.append("+".join(seq))
        if seq==["ctrl","backtick"] and self.focused_app=="code.exe":
            self.terminal_visible=not getattr(self,"terminal_visible",False)
            return True
        if seq == ["ctrl", "t"]:
            from .universal import browser_kind
            kind=browser_kind(self.focused_app)
            if kind and kind!="chrome":
                b=self.browsers[kind]
                b["tabs"].append({"url":"about:blank","title":"New Tab"})
                b["active"]=len(b["tabs"])-1
                return True
            self.tabs.append({"url": "chrome://newtab", "title": "New Tab", "pending": None})
            self.active = len(self.tabs) - 1
        elif seq == ["ctrl", "w"]:
            if self.tabs:
                self.closed_tabs.append(self.tabs.pop(self.active))
                if not self.tabs:
                    self.tabs = [{"url": "chrome://newtab", "title": "New Tab", "pending": None}]
                self.active = min(self.active, len(self.tabs) - 1)
        elif seq == ["ctrl", "tab"]:
            if self.tabs: self.active = (self.active + 1) % len(self.tabs)
        elif seq == ["ctrl", "shift", "tab"]:
            if self.tabs: self.active = (self.active - 1) % len(self.tabs)
        elif seq == ["ctrl", "shift", "t"]:
            if self.closed_tabs:
                self.tabs.append(self.closed_tabs.pop())
                self.active = len(self.tabs) - 1
        elif seq in (["f5"], ["ctrl", "r"]):
            if self.tabs:
                self._set_page(self.active, self.tabs[self.active]["url"])
        elif seq == ["alt", "left"]:
            tab = self.tabs[self.active] if self.tabs else None
            if tab and tab.get("history"):
                tab.setdefault("future", []).append(tab["url"])
                tab["_hist_nav"] = True
                self._set_page(self.active, tab["history"].pop())
                tab["_hist_nav"] = False
        elif seq == ["alt", "right"]:
            tab = self.tabs[self.active] if self.tabs else None
            if tab and tab.get("future"):
                tab.setdefault("history", []).append(tab["url"])
                tab["_hist_nav"] = True
                self._set_page(self.active, tab["future"].pop())
                tab["_hist_nav"] = False
        elif seq == ["ctrl", "l"]:
            self.address_focus = True
        elif seq == ["ctrl", "f"]:
            self.find_mode = True
        elif seq == ["enter"]:
            if self.compose_focus and self.compose_text:
                self.sent_messages.append({"to": self.thread_open, "text": self.compose_text})
                self.compose_text = ""
            elif self.address_focus and self.typed:
                url = self.typed[-1]
                if not url.startswith("http"):
                    url = "https://www.google.com/search?q=" + url.replace(" ", "+")
                self._set_page(self.active, url)
                self.address_focus = False
        elif len(seq) == 2 and seq[0] == "ctrl" and seq[1].isdigit():
            n = int(seq[1])
            if n == 0:
                self.browser_state["zoom"] = 100
            elif n == 9 and self.tabs:
                self.active = len(self.tabs) - 1
            elif 1 <= n <= len(self.tabs):
                self.active = n - 1
        elif seq == ["ctrl", "shift", "r"]:
            self.browser_state["hard_reloads"] += 1
        elif seq == ["ctrl", "shift", "n"]:
            if self.focused_app == "explorer.exe":
                self.explorer_state["new_folders"] += 1
            else:
                self.browser_state["incognito"] += 1
        elif seq == ["ctrl", "shift", "i"] or seq == ["f12"]:
            self.browser_state["devtools"] = not self.browser_state["devtools"]
        elif seq == ["ctrl", "d"]:
            self.browser_state["bookmarks"] += 1
        elif seq == ["ctrl", "h"]:
            self.browser_state["history"] += 1
        elif seq == ["ctrl", "j"]:
            self.browser_state["downloads"] += 1
        elif seq == ["f11"]:
            self.browser_state["fullscreen"] = not self.browser_state["fullscreen"]
        elif seq == ["ctrl", "="] or seq == ["ctrl", "+"]:
            self.browser_state["zoom"] += 10
        elif seq == ["ctrl", "-"]:
            self.browser_state["zoom"] = max(25, self.browser_state["zoom"] - 10)
        elif seq == ["alt", "enter"] and self.focused_app == "explorer.exe":
            self.explorer_state["properties"] += 1
        elif seq == ["alt", "up"] and self.focused_app == "explorer.exe":
            self.explorer_state["up"] += 1
        elif seq == ["alt", "p"] and self.focused_app == "explorer.exe":
            self.explorer_state["preview"] = not self.explorer_state["preview"]
        elif seq in (["ctrl", "e"], ["f3"]) and self.focused_app == "explorer.exe":
            self.explorer_state["search_focus"] = True
        elif len(seq) == 3 and seq[:2] == ["ctrl", "shift"] and seq[2].isdigit():
            self.explorer_state["view"] = int(seq[2])
        elif seq == ["win", "l"]:
            self.locked = True
        elif seq == ["win", "v"]:
            self.clipboard_history_open = True
        elif seq in (["win", "."], ["win", ";"]):
            self.emoji_open = True
        elif seq == ["win", "left"]:
            self.window_snapped = "left"
        elif seq == ["win", "right"]:
            self.window_snapped = "right"
        elif seq == ["win", "ctrl", "d"]:
            self.virtual_desktops += 1
            self.current_desktop = self.virtual_desktops - 1
        elif seq == ["win", "ctrl", "left"]:
            self.current_desktop = max(0, self.current_desktop - 1)
        elif seq == ["win", "ctrl", "right"]:
            self.current_desktop = min(self.virtual_desktops - 1, self.current_desktop + 1)
        elif seq == ["win", "ctrl", "f4"] and self.virtual_desktops > 1:
            self.virtual_desktops -= 1
            self.current_desktop = min(self.current_desktop, self.virtual_desktops - 1)
        elif seq in (["win", "="], ["win", "+"]):
            self.magnifier_zoom += 100
        elif seq == ["win", "-"]:
            self.magnifier_zoom = max(100, self.magnifier_zoom - 100)
        elif seq == ["win", "esc"]:
            self.magnifier_zoom = 100
        elif seq == ["win", "ctrl", "enter"]:
            self.narrator_on = not self.narrator_on
        elif seq == ["win", "ctrl", "c"]:
            self.color_filters_on = not self.color_filters_on
        elif seq == ["win", "h"]:
            self.voice_typing_on = not self.voice_typing_on
        elif seq == ["ctrl", "alt", "delete"]:
            return False
        elif self.simulate_window_keys:
            if seq == ["win", "up"]:
                self.caption_state = "maximize"
                return True
            if seq == ["win", "down"]:
                self.caption_state = "restore" if self.caption_state == "maximize" else "minimize"
                return True
            if seq == ["alt", "f4"]:
                self.caption_state = "close"
                if self.focused_app == "chrome.exe":
                    self.close_app("chrome.exe")
                else:
                    self.desktop_site = self.focused_app = ""
                return True
        if "+".join(seq) in self.simulate_shortcut_fail:
            return False
        return True

    def scroll(self, direction, amount=3):
        self.scrolled.append((direction, amount))
        if direction == "down":
            self.scrolled_down += 1
        return True

    # ------------------------------------------------- RC5 CDP/app-first
    def cdp_available(self):
        return bool(self.cdp_on and self._started_at is not None)

    def dom_click(self, element):
        return bool(element is not None and element.meta.get("id")
                    and self.click_element(element))

    def replace_person_query(self,element,text):
        if element.name!="Search messages":return False
        return self.dom_type(element,text)

    def dom_type(self, element, text):
        if element is None or not element.meta.get("id"):
            return False
        label = element.label()
        self.dom_typed_into.append(label)
        if "message" in label.lower() and "search" not in label.lower():
            self.compose_focus = True
            self.search_focus = False
            self.address_focus = False
        elif "search" in label.lower():
            self.people_query=text
            self.compose_focus=False
            self.search_focus = True
        self.type_text(text)
        return text in self.compose_text if self.compose_focus else True

    def installed_app(self, name):
        want = "".join(c for c in (name or "").lower() if c.isalnum())
        for label, launch in self.installed_apps.items():
            key = "".join(c for c in label.lower() if c.isalnum())
            if key == want or want in key:
                return (label, launch)
        return None

    def launch_installed(self, launch):
        self.launched_installed.append(launch)
        low = str(launch).lower()
        for site in ("linkedin", "whatsapp"):
            if site in low:
                self.desktop_site = site
                self.focused_app = site + ".exe"
                self.foreground_panel = False
                return True
        self.desktop_site = ""
        exe = low.replace("/", "\\").split("\\")[-1]
        self.focused_app = exe if exe in self.generic else low
        if exe in self.generic:
            self.procs.add(exe)
        self.foreground_panel = False
        self.compose_focus = False
        return True

    def open_settings(self, page=""):
        self.settings_page = page
        if page:
            self.settings_section = page
        self.procs.add("systemsettings.exe")
        self.focused_app = "systemsettings.exe"
        self.foreground_panel = False
        return True

    def wifi_state(self):
        return self.wifi_on

    def tab_count(self):
        return len(self.tabs)

    local_vision=True  # local synthetic images only
    def screenshot_png(self):
        return b"\x89PNG-FAKE-SCREENSHOT"

    # -- system --------------------------------------------------------------
    def volume_keys(self, key, presses):
        self._maybe_hang("volume_keys")
        if key == "volume_up": self.volume = min(100, self.volume + 2 * presses)
        elif key == "volume_down": self.volume = max(0, self.volume - 2 * presses)
        elif key == "play_pause": self.media_presses += presses

    def master_volume(self):
        self._maybe_hang("master_volume")
        return self.volume

    def media_play_pause(self):
        self.media_presses += 1
        if self.media_key_dead:
            return
        for t in self.tabs[self.active:self.active + 1]:
            if "youtube.com/watch" in t.get("url", ""):
                t["playing"] = not t.get("playing")

    def fetch(self, url, timeout):
        self._maybe_hang("fetch")
        if not self.network_up:
            raise OSError("network unreachable")
        time.sleep(0.15)
        return _results_html(url)


    # ------------------------------------------------- RC7 universal
    def _page_elements(self, url, title=""):
        from .screen import Element
        if "google.com/search" in url:
            return [Element("Skip to main content", "Link", meta={"nav": True}),
                    Element("Search", "Edit", meta={"placeholder": "Search"}),
                    Element("Live Cricket Score | Cricbuzz", "Link",
                            meta={"href": "https://www.cricbuzz.com/cricket-match/live-scores",
                                  "main_result": True}),
                    Element("ESPNcricinfo Live Scores", "Link",
                            meta={"href": "https://www.espncricinfo.com/live-cricket-score",
                                  "main_result": True})]
        if "linkedin.com/messaging" in url:
            els = [Element("Messaging", "Text"),
                   Element("Search messages", "Edit", meta={"placeholder": "Search messages"}),
                   Element("Abhiram Tanna", "ListItem", meta={"kind": "chat"}),
                   Element("Ravi Kumar", "ListItem", meta={"kind": "chat"})]
            if self.thread_open:
                els += [Element(self.thread_open, "Heading",meta={"kind":"header"}),
                        Element("Write a message", "Edit", value=self.compose_text,
                                meta={"placeholder": "Write a message\u2026"}),
                        Element("Send", "Button")]
                els.extend(Element(m["text"],"Text",meta={"kind":"outgoing"}) for m in self.sent_messages if m["to"]==self.thread_open)
            else:
                els.append(Element("Write a message", "Edit", value=self.compose_text,
                                   meta={"placeholder": "Write a message\u2026"}))
            return els
        if "linkedin.com" in url:
            return [Element("Start a post", "Button"), Element("Messaging", "Link"),
                    Element("My Network", "Link"), Element("Alex Example", "Link")]
        if url.startswith("http"):
            from urllib.parse import urlparse
            host = urlparse(url).netloc.replace("www.", "")
            return [Element(host.split(".")[0].title(), "Text"),
                    Element("Home", "Link"), Element("Search", "Edit"),
                    Element("Login", "Link")]
        return [Element(title or "New Tab", "Text"), Element("Search", "Edit")]

    def discover_apps(self):
        out = {v[2]: v[0][0] for v in APPS.values()}
        out.update(self.installed_apps)
        for exe, g in self.generic.items():
            out[g["title"].split(" - ")[-1]] = exe
        return out

    def browser_path(self, kind):
        if kind == "chrome": return self.chrome_path()
        return {"brave": r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
                "edge": r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                "firefox": r"C:\Program Files\Mozilla Firefox\firefox.exe"}.get(kind)

    def browser_running(self, kind):
        return self.chrome_running() if kind == "chrome" else self.browsers[kind]["running"]

    def focus_browser(self, kind):
        if kind == "chrome": return self.focus_chrome()
        if not self.browsers[kind]["running"]: return False
        self.focused_app = {"brave": "brave.exe", "edge": "msedge.exe",
                            "firefox": "firefox.exe"}[kind]
        self.foreground_panel = False
        return True

    def browser_title(self, kind):
        if kind == "chrome": return self.chrome_title()
        b = self.browsers[kind]
        if not b["tabs"]: return ""
        t = b["tabs"][b["active"]]
        return t.get("title") or self._title_for(t.get("url", ""))

    def browser_profiles(self, kind):
        if kind == "chrome": return self.chrome_profiles()
        from .screen import ChromeProfile
        return [ChromeProfile("Default", "Alex", "alex@example.com"),
                ChromeProfile("Profile 1", "Sam", "sam@example.com")]

    def launch_browser(self, kind, profile_dir="", url=""):
        if kind == "chrome":
            return self.launch_chrome(profile_dir, url)
        b = self.browsers[kind]; b["running"] = True
        if profile_dir: b["profile"] = profile_dir
        for p in self.browser_profiles(kind):
            if p.directory == b["profile"]: b["profile_name"] = p.name
        if not b["tabs"]:
            b["tabs"] = [{"url": url or "about:newtab", "title": "New Tab", "pending": None}]
            b["active"] = 0
        elif url:
            b["tabs"][b["active"]] = {"url": url, "title": self._title_for(url), "pending": None}
        if url and b["tabs"]:
            b["tabs"][b["active"]]["title"] = self._title_for(url)
        self.launches.append((kind + ".exe", (f"--profile-directory={b['profile']}", url,
                                              "--remote-debugging-port=9223")))
        return self.focus_browser(kind)

    def navigate_browser(self, kind, url):
        if kind == "chrome": return self.navigate_current_tab(url)
        b = self.browsers[kind]
        if not b["running"]: return self.launch_browser(kind, "", url)
        if not b["tabs"]:
            b["tabs"] = [{"url": url, "title": self._title_for(url), "pending": None}]
        else:
            b["tabs"][b["active"]] = {"url": url, "title": self._title_for(url), "pending": None}
        self.keystrokes.append(url)
        return self.focus_browser(kind)

    def pointer_click(self, x, y, button="left", count=1):
        self.generic_actions.append(("pointer_click", x, y, button, count))
        self.pointer_clicks.append((int(x), int(y), button, int(count)))
        return True

    def focus_window_by_name(self, name):
        want = str(name or "").strip().lower()
        if want in ("chrome", "chrome.exe"):
            return self.focus_chrome()
        if want in ("brave", "edge", "firefox"):
            return self.focus_browser(want)
        if want in APPS:
            return self.focus_app(APPS[want][1])
        return bool(self.focused_app)

    def drag(self, x1, y1, x2, y2):
        self.generic_actions.append(("drag", x1, y1, x2, y2))
        g = self.generic.get(self.focused_app or "")
        if g is not None:
            g["state"].setdefault("shapes", []).append("drag")
        return True

    def universal_action(self, action, state=None):
        act = action.get("action", "")
        self.generic_actions.append((act, dict(action)))
        app = self.focused_app or ""
        g = self.generic.get(app)
        # editor / document
        if act.startswith("editor_") or act in ("copy", "paste"):
            if act == "editor_save":
                if not self.doc_name:
                    return (False, "untitled: ask filename")
                self.doc_saved = True
                return (True, f"Saved {self.doc_name} in Notepad.")
            if act == "editor_save_as":
                self.doc_name = action.get("text", "notes.txt"); self.doc_saved = True
                return (True, f"Saved as {self.doc_name} in Notepad.")
            if act == "editor_find":
                self.find_found = action.get("target", "") in self.doc_text
                return (self.find_found,
                        f"Found '{action.get('target','')}' in the document."
                        if self.find_found else
                        f"'{action.get('target','')}' was not found in the document.")
            if act == "editor_replace":
                self.undo_stack.append(self.doc_text)
                n = self.doc_text.count(action.get("target", ""))
                self.doc_text = self.doc_text.replace(action.get("target", ""),
                                                      action.get("text", ""))
                return (n > 0, f"Replaced {n} occurrence(s) in the document.")
            if act == "editor_select_all":
                self.selection = self.doc_text
                return (True, f"Selected all text ({len(self.selection)} characters).")
            if act == "copy":
                self.clipboard = self.selection or self.doc_text
                return (True, "Copied the selected text.")
            if act == "paste":
                self.undo_stack.append(self.doc_text); self.doc_text += self.clipboard
                return (True, "Pasted from the clipboard.")
            if act == "editor_new":
                self.doc_text, self.doc_name, self.doc_saved = "", "", False
                return (True, "New file is open in Notepad.")
            if act == "editor_wrap":
                self.wrap = bool(action.get("on", True))
                return (True, f"Word wrap is {'on' if self.wrap else 'off'}.")
            if act == "editor_zoom":
                d = action.get("dir", "in")
                self.zoom = 100 if d == "reset" else max(10, self.zoom + (10 if d == "in" else -10))
                return (True, f"Zoom is now {self.zoom}%.")
            if act == "editor_cut":
                self.clipboard = self.selection or self.doc_text
                self.undo_stack.append(self.doc_text); self.doc_text = ""; self.selection = ""
                return (True, "Cut the selected text.")
            if act == "editor_clear":
                self.undo_stack.append(self.doc_text); self.doc_text = ""; self.selection = ""
                return (True, "Cleared the text field.")
            if act == "editor_print":
                self.keystrokes.append("ctrl+p"); return (True, "Opened Print dialog.")
            if act == "editor_undo":
                if self.undo_stack: self.doc_text = self.undo_stack.pop()
                return (True, "Undone.")
            if act == "editor_redo":
                return (True, "Redone.")
        if act == "calculate":
            a, b, op = float(action["a"]), float(action["b"]), action["op"]
            r = {"plus": a+b, "+": a+b, "minus": a-b, "-": a-b,
                 "times": a*b, "*": a*b, "x": a*b,
                 "multiplied by": a*b, "divided by": a/b if b else 0,
                 "/": a/b if b else 0}[op]
            r = int(r) if r == int(r) else r
            if g is not None: g["state"]["display"] = str(r)
            return (True, f"{action['a']} {op} {action['b']} = {r} in Calculator.")
        if act == "draw":
            if g is not None:
                g["state"].setdefault("shapes", []).append(action.get("shape", "line"))
                g["state"]["saved"] = False
            return (True, f"Drew a {action.get('shape','line')} on the canvas.")
        if act == "rename_file":
            if g is not None:
                g["state"]["renamed"][action["target"]] = action["text"]
                g["state"]["files"][action["text"]] = g["state"]["files"].pop(action["target"], "Downloads")
            return (True, f"Renamed '{action['target']}' to '{action['text']}' in File Explorer.")
        if act == "copy_file":
            if g is not None: g["state"]["copied"].append((action["target"], action["text"]))
            return (True, f"Copied '{action['target']}' to {action['text']}.")
        if act == "meeting":
            tgt = action.get("target", "")
            if g is not None:
                st = g["state"]
                if tgt == "mute": st["muted"] = True
                elif tgt == "unmute": st["muted"] = False
                elif tgt == "join": st["joined"] = True
                elif tgt == "leave": st["joined"] = False
                elif tgt == "share": st["sharing"] = True
                elif tgt == "camera": st["camera"] = not st.get("camera")
            return (True, f"Meeting {tgt} done in the live meeting app.")
        if act == "format":
            if g is not None: g["state"][action.get("target", "bold")] = True
            return (True, f"{action.get('target','bold').title()} applied to the selection.")
        if act == "media_toggle":
            if g is not None: g["state"]["playing"] = not g["state"].get("playing")
            return (True, "Media play/pause toggled in the live app.")
        if act == "key":
            keys = list(action.get("keys") or ())
            ok = self.press_keys(keys)
            return (ok, f"Pressed {'+'.join(k.title() for k in keys)}." if ok else f"Could not press {'+'.join(k.title() for k in keys)}.")
        if act == "shortcut":
            if action.get("os_note") == "SAS_BLOCKED":
                return (False, "Windows reserves Ctrl+Alt+Delete for physical keyboards.")
            keys = list(action.get("keys") or ())
            ok = self.press_keys(keys)
            if not ok:
                return (False, f"Shortcut {'+'.join(k.title() for k in keys)} was not accepted.")
            return (True, f"Ran {action.get('label') or '+'.join(k.title() for k in keys)} ({'+'.join(k.title() for k in keys)}).")
        if act == "pointer_click":
            ok = self.pointer_click(int(action["x"]), int(action["y"]), action.get("button", "left"), int(action.get("count", 1)))
            return (ok, f"Clicked at ({action['x']}, {action['y']}).")
        if act == "window_focus":
            ok = self.focus_window_by_name(action.get("app", ""))
            return (ok, f"Focused {action.get('app') or 'active window'}." if ok else f"Could not find window '{action.get('app','')}'.")
        if act in ("click", "drag", "universal"):
            return (True, "Done in the live app.")
        return (False, f"'{act}' is not available in the live app.")


class FakeLLM:
    def __init__(self, answers=None, up=True):
        self.answers, self.up, self.calls = answers or {}, up, []

    def configured(self): return True

    def vision_elements(self, png, budget=18.0):
        plat = getattr(self, "platform", None)
        if plat is not None:
            els = plat._elements_for(force=True)
            for e in els:
                e.source = "vision"
            return els
        from .screen import Element
        return [Element("Alex Example", "Link", source="vision"),
                Element("Messaging", "Link", source="vision"),
                Element("Start a post", "Button", source="vision")]

    def ask(self, question, budget=20.0, reply_lang="en"):
        from .llm import LLMError
        self.calls.append(question)
        if not self.up:
            raise LLMError("network: unreachable")
        for k, v in self.answers.items():
            if k in question.lower():
                return v
        return "I do not have a specific answer for that."
