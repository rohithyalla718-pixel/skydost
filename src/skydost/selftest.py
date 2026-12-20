"""Release gate: back-to-back sequences against a simulated Windows.

What this proves: lifecycle (every command ends, status returns to Ready,
the next command works), understanding of the three languages, verification
logic, and watchdog recovery.  What it cannot prove: that the real Windows
APIs behave like the simulation - that is what the live checklist is for."""
from __future__ import annotations

import tempfile
import threading
import time

from .assistant import Assistant, Session
from .diag import Diag
from .keys import Prefs
from .platform_fake import FakeLLM, FakePlatform, SONGS
from .runner import DONE, FAILED, QUESTION, Runner

ANSWERS = {"java": "Java is a general-purpose, object-oriented programming language that runs "
                   "on the Java Virtual Machine, so one program works on many operating systems."}


class FakeRecorder:
    def record(self, cancel, **kw):
        return b"RIFFfake"


class FakeSTT:
    def __init__(self): self.script: list[str] = []
    def transcribe(self, wav, budget=18.0):
        return self.script.pop(0)


class Rig:
    def __init__(self, scale=1.0, deadline=75.0, grace=4.0, llm=None, fake=None):
        self.tmp = tempfile.mkdtemp()
        self.diag = Diag(self.tmp); self.diag.write_files = False
        self.fake = fake or FakePlatform()
        self.stt = FakeSTT()
        self.prefs = Prefs(self.tmp + "/s.json")
        # Simulated user picked their signed-in profile in Settings.
        self.prefs.set("rc3_chrome_profile", "Profile 1")
        self.llm = llm or FakeLLM(ANSWERS)
        if hasattr(self.llm, "platform"):
            pass
        try:
            self.llm.platform = self.fake
        except Exception:
            pass
        self.session = Session()
        self.asst = Assistant(self.fake, self.llm, self.stt, FakeRecorder(), self.prefs, self.session)
        self.events: list[tuple] = []
        self.runner = Runner(self.asst, self.diag, self._ev, task_deadline=deadline,
                             grace=grace, timeout_scale=scale)

    def _ev(self, kind, data): self.events.append((kind, data))

    def say(self, text, voice=False, wait=120.0):
        n = len([e for e in self.events if e[0] == "result"])
        if voice:
            self.stt.script.append(text)
            self.runner.submit(None, "voice")
        else:
            self.runner.submit(text, "typed")
        t0 = time.monotonic()
        ok = self.runner.wait_idle(wait)
        took = time.monotonic() - t0
        res = [e[1] for e in self.events if e[0] == "result"]
        r = res[-1] if len(res) > n else {"outcome": "NONE", "message": "(no result)", "ended_by": "-"}
        return r, took, ok


class Gate:
    def __init__(self): self.rows, self.fail = [], 0

    def check(self, label, cond, detail=""):
        if not cond: self.fail += 1
        self.rows.append(("PASS" if cond else "FAIL", label, detail))
        print(f"  [{'PASS' if cond else 'FAIL'}] {label}" + (f"  -- {detail}" if detail and not cond else ""))

    def cmd(self, rig, text, expect, voice=False, contains=None, limit=40.0):
        r, took, idle = rig.say(text, voice)
        tag = "voice" if voice else "typed"
        print(f"   {tag:5} {text!r}\n         -> {r['outcome'].upper()} in {took:4.1f}s | {r['message']}")
        ok = (r["outcome"] == expect and idle and rig.runner.status == "Ready" and took < limit
              and (contains is None or contains.lower() in r["message"].lower()))
        self.check(f"{text!r} ends as {expect} and status is Ready", ok,
                   f"got {r['outcome']} / status={rig.runner.status} / {r['message']}")
        return r


