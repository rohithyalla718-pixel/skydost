"""RC41 regression tests mapped directly to user's 2026-12-25 00:51-00:56 RC40 live log (#1-#7)."""
from __future__ import annotations

import asyncio
import copy
import json
import queue
import threading
import time

from skydost import v253_voice
from skydost.screen import Element, ScreenState
from skydost.selftest import Rig

# 1. Log #3: click_name "YouTube" matches access.handle() single-scan fast-path (no 4x scans!)
r1 = Rig()
try:
    scans = []
    cur = [ScreenState(
        app="chrome.exe",
        window_title="New Tab - Google Chrome",
        source="uia-cache",
        elements=[Element("YouTube", "Button", rect=(650, 660, 740, 716))],
    )]
    cur[0].hwnd = 77
    clicked = []
    def ss(with_elements=False):
        scans.append(bool(with_elements))
        return copy.deepcopy(cur[0])
    def clk(el, button="left"):
        clicked.append(el.name)
        nxt = copy.deepcopy(cur[0])
        nxt.window_title = "Untitled - Google Chrome"
        nxt.tab_url = "https://www.youtube.com/"
        cur[0] = nxt
        return True
    r1.fake.screen_state = ss
    r1.fake.click_element = clk
    t = r1.runner.submit('click_name "YouTube"', "v253_live")
    t.data["v253_live"] = True
    assert r1.runner.wait_idle(10)
    res = [e[1] for e in r1.events if e[0] == "result"][-1]
    assert res["outcome"] == "done" and clicked == ["YouTube"], (res, clicked)
    assert scans.count(True) == 2, f"Expected 1 pre-click scan + 1 verify scan, got {scans}"
    print("PASS #3 single-scan click_name fast-path")
finally:
    r1.runner.shutdown()

# 2. Log #6: choose 1 on UIA Hyperlink Home (no href metadata!) returns DONE when URL/text changed
r2 = Rig()
try:
    cur_yt = [ScreenState(
        app="chrome.exe",
        window_title="(578) Wallsflow - YouTube - Google Chrome",
        tab_url="",
        source="uia-cache",
        elements=[
            Element("Home", "Hyperlink", rect=(100, 200, 180, 238)),
            Element("Home", "TabItem", rect=(100, 10, 200, 42)),
        ],
    )]
    cur_yt[0].hwnd = 88
    r2.fake.screen_state = lambda *a: copy.deepcopy(cur_yt[0])
    def clk_home(el, button="left"):
        nxt = copy.deepcopy(cur_yt[0])
        nxt.tab_url = "https://youtube.com"
        nxt.elements.append(Element("Trending", "Hyperlink", rect=(100, 260, 180, 290)))
        cur_yt[0] = nxt
        return True
    r2.fake.click_element = clk_home
    t1 = r2.runner.submit('click_name "Home"', "v253_live")
    t1.data["v253_live"] = True
    assert r2.runner.wait_idle(10)
    res1 = [e[1] for e in r2.events if e[0] == "result"][-1]
    assert res1["outcome"] == "question" and "1 to 2" in res1["message"], res1

    t2 = r2.runner.submit("choose 1", "v253_live")
    t2.data["v253_live"] = True
    assert r2.runner.wait_idle(10)
    res2 = [e[1] for e in r2.events if e[0] == "result"][-1]
    assert res2["outcome"] == "done", res2
    print("PASS #5/#6 choose 1 UIA Hyperlink verified DONE without href")
finally:
    r2.runner.shutdown()

# 3. Log #4: type "Telugu Songs" on YouTube does 1 scan & routes to YouTube Search (ignoring Chrome address bar!)
r3 = Rig()
try:
    yt_scans = []
    typed_into = []
    pressed = []
    yt_st = ScreenState(
        app="chrome.exe",
        window_title="(578) Wallsflow - YouTube - Google Chrome",
        tab_url="https://www.youtube.com/",
        source="uia-cache",
        elements=[
            Element("Address and search bar", "Edit", rect=(100, 50, 800, 80), meta={"hwnd": 99, "id": "addr"}),
            Element("Search", "Edit", rect=(300, 120, 750, 156), meta={"hwnd": 99, "id": "s1"}),
        ],
    )
    yt_st.hwnd = 99
    def yt_ss(with_elements=False):
        yt_scans.append(bool(with_elements))
        return copy.deepcopy(yt_st)
    r3.fake.screen_state = yt_ss
    r3.fake.focused_value = lambda e: ""
    r3.fake.dom_type = lambda e, txt: (typed_into.append((e.name, txt)) or True)
    r3.fake.submit_search = lambda e, q: True
    r3.fake.press_keys = lambda ks: (pressed.append(list(ks)) or True)
    r3.fake.click_element = lambda e, *a: True

    t_yt = r3.runner.submit('type "Telugu Songs"', "v253_live")
    t_yt.data["v253_live"] = True
    assert r3.runner.wait_idle(10)
    res_yt = [e[1] for e in r3.events if e[0] == "result"][-1]
    assert res_yt["outcome"] == "done" and typed_into == [("Search", "Telugu Songs")] and pressed == [["enter"]], (res_yt, typed_into, pressed)
    assert yt_scans.count(True) == 1, f"Expected 1 UIA scan (was 4!), got {yt_scans}"
    print("PASS #4 YouTube type -> single-scan Search + Enter (address bar excluded)")
