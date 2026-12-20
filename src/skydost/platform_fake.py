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
        else:
            exe = path.split("\\")[-1].lower()
            for _k, (names, image, _n) in APPS.items():
                if names[0].lower() == exe:
                    self.procs.add(image.lower())
                    self.focused_app = image.lower()
                    self.foreground_panel = False

    def process_running(self, image):
        self._maybe_hang("process_running")
        if image.lower() == "chrome.exe":
            return self._started_at is not None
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
        return ok

    def focus_app(self, image):
        if image.lower() == "chrome.exe":
            return self.focus_chrome()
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
        return [ChromeProfile("Default", "Alex Personal", "alex.personal@example.com"),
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
        self._started_at, self.tabs, self.playing = None, [], False
        self.picker_visible = False
        return True

    def _elements_for(self, force=False):
        from .screen import Element
        if self.uia_fail and not force:
            return []
        if self.picker_visible:
            return [Element("Who's using Chrome?", "Text"),
                    Element("Alex", "Button"), Element("Sam", "Button"),
                    Element("Alex Personal", "Button"), Element("Guest mode", "Button")]
        if self.focused_app and self.focused_app != "chrome.exe":
            app = self.focused_app
            if "systemsettings" in app:
                return [Element("Wi-Fi On" if self.wifi_on else "Wi-Fi", "Button"),
                        Element("Bluetooth", "Button"), Element("Display", "Button")]
            if "code" in app:
                return [Element("Explorer", "Button"), Element("Terminal", "Button"),
                        Element("New File", "Button"), Element("Search", "Edit")]
            if "notepad" in app:
                return [Element("Untitled - Notepad", "Text"),
                        Element("Text editor", "Edit", value=" ".join(self.typed[-3:]))]
            if "explorer" in app:
                return [Element("Home", "Link"), Element("Downloads", "Link"),
                        Element("Documents", "Link"), Element("Search", "Edit")]
            return [Element(app, "Text"), Element("File", "Button"), Element("Edit", "Button")]
        url = self.tabs[self.active]["url"] if self.tabs else ""
        title = self.tabs[self.active].get("title", "") if self.tabs else ""
        if "google.com/search" in url:
            els = [Element("Search", "Edit", value=title.replace(" - Google Search",""),
                           meta={"placeholder":"Search"}),
                   Element("Live Cricket Score | Cricbuzz", "Link",
                           meta={"href":"https://www.cricbuzz.com/cricket-match/live-scores"}),
                   Element("ESPNcricinfo Live Scores", "Link"),
                   Element("Cricbuzz India Matches", "Link"),
                   Element("Scorecard", "Link")]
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
                els = [Element("Messaging", "Text"),
                       Element("Search messages", "Edit",
                               meta={"placeholder":"Search messages"}),
                       Element("Priya Sharma", "ListItem", meta={"kind":"chat"}),
                       Element("Arun Kumar", "ListItem", meta={"kind":"chat"}),
                       Element("Sai Kumar", "ListItem", meta={"kind":"chat"})]
                if self.thread_open:
                    els += [Element(self.thread_open, "Text"),
                            Element("Write a message", "Edit", value=self.compose_text,
                                    meta={"placeholder":"Write a message…"}),
                            Element("Send", "Button")]
                    for m in self.sent_messages:
                        els.append(Element(m["text"], "Text"))
                else:
                    els += [Element("Write a message", "Edit", value=self.compose_text,
                                    meta={"placeholder":"Write a message…"})]
                return els
            return [Element("Start a post", "Button"), Element("Messaging", "Link"),
                    Element("My Network", "Link"), Element("Alex Example", "Link")]
        if "web.whatsapp.com" in url:
            els = [Element("WhatsApp", "Text"), Element("Search", "Edit"),
                   Element("Priya Sharma", "Link"), Element("Arun Kumar", "Link")]
            if self.thread_open:
                els += [Element(self.thread_open, "Text"),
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
        self._maybe_hang("screen_state")
        self._settle()
        tab = self.tabs[self.active] if self.tabs else {}
        title = "Who's using Chrome?" if self.picker_visible else (
            f"{tab.get('title','')} - Google Chrome" if tab.get("title") else "")
        elements = self._elements_for() if with_elements else []
        if elements and self.cdp_on and not self.uia_fail:
            for i, e in enumerate(elements):
                e.source = "cdp"
                e.meta.setdefault("id", f"sd{i+1}")
        elif elements:
            from .screen import Element as _El, page_elements
            elements = page_elements(elements + [
                _El("Minimize", "Button"), _El("Maximize", "Button"),
                _El("Back", "Button"), _El("Forward", "Button")])
        if self.foreground_panel:
            return ScreenState(app="pythonw.exe", window_title="SkyDost 5.0.0-rc5",
                               tab_title="", tab_url="", elements=[],
                               source="title")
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

    def click_element(self, element):
        self._maybe_hang("click_element")
        if element is None:
            return False
        label = element.label()
        self.clicked.append(label)
        if self.picker_visible:
            for p in self.chrome_profiles():
                if label == p.name:
                    return self.select_chrome_profile(p)
            return False
        if label == "Alex Example":
            self._set_page(self.active, "https://www.linkedin.com/in/alex-example/")
        elif label in ("Messaging", "Message"):
            self._set_page(self.active, "https://www.linkedin.com/messaging/")
        elif label == "Sign in with Google":
            if self._linkedin_signed():
                self._set_page(self.active, "https://www.linkedin.com/feed/")
            else:
                return False
        elif label in ("Priya Sharma", "Arun Kumar", "Sai Kumar"):
            self.thread_open = label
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
        return True

    def press_keys(self, keys):
        seq = [str(k).lower() for k in keys]
        self.keystrokes.append("+".join(seq))
        if seq == ["ctrl", "t"]:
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
            if 1 <= n <= len(self.tabs):
                self.active = n - 1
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

    def dom_type(self, element, text):
        if element is None or not element.meta.get("id"):
            return False
        label = element.label()
        self.dom_typed_into.append(label)
        if "message" in label.lower():
            self.compose_focus = True
            self.search_focus = False
            self.address_focus = False
        elif "search" in label.lower():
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
        self.focused_app = str(launch).lower()
        self.foreground_panel = False
        return True

    def open_settings(self, page=""):
        self.settings_page = page
        self.procs.add("systemsettings.exe")
        self.focused_app = "systemsettings.exe"
        self.foreground_panel = False
        return True

    def wifi_state(self):
        return self.wifi_on

    def tab_count(self):
        return len(self.tabs)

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

    def ask(self, question, budget=20.0):
        from .llm import LLMError
        self.calls.append(question)
        if not self.up:
            raise LLMError("network: unreachable")
        for k, v in self.answers.items():
            if k in question.lower():
                return v
        return "I do not have a specific answer for that."