def sequence(g: Gate, voice: bool, texts: dict, title: str):
    print(f"\n=== {title}")
    rig = Rig(); f = rig.fake
    c = lambda key, exp, **kw: g.cmd(rig, texts[key], exp, voice=voice, **kw)
    c("chrome", DONE, contains="chrome is open")
    g.check("Chrome is running and has exactly one tab", f.chrome_running() and len(f.tabs) == 1)
    c("songs", DONE, contains="playing")
    g.check("songs played IN THE SAME Chrome tab (still 1 tab) and sound is active",
            len(f.tabs) == 1 and "youtube.com/watch" in f.tabs[0]["url"] and f.chrome_audio_active() is True,
            f"tabs={len(f.tabs)} url={f.tabs[0]['url']}")
    first = f.tabs[0]["url"]
    c("third", DONE, contains="result 3")
    g.check("third result is playing (vid00000002) in the same tab",
            "vid00000003" not in f.tabs[0]["url"] and "vid00000002" not in first and
            "vid00000002" in f.tabs[0]["url"] and len(f.tabs) == 1, f.tabs[0]["url"])
    c("linkedin", DONE, contains="linkedin")
    g.check("LinkedIn loaded", "LinkedIn" in f.tabs[f.active]["title"])
    c("messages", DONE, contains="messages")
    g.check("LinkedIn messaging page loaded", "linkedin.com/messaging" in f.tabs[f.active]["url"],
            f.tabs[f.active]["url"])
    v0 = f.volume
    c("volume", DONE, contains="volume")
    g.check("volume really increased", f.volume > v0, f"{v0}->{f.volume}")
    c("java", DONE, contains="java")
    launches = len(f.launches); keys = len(f.keystrokes); vol = f.volume
    c("negated", DONE, contains="will not")
    g.check("negated command ran NOTHING (no launch, no typing, no volume change)",
            len(f.launches) == launches and len(f.keystrokes) == keys and f.volume == vol)
    g.check("all 8 commands logged with a reason for ending",
            len(rig.diag.recent()) == 8 and all(r["ended_by"] for r in rig.diag.recent()))