finally:
    r3.runner.shutdown()

# 4. Log #4 safety: messaging searchbox MUST NOT be typed into via bare type!
r4 = Rig()
try:
    li_st = ScreenState(
        app="chrome.exe",
        window_title="Messaging | LinkedIn - Google Chrome",
        tab_url="https://www.linkedin.com/messaging/",
        source="uia-cache",
        elements=[Element("Search messages", "Edit", rect=(40, 120, 280, 160), meta={"hwnd": 101})],
    )
    li_st.hwnd = 101
    r4.fake.screen_state = lambda *a: copy.deepcopy(li_st)
    r4.fake.focused_value = lambda e: ""
    bad_typed = []
    r4.fake.dom_type = lambda e, txt: (bad_typed.append(txt) or True)
    r4.fake.press_keys = lambda ks: True
    res_msg = r4.say('type "hi"', voice=False)[0]
    assert not bad_typed and res_msg["outcome"] == "question", (res_msg, bad_typed)
    print("PASS messaging searchbox stays protected against bare type")
finally:
    r4.runner.shutdown()

# 5. Log #1: Chrome open in front with unreadable toolbar profile label finishes DONE in v253_live
r5 = Rig()
try:
    r5.fake._started_at = time.monotonic() - 2
    r5.fake.tabs = [{"url": "chrome://newtab", "title": "New Tab", "pending": None}]
    r5.fake.focused_app = "chrome.exe"
    r5.fake.verify_app = lambda key, prof: False
    t_ch = r5.runner.submit("open_app chrome", "v253_live")
    t_ch.data["v253_live"] = True
    assert r5.runner.wait_idle(10)
    res_ch = [e[1] for e in r5.events if e[0] == "result"][-1]
    assert res_ch["outcome"] == "done" and "profile icon" in res_ch["message"].lower(), res_ch
    print("PASS #1 Chrome open_app succeeds honestly when profile icon hidden from UIA")
finally:
    r5.runner.shutdown()

# 6. Log #7: Empty foreground window yields clear user-facing error (matches WindowsPlatform.activate PlatformError)
r6 = Rig()
try:
    from skydost.platform_base import PlatformError
    r6.fake.screen_state = lambda *a: ScreenState(app="", window_title="", source="title")
    def _no_fg_press(_keys):
        raise PlatformError("The live window changed. Please select it again.")
    r6.fake.press_keys = _no_fg_press
    t_nf = r6.runner.submit("hotkey alt+f4", "v253_live")
    t_nf.data["v253_live"] = True
    assert r6.runner.wait_idle(10)
    res_nf = [e[1] for e in r6.events if e[0] == "result"][-1]
    assert res_nf["outcome"] == "failed" and "No active window is focused" in res_nf["message"], res_nf
    print("PASS #7 clear no-foreground-window message")
finally:
    r6.runner.shutdown()

# 7. Concise V253_SYSTEM_INSTRUCTION + YouTube web_search rule + non-blocking dispatch thread
assert len(v253_voice.V253_SYSTEM_INSTRUCTION) <= 1800, len(v253_voice.V253_SYSTEM_INSTRUCTION)
assert "web_search youtube" in v253_voice.V253_SYSTEM_INSTRUCTION

entered = threading.Event()
release = threading.Event()
second_msg_seen = threading.Event()
msgs = [
    json.dumps({"serverContent": {"outputTranscription": {"text": "CMD: open_app notepad"}, "turnComplete": True}}),
    json.dumps({"serverContent": {"outputTranscription": {"text": "Hello while busy"}, "turnComplete": True}}),
]
class SlowCmdWS:
    def __init__(self, url): self.i = 0
    async def __aenter__(self): return self
    async def __aexit__(self, *a): pass
    async def send(self, raw): pass
    async def recv(self):
        if self.i < len(msgs):
            v = msgs[self.i]; self.i += 1; return v
        await asyncio.sleep(0.05); raise asyncio.TimeoutError

def slow_cmds(cmds, raw):
    entered.set()
    release.wait(3)

def ev_cb(k, d):
    if k == "v253_transcript" and d.get("text") == "Hello while busy":
        second_msg_seen.set()

ctrl = v253_voice.V253LiveController(
    get_api_key_fn=lambda: "AIza-fake-123",
    on_commands=slow_cmds,
    on_event=ev_cb,
    play_audio=False,
    max_reconnects=0,
    ws_connect=lambda url, **kw: SlowCmdWS(url),
)
assert ctrl.start(mic=False, audio_q=queue.Queue())
assert entered.wait(2)
assert second_msg_seen.wait(1.5), "recv_loop blocked on on_commands!"
release.set()
ctrl.stop()
print("PASS non-blocking dispatch thread + concise V253_SYSTEM_INSTRUCTION")
