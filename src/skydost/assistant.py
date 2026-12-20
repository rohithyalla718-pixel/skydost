"""Command handlers.  Every command returns exactly one Result:
DONE (verified), FAILED (with the exact reason) or QUESTION (one short ask).
All blocking work goes through ctx.step / ctx.wait_until."""
from __future__ import annotations

import re
import time

from . import lang, youtube
from .catalog import APPS, KNOWLEDGE, SECTION_ALIASES, SITES
from .llm import LLMError
from .runner import DONE, FAILED, QUESTION, Cancelled, Ctx, Result, StepTimeout
from .voice import VoiceError


class Session:
    """Conversation context that survives from one command to the next."""
    def __init__(self) -> None:
        self.last_site: str | None = None
        self.videos: list[youtube.Video] = []
        self.index: int = -1
        self.query: str = ""
        self.pending: dict | None = None      # one outstanding short question
        self.last_app: str | None = None
        self.last_links: list[str] = []
        self.last_elements: list[str] = []


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", s.lower()).strip()


class Assistant:
    def __init__(self, platform, llm, stt, recorder, prefs, session=None,
                 monitor=None) -> None:
        self.p, self.llm, self.stt, self.recorder = platform, llm, stt, recorder
        self.prefs = prefs
        self.s = session or Session()
        if monitor is None:
            from .monitor import LiveMonitor
            monitor = LiveMonitor(platform, prefs)
        self.monitor = monitor

    # ================================================================ entry
    def __call__(self, ctx: Ctx) -> Result:
        self.monitor.pause()
        try:
            return self._run(ctx)
        except _Fail as exc:
            return Result(FAILED, str(exc))
        finally:
            self.monitor.resume()
            try:
                self.monitor.refresh(elements=False)
            except Exception:
                pass

    def _run(self, ctx: Ctx) -> Result:
        text = ctx.text
        self._was_voice = text is None
        if text is None:                                   # voice task
            text = self._hear(ctx)
        text = (text or "").strip()
        if not text:
            return Result(FAILED, "I did not receive a command. Please try again.")
        intent, toks = lang.parse(text)
        ctx.runner.diag.note(ctx.task.rec, heard=text, normalized=" ".join(toks),
                             intent=intent.as_dict())
        return self._dispatch(ctx, intent, text)

    def _hear(self, ctx: Ctx) -> str:
        ctx.runner.set_status("Listening")
        try:
            wav = ctx.step("listen", lambda: self.recorder.record(ctx.task.cancel), timeout=20)
        except VoiceError as exc:
            raise _Fail(str(exc))
        ctx.runner.set_status("Working")
        try:
            heard = ctx.step("transcribe", lambda: self.stt.transcribe(wav), timeout=22)
        except LLMError as exc:
            raise _Fail("Voice service is unavailable right now. Please try again, or type the command.")
        ctx.runner.on_event("heard", {"text": heard})
        return heard

    def _dispatch(self, ctx: Ctx, it: lang.Intent, raw: str) -> Result:
        s, k, a = self.s, it.kind, it.args
        # a one-word answer to the last short question
        if s.pending and k in ("yes", "no", "cancel"):
            pend, s.pending = s.pending, None
            if k == "yes":
                return self._confirmed(ctx, pend)
            return Result(DONE, "Okay, cancelled. Nothing was changed.")
        if s.pending and k in ("chat", "open_site", "open_app") and pend_slot(s.pending):
            filled = self._fill_pending(it)
            if filled:
                pend, s.pending = s.pending, None
                return self._dispatch(ctx, filled, raw)
        if k == "complaint":
            s.pending = None
            return Result(QUESTION, "Sorry it is not working. Tell me exactly "
                                    "what to do now - for example 'Chrome open "
                                    "chey' or '1st link click chey' - and I will "
                                    "do only that.")
        if k == "open_any" and getattr(self, "_was_voice", False):
            target = (a.get("target") or "").strip().lower()
            known = target.replace(" ", "") in SITES or target in APPS
            installed = None
            if not known and hasattr(self.p, "installed_app"):
                try:
                    installed = ctx.step("installed_check",
                                         lambda: self.p.installed_app(target), 6)
                except Exception:
                    installed = None
            if not known and not installed:
                s.pending = {"what": "confirm_open_any", "target": a.get("target", "")}
                return Result(QUESTION, f"I heard '{a.get('target','')}'. Did you "
                                        "mean Chrome? Say yes for Chrome, or type "
                                        "the exact app/site name.")
        if k == "cancel":
            s.pending = None
            return Result(DONE, "Okay, cancelled. Nothing was run.")
        if it.negated:
            return Result(DONE, f"Understood - I will not {lang.describe(it)}. Nothing was run.")
        try:
            handler = getattr(self, f"do_{k}", None)
            if handler is None:
                return self.do_chat(ctx, it, raw)
            return handler(ctx, it, raw)
        except _Fail as exc:
            return Result(FAILED, str(exc))

    def _fill_pending(self, it: lang.Intent):
        p = self.s.pending
        if p["need"] == "site" and it.kind == "open_site":
            return lang.Intent("section", {"site": it.args["site"], "section": p["section"], "ctx": False})
        return None

    def _confirmed(self, ctx: Ctx, pend: dict) -> Result:
        if pend["what"] == "close":
            app = pend["app"]
            image = APPS[app][1]
            if app == "chrome":
                ok = ctx.step("close_chrome", self.p.close_chrome, 8)
            else:
                ok = ctx.step("close_app", lambda: self.p.close_app(image), 8)
            if not ok:
                return Result(FAILED, f"{APPS[app][2]} did not accept the close request.")
            gone, _ = ctx.wait_until("app_closed", lambda: not self.p.chrome_running()
                                     if app == "chrome" else not self.p.process_running(image),
                                     3, interval=0.15)
            return Result(DONE if gone else FAILED,
                          f"{APPS[app][2]} is closed." if gone else
                          f"I asked {APPS[app][2]} to close but it is still running.")
        if pend["what"] == "confirm_open_any":
            return self.do_open_app(ctx, lang.Intent("open_app", {"app": "chrome"}), "")
        if pend["what"] == "send_message":
            from .screen import find_element
            self._focus_chrome(ctx)
            st = self._screen(ctx, elements=True)
            send = find_element(st.elements, "Send", roles=("Button", ""))
            if send is not None:
                ctx.step("click_send", lambda: self.p.click_element(send), 5)
            else:
                ctx.step("send_message", lambda: self.p.press_keys(["enter"]), 4)
            ctx.sleep(0.5)
            st2 = self._screen(ctx, elements=True)
            box = (find_element(st2.elements, "write a message", roles=("Edit", ""))
                   or find_element(st2.elements, "type a message", roles=("Edit", "")))
            cleared = box is None or not (box.value or "").strip()
            shown = pend.get("text", "") in st2.text_blob()
            ok = cleared or shown
            return Result(DONE if ok else FAILED,
                          f"Message sent to {pend['name']}." if ok else
                          "I clicked Send but could not verify the message was sent.")
        return Result(FAILED, "Nothing to confirm.")

    # ============================================================ navigation
    def _navigate(self, ctx: Ctx, url: str, hints: list[str],
                  require_signed: str | None = None) -> str:
        """Put `url` in front of the user in the EXACT Chrome profile and
        VERIFY it loaded (and, for LinkedIn, that it is signed in).
        Returns 'same-tab' | 'new-tab' | 'new-window'.  Raises _Fail."""
        from .screen import linkedin_state
        p = self.p
        chrome = ctx.step("find_chrome", p.chrome_path, 5)
        if not chrome:
            raise _Fail("Chrome is not installed in a standard location, so I could not open it.")
        hints = [h.lower() for h in hints]
        prof = self._chosen_profile(ctx)

        def title_ok(t) -> bool:
            tl = (t or "").lower()
            if any(bad in tl for bad in ("can't be reached", "cant be reached",
                                         "err_", "site can't", "not available")):
                return False
            return bool(tl) and any(h in tl for h in hints)

        def wait_loaded(timeout=9.0):
            return ctx.wait_until("page_loaded", p.chrome_title, timeout,
                                  interval=0.2, accept=title_ok)

        def verify_signed(how: str) -> str:
            if require_signed != "linkedin":
                return how
            st = self._screen(ctx, elements=True)
            state = linkedin_state(st)
            if state == "signed_in":
                return how
            # login page = wrong profile or signed out: recover once via
            # the exact profile, then honestly fail / ask for sign-in
            ctx.runner.diag.step(ctx.task.rec, "signed_check", "note", 0.0,
                                 f"linkedin state={state}; recovering via exact profile")
            if prof:
                ctx.step("launch_exact_profile",
                         lambda: p.launch_chrome(prof.directory, url), 8)
                self._recover_picker(ctx, prof)
                wait_loaded()
                st = self._screen(ctx, elements=True)
                if linkedin_state(st) == "signed_in":
                    return "new-window"
            raise _Fail("LinkedIn opened on the sign-in page, so the Chrome profile "
                        "in front is not signed in. I tried your exact Chrome profile"
                        + (f" ({prof.name})" if prof and prof.name else "")
                        + ". Please sign in to LinkedIn once in that profile, then ask again.")

        running = ctx.step("chrome_running", p.chrome_running, 5)
        if not running:
            ctx.step("launch_chrome",
                     lambda: p.launch_chrome(prof.directory if prof else "", url), 8)
            self._recover_picker(ctx, prof)
            ok, last = wait_loaded(12)
            if not ok:
                raise _Fail(f"Chrome started but the page did not load "
                            f"(window title: {last or 'none'}).")
            return verify_signed("new-window")

        # Chrome running: is it the exact profile / picker?
        st = ctx.step("screen_state", lambda: p.screen_state(False), 5)
        ctx.runner.diag.note(ctx.task.rec, screen=st.as_dict())
        from .screen import is_profile_picker
        if is_profile_picker(st):
            self._recover_picker(ctx, prof)
            ok, last = wait_loaded(9)
            if ok:
                return verify_signed("same-tab")
            # picker recovery did not land on the page: launch exact profile
            ctx.step("launch_exact_profile",
                     lambda: p.launch_chrome(prof.directory if prof else "", url), 8)
            ok, last = wait_loaded(9)
            if not ok:
                raise _Fail(f"The Chrome profile picker blocked the page "
                            f"(window title: {last or 'none'}).")
            return verify_signed("new-window")
        if prof and st.chrome_profile and st.chrome_profile != prof.directory:
            ctx.runner.diag.step(ctx.task.rec, "wrong_profile", "note", 0.0,
                                 f"front profile {st.chrome_profile} != exact {prof.directory}")
            ctx.step("launch_exact_profile",
                     lambda: p.launch_chrome(prof.directory, url), 8)
            self._recover_picker(ctx, prof)
            ok, last = wait_loaded(9)
            if not ok:
                raise _Fail(f"I opened your exact Chrome profile but the page did not load "
                            f"(window title: {last or 'none'}).")
            return verify_signed("new-window")

        mode_note = ""
        if self.prefs.get("rc2_same_tab"):
            focused = ctx.step("focus_chrome", p.focus_chrome, 5)
            if focused:
                before = ctx.step("read_title", p.chrome_title, 3)
                try:
                    typed = ctx.step("navigate_current_tab",
                                     lambda: p.navigate_current_tab(url), 8)
                except StepTimeout as exc:
                    if exc.what == "task":
                        raise
                    typed = None
                if typed:
                    t0 = time.monotonic()

                    def accept_changed(t, before=before, t0=t0):
                        if not title_ok(t):
                            return False
                        return t != before or time.monotonic() - t0 > 1.5
                    ok, last = ctx.wait_until("page_loaded", p.chrome_title, 7,
                                              interval=0.2, accept=accept_changed)
                    if ok:
                        return verify_signed("same-tab")
                    if self._recover_picker(ctx, prof):
                        ok, last = wait_loaded(7)
                        if ok:
                            return verify_signed("same-tab")
                    mode_note = "same-tab navigation was not confirmed; using a new tab"
                else:
                    mode_note = "could not type into the current tab; using a new tab"
            else:
                mode_note = "could not bring Chrome to the front; using a new tab"
            ctx.runner.diag.step(ctx.task.rec, "fallback", "note", 0.0, mode_note)

        ctx.step("open_new_tab",
                 lambda: p.launch_chrome(prof.directory if prof else "", url), 8)
        self._recover_picker(ctx, prof)
        ok, last = wait_loaded(9)
        if not ok:
            raise _Fail(f"I sent the page to Chrome but it did not load "
                        f"(window title: {last or 'none'}).")
        return verify_signed("new-tab")

    # =============================================================== handlers
    def do_open_app(self, ctx: Ctx, it, raw) -> Result:
        key = it.args["app"]
        exe_names, image, nice = APPS[key]
        if key == "chrome":
            path = ctx.step("find_chrome", self.p.chrome_path, 5)
            if not path:
                return Result(FAILED, "Chrome is not installed in a standard location.")
            prof = self._chosen_profile(ctx)
            running = ctx.step("chrome_running", self.p.chrome_running, 5)
            st = ctx.step("screen_state", lambda: self.p.screen_state(False), 5)
            from .screen import is_profile_picker
            if running and is_profile_picker(st):
                self._recover_picker(ctx, prof)
                ok, _ = ctx.wait_until("chrome_window", self.p.chrome_running, 6, interval=0.2)
                return Result(DONE if ok else FAILED,
                              "Chrome is open in your exact profile." if ok else
                              "The Chrome profile picker is still showing.")
            if running and prof and st.chrome_profile and st.chrome_profile != prof.directory:
                ctx.step("launch_exact_profile",
                         lambda: self.p.launch_chrome(prof.directory, ""), 8)
                self._recover_picker(ctx, prof)
                ctx.step("focus_chrome", self.p.focus_chrome, 5)
                return Result(DONE, f"Chrome is open in your {prof.name or 'exact'} profile.")
            if running:
                ctx.step("focus_chrome", self.p.focus_chrome, 5)
                return Result(DONE, "Chrome is already open. I brought it to the front.")
            ctx.step("launch_chrome",
                     lambda: self.p.launch_chrome(prof.directory if prof else "", ""), 8)
            self._recover_picker(ctx, prof)
            ok, _ = ctx.wait_until("chrome_window", self.p.chrome_running, 9, interval=0.2)
            if not ok:
                return Result(FAILED, "I started Chrome but no Chrome window appeared.")
            return Result(DONE, "Chrome is open in your exact profile and ready.")
        self.s.last_app = key
        if ctx.step("app_running_check", lambda: self.p.process_running(image), 5):
            if hasattr(self.p, "focus_app"):
                ctx.step("focus_app", lambda: self.p.focus_app(image), 5)
            return Result(DONE, f"{nice} is open. I brought it to the front.")
        path = ctx.step("find_app", lambda: self.p.find_app(key), 8)
        if not path:
            return Result(FAILED, f"I could not find {nice} on this computer.")
        ctx.step("launch_app", lambda: self.p.launch(path), 8)
        ok, _ = ctx.wait_until("app_running", lambda: self.p.process_running(image), 10)
        if not ok:
            return Result(FAILED, f"I started {nice} but it did not appear within 10s.")
        return Result(DONE, f"{nice} is open.")

    def do_open_site(self, ctx: Ctx, it, raw) -> Result:
        # App-first rule: desktop app installed -> open it; else web.
        site_key = it.args["site"]
        if hasattr(self.p, "installed_app"):
            try:
                found = ctx.step("installed_check",
                                 lambda: self.p.installed_app(
                                     SITES[site_key]["name"].replace(" Web", "")), 8)
            except Exception:
                found = None
            if found:
                label, launch = found
                ctx.runner.diag.step(ctx.task.rec, "route", "note", 0.0,
                                     f"app-first: desktop {label}")
                ok = ctx.step("launch_installed",
                              lambda: self.p.launch_installed(launch), 8)
                if ok:
                    self.s.last_site = site_key
                    self.s.last_app = site_key
                    return Result(DONE, f"{label} app is open (desktop app).")
        ctx.runner.diag.step(ctx.task.rec, "route", "note", 0.0,
                             f"app-first: no desktop app, web {site_key}")
        self.s.last_app = "chrome"
        site = SITES[it.args["site"]]
        how = self._navigate(ctx, site["home"], site["hints"],
                             require_signed=it.args["site"] if it.args["site"] == "linkedin" else None)
        self.s.last_site = it.args["site"]
        return Result(DONE, f"{site['name']} is open ({_how(how)}).")

    def do_section(self, ctx: Ctx, it, raw) -> Result:
        site_key = it.args.get("site") or self.s.last_site
        section = SECTION_ALIASES.get(it.args["section"], it.args["section"])
        if not site_key:
            self.s.pending = {"need": "site", "section": section}
            return Result(QUESTION, f"Which app should I open {section} in - LinkedIn, Gmail or WhatsApp?")
        site = SITES[site_key]
        entry = site["sections"].get(section) or (
            site["sections"].get("messages") if section == "inbox" else None)
        if not entry:
            return Result(FAILED, f"I do not have a '{section}' page for {site['name']}. "
                                  f"I can open: {', '.join(sorted(site['sections'])) or 'its home page'}.")
        url, hints = entry
        how = self._navigate(ctx, url, hints,
                             require_signed=site_key if site_key == "linkedin" else None)
        self.s.last_site = site_key
        return Result(DONE, f"{site['name']} {section} is open ({_how(how)}).")

    def do_play(self, ctx: Ctx, it, raw) -> Result:
        query = it.args.get("query", "").strip()
        if not query:
            return Result(QUESTION, "What would you like me to play?")
        url = youtube.search_url(query)
        videos, why = [], "YouTube returned no video results"
        try:
            html = ctx.step("youtube_search", lambda: self.p.fetch(url, 8), 11)
            videos = youtube.parse_results(html)
        except (StepTimeout, Cancelled):
            raise
        except Exception as exc:  # noqa: BLE001 - network / parse problem
            why = f"{type(exc).__name__}: {exc}"
        if not videos:
            try:
                self._navigate(ctx, url, ["youtube"])
                self.s.last_site = "youtube"
            except _Fail:
                pass
            return Result(FAILED, f"I could not pick a video automatically ({why}). "
                                  f"I opened the YouTube results for '{query}' instead - click one to play.")
        self.s.videos, self.s.query, self.s.last_site = videos, query, "youtube"
        return self._play_index(ctx, 0, f"for '{query}'")

    def do_play_nth(self, ctx: Ctx, it, raw) -> Result:
        n = it.args["n"]
        if not self.s.videos:
            return Result(QUESTION, "Which songs? Say for example 'Telugu songs play chey' first.")
        if n > len(self.s.videos):
            return Result(FAILED, f"There are only {len(self.s.videos)} results, so I cannot play number {n}.")
        return self._play_index(ctx, n - 1, "")

    def do_music_step(self, ctx: Ctx, it, raw) -> Result:
        if not self.s.videos or self.s.index < 0:
            return Result(QUESTION, "Nothing is queued yet. What should I play?")
        i = self.s.index + it.args["delta"]
        if not 0 <= i < len(self.s.videos):
            return Result(FAILED, "There is no further result in that direction.")
        return self._play_index(ctx, i, "")

    def do_music_pause(self, ctx: Ctx, it, raw) -> Result:
        active = ctx.step("audio_check", self.p.chrome_audio_active, 5)
        if active is False:
            return Result(DONE, "Nothing is playing in Chrome right now.")
        ctx.step("media_key", self.p.media_play_pause, 3)
        ok, _ = ctx.wait_until("audio_stopped", self.p.chrome_audio_active, 6,
                               accept=lambda v: v is False or v is None)
        return Result(DONE, "Paused." if ok else "I sent pause but audio is still playing.")

    def _play_index(self, ctx: Ctx, i: int, suffix: str) -> Result:
        v = self.s.videos[i]
        title_hint = _norm(v.title)[:16]
        how = self._navigate(ctx, youtube.watch_url(v.id), [title_hint or "- youtube", "- youtube"])
        self.s.index, self.s.last_site = i, "youtube"
        label = f"result {i + 1}: {v.title}" if i else f"{v.title}"
        # verify real sound, not just a loaded page
        state = ctx.step("audio_check", self.p.chrome_audio_active, 5)
        if state is None:
            return Result(DONE, f"Opened {label} on YouTube ({_how(how)}). "
                                "I could not measure audio, so playback is unverified.")
        ok, _ = ctx.wait_until("audio_playing", self.p.chrome_audio_active, 5, interval=0.2, accept=lambda v: v is True)
        if not ok:
            ctx.step("media_key", self.p.media_play_pause, 3)
            ok, _ = ctx.wait_until("audio_playing_retry", self.p.chrome_audio_active, 4, interval=0.2,
                                   accept=lambda v: v is True)
        if not ok:
            return Result(FAILED, f"The page for '{v.title}' opened but no sound started "
                                  "(Chrome may be blocking autoplay). Click the video once to play.")
        return Result(DONE, f"Playing {label} on YouTube ({_how(how)}).")

    def do_volume(self, ctx: Ctx, it, raw) -> Result:
        op, amt = it.args["op"], it.args.get("amount", 10)
        if op == "ask":
            return Result(QUESTION, "Should I raise or lower the volume?")
        before = ctx.step("read_volume", self.p.master_volume, 5)
        presses = max(1, round(amt / 2))
        if op == "up":
            ctx.step("volume_up", lambda: self.p.volume_keys("volume_up", presses), 5)
        elif op == "down":
            ctx.step("volume_down", lambda: self.p.volume_keys("volume_down", presses), 5)
        elif op in ("mute", "unmute"):
            ctx.step("mute_toggle", lambda: self.p.volume_keys("mute", 1), 4)
            return Result(DONE, "Volume muted." if op == "mute" else "Sound restored.")
        elif op == "set":
            def go():
                self.p.volume_keys("volume_down", 50)
                self.p.volume_keys("volume_up", round(amt / 2))
            ctx.step("set_volume", go, 8)
        ctx.sleep(0.25)
        after = ctx.step("read_volume", self.p.master_volume, 5)
        if before is not None and after is not None:
            if op in ("up",) and after <= before and before < 100:
                return Result(FAILED, f"I pressed volume up but the level stayed at {after}%.")
            if op == "down" and after >= before and before > 0:
                return Result(FAILED, f"I pressed volume down but the level stayed at {after}%.")
            return Result(DONE, f"Volume is now {after}% (was {before}%).")
        word = {"up": "increased", "down": "decreased", "set": f"set to about {amt}%"}[op]
        return Result(DONE, f"Volume {word}. (Windows did not report the exact level.)")

    def do_search(self, ctx: Ctx, it, raw) -> Result:
        self.s.last_app = "chrome"
        q = it.args.get("query", "")
        if not q:
            return Result(QUESTION, "What should I search for?")
        from urllib.parse import quote_plus
        how = self._navigate(ctx, "https://www.google.com/search?q=" + quote_plus(q), ["google search", q])
        self.s.last_site = "google"
        return Result(DONE, f"Showing Google results for '{q}' ({_how(how)}).")

    def do_close(self, ctx: Ctx, it, raw) -> Result:
        app = it.args.get("app")
        if app not in APPS:
            return Result(QUESTION, "Which app should I close?")
        self.s.pending = {"what": "close", "app": app}
        extra = " Your open tabs will close." if app == "chrome" else ""
        return Result(QUESTION, f"Close {APPS[app][2]}?{extra} Say yes or no.")

    def do_open_unknown(self, ctx: Ctx, it, raw) -> Result:
        return self.do_open_any(ctx, it, raw)

    def do_yes(self, ctx, it, raw) -> Result:
        return Result(DONE, "Okay. There is nothing waiting for a yes.")

    do_no = do_yes

    # ============================================================ RC3 Jarvis
    def _chosen_profile(self, ctx):
        from .screen import choose_profile
        try:
            profiles = ctx.step("chrome_profiles", self.p.chrome_profiles, 4)
        except Exception:
            profiles = []
        prof = choose_profile(profiles, str(self.prefs.get("rc3_chrome_profile") or ""))
        if prof:
            ctx.runner.diag.note(ctx.task.rec, chrome_profile=prof.as_dict())
        return prof

    def _focus_chrome(self, ctx) -> bool:
        try:
            if ctx.step("chrome_running", self.p.chrome_running, 4):
                return bool(ctx.step("focus_chrome", self.p.focus_chrome, 5))
        except Exception:
            pass
        return False

    def _screen(self, ctx, elements: bool = True):
        """Foreground screen state; UIA first, vision fallback, logged.
        The SkyDost panel itself is never the target: if it is in front,
        Chrome (or the last app) is focused first."""
        st = ctx.step("screen_state", lambda: self.p.screen_state(elements), 6)
        if "skydost" in (st.window_title or "").lower() or st.app in ("pythonw.exe", "python.exe"):
            if self._focus_chrome(ctx):
                st = ctx.step("screen_state", lambda: self.p.screen_state(elements), 6)
            elif self.s.last_app and self.s.last_app in APPS and hasattr(self.p, "focus_app"):
                try:
                    ctx.step("focus_app", lambda: self.p.focus_app(APPS[self.s.last_app][1]), 5)
                    st = ctx.step("screen_state", lambda: self.p.screen_state(elements), 6)
                except Exception:
                    pass
        if elements and not st.elements and hasattr(self.llm, "vision_elements"):
            try:
                png = ctx.step("screenshot", self.p.screenshot_png, 5)
                if png:
                    els = ctx.step("vision_elements",
                                   lambda: self.llm.vision_elements(png), 20)
                    if els:
                        st.elements, st.source = els, "vision"
            except Exception:
                pass
        ctx.runner.diag.note(ctx.task.rec, screen=st.as_dict(),
                             live_context=self.monitor.context_line())
        try:
            self.monitor._store(st)
        except Exception:
            pass
        links = [e.label() for e in st.elements
                 if e.role in ("Link", "Hyperlink") and e.label()]
        self.s.last_links = links
        self.s.last_elements = [e.label() for e in st.elements if e.label()]
        if links:
            ctx.runner.diag.step(ctx.task.rec, "page_links", "note", 0.0,
                                 "; ".join(f"{i+1}. {x}" for i, x in enumerate(links[:15])))
        return st

    def _recover_picker(self, ctx, prof) -> bool:
        st = ctx.step("screen_state", lambda: self.p.screen_state(True), 6)
        from .screen import is_profile_picker
        if not is_profile_picker(st):
            return False
        ctx.runner.diag.step(ctx.task.rec, "profile_picker", "note", 0.0,
                             f"picker visible; selecting {prof.name if prof else '?'}")
        ok = ctx.step("select_profile", lambda: self.p.select_chrome_profile(prof), 6)
        ctx.sleep(0.4)
        return bool(ok)

    def do_screen(self, ctx, it, raw) -> Result:
        from .screen import describe_screen
        st = self._screen(ctx, elements=True)  # fresh, never stale cache
        if not st.window_title and not st.app:
            return Result(FAILED, "I could not read the foreground window. "
                                  "Bring the app to the front and ask again.")
        return Result(DONE, describe_screen(st, raw))

    def do_signin(self, ctx, it, raw) -> Result:
        site = SITES[it.args["site"]]
        how = self._navigate(ctx, site["home"], site["hints"],
                             require_signed=it.args["site"])
        self.s.last_site = it.args["site"]
        return Result(DONE, f"You are signed in to {site['name']} ({_how(how)}).")

    def do_open_profile(self, ctx, it, raw) -> Result:
        from urllib.parse import quote_plus
        from .screen import find_element, linkedin_state
        name = it.args["name"]
        site_key = it.args.get("site") or "linkedin"
        if site_key != "linkedin":
            return self.do_site_search(ctx, lang.Intent(
                "site_search", {"query": name, "site": site_key}), raw)
        url = ("https://www.linkedin.com/search/results/people/?keywords="
               + quote_plus(name))
        self._navigate(ctx, url, ["search", "linkedin"], require_signed="linkedin")
        self.s.last_site = "linkedin"
        st = self._screen(ctx, elements=True)
        el = find_element(st.elements, name, roles=("Link", "Hyperlink", "Button", "ListItem", ""))
        if el is None:
            return Result(FAILED, f"LinkedIn search is open, but I could not see an exact "
                                  f"'{name}' result on screen to open safely.")
        ctx.runner.diag.step(ctx.task.rec, "screen_element", "note", 0.0,
                             f"clicking {el.role} {el.label()!r} via {st.source}")
        if not ctx.step("click_profile", lambda: self.p.click_element(el), 6):
            return Result(FAILED, f"I found '{name}' in the results but the click did not land.")
        ok, last = ctx.wait_until(
            "profile_page", lambda: self.p.screen_state(True), 8, interval=0.25,
            accept=lambda s: name.lower() in (s.tab_title + " " + s.text_blob()).lower()
            and ("/in/" in (s.tab_url or "") or "message" in s.text_blob().lower()))
        if not ok:
            return Result(FAILED, f"I clicked the '{name}' result but the profile page "
                                  "did not verify on screen.")
        ctx.runner.diag.note(ctx.task.rec, screen=last.as_dict())
        return Result(DONE, f"{name}'s LinkedIn profile is open and verified on screen.")

    def do_site_search(self, ctx, it, raw) -> Result:
        from urllib.parse import quote_plus
        q, site_key = it.args.get("query", ""), it.args.get("site")
        if not q:
            return Result(QUESTION, "What should I search for?")
        if site_key == "linkedin":
            url = ("https://www.linkedin.com/search/results/all/?keywords="
                   + quote_plus(q))
            how = self._navigate(ctx, url, ["search", "linkedin"],
                                 require_signed="linkedin")
        elif site_key == "youtube":
            how = self._navigate(ctx, youtube.search_url(q), ["youtube"])
        elif site_key:
            site = SITES[site_key]
            how = self._navigate(ctx, site["home"], site["hints"])
            st = self._screen(ctx, elements=True)
            from .screen import find_element
            box = find_element(st.elements, "search", roles=("Edit", ""))
            if box and ctx.step("click_search", lambda: self.p.click_element(box), 5):
                ctx.step("type_query", lambda: self.p.type_text(q), 5)
                ctx.step("press_enter", lambda: self.p.press_keys(["enter"]), 4)
                ctx.sleep(0.8)
            else:
                return Result(FAILED, f"{site['name']} is open but I could not find its "
                                      "search box on screen.")
        else:
            return self.do_search(ctx, it, raw)
        self.s.last_site = site_key
        return Result(DONE, f"Showing {SITES[site_key]['name']} results for '{q}' ({_how(how)}).")

    # ---------------------------------------------------------- RC4 control
    def _numbered(self, elements, kind="link"):
        from .screen import page_elements
        out, seen = [], set()
        for e in page_elements(elements):
            lab = e.label()
            if kind == "chat":
                ok = e.meta.get("kind") == "chat" or e.role == "ListItem"
            elif kind in ("link", "result", "video"):
                ok = e.role in ("Link", "Hyperlink")
            else:
                ok = e.role in ("Link", "Hyperlink", "ListItem", "Button")
            if ok and lab and lab.lower() not in seen:
                seen.add(lab.lower()); out.append(e)
        return out

    def _click_verified(self, ctx, el, label):
        before = self._screen(ctx, elements=True)
        if not ctx.step("click_element", lambda: self.p.click_element(el), 6):
            return None
        ctx.runner.diag.step(ctx.task.rec, "clicked", "note", 0.0, label)
        ctx.sleep(0.5)
        after = self._screen(ctx, elements=True)
        changed = (after.tab_url != before.tab_url
                   or after.window_title != before.window_title
                   or after.text_blob() != before.text_blob())
        return after if changed else None

    def _ensure_cdp(self, ctx) -> None:
        """Chrome running without the debugging port (started by hand):
        restart the exact profile once with CDP + session restore so page
        control works instead of failing on window controls."""
        if getattr(self, "_cdp_restarted", False):
            return
        try:
            if ctx.step("cdp_check", self.p.cdp_available, 3):
                return
            if not ctx.step("chrome_running", self.p.chrome_running, 4):
                return
        except Exception:
            return
        self._cdp_restarted = True
        prof = self._chosen_profile(ctx)
        ctx.runner.diag.step(ctx.task.rec, "cdp_restart", "note", 0.0,
                             "Chrome had no CDP port; restarting exact "
                             "profile with --remote-debugging-port + restore")
        try:
            ctx.step("close_chrome_cdp", self.p.close_chrome, 8)
            ctx.step("launch_chrome_cdp",
                     lambda: self.p.launch_chrome(
                         prof.directory if prof else "", "", restore=True), 8)
            ctx.sleep(0.8)
            self._recover_picker(ctx, prof)
        except Exception:
            pass

    def _click_target(self, ctx, target="", n=None, kind="link"):
        """Observe-act-verify-replan click: numbered/fuzzy, scroll-retry,
        vision (via _screen), Ctrl+F keyboard fallback. Returns (state,label)
        or raises _Fail with what was seen."""
        from .screen import find_element
        # act in the app the user is in: a non-Chrome last app (Settings,
        # VS Code...) keeps focus; otherwise Chrome behind the panel.
        if self.s.last_app and self.s.last_app not in ("chrome",) \
                and self.s.last_app in APPS and hasattr(self.p, "focus_app"):
            try:
                ctx.step("focus_app", lambda: self.p.focus_app(APPS[self.s.last_app][1]), 5)
            except Exception:
                self._focus_chrome(ctx)
        else:
            self._focus_chrome(ctx)
            self._ensure_cdp(ctx)
        seen_labels = []
        for attempt in range(3):
            st = self._screen(ctx, elements=True)
            seen_labels = [e.label() for e in st.elements if e.label()][:12]
            el = None
            if n:
                items = self._numbered(st.elements, kind)
                if 1 <= n <= len(items):
                    el = items[n - 1]
            elif target:
                el = find_element(st.elements, target)
            if el is not None and target:
                # already on that page/section: verified, not a false Done
                blob = ((st.tab_url or "") + " " + (st.tab_title or "")).lower()
                key = target.lower().replace(" ", "")
                if key and (key in blob.replace(" ", "").replace("-", "")
                            or key.rstrip("s") in blob.replace(" ", "")):
                    return st, el.label()
            if el is not None:
                after = self._click_verified(ctx, el, el.label())
                if after is not None:
                    return after, el.label()
                # click landed but nothing changed: scroll + replan; if it
                # still does not change, fail honestly (never false Done,
                # RC4 'Opened Scorecard' on the same page).
            if attempt < 2:
                ctx.step("scroll_retry", lambda: self.p.scroll("down", 4), 4)
                ctx.sleep(0.4)
        # keyboard fallback: Ctrl+F find text, Enter, Esc, Enter on link
        if target:
            try:
                ctx.step("find_text", lambda: self.p.press_keys(["ctrl", "f"]), 4)
                ctx.step("type_find", lambda: self.p.type_text(target), 5)
                ctx.step("find_enter", lambda: self.p.press_keys(["enter"]), 4)
                ctx.sleep(0.4)
                ctx.step("find_esc", lambda: self.p.press_keys(["esc"]), 4)
                st = self._screen(ctx, elements=True)
                el = find_element(st.elements, target)
                if el is not None:
                    after = self._click_verified(ctx, el, el.label())
                    if after is not None:
                        return after, el.label()
            except Exception:
                pass
        what = f" Visible: {', '.join(seen_labels[:8])}." if seen_labels else ""
        raise _Fail(f"I could not click '{target or (str(n) + 'th ' + kind)}' on the "
                    f"current page after checking, scrolling and searching.{what}")

    def do_click(self, ctx, it, raw) -> Result:
        target = it.args.get("target", "")
        n, kind = it.args.get("n"), it.args.get("kind") or "link"
        # "adi click chey" / that one -> first numbered link
        if target in ("adi", "that", "it", "dani", "daani"):
            target, n, kind = "", n or 1, "link"
        after, label = self._click_target(ctx, target, n, kind)
        title = (after.tab_title or after.window_title or "").replace(" - Google Chrome", "")
        return Result(DONE, f"Clicked '{label}'." + (f" Now showing: {title}." if title else ""))

    def do_sequence(self, ctx, it, raw) -> Result:
        msgs = []
        for step_text in it.args.get("steps", []):
            sub, _ = lang.parse(step_text)
            r = self._dispatch(ctx, sub, step_text)
            msgs.append(r.message)
            if r.outcome != DONE:
                return Result(r.outcome, " ".join(msgs))
        return Result(DONE, " ".join(msgs))

    def do_open_any(self, ctx, it, raw) -> Result:
        if (it.args.get("target") or "").strip().lower() not in ("settings",):
            self.s.last_app = "chrome"
        target = (it.args.get("target") or "").strip()
        if not target:
            return Result(QUESTION, "What should I open?")
        if lang.is_complaint(target):
            return Result(QUESTION, "Sorry it is not working. Tell me exactly "
                                    "what to open and I will do only that.")
        key = target.lower().replace(" ", "")
        if key in APPS:
            return self.do_open_app(ctx, lang.Intent("open_app", {"app": key}), raw)
        if key in SITES:
            return self.do_open_site(ctx, lang.Intent("open_site", {"site": key}), raw)
        # App-first: any installed desktop app by this name wins over web.
        if hasattr(self.p, "installed_app"):
            try:
                found = ctx.step("installed_check",
                                 lambda: self.p.installed_app(target), 8)
            except Exception:
                found = None
            if found:
                label, launch = found
                ctx.runner.diag.step(ctx.task.rec, "route", "note", 0.0,
                                     f"app-first: desktop {label}")
                if ctx.step("launch_installed",
                            lambda: self.p.launch_installed(launch), 8):
                    self.s.last_app = key
                    return Result(DONE, f"{label} app is open (desktop app).")
        # 1) in-page element on the live screen (india matches on Cricbuzz,
        #    cricbuzz link on Google results, wifi in Settings...)
        self._focus_chrome(ctx)
        st = self._screen(ctx, elements=True)
        from .screen import find_element
        el = find_element(st.elements, target)
        if el is not None and st.tab_url not in ("", "chrome://newtab"):
            try:
                after, label = self._click_target(ctx, target)
                title = (after.tab_title or after.window_title or "").replace(" - Google Chrome", "")
                return Result(DONE, f"Opened '{label}'." + (f" Now showing: {title}." if title else ""))
            except _Fail:
                pass
        # 2) domain guess only for plausible site names, verified by title;
        #    in-page nouns and complaint/filler words never become domains.
        _inpage = {"scorecard","livescore","indiamatches","messages","settings",
                   "wifi","home","login","search","video","song","chat"}
        if " " not in target and key.isalpha() and len(key) >= 3 \
                and key not in _inpage and not lang.is_complaint(key):
            for url in (f"https://www.{key}.com/", f"https://{key}.com/",
                        f"https://www.{key}.in/"):
                try:
                    how = self._navigate(ctx, url, [key])
                    self.s.last_site = key
                    return Result(DONE, f"{target.title()} is open ({_how(how)}).")
                except _Fail:
                    continue
        # 3) search, then click the best matching result
        q = lang.clean_query(target) or target
        self.do_search(ctx, lang.Intent("search", {"query": q}), raw)
        try:
            after, label = self._click_target(ctx, target.split()[0])
            title = (after.tab_title or after.window_title or "").replace(" - Google Chrome", "")
            return Result(DONE, f"Opened '{label}' from search." +
                          (f" Now showing: {title}." if title else ""))
        except _Fail:
            return Result(DONE, f"Showing Google results for '{q}' - "
                                "say '1st link click chey' to open the first result.")

    def do_chrome_profile(self, ctx, it, raw) -> Result:
        name = it.args.get("name", "")
        profiles = []
        try:
            profiles = ctx.step("chrome_profiles", self.p.chrome_profiles, 4)
        except Exception:
            profiles = []
        prof = next((p for p in profiles
                     if name.lower() in (p.name or "").lower()
                     or name.lower() in (p.email or "").lower()), None)
        if prof is None:
            names = ", ".join(p.name for p in profiles if p.name) or "none found"
            return Result(FAILED, f"I could not find a Chrome profile named "
                                  f"'{name}'. Profiles on this laptop: {names}.")
        ctx.step("launch_chrome_profile",
                 lambda: self.p.launch_chrome(prof.directory, ""), 8)
        self._recover_picker(ctx, prof)
        self._focus_chrome(ctx)
        ctx.sleep(0.4)
        st = self._screen(ctx, elements=False)
        ctx.runner.diag.note(ctx.task.rec, chrome_profile=prof.as_dict())
        return Result(DONE, f"Chrome is open with your {prof.name} profile.")

    def do_tab_site(self, ctx, it, raw) -> Result:
        n = int(it.args.get("n", 1))
        self._focus_chrome(ctx)
        if not ctx.step("chrome_running", self.p.chrome_running, 4):
            prof = self._chosen_profile(ctx)
            ctx.step("launch_chrome",
                     lambda: self.p.launch_chrome(prof.directory if prof else "", ""), 8)
            self._recover_picker(ctx, prof)
        # select tab N (create tabs until it exists), then navigate there
        try:
            count = ctx.step("tab_count", self.p.tab_count, 4)
        except Exception:
            count = 0
        for _ in range(max(0, n - (count or 0))):
            ctx.step("tab_new", lambda: self.p.press_keys(["ctrl", "t"]), 5)
            ctx.sleep(0.3)
        ctx.step("tab_goto", lambda: self.p.press_keys(["ctrl", str(n)]), 5)
        ctx.sleep(0.3)
        if it.args.get("site"):
            site = SITES[it.args["site"]]
            how = self._navigate(ctx, site["home"], site["hints"],
                                 require_signed=it.args["site"]
                                 if it.args["site"] == "linkedin" else None)
            self.s.last_site = it.args["site"]
            return Result(DONE, f"Tab {n}: {site['name']} is open ({_how(how)}).")
        return self.do_open_app(ctx, lang.Intent(
            "open_app", {"app": it.args.get("app", "chrome")}), raw)

    def do_settings_wifi(self, ctx, it, raw) -> Result:
        want_on = bool(it.args.get("on", True))
        self.s.last_app = "settings"
        ctx.step("open_settings_wifi",
                 lambda: self.p.open_settings("network-wifi"), 8)
        ctx.sleep(0.8)
        st = self._screen(ctx, elements=True)
        from .screen import find_element, page_elements
        state = None
        try:
            state = ctx.step("wifi_state", self.p.wifi_state, 5)
        except Exception:
            state = None
        if state is want_on:
            return Result(DONE, f"Wi-Fi is already {'on' if want_on else 'off'} "
                                "in Settings.")
        el = find_element(page_elements(st.elements), "wi-fi") or \
            find_element(page_elements(st.elements), "wifi")
        if el is None:
            return Result(FAILED, "Settings Wi-Fi page is open, but I could not "
                                  "see the Wi-Fi toggle on screen.")
        ctx.step("click_wifi_toggle", lambda: self.p.click_element(el), 6)
        ctx.sleep(0.6)
        try:
            after = ctx.step("wifi_state", self.p.wifi_state, 5)
        except Exception:
            after = None
        st2 = self._screen(ctx, elements=True)
        blob = st2.text_blob().lower()
        ok = after is want_on or (want_on and "wi-fi on" in blob) or \
            (not want_on and "wi-fi off" in blob)
        return Result(DONE if ok else FAILED,
                      f"Wi-Fi is {'on' if want_on else 'off'} in Settings."
                      if ok else
                      "I clicked the Wi-Fi toggle but could not verify the "
                      "new state in Settings.")

    def do_tab(self, ctx, it, raw) -> Result:
        action = it.args.get("action")
        self._focus_chrome(ctx)
        keys = {"new": ["ctrl", "t"], "close": ["ctrl", "w"],
                "next": ["ctrl", "tab"], "prev": ["ctrl", "shift", "tab"],
                "reopen": ["ctrl", "shift", "t"], "refresh": ["f5"],
                "back": ["alt", "left"], "forward": ["alt", "right"]}
        if action == "goto":
            keys_list = ["ctrl", str(it.args.get("n", 1))]
        elif action == "address":
            q = it.args.get("query", "")
            ctx.step("address_bar", lambda: self.p.press_keys(["ctrl", "l"]), 4)
            if q:
                url = q if ("." in q and " " not in q) else \
                    "https://www.google.com/search?q=" + q.replace(" ", "+")
                if not url.startswith("http"):
                    url = "https://" + url
                how = self._navigate(ctx, url, [q.split()[0].lower(), "google"])
                return Result(DONE, f"Opened {q} ({_how(how)}).")
            return Result(DONE, "Address bar is focused. Type or tell me the site.")
        else:
            keys_list = keys.get(action, [])
        if not keys_list:
            return Result(FAILED, f"I do not know that tab action: {action}.")
        before = self._screen(ctx, elements=False)
        ctx.step(f"tab_{action}", lambda: self.p.press_keys(keys_list), 5)
        ctx.sleep(0.5)
        after = self._screen(ctx, elements=False)
        title = (after.tab_title or after.window_title or "").replace(" - Google Chrome", "")
        labels = {"new": "New tab is open", "close": "Tab closed",
                  "next": "Next tab", "prev": "Previous tab",
                  "reopen": "Closed tab reopened", "refresh": "Page refreshed",
                  "back": "Went back", "forward": "Went forward",
                  "goto": f"Tab {it.args.get('n')} selected"}
        return Result(DONE, f"{labels.get(action, 'Done')}." +
                      (f" Now showing: {title}." if title else ""))

    def do_close_site(self, ctx, it, raw) -> Result:
        site_key = it.args.get("site")
        site = SITES.get(site_key, {"name": site_key.title(), "hints": [site_key]})
        self._focus_chrome(ctx)
        for _ in range(8):   # bounded tab search
            st = self._screen(ctx, elements=False)
            blob = ((st.tab_url or "") + " " + (st.tab_title or "")).lower()
            if site_key in blob or any(h in blob for h in site["hints"]):
                ctx.step("close_tab", lambda: self.p.press_keys(["ctrl", "w"]), 5)
                ctx.sleep(0.5)
                after = self._screen(ctx, elements=False)
                title = (after.tab_title or after.window_title or "").replace(" - Google Chrome", "")
                return Result(DONE, f"{site['name']} tab closed." +
                              (f" Now showing: {title}." if title else ""))
            ctx.step("next_tab", lambda: self.p.press_keys(["ctrl", "tab"]), 4)
            ctx.sleep(0.3)
        return Result(FAILED, f"I checked your Chrome tabs and did not find a "
                              f"{site['name']} tab to close.")

    def do_type_text(self, ctx, it, raw) -> Result:
        text = it.args.get("text", "")
        self._focus_chrome(ctx)
        ctx.step("type_text", lambda: self.p.type_text(text), 6)
        return Result(DONE, f"Typed: {text}")

    def do_draft_message(self, ctx, it, raw) -> Result:
        from .screen import find_element
        name = it.args.get("name", "")
        n = it.args.get("n")
        text = it.args.get("text", "")
        site_key = it.args.get("site") or self.s.last_site or "linkedin"
        if site_key not in SITES or not SITES[site_key]["sections"].get("messages"):
            site_key = "linkedin"
        site = SITES[site_key]
        # already on messaging? stay there - never navigate/search away
        self._focus_chrome(ctx)
        st = self._screen(ctx, elements=True)
        url = (st.tab_url or "").lower()
        on_messages = ("messaging" in url or "web.whatsapp" in url
                       or "messages" in url)
        if not on_messages:
            entry = site["sections"]["messages"]
            self._navigate(ctx, entry[0], entry[1],
                           require_signed=site_key if site_key == "linkedin" else None)
            self.s.last_site = site_key
            st = self._screen(ctx, elements=True)
        self._ensure_cdp(ctx)
        st = self._screen(ctx, elements=True)
        # pick the conversation: nth chat or named (fuzzy), search fallback.
        # Chats come from page DOM only - window controls can never be a chat.
        chats = [e for e in self._numbered(st.elements, "chat")
                 if e.label().lower() not in ("messaging", "message", "my network",
                                              "home", "jobs", "notifications",
                                              "minimize", "maximize", "close")]
        el = None
        if n and 1 <= n <= len(chats):
            el = chats[n - 1]
            name = el.label()
        elif name:
            el = find_element(chats, name) or find_element(st.elements, name)
            if el is None:
                box = find_element(st.elements, "search", roles=("Edit", ""))
                if box and ctx.step("click_search", lambda: self.p.click_element(box), 5):
                    ctx.step("type_name", lambda: self.p.type_text(name), 5)
                    ctx.sleep(0.8)
                    st = self._screen(ctx, elements=True)
                    el = find_element(st.elements, name)
        if el is None:
            seen = ", ".join(e.label() for e in chats[:6])
            return Result(FAILED, f"{site['name']} messages are open, but I could not "
                                  f"see '{name or str(n) + 'th chat'}' on screen."
                                  + (f" Visible chats: {seen}." if seen else ""))
        name = name or el.label()
        ctx.step("click_chat", lambda: self.p.click_element(el), 6)
        ctx.sleep(0.6)
        st = self._screen(ctx, elements=True)
        if name.split()[0].lower() not in st.text_blob().lower():
            return Result(FAILED, f"I clicked the chat but could not verify "
                                  f"'{name}' is the open conversation.")
        if not text:
            return Result(QUESTION, f"{name}'s chat is open. What should I write?")
        from .screen import is_message_box, page_elements
        box = next((e for e in page_elements(st.elements)
                    if e.role in ("Edit", "") and is_message_box(e)), None)
        if box is None:
            return Result(FAILED, f"{name}'s chat is open, but I could not find "
                                  "the message box on screen.")
        ctx.step("click_compose", lambda: self.p.click_element(box), 5)
        typed_ok = ctx.step("type_message",
                            lambda: self.p.dom_type(box, text)
                            if hasattr(self.p, "dom_type") else False, 6)
        if not typed_ok:
            ctx.step("type_message_keys", lambda: self.p.type_text(text), 6)
        ctx.sleep(0.3)
        st = self._screen(ctx, elements=True)
        from .screen import is_message_box as _imb, page_elements as _pe
        box2 = next((e for e in _pe(st.elements)
                     if e.role in ("Edit", "") and _imb(e)), None)
        if box2 is not None and (box2.value or "") and text not in (box2.value or ""):
            return Result(FAILED, "I typed the message but could not verify it "
                                  "in the message box, so I did not send anything.")
        self.s.pending = {"what": "send_message", "name": name, "text": text,
                          "site": site_key}
        return Result(QUESTION, f"Ready to send '{text}' to {name}? Say yes to send, "
                                "or no to cancel.")

    def do_scroll(self, ctx, it, raw) -> Result:
        direction = it.args.get("direction", "down")
        self._focus_chrome(ctx)
        ctx.step("scroll", lambda: self.p.scroll(direction, 3), 4)
        self._screen(ctx, elements=True)
        return Result(DONE, f"Scrolled {direction}.")

    # ------------------------------------------------- agentic planner
    def do_plan(self, ctx, it, raw) -> Result:
        from . import planner
        st = self._screen(ctx, elements=True)
        steps = None
        _plain = [t for t in lang.tokens(raw) if not t.startswith("_")]
        _site_ctx = any(t in lang.SITE_WORDS for t in _plain) or \
            "settings" in _plain
        if _site_ctx:
            steps = planner.local_plan(raw, st) or None
        if not steps:
            try:
                steps = ctx.step("llm_plan",
                                 lambda: planner.llm_plan(self.llm, raw, st), 24)
            except Exception:
                steps = None
        if not steps:
            steps = planner.local_plan(raw, st)
        if not steps:
            seen = ", ".join(self.s.last_elements[:8])
            return Result(QUESTION, "I could not work out how to do that on the "
                                    f"current screen ({st.tab_title or st.window_title})."
                                    + (f" I can see: {seen}. " if seen else " ")
                                    + "Tell me which app or link to use.")
        ctx.runner.diag.step(ctx.task.rec, "plan", "note", 0.0,
                             "; ".join(str(x) for x in steps))
        msgs = []
        for step in steps[:6]:
            r = self._exec_plan_step(ctx, step, raw)
            msgs.append(r.message)
            if r.outcome != DONE:
                return Result(r.outcome, " ".join(msgs))
        return Result(DONE, " ".join(msgs))

    def _exec_plan_step(self, ctx, step, raw) -> Result:
        do = step.get("do")
        target = str(step.get("target", ""))
        if do == "ask":
            return Result(QUESTION, "That step needs your approval (it may involve "
                                    "payment, password, delete or sending). "
                                    "Please confirm exactly what to do.")
        if do == "open_site" and target in SITES:
            return self.do_open_site(ctx, lang.Intent("open_site", {"site": target}), raw)
        if do == "open_app" and target in APPS:
            return self.do_open_app(ctx, lang.Intent("open_app", {"app": target}), raw)
        if do in ("open_any", "open_site", "open_app"):
            return self.do_open_any(ctx, lang.Intent("open_any", {"target": target}), raw)
        if do == "click":
            return self.do_click(ctx, lang.Intent("click", {"target": target}), raw)
        if do == "click_nth":
            return self.do_click(ctx, lang.Intent(
                "click", {"target": "", "n": int(step.get("n", 1)),
                          "kind": step.get("kind", "link")}), raw)
        if do == "type":
            return self.do_type_text(ctx, lang.Intent(
                "type_text", {"text": str(step.get("text", ""))}), raw)
        if do == "key":
            keys = [str(k).lower() for k in step.get("keys", ["enter"])]
            if any(k in ("delete",) for k in keys):
                return Result(QUESTION, "Deleting needs your approval first.")
            self._focus_chrome(ctx)
            ctx.step("press_keys", lambda: self.p.press_keys(keys), 5)
            return Result(DONE, f"Pressed {'+'.join(keys)}.")
        if do == "scroll":
            return self.do_scroll(ctx, lang.Intent(
                "scroll", {"direction": step.get("direction", "down")}), raw)
        if do == "search":
            return self.do_search(ctx, lang.Intent(
                "search", {"query": lang.clean_query(str(step.get("query", "")))}), raw)
        if do == "section":
            return self.do_section(ctx, lang.Intent(
                "section", {"site": self.s.last_site, "section": target, "ctx": True}), raw)
        return Result(FAILED, f"Unknown plan step: {do}.")

    # ---------------------------------------------------------- Q&A / chat
    def do_ask(self, ctx: Ctx, it, raw) -> Result:
        topic = it.args.get("topic", "")
        asked = raw if not topic else f"{raw}\n(Interpreted topic: {topic})"
        return self._answer(ctx, asked, topic)

    def do_chat(self, ctx: Ctx, it, raw) -> Result:
        # Every command must be worked on: imperative/novel commands go to
        # the planner with live screen context instead of a bare refusal.
        toks = lang.tokens(raw)
        plain = [t for t in toks if not t.startswith("_")]
        imperative = bool(set(toks) & {"_open", "_do", "_put", "_search", "_play",
                                       "_close"}) or any(
            w in plain for w in ("click", "send", "pampu", "on", "off", "play",
                                 "chudu", "chupi", "show", "settings", "wifi"))
        if imperative:
            return self.do_plan(ctx, it, raw)
        return self._answer(ctx, raw, "")

    def _answer(self, ctx: Ctx, raw: str, topic: str) -> Result:
        err = ""
        if self.llm.configured():
            try:
                text = ctx.step("ai_answer", lambda: self.llm.ask(raw, 20), 26)
                return Result(DONE, text)
            except LLMError as exc:
                err = str(exc)
        topic_key = _norm(topic).split(" ")[-1] if topic else ""
        for key, text in KNOWLEDGE.items():
            if key == topic_key or (topic and key == _norm(topic)):
                return Result(DONE, text)
        why = err or "no free AI key is saved (open Settings and add a Gemini or Groq key)"
        return Result(FAILED, f"I could not answer that: {why}.")


class _Fail(Exception):
    pass


def pend_slot(p: dict) -> bool:
    return p.get("need") == "site"


def _how(mode: str) -> str:
    return {"same-tab": "in your current Chrome tab", "new-tab": "in a new Chrome tab",
            "new-window": "in a new Chrome window"}[mode]