def run_gate() -> int:
    g = Gate()
    typed = {"chrome": "Chrome open chey", "songs": "Telugu songs play chey",
             "third": "third song pettu", "linkedin": "LinkedIn open chey",
             "messages": "andulo messages open chey", "volume": "volume penchu",
             "java": "Java ante enti", "negated": "Chrome open cheyaku"}
    telugu = {"chrome": "క్రోమ్ ఓపెన్ చేయి", "songs": "తెలుగు సాంగ్స్ ప్లే చేయి",
              "third": "మూడో సాంగ్ పెట్టు", "linkedin": "లింక్డ్ఇన్ ఓపెన్ చేయి",
              "messages": "అందులో మెసేజెస్ ఓపెన్ చేయి", "volume": "వాల్యూమ్ పెంచు",
              "java": "జావా అంటే ఏంటి", "negated": "క్రోమ్ ఓపెన్ చేయకు"}
    tanglish = {"chrome": "chrome open chey", "songs": "telugu songs play cheyyi",
                "third": "3rd song pettu", "linkedin": "linkedin lo open chey",
                "messages": "andulo messageslu open cheyyi", "volume": "sound penchu",
                "java": "java ante emiti", "negated": "chrome open cheyyaku"}
    sequence(g, False, typed, "GATE 1: typed, exact sequence")
    sequence(g, True, typed, "GATE 2: simulated voice (STT returns Roman text), exact sequence")
    sequence(g, True, telugu, "GATE 3: simulated voice, Telugu-script transcripts")
    sequence(g, False, tanglish, "GATE 4: typed Tanglish / spelling variants")

    print("\n=== HANG 1: a step hangs (YouTube fetch never answers) -> Failed with reason, next command works")
    rig = Rig(); f = rig.fake
    g.cmd(rig, "Chrome open chey", DONE)
    f.hang.add("fetch")
    r = g.cmd(rig, "Telugu songs play chey", FAILED, contains="youtube_search", limit=20)
    g.check("hung step was reported by name and elapsed time", "within" in r["message"], r["message"])
    f.hang.clear(); f.release.set(); f.release = threading.Event()
    g.cmd(rig, "Telugu songs play chey", DONE, contains="playing")
    g.cmd(rig, "volume penchu", DONE)

    print("\n=== HANG 2: typing into the tab hangs -> falls back to a new tab and still finishes")
    rig = Rig(); f = rig.fake
    g.cmd(rig, "Chrome open chey", DONE)
    f.hang.add("navigate_current_tab")
    g.cmd(rig, "LinkedIn open chey", DONE, contains="new chrome tab", limit=40)
    f.hang.clear(); f.release.set(); f.release = threading.Event()
    g.cmd(rig, "andulo messages open chey", DONE, contains="messages")

    print("\n=== HANG 3: handler code hangs OUTSIDE any step -> WATCHDOG force-recovers (deadline 3s, grace 1s)")
    rig = Rig(deadline=3.0, grace=1.0)
    orig = rig.asst.do_volume
    rig.asst.do_volume = lambda ctx, it, raw: time.sleep(3600)
    r = g.cmd(rig, "volume penchu", FAILED, contains="watchdog", limit=15)
    g.check("watchdog ended it (ended_by=watchdog)", r["ended_by"] == "watchdog", r["ended_by"])
    rig.asst.do_volume = orig
    g.cmd(rig, "Chrome open chey", DONE)
    g.cmd(rig, "volume penchu", DONE)

    print("\n=== HANG 4: user presses Stop during a hang -> Ready, next command works")
    rig = Rig(); f = rig.fake
    g.cmd(rig, "Chrome open chey", DONE)
    f.hang.add("fetch")
    rig.runner.submit("Telugu songs play chey")
    time.sleep(1.0)
    rig.runner.stop()
    g.check("idle after Stop", rig.runner.wait_idle(10) and rig.runner.status == "Ready")
    f.hang.clear()
    g.cmd(rig, "Telugu songs play chey", DONE, contains="playing")

    print("\n=== FAILURE HONESTY: every failure says what failed and stays Ready")
    rig = Rig(); f = rig.fake
    f.chrome_installed = False
    g.cmd(rig, "Chrome open chey", FAILED, contains="not installed")
    f.chrome_installed = True
    g.cmd(rig, "Chrome open chey", DONE)
    f.network_up = False
    g.cmd(rig, "Telugu songs play chey", FAILED, contains="could not pick a video")
    f.network_up = True
    f.autoplay_blocked = True
    g.cmd(rig, "Telugu songs play chey", DONE, contains="playing")   # media key recovers it
    f.media_key_dead = True
    g.cmd(rig, "Telugu songs play chey", FAILED, contains="no sound started")
    g.cmd(rig, "third song pettu", FAILED, contains="no sound started")
    f.media_key_dead = False; f.autoplay_blocked = False
    g.cmd(rig, "third song pettu", DONE, contains="result 3")

    print("\n=== SHORT QUESTIONS end the task; the answer completes it")
    rig = Rig()
    g.cmd(rig, "third song pettu", QUESTION, contains="which songs")
    g.cmd(rig, "messages open chey", QUESTION, contains="which app")
    g.cmd(rig, "linkedin open chey", DONE, contains="messages")
    g.check("the answer 'linkedin' completed the pending 'messages' request",
            "linkedin.com/messaging" in rig.fake.tabs[rig.fake.active]["url"])
    g.cmd(rig, "close chrome", QUESTION, contains="close chrome")
    g.cmd(rig, "yes", DONE, contains="closed")

    print("\n=== OFFLINE / NO KEY: local knowledge, honest failure otherwise")
    rig = Rig(llm=FakeLLM(up=False))
    g.cmd(rig, "Java ante enti", DONE, contains="programming language")
    g.cmd(rig, "quantum entanglement ante enti", FAILED, contains="could not answer")
    g.cmd(rig, "volume penchu", DONE)

    print("\n=== QUEUE: two commands sent together both finish, in order")
    rig = Rig()
    rig.runner.submit("Chrome open chey"); rig.runner.submit("volume penchu")
    g.check("both finished and Ready", rig.runner.wait_idle(60) and rig.runner.status == "Ready"
            and [e[1]["outcome"] for e in rig.events if e[0] == "result"] == [DONE, DONE])

    print("\n=== SOAK: 60 mixed commands with random hangs; every one must end and recover")
    import random
    rnd = random.Random(7)
    rig = Rig(scale=0.15, deadline=20.0, grace=1.0); f = rig.fake
    pool = ["Chrome open chey", "Telugu songs play chey", "third song pettu", "LinkedIn open chey",
            "andulo messages open chey", "volume penchu", "volume taggu", "Java ante enti",
            "Chrome open cheyaku", "next song", "vaddu", "క్రోమ్ ఓపెన్ చేయి", "gmail open chey",
            "tell me a joke", "mute", "jobs open chey"]
    hangs = ["fetch", "navigate_current_tab", "chrome_title", "focus_chrome", "volume_keys", "master_volume"]
    bad = 0
    for i in range(60):
        f.hang.clear(); f.release.set(); f.release = threading.Event()
        if rnd.random() < 0.3:
            f.hang.add(rnd.choice(hangs))
        cmd = rnd.choice(pool)
        rig.runner.submit(cmd)
        if not rig.runner.wait_idle(40) or rig.runner.status != "Ready":
            bad += 1
            print(f"   !! #{i} {cmd!r} did not return to Ready")
    f.hang.clear(); f.release.set()
    g.check(f"soak: 60/60 commands ended and returned to Ready (stuck: {bad})", bad == 0)
    g.cmd(rig, "volume penchu", DONE)
    stuck = [r for r in rig.diag.recent(400) if r["outcome"] is None]
    g.check("every soak record has an outcome and an ending reason", not stuck)

    print("\n=== RC3 JARVIS: exact log sequence, back-to-back (typed)")
    rig = Rig(); f = rig.fake
    g.cmd(rig, "Chrome open chey", DONE, contains="exact profile")
    g.check("exact Alex profile chosen, no picker", f.profile_dir == "Profile 1"
            and not f.picker_visible, f.profile_dir)
    g.cmd(rig, "search for linkedin", DONE, contains="linkedin")
    g.check("LinkedIn signed-in feed (not login page)",
            "Feed" in f.tabs[f.active]["title"], f.tabs[f.active]["title"])
    g.cmd(rig, "alex example profile open chey", DONE, contains="verified")
    g.check("exact Alex Example profile page open",
            "/in/alex-example" in f.tabs[f.active]["url"], f.tabs[f.active]["url"])
    g.cmd(rig, "do you see the linkedin page", DONE, contains="yes")
    g.cmd(rig, "andulo messages open chey", DONE, contains="messages")
    g.cmd(rig, "Telugu songs play chey", DONE, contains="playing")
    g.cmd(rig, "third song pettu", DONE, contains="result 3")
    g.cmd(rig, "chrome close chey", QUESTION, contains="close chrome")
    g.cmd(rig, "yes", DONE, contains="closed")
    g.check("Chrome really closed", not f.chrome_running())
    launches = len(f.launches)
    g.cmd(rig, "Chrome open cheyaku", DONE, contains="will not")
    g.check("negated command launched nothing", len(f.launches) == launches)
    ctx_logged = [r for r in rig.diag.recent() if r.get("screen")]
    g.check("diagnostics carry screen/profile context", bool(ctx_logged))

    print("\n=== RC3 JARVIS: same sequence, simulated voice")
    rig = Rig(); f = rig.fake
    for text, exp in [("Chrome open chey", DONE), ("search for linkedin", DONE),
                      ("alex example profile open chey", DONE),
                      ("do you see the linkedin page", DONE),
                      ("andulo messages open chey", DONE),
                      ("Telugu songs play chey", DONE), ("third song pettu", DONE)]:
        g.cmd(rig, text, exp, voice=True)

    print("\n=== RC3: profile picker appears -> auto-select exact profile")
    rig = Rig(); f = rig.fake; f.picker_on_launch = True
    g.cmd(rig, "LinkedIn open chey", DONE, contains="linkedin")
    g.check("picker auto-selected Alex profile, signed in",
            f.profile_dir == "Profile 1" and not f.picker_visible
            and "Feed" in f.tabs[f.active]["title"],
            f"{f.profile_dir} {f.tabs[f.active]['title']}")

    print("\n=== RC3: wrong profile in front -> switch to exact profile")
    rig = Rig(); f = rig.fake
    g.cmd(rig, "Chrome open chey", DONE)
    f.profile_dir = "Default"          # user switched to wrong profile
    g.cmd(rig, "LinkedIn open chey", DONE, contains="linkedin")
    g.check("recovered to signed-in profile", f.profile_dir == "Profile 1"
            and "Feed" in f.tabs[f.active]["title"], f.tabs[f.active]["title"])

    print("\n=== RC3: UIA fails -> vision fallback still opens exact profile")
    rig = Rig(); f = rig.fake; f.uia_fail = True
    g.cmd(rig, "alex example profile open chey", DONE, contains="verified")

    print("\n=== RC3: signin + draft message with approval")
    rig = Rig(); f = rig.fake
    g.cmd(rig, "linkedin signin chey", DONE, contains="signed in")
    g.cmd(rig, "arun kumar ki hi bro ani message pampu", QUESTION, contains="ready to send")
    g.check("draft typed, not sent yet", any("hi bro" in x for x in f.typed))
    g.cmd(rig, "yes", DONE, contains="sent")
    g.cmd(rig, "kinda scroll chey", DONE, contains="scrolled")

    print("\n=== RC3: voice provider failover Groq403/Gemini404/429 -> next works")
    from .llm import LLMError, Transcriber
    class FakeKeys:
        def __init__(self, d): self.d = d
        def get(self, p): return self.d.get(p, "")
    tr = Transcriber(FakeKeys({"groq": "x", "gemini": "y", "openrouter": "z"}))
    calls = []
    def boom(*a, **k):
        calls.append(a)
        raise LLMError("HTTP 403 error code: 1010")
    tr._groq = boom
    gem_calls = []
    def gem(wav, model, timeout):
        gem_calls.append(model)
        if len(gem_calls) == 1:
            raise LLMError("HTTP 404 model no longer available")
        return "Chrome open chey"
    tr._gemini = gem
    heard = tr.transcribe(b"RIFFfake")
    g.check("Groq 403 + Gemini 404 fail over to next Gemini model",
            heard == "Chrome open chey" and len(gem_calls) == 2
            and "gemini-2.5" not in " ".join(gem_calls), str(gem_calls))
    tr2 = Transcriber(FakeKeys({"groq": "x", "openrouter": "z"}))
    tr2._groq = lambda *a, **k: (_ for _ in ()).throw(LLMError("HTTP 429 rate limit"))
    tr2._openrouter = lambda wav, timeout: "Telugu songs play chey"
    g.check("Groq 429 fails over to OpenRouter",
            tr2.transcribe(b"RIFFfake") == "Telugu songs play chey")

    print("\n=== RC3: profile/screen pure logic")
    from .screen import (ChromeProfile, Element, ScreenState, choose_profile,
                         describe_screen, find_element, linkedin_state,
                         parse_local_state)
    profs = parse_local_state({"profile": {"info_cache": {
        "Default": {"name": "Alex Personal", "user_name": "alex.personal@example.com"},
        "Profile 1": {"name": "Alex", "user_name": "alex@example.com"}}}})
    g.check("Local State parsed + Alex profile chosen",
            choose_profile(profs, preferred="Profile 1").directory == "Profile 1")
    g.check("saved profile preference wins",
            choose_profile(profs, preferred="Default").directory == "Default")
    login = ScreenState(app="chrome.exe", tab_title="LinkedIn Login, Sign in",
                        tab_url="https://www.linkedin.com/login",
                        elements=[Element("Sign in", "Button")])
    g.check("login page classified, not Done", linkedin_state(login) == "login")
    g.check("screen answer names the page",
            "LinkedIn" in describe_screen(login, "do you see the linkedin page"))
    g.check("exact element beats partial",
            find_element([Element("Alex Kumar", "Link"),
                          Element("Alex Example", "Link")], "Alex Example").label()
            == "Alex Example")

    print("\n=== RC4 CHROME CONTROL: exact screenshot sequence (typed)")
    rig = Rig(); f = rig.fake
    g.cmd(rig, "Chrome open chey", DONE, contains="exact profile")
    g.cmd(rig, "ninna crciket score chupi", DONE, contains="yesterday cricket score")
    g.check("clean query, never raw", "yesterday+cricket+score" in f.tabs[f.active]["url"]
            and "crciket" not in f.tabs[f.active]["url"], f.tabs[f.active]["url"])
    f.foreground_panel = True   # panel in front: click must target Chrome
    g.cmd(rig, "yes 1st link click chey", DONE, contains="clicked")
    g.check("1st link clicked Cricbuzz", "cricbuzz.com" in f.tabs[f.active]["url"],
            f.tabs[f.active]["url"])
    g.cmd(rig, "open cricbuzz and open the india matches", DONE, contains="india")
    g.check("multi-step landed on India matches", "india" in f.tabs[f.active]["url"],
            f.tabs[f.active]["url"])
    g.cmd(rig, "open the cricbuzz", DONE, contains="cricbuzz")
    g.cmd(rig, "ninna crciket match score chudu", DONE, contains="yesterday cricket")
    g.cmd(rig, "open ayina chrome lo cricbuzz link open chey", DONE, contains="cricbuzz")
    g.check("cricbuzz link clicked in current results",
            "cricbuzz.com" in f.tabs[f.active]["url"], f.tabs[f.active]["url"])
    g.cmd(rig, "ninna crciket score search chesi chupi", DONE, contains="yesterday cricket score")
    g.cmd(rig, "2nd link click chey", DONE, contains="clicked")

    print("\n=== RC4: same screenshot sequence, simulated voice")
    rig = Rig(); f = rig.fake
    for text in ("Chrome open chey", "ninna crciket score chupi",
                 "yes 1st link click chey", "open the cricbuzz"):
        g.cmd(rig, text, DONE, voice=True)

    print("\n=== RC4 PROFILE/TAB: Sam profile, tabs, close site")
    rig = Rig(); f = rig.fake
    g.cmd(rig, "open chrome with sam profile", DONE, contains="sam profile")
    g.check("Sam Chrome profile, not LinkedIn", f.profile_dir == "Profile 3"
            and "linkedin" not in f.tabs[f.active]["url"], f.profile_dir)
    g.cmd(rig, "open chromi with sam profile", DONE, contains="sam")
    g.cmd(rig, "now search for youtube", DONE, contains="youtube is open")
    g.check("YouTube home, not search for now", f.tabs[f.active]["url"].rstrip("/").endswith("youtube.com"),
            f.tabs[f.active]["url"])
    g.cmd(rig, "open new tab", DONE, contains="new tab")
    g.cmd(rig, "previous tab", DONE)
    g.cmd(rig, "youtube close chey", DONE, contains="youtube tab closed")
    g.cmd(rig, "reopen tab", DONE, contains="reopened")
    g.cmd(rig, "refresh chey", DONE, contains="refreshed")
    g.cmd(rig, "close tab", DONE, contains="tab closed")
    g.cmd(rig, "back", DONE, contains="back")

    print("\n=== RC4 LINKEDIN MESSAGING: exact screenshot sequence")
    rig = Rig(); f = rig.fake
    g.cmd(rig, "open linkedin", DONE, contains="linkedin")
    g.cmd(rig, "open messaging option", DONE, contains="messages")
    g.cmd(rig, "now send hi message to the 1st chat", QUESTION, contains="priya sharma")
    g.check("draft typed in box, not sent", f.compose_text == "hi" and not f.sent_messages)
    g.cmd(rig, "yes", DONE, contains="sent to priya")
    g.check("message sent + box cleared", f.sent_messages[-1]["text"] == "hi"
            and f.compose_text == "")
    g.cmd(rig, "send hi message to priya sharma", QUESTION, contains="ready to send")
    g.cmd(rig, "yes", DONE, contains="sent")
    g.cmd(rig, "priya ki hello ani message pampu", QUESTION, contains="hello")
    g.cmd(rig, "no", DONE, contains="cancelled")
    g.check("no Google search for Send hijack",
            "google.com/search" not in f.tabs[f.active]["url"], f.tabs[f.active]["url"])

    print("\n=== RC4 LIVE MONITOR: manual switch tracked, stale refresh, log")
    rig = Rig(); f = rig.fake
    mon = rig.asst.monitor
    g.cmd(rig, "Chrome open chey", DONE)
    g.cmd(rig, "ninna crciket score chupi", DONE)
    # user manually switches tab/app: monitor must see it
    f.tabs.append({"url": "https://www.youtube.com/", "title": "YouTube", "pending": None})
    f.active = len(f.tabs) - 1
    mon.refresh(elements=True)
    st, age = mon.snapshot()
    g.check("monitor tracks manual tab switch", "youtube" in (st.tab_url or "")
            and "youtube" in mon.context_line().lower(), mon.context_line())
    # stale cache: change page behind monitor, click must refresh first
    f.active = 0
    f.foreground_panel = True
    g.cmd(rig, "1st link click chey", DONE, contains="clicked")
    g.check("click refreshed stale context, landed Cricbuzz",
            "cricbuzz.com" in f.tabs[f.active]["url"], f.tabs[f.active]["url"])
    recs = rig.diag.recent()
    g.check("live context + page links in diagnostics",
            any(r.get("live_context") for r in recs)
            and any(s["step"] == "page_links" for r in recs for s in r["steps"]))
    g.check("monitor pauses during command / resumes after",
            not mon._paused.is_set())

    print("\n=== RC4 PLANNER: novel commands, every command worked on")
    rig = Rig(); f = rig.fake
    g.cmd(rig, "Chrome open chey", DONE)
    g.cmd(rig, "cricbuzz lo india match score chudu", DONE, contains="india")
    g.cmd(rig, "ee page lo kindha unna video play chey", DONE)
    g.cmd(rig, "settings lo wifi on chey", DONE, contains="wi-fi")
    g.check("wifi toggled in Settings", f.wifi_on is True)
    g.cmd(rig, "open xyzapp", DONE)   # unknown: domain/search fallback, never bare unknown
    g.cmd(rig, "adi click chey", DONE, contains="clicked")
    # planner failure fail-closed: no llm, gibberish imperative on empty screen
    rig2 = Rig(llm=FakeLLM(up=False))
    r = g.cmd(rig2, "flibberty gibbet chey", QUESTION, contains="could not work out")
    g.check("planner failure asks, Ready", rig2.runner.status == "Ready")


    print("\n=== RC5 FIXES: exact RC4 screenshot failures (typed + voice)")
    rig = Rig(); f = rig.fake
    g.cmd(rig, "from open chey", DONE, voice=True, contains="chrome")
    g.check("voice mishear 'from' opened Chrome, not a From site",
            "from.com" not in f.tabs[f.active]["url"], f.tabs[f.active]["url"])
    launches = len(f.launches)
    g.cmd(rig, "xyzqq open chey", QUESTION, voice=True, contains="did you mean chrome")
    g.check("unknown voice site confirmed, nothing launched",
            len(f.launches) == launches)
    g.cmd(rig, "no", DONE, contains="cancelled")
    g.cmd(rig, "ninna cricket score chuupi", DONE, contains="yesterday cricket score")
    g.check("chuupi stripped from query",
            "chuupi" not in f.tabs[f.active]["url"]
            and "yesterday+cricket+score" in f.tabs[f.active]["url"],
            f.tabs[f.active]["url"])
    g.cmd(rig, "open the first link", DONE, contains="clicked")
    g.check("1st DOM link clicked Cricbuzz (no window controls)",
            "cricbuzz.com" in f.tabs[f.active]["url"], f.tabs[f.active]["url"])
    g.cmd(rig, "open circkbuzz and check the live score", DONE, contains="cricbuzz")
    g.check("circkbuzz stayed on site, no Google live-score search",
            "cricbuzz.com" in f.tabs[f.active]["url"]
            and "google.com/search" not in f.tabs[f.active]["url"],
            f.tabs[f.active]["url"])
    g.cmd(rig, "cricbuzz lo india match score chudu", DONE, contains="india")
    g.check("site-context stayed on Cricbuzz",
            "cricbuzz.com" in f.tabs[f.active]["url"], f.tabs[f.active]["url"])
    g.cmd(rig, "scorecard open chey", DONE, contains="scorecard")
    g.check("scorecard really navigated", "scorecard" in f.tabs[f.active]["url"],
            f.tabs[f.active]["url"])
    g.cmd(rig, "kanipistunna chrome lo score card open chey mowa", DONE,
          contains="scorecard")
    g.cmd(rig, "3rd tab lo linkedin open chey", DONE, contains="tab 3")
    g.check("tab 3 exists and shows LinkedIn", len(f.tabs) >= 3
            and "linkedin.com" in f.tabs[f.active]["url"],
            f"tabs={len(f.tabs)} url={f.tabs[f.active]['url']}")
    g.cmd(rig, "open messaging option", DONE, contains="messages")
    g.cmd(rig, "ippudu 1st chat ki hi message ani send chey", QUESTION,
          contains="priya sharma")
    g.check("draft in message box, not search/address bar",
            f.compose_text == "hi" and not f.search_focus
            and not f.address_focus and f.dom_typed_into
            and "message" in f.dom_typed_into[-1].lower(),
            f"compose={f.compose_text!r} typed_into={f.dom_typed_into}")
    g.cmd(rig, "yes", DONE, contains="sent to priya")
    g.cmd(rig, "now send hi message to the 1st chat", QUESTION,
          contains="priya sharma")
    g.cmd(rig, "yes", DONE, contains="sent")
    g.cmd(rig, "send hi message to priya sharma", QUESTION, contains="ready to send")
    g.check("hi not typed into messaging search box",
            f.compose_text == "hi" and not f.search_focus)
    g.cmd(rig, "yes", DONE, contains="sent")
    g.cmd(rig, "settings lo wifi on chey", DONE, contains="wi-fi")
    g.check("Settings deep link + wifi on, no Google",
            f.settings_page == "network-wifi" and f.wifi_on is True)
    launches = len(f.launches)
    g.cmd(rig, "open avvaledu", QUESTION, contains="sorry")
    g.check("complaint ran nothing, no avvaledu.com",
            len(f.launches) == launches
            and "avvaledu" not in f.tabs[f.active]["url"])
    g.cmd(rig, "work avvatledu mowa", QUESTION, contains="sorry")

    print("\n=== RC5 APP-FIRST: desktop app wins, else web")
    rig = Rig(); f = rig.fake
    f.installed_apps = {"LinkedIn": "shell:AppsFolder\\LinkedIn_1",
                        "WhatsApp": "C:\\fake\\WhatsApp.exe"}
    g.cmd(rig, "open linkedin", DONE, contains="desktop app")
    g.check("LinkedIn desktop launched, no web tab",
            bool(f.launched_installed) and not f.tabs)
    g.cmd(rig, "open whatsapp", DONE, contains="desktop app")
    rig2 = Rig(); f2 = rig2.fake
    g.cmd(rig2, "open whatsapp", DONE, contains="whatsapp")
    g.check("no desktop WhatsApp -> WhatsApp Web",
            "web.whatsapp.com" in f2.tabs[f2.active]["url"],
            f2.tabs[f2.active]["url"])
    g.cmd(rig2, "open the 1st link", DONE, voice=True, contains="clicked")


    total = len(g.rows)
    print(f"\n{'=' * 60}\nGATE RESULT: {total - g.fail}/{total} checks passed")
    print("Simulation only: real Windows behaviour must still be confirmed with LIVE_CHECKLIST.txt")
    return 0 if g.fail == 0 else 1
