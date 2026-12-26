"""Command handlers.  Every command returns exactly one Result:
DONE (verified), FAILED (with the exact reason) or QUESTION (one short ask).
All blocking work goes through ctx.step / ctx.wait_until."""
from __future__ import annotations
from .platform_base import PlatformError
from .privacy import is_sensitive_text as _privacy_sensitive_text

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
        self.person_pending = None
        self.last_site: str | None = None
        self.videos: list[youtube.Video] = []
        self.index: int = -1
        self.query: str = ""
        self.pending: dict | None = None      # one outstanding short question
        self.last_app: str | None = None
        self.last_links: list[str] = []
        self.last_elements: list[str] = []
        self.settings_choice: str | None = None  # 'app' | 'desktop'
        self.switch_choices: dict = {}   # (live app, action) -> approved bool
        self.live_browser: str = ""      # chrome|brave|edge|firefox
        self.last_scroll = None           # (monotonic_ts, direction, amount)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", s.lower()).strip()


class Assistant:
    def __init__(self, platform, llm, stt, recorder, prefs, session=None,
                 monitor=None) -> None:
        self.p, self.llm, self.stt, self.recorder = platform, llm, stt, recorder
        self.prefs = prefs
        self.s = session or Session()
        from .freefall_core import ChangeGate
        self.change_gate = ChangeGate()
        if monitor is None:
            from .monitor import LiveMonitor
            monitor = LiveMonitor(platform, prefs)
        self.monitor = monitor
        self._snap = None          # (at, ScreenState) one per command
        self._snap_elements = False

    # ================================================================ entry
    def __call__(self, ctx: Ctx) -> Result:
        if hasattr(self.llm, 'preferred'):
            self.llm.preferred = str(self.prefs.get('ai_provider') or 'auto').lower()
        self.monitor.pause()
        cached,age=self.monitor.snapshot()
        ctx.runner.diag.note(ctx.task.rec,live_context=self.monitor.context_line() or "Live: waiting for the foreground window",
                             screen=cached.as_dict() if cached and age<4 else {})
        try:
            return self._run(ctx)
        except (_Fail, PlatformError) as exc:
            return Result(FAILED, str(exc))
        finally:
            self.monitor.resume()


    def _run(self, ctx: Ctx) -> Result:
        self._snap = None
        text = ctx.text
        from . import talk
        self._was_voice = text is None
        spoken=ctx.task.data['spoken']={'lang':getattr(self,'last_lang','en')}
        speaker=getattr(self,'speaker',None)
        if speaker and ctx.task.source != "v253_live" and not ctx.task.data.get("v253_live"):
            if text is None:ctx.step("quiet_before_mic",speaker.before_mic,2)
            else:speaker.stop()
        self._live_tool = None
        if text is None:                                   # voice task
            try:
                ctx.task.data['captions']=bool(self.prefs.get('duo'))
                text=self._hear(ctx)
                if ctx.task.data['captions']:
                    self.s.person_pending=self.s.pending=None
                    return Result(DONE,"Conversation captions • No actions\n"+text)
                if ctx.task.data.get("voice_hold"):
                    spoken['lang']=talk.language(text or '')
                    spoken['cancel']=ctx.task.rec.get('voice_decision')=='cancel' 
                    self.s.person_pending=None
                    self.s.pending=None
                    return Result(QUESTION,ctx.task.data["voice_hold"])
            except BaseException:
                self.s.person_pending=None
                raise
        text = (text or "").strip()
        boxed = re.fullmatch(r'(?i)type\s+(.+?)\s+(?:in|into)\s+(?:the\s+)?search(?:\s*(?:box|bar|field))?[.!]*', text)
        if boxed:
            where = self._live(ctx)
            if where.browser or where.tab_url:  # in a browser, typing into search means searching
                text = "search " + boxed.group(1)
        if ctx.task.source == "v253_live" and re.match(r"(?i)(?:press|hotkey|hit|enter|return|click)", text):
            from .v253_voice import needs_user
            ask = needs_user(text, self._live(ctx))
            if ask:
                return Result(QUESTION, ask)
        from . import access
        input_language=talk.language(text)
        if getattr(self.s,'numbers',None) and access.number(text) is None:
            self.s.numbers=None
            access.emit(ctx,[])
        if access.number(text) is not None and self.s.person_pending and self.s.person_pending.get('kind')=='pick':
            text=str(access.number(text))
        if re.search(r'(?i)\b(?:mat|nahi|nahin)\b|मत |नहीं',text):
            self.s.pending=self.s.person_pending=self.s.numbers=None
            access.emit(ctx,[])
            return Result(QUESTION,'Nothing was run. What would you like instead?')
        if access.explicit_question(text) and not access.blocked(text) and not self.s.pending and not self.s.person_pending and not talk.sensitive(text):
            ctx.runner.diag.note(ctx.task.rec,heard=text,intent={'kind':'ask'})
            return self._answer(ctx,text,'')
        if re.search(r'(?i)\b(?:kholo|karo|achhi|open kar|bhejo)\b',text) and not re.search(r'(?i)\b(send|message|type|pampu)\b',text):
            return Result(QUESTION,"Please use English, Telugu or mixed Telugu and English.")
        from .instant_ff import clean_transcript as _ff_ct, match_instant as _ff_inst
        text = _ff_ct(text) if self._was_voice else text
        if not text:
            return Result(QUESTION, "I did not hear clear speech. Please try again.")
        original_command=text
        spoken['lang']=input_language
        if access.number(text) is not None and text.isnumeric() and input_language=='en':spoken['lang']=getattr(self,'last_lang','en')
        self.last_lang=spoken['lang']
        text=access.adapt(text)
        _low_cmd = text.strip(' .!?').casefold()
        if _low_cmd in ('mute microphone', 'mute mic', 'mic mute', 'మైక్ మ్యూట్'):
            self.prefs.set('wake', False)
            return Result(DONE, 'Microphone wake word muted. Press Ctrl+Shift+Space or double-click when ready to speak.')
        if _low_cmd in ('unmute microphone', 'unmute mic', 'mic unmute', 'మైక్ అన్‌మ్యూట్'):
            self.prefs.set('wake', True)
            return Result(DONE, 'Microphone wake word enabled.')
        _pp_kind = (self.s.person_pending or {}).get("kind")
        if _pp_kind != "await_message" and access.number(text) is None and not re.fullmatch(r"(?i)(?:yes|yes send|send|send it|send cheyy?i?|yes send chey|call cheyy?i?|call|pampu|pampinchu|పంపు|ok|okay|sare|సరే|no|stop|cancel|avunu|అవును|కాదు|ledu|vaddu|oddu|వద్దు)[ .?!]*",text):
            self.s.person_pending=None
        if not text:
            return Result(FAILED, "I did not receive a command. Please try again.")
        if _privacy_sensitive_text(text):
            ctx.task.rec["heard"]="[private]"
            return Result(QUESTION,"Please enter private information manually. What else can I help with?")
        if text.lower().strip(" .?!") in ("pointer corners test","pointer corner test","ponter corners test"):
            st=self._live(ctx)
            ctx.runner.diag.note(ctx.task.rec,heard=text,intent={"kind":"pointer_corners"})
            if not hasattr(self.p,"pointer"):return Result(FAILED,"The Windows pointer is unavailable.")
            ctx.step("corner_test",lambda:self.p.pointer.corners(st.hwnd),6)
            return Result(DONE,"All four display corners reached. No clicks were made.")
        if text.lower().strip(" .?!") in ("pointer test","test pointer","mouse test","pointer test chey","mouse test chey","పాయింటర్ టెస్ట్","పాయింటర్ టెస్ట్ చేయి"):
            self._live(ctx)
            ctx.runner.diag.note(ctx.task.rec,heard=text,intent={"kind":"pointer_test"})
            point=ctx.step("pointer_test",self.p.pointer_test,4)
            return Result(DONE,f"Pointer verified at {point}. No clicks were made.")
        # Treat question marks and verbs inside dictated prose as literal data.
        dictate=re.fullmatch(r'(?is)(?:(?:please |mowa )?(?:type|write|dictate|టైప్ చేయి|టైప్ చెయ్|రాయి)\s+(.+)|(.+?)\s+(?:(?:ani|అని)\s+)?(?:type cheyy?i?|rayi|టైప్ (?:చేయి|చెయ్|చెయ్యి)|రాయి)[.!?]*)',original_command)
        _not_dictate = bool(dictate and dictate[1] and re.match(r'(?i)^(?:chesina|cheyyina|typed|already typed)\b', dictate[1].strip()) and re.search(r'(?i)\b(?:select|copy|cut|delete|clear|undo|redo|format|bold)\b', dictate[1]))
        if dictate and not _not_dictate and not access.blocked(original_command) and not self.s.pending and not self.s.person_pending:
            before=self._live(ctx)
            if before.app.casefold()=='notepad.exe':
                literal=dictate[1] or dictate[2]
                if talk.sensitive(literal):return Result(QUESTION,'Please enter private information manually.')
                if len(literal)>1 and (literal[0],literal[-1]) in [('"','"'),('“','”')]:literal=literal[1:-1]
                if not literal or '\x00' in literal:return Result(QUESTION,'What should I type?')
                ctx.runner.diag.note(ctx.task.rec,heard=original_command,intent={'kind':'type_text','length':len(literal)})
                return self.do_type_text(ctx,lang.Intent('type_text',{'text':literal}),original_command,before)
        from .person_flow import route
        text=re.sub(r'(?i)^common search for ', 'search for ',text)
        if re.fullmatch(r"(?i)(?:mowa )?(?:voice (?:use chesi|lo)|speak (?:to me |out )?(?:in voice|aloud)|talk to me|వాయిస్ లో)(?: (?:matladu|matladava|మాట్లాడు))?(?: mowa)?[.!? ]*",text):
            self.s.pending=None
            spoken.update(explicit=True)
            spoken['answer']="I'm listening. What would you like to talk about?" if spoken['lang']=='en' else "చెప్పండి, ఏం మాట్లాడుకుందాం?"
            return Result(DONE,"What would you like to talk about?")
        intent, toks = lang.parse(text)
        _lt = getattr(self, '_live_tool', None)
        self._live_tool = None
        if _lt and not self.s.pending and not self.s.person_pending and not access.blocked(original_command) and '_neg' not in toks:
            from .live_voice import tool_to_intent
            _ti = tool_to_intent(_lt[0], _lt[1], original_command)
            if _ti is not None and (intent.kind in ('chat', 'ask', 'plan') or _ti.kind in ('cancel', 'open_chat')):
                intent = _ti
                ctx.runner.diag.step(ctx.task.rec, 'live_tool', 'note', 0.0, f'{_lt[0]} -> {_ti.kind}')
        explicit_draft=bool(re.search(r'(?i)^(?:send|message|text|type|write)\s|\s(?:pampu|pampinchu|pampandi|pettu|send cheyy?i?|పంపు|పంపించు|పంపండి|పెట్టు|సెండ్ చెయ్|సెండ్ చేయి)[.!?]*$|screen\s+(?:meeda|meda|lo)|స్క్రీన్\s*(?:మీద|పై)|స్క్రీన్‌పై',text))
        if not explicit_draft and intent.kind not in ('no','cancel','yes') and not intent.negated and '_neg' not in toks and not self.s.pending and not self.s.person_pending:
            if talk.explanation(text) or (talk.follow(text) and getattr(self,'last_qa',None) and intent.kind in ('ask','chat')):
                intent=lang.Intent('ask',{'topic':text})
                ctx.runner.diag.note(ctx.task.rec,heard=text,intent=intent.as_dict())
                return self.do_ask(ctx,intent,text)
        if self.s.person_pending and self.s.person_pending.get('kind')=='pick' and access.number(text) is not None:access.emit(ctx,[])
        if self._was_voice and speaker and not intent.negated and '_neg' not in toks and not self.s.pending and not self.s.person_pending:
            spoken.update(kind=intent.kind,target=intent.args.get('app') or intent.args.get('site') or '')
            speaker.say(spoken)
        _mc = re.fullmatch(r'(?i)(?:open\s+)?(whatsapp|linkedin|telegram|instagram|messenger|discord|slack|teams|gmail)\s+(?:(?:open\s+chesi|terichi|lo|and|open\s+చేసి|తెరిచి)\s+)?(.+?)\s+(?:ki|ku|కి|కు)\s+(?:message|msg|మెసేజ్|సందేశం)(?:\s+(?:cheyy?i?|pettu|చేయి|చెయ్|పెట్టు))?[.!?]*', text.strip())
        if _mc and '_neg' not in toks and not self.s.person_pending:
            _site = lang.SITE_WORDS.get(_mc[1].lower(), _mc[1].lower())
            _name = _mc[2].strip()
            _r = self.do_open_site(ctx, lang.Intent('open_site', {'site': _site}), text)
            if _r.outcome != DONE: return _r
            return self.do_open_chat(ctx, lang.Intent('open_chat', {'name': _name, 'site': _site, 'wait_for_message': True}), f'{_name} ki message chey')
        if not self.s.pending and not self.s.person_pending and not getattr(self.s,'numbers',None) and '_neg' not in toks and not access.blocked(text):
            _mon_st = self.monitor.snapshot()[0] if getattr(self, "monitor", None) else None
            _cur_app = (self._snap[1].app if (self._snap and time.monotonic()-self._snap[0]<4.0) else "") or (getattr(_mon_st, "app", "") if _mon_st else "") or (self.s.live_browser or self.s.last_app or "")
            _inst = _ff_inst(text, last_scroll=getattr(self.s,'last_scroll',None), app=_cur_app)
            if _inst is not None:
                ctx.runner.diag.note(ctx.task.rec, heard=text, intent={"kind": "instant_"+_inst.kind, "args": _inst.args})
                ctx.runner.on_event('agent_step', {'text': f"Instant {_inst.kind}…", 'id': ctx.task.id})
                _it = lang.Intent(_inst.kind, _inst.args)
                return getattr(self, f"do_{_inst.kind}")(ctx, _it, text)
        direct=route(self,ctx,text,intent,toks)
        if direct is not None:return direct
        numbered=access.handle(self,ctx,text,intent) if '_neg' not in toks else None
        if numbered is not None:
            ctx.runner.diag.note(ctx.task.rec,heard=text,intent={'kind':'visible_choice'})
            return numbered
        # Search is surface-sensitive: in a live messaging app, bare "search X"
        # means its own conversation/search UI, never Ctrl+F or Google.
        if intent.kind == "search" and intent.args.get("query"):
            try:
                live = self._live(ctx)
                from .screen import live_site
                from .targeting import protected_tab
                if live_site(live)=="youtube" or protected_tab(live) or __import__("skydost.messaging", fromlist=["is_messaging_surface"]).is_messaging_surface(live):
                    intent = lang.Intent("in_app_search", {"query":intent.args["query"]})
            except Exception:
                pass
        # Compound click + type is handled as a single messaging workflow when
        # the user clearly names a chat composer and exact text.
        if intent.kind == "click" and re.search(r"(?i)\b(?:write|type) (?:a )?message\b",text) and re.search(r"(?i)\btype\s+.+\b",text):
            msg = re.search(r"(?i)\btype\s+(.+)$",text)
            if msg:
                intent = lang.Intent("draft_message", {"name":"","n":None,"text":msg.group(1).strip(),"site":None})
        if intent.kind not in ("no","cancel") and ("_neg" in toks or re.search(r"(?i)\b(?:do not|don.t|dont|cheyy?aku|vaddu|oddu)\b|చేయకు|చెయ్యకు|వద్దు",text)):
            self.s.pending=None
            return Result(DONE,"I will not perform that action. Nothing was run.")
        if intent.kind not in ("yes","no","cancel") and (self.s.pending or {}).get("what")=="send_message":
            self.s.pending=None
        ctx.runner.diag.note(ctx.task.rec, heard=text, normalized=" ".join(toks),
                             intent=intent.as_dict())
        return self._dispatch(ctx, intent, text)

    def do_pointer_probe(self,ctx,it,raw):
        self._live(ctx)
        point=ctx.step("pointer_test",self.p.pointer_test,6)
        return Result(DONE,f"Pointer verified at {point}. No clicks were made.")

    def _keys_then_pointer(self, ctx, keys, st, pointer_targets=(), label="shortcut",
                           follow_focus=False, verify_fn=None, timeout=5):
        """RC39 Hybrid Keys-First -> Pointer-Navigate executor.
        1) Tries keyboard shortcut first (fast, zero-LLM).
        2) Releases modifiers on error/cancellation.
        3) If keys fail or do not verify the change, glides the mouse pointer to
           the first matching visible UIA/DOM target and clicks it."""
        keys_list = [str(k).lower().strip() for k in (keys or ()) if str(k).strip()]
        if not keys_list:
            return False, "none", "No shortcut keys provided."
        key_label = "+".join(k.title() for k in keys_list)
        key_ok = False
        try:
            ctx.runner.on_event("agent_step", {"text": f"Keys: {key_label}…", "id": ctx.task.id})
            key_ok = bool(ctx.step("keys_first", lambda: self.p.press_keys(keys_list), min(4, timeout)))
        except Cancelled:
            if hasattr(self.p, "release_modifiers"):
                self.p.release_modifiers()
            raise
        except Exception as exc:
            if hasattr(self.p, "release_modifiers"):
                self.p.release_modifiers()
            ctx.runner.diag.step(ctx.task.rec, "keys_first_fail", "note", 0.0, str(exc)[:120])
            key_ok = False
        if key_ok:
            if verify_fn is not None:
                try:
                    if verify_fn():
                        return True, "keys", f"Ran {label} ({key_label}) via keys."
                except Exception:
                    pass
            else:
                return True, "keys", f"Ran {label} ({key_label})." + (" Ready for pointer or typing." if follow_focus else "")
        if pointer_targets:
            from .screen import find_element, page_elements
            try:
                fresh = self._screen(ctx, elements=True, force=True) if st is not None else None
                els = page_elements(fresh.elements) if fresh and fresh.elements else []
            except Exception:
                els = []
            for pt in pointer_targets:
                el = find_element(els, pt)
                if el is not None:
                    ctx.runner.on_event("agent_step", {"text": f"Pointer fallback: {el.label()}…", "id": ctx.task.id})
                    try:
                        self._click_el(ctx, el, timeout=timeout)
                        ctx.runner.diag.step(ctx.task.rec, "pointer_fallback", "note", 0.0, f"{key_label} -> click {el.label()!r}")
                        return True, "pointer", f"Ran {label} via pointer click on '{el.label()}'."
                    except Exception as exc:
                        ctx.runner.diag.step(ctx.task.rec, "pointer_fallback_fail", "note", 0.0, str(exc)[:120])
        if key_ok and verify_fn is None:
            return True, "keys", f"Ran {label} ({key_label})."
        if st is not None and not (st.app or "").strip():
            return False, "none", f"No active window is focused for {key_label}. Click the target window first."
        return False, "none", f"Shortcut {key_label} could not be verified and no matching pointer target was visible."

    def do_pointer_click(self, ctx, it, raw) -> Result:
        x, y = int(it.args.get("x", 0)), int(it.args.get("y", 0))
        btn = it.args.get("button", "left")
        cnt = int(it.args.get("count", 1))
        if not hasattr(self.p, "pointer_click"):
            return Result(FAILED, "Coordinate pointer click is unavailable on this platform.")
        ok = ctx.step("pointer_click", lambda: self.p.pointer_click(x, y, btn, cnt), 6)
        self._invalidate()
        verb = "Right-clicked" if btn == "right" else "Double-clicked" if cnt == 2 else "Clicked"
        return Result(DONE if ok else FAILED, f"{verb} at ({x}, {y})." if ok else f"Could not click at ({x}, {y}).")

    def do_window_focus(self, ctx, it, raw) -> Result:
        target = (it.args.get("app") or "").strip()
        if hasattr(self.p, "focus_window_by_name"):
            ok = ctx.step("window_focus", lambda: self.p.focus_window_by_name(target), 5)
            self._invalidate()
            return Result(DONE if ok else FAILED, f"Focused {target or 'window'}." if ok else f"Could not focus '{target}'.")
        if target.lower() in APPS:
            return self.do_open_app(ctx, lang.Intent("open_app", {"app": target.lower()}), raw)
        return Result(FAILED, "Window focus is unavailable on this platform.")

    def do_choose_number(self, ctx, it, raw) -> Result:
        n = str(int(it.args.get("n", 1)))
        from . import access
        from .person_flow import route
        direct = route(self, ctx, n, lang.Intent("chat", {"text": n}), lang.tokens(n))
        if direct is not None:
            return direct
        numbered = access.handle(self, ctx, n, lang.Intent("chat", {"text": n}))
        if numbered is not None:
            return numbered
        return Result(QUESTION, "No numbered choice is active right now.")

    def do_caption(self,ctx,it,raw):
        st=self._screen(ctx,False,True)
        action=it.args["action"]
        named_app = (it.args.get("app_hint") or "").strip().lower() or None
        if not named_app:
            for name in ("brave","chrome","edge","firefox","notepad","vscode","explorer","spotify","settings","word","excel","powerpoint","paint","zoom","calculator","muse","linkedin","whatsapp"):
                if re.search(r"\b"+name+r"\b",raw,re.I):
                    named_app=name; break
        if named_app and named_app not in (st.app+" "+st.window_title+" "+st.tab_url).lower():
            if named_app in APPS:
                img=APPS[named_app][1]
                running=False
                try:
                    if named_app=="chrome": running=bool(ctx.step("check_app_running",self.p.chrome_running,3))
                    elif named_app in ("brave","edge","firefox"): running=bool(ctx.step("check_app_running",lambda:self.p.browser_running(named_app),3))
                    else: running=bool(ctx.step("check_app_running",lambda:self.p.process_running(img),3))
                except Exception: running=False
                if not running:
                    return Result(QUESTION,f"{APPS[named_app][2]} is not open right now.")
                focused=False
                try:
                    if named_app=="chrome": focused=bool(ctx.step("focus_for_caption",self.p.focus_chrome,4))
                    elif named_app in ("brave","edge","firefox"): focused=bool(ctx.step("focus_for_caption",lambda:self.p.focus_browser(named_app),4))
                    else: focused=bool(ctx.step("focus_for_caption",lambda:self.p.focus_app(img),4))
                except Exception: focused=False
                if focused:
                    ctx.sleep(0.08)
                    st=self._screen(ctx,False,True)
                if not focused or named_app not in (st.app+" "+st.window_title+" "+st.tab_url).lower():
                    return Result(QUESTION,"Please bring the named window forward. Which window should I use?")
            else:
                return Result(QUESTION,"Please bring the named window forward. Which window should I use?")
        if not st.app:raise _Fail("Please bring the intended window forward.")
        _win_keys = {"maximize": ["win", "up"], "minimize": ["win", "down"], "restore": ["win", "down"], "close": ["alt", "f4"]}.get(action)
        _keys_done = False
        if _win_keys and not re.search(r"\b(?:symbol|button|icon|top right)\b", raw or "", re.I):
            def _cap_verified():
                if hasattr(self.p, "user32") and getattr(st, "hwnd", 0):
                    u = self.p.user32
                    from ctypes import wintypes as W
                    if action == "close":
                        return not bool(u.IsWindow(W.HWND(st.hwnd)))
                    if action == "maximize":
                        return bool(u.IsZoomed(W.HWND(st.hwnd)))
                    if action == "minimize":
                        return bool(u.IsIconic(W.HWND(st.hwnd)))
                    if action == "restore":
                        return not bool(u.IsIconic(W.HWND(st.hwnd))) and not bool(u.IsZoomed(W.HWND(st.hwnd)))
                return bool(getattr(self.p, "simulate_window_keys", False) and getattr(self.p, "caption_state", "") == action)
            try:
                if ctx.step("caption_keys_first", lambda: self.p.press_keys(_win_keys), 3):
                    ctx.sleep(0.06)
                    if _cap_verified():
                        _keys_done = True
                        ctx.runner.diag.step(ctx.task.rec, "caption_mode", "note", 0.0, f"keys_first verified ({'+'.join(_win_keys)})")
            except Cancelled:
                if hasattr(self.p, "release_modifiers"):
                    self.p.release_modifiers()
                raise
            except Exception:
                if hasattr(self.p, "release_modifiers"):
                    self.p.release_modifiers()
        if not _keys_done:
            ok=ctx.step("title_bar_"+action,lambda:self.p.caption_action(st,action),7)
            if not ok:raise _Fail("The window state could not be verified. Check for a dialog or unsaved document.")
        self._invalidate()
        return Result(DONE,"Window "+{"minimize":"minimized","maximize":"maximized","restore":"restored","close":"closed"}[action]+".")

    def do_close_settings(self,ctx,it,raw):
        from .targeting import settings_window
        st=self._screen(ctx,False,True)
        if not settings_window(st.app,st.window_title):
            return Result(QUESTION,"Please bring Windows Settings forward. Should I close it then?")
        if not ctx.step("close_settings",lambda:self.p.caption_action(st,"close"),7):
            raise _Fail("Settings did not close. Check for an open dialog.")
        return Result(DONE,"Windows Settings closed.")

    def do_close_surface(self,ctx,it,raw):
        from .targeting import appname
        st=self._live(ctx)
        from .screen import surface_label
        name=it.args.get("name","")
        label=surface_label(st)
        if name and name not in appname(st.app+" "+label+" "+st.window_title):
            return Result(QUESTION,f"{label} is active. Please bring the intended window forward. Which window should I close?")
        if getattr(st,"browser","") and name and name!=st.browser:
            return self.do_close_site(ctx,lang.Intent("close_site",{"site":name}),raw)
        ok=ctx.step("close_live_window",lambda:self.p.caption_action(st,"close"),7)
        return Result(DONE if ok else FAILED, f"Closed {label}." if ok else "The window is still open. Check for a save prompt.")

    def do_select_chat(self,ctx,it,raw):
        return self.do_draft_message(ctx,it,raw)

    def _hear(self, ctx: Ctx) -> str:
        ctx.runner.set_status("Listening")
        from .llm import Transcriber
        if isinstance(self.stt,Transcriber):
            from .live_voice import Turn,review,revised
            preview_text=[]
            def partial(text):
                if ctx.task.cancel.is_set() or ctx.task.finished:return
                if not _privacy_sensitive_text(text):
                    preview_text[:]=[text]
                    ctx.runner.on_event("partial",{"text":text if duo else revised(text),"id":ctx.task.id})
            duo=ctx.task.data.get('captions')
            model=self.prefs.get("voice_model") or "gemini-live-1"
            if duo and (model=='Local voice only' or not self.stt.keys.get("gemini")):
                raise _Fail("Conversation captions need a Gemini key and a cloud voice mode.")
            preview=duo or (model=='Gemini direct' and self.prefs.get('stream_preview'))
            turn=Turn(self.stt.keys,{'voice_model':'gemini-live-1'} if preview else self.prefs,ctx.task.cancel,partial)
            turn.pending_choice=bool(self.s.person_pending or getattr(self.s,'numbers',None) or self.s.pending)
            self.recorder.captions=bool(duo)
            if duo:
                self.s.pending=self.s.person_pending=None
                turn.duo=True
            from .partial_local import Preview
            def local_text(value):
                if preview_text and turn.started:return
                if not ctx.task.cancel.is_set() and not ctx.task.finished and not talk_sensitive(value):
                    ctx.runner.on_event('partial',{'text':value if duo else revised(value),'id':ctx.task.id})
            from .talk import sensitive as talk_sensitive
            local_preview=Preview(local_text,ctx.task.cancel)
            turn.start()
            try:
                announced=False
                def feed(chunk):
                    nonlocal announced
                    if not announced and not ctx.task.cancel.is_set() and not ctx.task.finished:
                        announced=True
                        ctx.runner.on_event("fallback",{"text":"Speak now"})
                    turn.feed(chunk)
                    if not preview_text or not turn.started:
                        local_preview.add(chunk)
                def _emit_meter(bands):
                    if not ctx.task.cancel.is_set() and not ctx.task.finished:
                        ctx.runner.on_event("audio_levels", {"bands": bands, "id": ctx.task.id})
                def _rec_call():
                    try:
                        return self.recorder.record(ctx.task.cancel,max_seconds=55 if duo else 35,silence_s=3.5 if duo else 0.75,on_pcm=feed,on_meter=_emit_meter)
                    except TypeError:
                        return self.recorder.record(ctx.task.cancel,max_seconds=55 if duo else 35,silence_s=3.5 if duo else 0.75,on_pcm=feed)
                wav=ctx.step("listen",_rec_call,59 if duo else 39)
                ctx.check()
                local_preview.closed.set()
                ctx.runner.set_status("Working")
                if duo:
                    turn.close()
                    turn.provider='gemini-3.1-flash-lite'
                    try:
                        transcript=ctx.step('voice_recognition',lambda:self.stt.conversation(wav),12)
                    except LLMError:
                        if not preview_text:raise
                        turn.provider=turn.model
                        transcript="Partial only • Final transcription failed.\n"+preview_text[0]
                    ctx.runner.diag.note(ctx.task.rec,voice_decision='captions only')
                    return transcript
                heard=ctx.step("voice_recognition",lambda:turn.finish(wav),18 if turn.model!="Local voice only" else 26)
                if 'Live timeout' in turn.errors and turn.provider.endswith(' (stream)'):
                    ctx.task.data['voice_hold'] = 'The transcript was incomplete. Could you repeat the command?'
                    ctx.runner.diag.note(ctx.task.rec, voice_decision='repeat', heard='[partial]')
                    return heard
                if getattr(turn,'tool_name',''):
                    self._live_tool=(turn.tool_name,dict(turn.tool_args or {}))
            except VoiceError as exc:raise _Fail(str(exc))
            except LLMError as exc:
                if any(k in str(exc) for k in ("11001", "getaddrinfo")):
                    raise _Fail("Internet/DNS error - check Wi-Fi and try again (or install local Whisper).")
                raise _Fail("Voice unavailable. Check quota or install local Whisper. You can still type.")
            finally:
                local_preview.closed.set()
                turn.close()
                ctx.runner.diag.note(ctx.task.rec,voice_model=turn.requested,voice_provider=turn.provider or 'none',
                                     voice_fallbacks=list(turn.errors),audio_stats=dict(getattr(self.recorder,'stats',{})),
                                     speech_language=turn.language or 'unreported')
            ctx.check()
            from .access import number as _anum_chk
            _ans_choice=bool((self.s.person_pending or getattr(self.s,'numbers',None)) and heard and (_anum_chk(heard) is not None or heard.casefold().strip(' .!?') in ('yes','no','avunu','అవును','vaddu','వద్దు','sare','సరే','ok','okay')))
            flag='ok' if _ans_choice or (getattr(turn,'tool_name','') and turn.tool_name!='cancel_action' and review(heard)!='cancel') else review(heard,turn.label)
            from .access import grounded_open,explicit_question
            if flag=='repeat' and not turn.uncertain and not self.prefs.get("voice_preview"):
                target=grounded_open(heard,turn.label)
                if target and not talk_sensitive(heard):
                    # Do not execute ambiguous foreign instructions as actions.
                    ctx.task.data["voice_hold"]=f"Did you mean to open {target}? Please repeat the command."
                    ctx.runner.diag.note(ctx.task.rec,voice_decision='unclear app')
                    return heard
            if getattr(self.recorder,"stats",{}).get("pitch_shift") and flag!="cancel":
                turn.uncertain=True
            if turn.uncertain and flag!='cancel':flag="repeat" 
            private=_privacy_sensitive_text(heard)
            ctx.runner.diag.note(ctx.task.rec,heard="[private]" if private else heard,voice_decision=flag)
            if not private and flag!='cancel' and revised(heard)!=heard and not self.prefs.get('voice_preview'):
                _rev = revised(heard)
                if not _rev:
                    ctx.task.data["voice_hold"]="Cleared. Say your next command."
                else:
                    ctx.task.data["voice_hold"]="Review the corrected transcript. Press Enter to run it."
                    ctx.runner.on_event('edit_review',{'text':_rev,'id':ctx.task.id})
            elif self.prefs.get('voice_preview'):
                ctx.task.data["voice_hold"]="Preview only. I heard “"+heard+"”. Was that correct?"
                if _privacy_sensitive_text(heard):
                    ctx.task.data["voice_hold"]="Private input hidden. Try another phrase?"
            elif flag=="cancel":
                ctx.task.data["voice_hold"]="Nothing was run. What would you like to do instead?"
            elif turn.uncertain or flag=="repeat":
                ctx.task.data["voice_hold"]=("I heard “"+heard[:90]+"”. Could you repeat the command?" if turn.uncertain and not private and flag!="cancel" else "I am unsure what you meant. Could you repeat the command?")
            if turn.errors and not ctx.task.data.get('voice_hold'):
                ctx.runner.on_event("fallback",{"text":"Voice via "+turn.provider})
            if not private and not ctx.task.data.get('voice_hold') and not ctx.task.cancel.is_set():
                ctx.runner.on_event('transcript',{'text':heard,'id':ctx.task.id})
                if getattr(self,'edit_grace',False) and bool(self.prefs.get('edit_grace_enabled', False)):
                    ctx.sleep(1.25)
                    ctx.task.data['committed']=True
                    ctx.runner.on_event('commit',{'id':ctx.task.id})
                    ctx.check()
            return heard
        try:
            wav = ctx.step("listen", lambda: self.recorder.record(ctx.task.cancel), timeout=20)
        except VoiceError as exc:
            raise _Fail(str(exc))
        ctx.runner.set_status("Working")
        try:
            heard = ctx.step("transcribe", lambda: self.stt.transcribe(wav), timeout=22)
        except LLMError as exc:
            ctx.runner.diag.step(ctx.task.rec,"provider","error",0,str(exc)[:400])
            raise _Fail("Voice service is unavailable right now. Please try again, or type the command.")
        for issue in getattr(self.stt,"last_errors",[])[:6]:ctx.runner.diag.step(ctx.task.rec,"provider","fallback",0,str(issue)[:260])
        if getattr(self.stt,"uncertain",False):
            raise _Fail("The recording was unclear. Please repeat the command.")
        ctx.runner.on_event("heard", {"text": heard})
        return heard

    def _dispatch(self, ctx: Ctx, it: lang.Intent, raw: str) -> Result:
        s, k, a = self.s, it.kind, it.args
        # context-lock questions: app vs desktop settings / switch surface
        if s.pending and s.pending.get("what") in ("settings_choice",
                                                   "switch_surface"):
            words = set(lang.tokens(raw))
            plain = {w for w in words if not w.startswith("_")}
            pend = s.pending
            if pend["what"] == "settings_choice":
                if plain & {"app", "application", "ide", "dani", "daani"} or k == "yes":
                    s.pending, s.settings_choice = None, "app"
                    return self._app_settings(ctx, pend.get("app_label", "app"))
                if plain & {"desktop", "windows", "laptop", "system"} or k == "no":
                    s.pending, s.settings_choice = None, "desktop"
                    return self.do_open_app(
                        ctx, lang.Intent("open_app", {"app": "settings",
                                                      "force_desktop": True}), raw)
                return Result(QUESTION, "App settings or Windows settings? "
                                        "Reply 'app' or 'desktop'.")
            if k == "yes":
                s.pending = None
                if pend.get("choice_key"):
                    s.switch_choices[pend["choice_key"]] = True
                return self._dispatch(ctx, pend["intent"], raw)
            if k in ("no", "cancel"):
                s.pending = None
                if pend.get("choice_key"):
                    s.switch_choices[pend["choice_key"]] = False
                return Result(DONE, "Okay, staying in the current app. "
                                    "Nothing was switched.")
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
        if k == "close" and not a.get("app"):
            return self.do_caption(ctx, lang.Intent("caption", {"action": "close"}), raw)
        if k == "open_any" and getattr(self, "_was_voice", False):
            target = (a.get("target") or "").strip().lower()
            tk = target.replace(" ", "")
            if tk in lang.APP_WORDS:
                return self.do_open_app(ctx, lang.Intent("open_app", {"app": lang.APP_WORDS[tk]}), raw)
            if tk in lang.SITE_WORDS and not a.get("desktop"):
                return self.do_open_site(ctx, lang.Intent("open_site", {"site": lang.SITE_WORDS[tk]}), raw)
            known = tk in SITES or target in APPS
            installed = None
            if not known and hasattr(self.p, "installed_app"):
                try:
                    installed = ctx.step("installed_check",
                                         lambda: self.p.installed_app(target), 4)
                except Exception:
                    installed = None
            if not known and not installed:
                s.pending = None
                return Result(QUESTION,"Which installed app or website did you mean?")
        if k == "cancel":
            s.pending = None
            return Result(DONE, "Okay, cancelled. Nothing was run.")
        if it.negated:
            return Result(DONE, f"Understood - I will not {lang.describe(it)}. Nothing was run.")
        try:
            handler = getattr(self, f"do_{k}", None)
            if handler is None:
                return self.do_chat(ctx, it, raw)
            _step_map = {
                'open_app': f"Opening {APPS.get(a.get('app',''), ('','','app'))[2]}…",
                'open_site': f"Opening {SITES.get(a.get('site',''), {}).get('name', a.get('site','site'))}…",
                'open_chat': f"Searching {a.get('name','contact')}…",
                'draft_message': "Drafting message…",
                'search': f"Searching '{str(a.get('query',''))[:28]}'…",
                'in_app_search': f"Searching '{str(a.get('query',''))[:28]}' in app…",
                'play': f"Finding '{str(a.get('query',''))[:28]}' on YouTube…",
                'universal': f"Running {str(a.get('action','action')).replace('editor_','').replace('_',' ')}…",
                'volume': "Adjusting volume…",
                'scroll': f"Scrolling {a.get('direction','down')}…",
                'close': "Closing window…",
                'close_site': "Closing tab…",
                'caption': f"Window: {a.get('action','')}…",
                'click': "Locating on screen…",
                'type_text': f"Typing {len(a.get('text',''))} chars…",
                'plan': "Planning steps…",
                'ask': "Thinking…",
                'close_all': "Closing all windows…",
                'voice_call': f"Preparing voice call…",
                'video_call': f"Preparing video call…",
                'upload_file': f"Opening {a.get('media','file')} upload…",
                'ai_prompt': "Sending prompt to AI…",
                'pointer_click': "Moving pointer & clicking…",
                'window_focus': "Focusing window…",
                'choose_number': "Selecting numbered option…",
            }
            if k in _step_map:
                ctx.runner.on_event('agent_step', {'text': _step_map[k], 'id': ctx.task.id})
            result=handler(ctx,it,raw)
            if result.outcome==DONE and k=="open_app" and (a.get("app")!="settings" or "inside" not in result.message) and hasattr(self.p,"verify_app") and a.get("app") in APPS:
                key=a["app"]
                expected=self._chosen_profile(ctx) if key=="chrome" else None
                ok,_=ctx.wait_until("foreground",lambda:self.p.verify_app(key,expected),1.6 if key=="chrome" else 3,interval=.25)
                if not ok:
                    if key=="chrome":
                        st_chk = ctx.step("inspect_chrome",lambda:self.p.screen_state(False),3)
                        if st_chk.app=="chrome.exe" and "who's using" not in (st_chk.window_title or "").lower():
                            if self._was_voice or ctx.task.source=="v253_live":
                                return Result(DONE,"Chrome is open in front (profile icon could not be verified via accessibility).")
                            return Result(FAILED,"Chrome is visible, but I could not verify the selected profile. Check the profile menu and SkyDost Settings.")
                    return Result(FAILED,"The requested app did not reach the foreground in time.")
            return result
        except (_Fail, PlatformError) as exc:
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
        return Result(FAILED, "Nothing to confirm.")

    # ============================================================ navigation
    def _navigate(self, ctx: Ctx, url: str, hints: list[str],
                  require_signed: str | None = None, force: bool = False) -> str:
        """Put `url` in front of the user in the EXACT Chrome profile and
        VERIFY it loaded (and, for LinkedIn, that it is signed in).
        Returns 'same-tab' | 'new-tab' | 'new-window'.  Raises _Fail."""
        from .screen import linkedin_state
        p = self.p
        if hasattr(p,"pointer"):
            current=self._screen(ctx,False,True)
            if current.browser and current.browser!="chrome":
                return self._navigate_live_browser(ctx,current.browser,url,hints)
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

        def wait_loaded(timeout=6.0):
            return ctx.wait_until("page_loaded", p.chrome_title, timeout,
                                  interval=0.12, accept=title_ok)

        def verify_signed(how: str) -> str:
            if hasattr(p,"pointer"):
                from urllib.parse import urlsplit,parse_qs
                state=self._screen(ctx,True,True)
                actual=urlsplit(state.tab_url if "://" in state.tab_url else "https://"+state.tab_url)
                dest=urlsplit(url)
                host=(dest.hostname or "").removeprefix("www.")
                seen=(actual.hostname or "").removeprefix("www.")
                if state.app!="chrome.exe" or not host or not (seen==host or seen.endswith("."+host)):
                    raise _Fail("The requested website could not be verified in the foreground tab.")
                for key,values in parse_qs(dest.query).items():
                    if key in ("q","v","search_query","keywords") and parse_qs(actual.query).get(key)!=values:
                        raise _Fail("The current tab does not show the requested search or video.")
            if require_signed != "linkedin":
                return how
            st = self._screen(ctx, elements=True, force=True)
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
                st = self._screen(ctx, elements=True, force=True)
                if linkedin_state(st) == "signed_in":
                    return "new-window"
            raise _Fail("LinkedIn opened on the sign-in page, so the Chrome profile "
                        "in front is not signed in. I tried your exact Chrome profile"
                        + (f" ({prof.name})" if prof and prof.name else "")
                        + ". Please sign in to LinkedIn once in that profile, then ask again.")

        # already on the requested page/section: verify, never reload
        try:
            cur = self._snap[1] if (self._snap and time.monotonic() - self._snap[0] < 2.0) else self._screen(ctx, elements=False)
            cur_url = (cur.tab_url or "").lower()
            want = url.lower()
            if not force and cur_url and (cur_url.rstrip("/") == want.rstrip("/")
                            or ("/messaging" in want and "/messaging" in cur_url)):
                if require_signed != "linkedin":
                    return "same-tab"
                from .screen import linkedin_state as _ls
                if _ls(self._screen(ctx, elements=True, force=True)) == "signed_in":
                    return "same-tab"
        except Exception:
            pass
        running = ctx.step("chrome_running", p.chrome_running, 3)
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
            if hasattr(p,"pointer"):raise _Fail("I could not verify navigation in the selected tab. No new tab was opened.")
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
        key = str(it.args.get("app") or "").strip().lower()
        if key not in APPS:
            if key in SITES:
                return self.do_open_site(ctx, lang.Intent("open_site", {"site": key}), raw)
            return self.do_open_any(ctx, lang.Intent("open_any", {"target": key}), raw)
        from .privacy import is_blocked_app
        if is_blocked_app(key, self.prefs):
            return Result(QUESTION, f"{key.title()} is protected as manual-only for your privacy. Please open it yourself.")
        if key=='notepad' and re.search(r'(?i)\bnew\b|కొత్త|kotha|kotta',raw or '') and hasattr(self.p,'fresh_note'):
            base=self.do_open_app(ctx,it,'open notepad')
            if base.outcome!=DONE:return base
            if ctx.step('new_blank_note',self.p.fresh_note,5):
                return Result(DONE,'A new blank Notepad document is active.')
            return Result(FAILED,'I could not verify a new blank Notepad document.')
        if key == "settings" and not it.args.get("force_desktop"):
            from .screen import (find_element, is_desktop_surface,
                                 page_elements, surface_label)
            try:
                st = self._live(ctx)
            except Exception:
                st = None
            if st is not None and (is_desktop_surface(st) or getattr(st,"browser","")) \
                    and surface_label(st) != "Settings app":
                if not it.args.get("force_desktop"):
                    el = find_element(page_elements(st.elements), "settings")
                    if el is not None:
                        return self._app_settings(ctx, surface_label(st))
                    self.s.pending = {"what": "settings_choice",
                                      "app_label": surface_label(st)}
                    return Result(QUESTION,
                                  f"{surface_label(st)} is active. App "
                                  "settings or Windows settings? "
                                  "Reply 'app' or 'desktop'.")
        if key=="settings":
            from .targeting import settings_window
            def active():
                st=self.p.screen_state(False)
                return settings_window(st.app,st.window_title)
            if not ctx.step("open_settings",self.p.open_settings,4):
                raise _Fail("Windows did not accept the Settings request.")
            ok,_=ctx.wait_until("settings_foreground",active,5,interval=.2)
            if not ok:raise _Fail("Windows Settings did not reach the foreground.")
            self.s.last_app="settings"
            return Result(DONE,"Windows Settings is open.")
        exe_names, image, nice = APPS[key]
        if key=='explorer' and hasattr(self.p,'folder_in_front'):
            def verified():
                handle=self.p.folder_in_front()
                if not handle:return False
                ctx.sleep(.12)
                return handle==self.p.folder_in_front()
            if not ctx.step('folder_foreground',verified,2):
                try:ctx.step('focus_folder',lambda:self.p.focus_app(image),3)
                except PlatformError:pass
                if not ctx.step('verify_folder_focus',verified,2):
                    ctx.step('launch_folder',self.p.start_folder,3)
                    ok,_=ctx.wait_until('verify_folder_window',verified,5,interval=.18)
                    if not ok:return Result(FAILED,'A File Explorer folder window did not reach the foreground.')
            self.s.last_app=key
            self._invalidate()
            return Result(DONE,'File Explorer is open.')
        if key in ("brave", "edge", "firefox"):
            if ctx.step("browser_running", lambda: self.p.browser_running(key), 4):
                try:focused=ctx.step("focus_browser",lambda:self.p.focus_browser(key),4)
                except PlatformError:focused=False
                if focused:
                    self.s.live_browser = key; self.s.last_app = key
                    self._invalidate()
                    return Result(DONE, f"{nice} is already open. I brought it to the front.")
            profs = []
            try:
                profs = ctx.step("browser_profiles",
                                 lambda: self.p.browser_profiles(key), 3)
            except Exception:
                pass
            from .screen import choose_profile
            prof = choose_profile(profs, "")
            ok = ctx.step("launch_browser",
                          lambda: self.p.launch_browser(
                              key, prof.directory if prof else "", ""), 8)
            if not ok:
                return Result(FAILED, f"{nice} is not installed in a standard location.")
            if hasattr(self.p,"verify_app"):
                def foreground():
                    if self.p.verify_app(key,None):return True
                    return self.p.focus_browser(key) and self.p.verify_app(key,None)
                ok,_=ctx.wait_until("browser_window",foreground,5,interval=.2)
                if not ok:return Result(FAILED,"I could not confirm the browser window in front.")
            self.s.live_browser = key; self.s.last_app = key
            self._invalidate()
            return Result(DONE, f"{nice} is open"
                                + (f" in your {prof.name} profile." if prof and prof.name else "."))
        if key == "chrome":
            self.s.last_app = "chrome"; self.s.live_browser = "chrome"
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
            if running and prof and hasattr(self.p,"verify_app"):
                if not ctx.step("check_active_profile",lambda:self.p.verify_app("chrome",prof),2):
                    ctx.step("launch_named_profile",lambda:self.p.launch_chrome(prof.directory,""),5)
                    ctx.sleep(.25)
                    try: ctx.step("focus_chrome",self.p.focus_chrome,3)
                    except Exception: pass
                    self._recover_picker(ctx,prof)
                return Result(DONE,"Chrome is open in the selected profile.")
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
                focused=ctx.step("focus_app", lambda: self.p.focus_app(image), 5)
                if focused and (not hasattr(self.p,'verify_app') or ctx.step('verify_existing_window',lambda:self.p.verify_app(key,None),3)):
                    return Result(DONE, f"{nice} is open. I brought it to the front.")
                if not focused and not hasattr(self.p,'verify_app'):
                    return Result(FAILED,f"I could not bring {nice} to the front.")
        path = ctx.step("find_app", lambda: self.p.find_app(key), 8)
        if not path:
            if hasattr(self.p,"launch_installed"):
                match=ctx.step("installed_fallback",lambda:self.p.installed_app(nice),4)
                if match and ctx.step("launch_installed",lambda:self.p.launch_installed(match[1]),6):
                    ok,_=ctx.wait_until("installed_foreground",lambda:self.p.verify_installed(match[0]),5)
                    if ok:return Result(DONE,f"{nice} is open.")
                    return Result(FAILED,f"I launched {nice} but could not verify its window.")
            return Result(FAILED, f"I could not find {nice} on this computer.")
        ctx.step("launch_app", lambda: self.p.launch(path), 8)
        if hasattr(self.p,'verify_app'):
            ok,_=ctx.wait_until('app_window',lambda:self.p.verify_app(key,None),5,interval=.2)
            if not ok:return Result(FAILED,f"I could not verify {nice} in the foreground.")
        else:
            ok, _ = ctx.wait_until("app_running", lambda: self.p.process_running(image), 10)
        if not ok:
            return Result(FAILED, f"I started {nice} but it did not appear within 10s.")
        return Result(DONE, f"{nice} is open.")

    def do_open_site(self, ctx: Ctx, it, raw) -> Result:
        site_key = it.args["site"]
        from .privacy import is_blocked_app
        if is_blocked_app(site_key, self.prefs):
            return Result(QUESTION, f"{site_key.title()} is protected as manual-only for your privacy. Please open it yourself.")
        st_head = None
        try:
            from .screen import is_desktop_surface, live_site, surface_label
            st_head = self._screen(ctx, elements=False, force=True)
            if is_desktop_surface(st_head) and live_site(st_head) == site_key:
                return Result(DONE, f"{surface_label(st_head)} is already open. "
                                    "Staying in the desktop app.")
        except Exception:
            pass
        if hasattr(self.p,"installed_app") and not re.search(r"(?i)\b(?:website|site|tab|browser|chrome|brave|edge|firefox|search|web)\b",raw):
            try:
                found = ctx.step("installed_check",
                                 lambda: self.p.installed_app(
                                     SITES[site_key]["name"].replace(" Web", "")), 4)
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
                    if hasattr(self.p,"verify_installed"):
                        ok,_=ctx.wait_until("installed_foreground",lambda:self.p.verify_installed(label),4,interval=.18)
                        if not ok:raise _Fail("The installed app was launched but its window could not be verified.")
                    return Result(DONE, f"{label} app is open (desktop app).")
        kind = self._live_browser_kind(ctx, st_head)
        if not kind and self.s.live_browser and re.search(r"\b(?:brave|edge|firefox)\b", raw, re.I):
            kind = self.s.live_browser
        if kind and kind != "chrome":
            site = SITES[site_key]
            how = self._navigate_live_browser(ctx, kind, site["home"], site["hints"])
            self.s.last_site = site_key; self.s.last_app = kind
            return Result(DONE, f"{site['name']} is open ({how}).")
        ctx.runner.diag.step(ctx.task.rec, "route", "note", 0.0,
                             f"app-first: no desktop app, web {site_key}")
        self.s.last_app = "chrome"
        site = SITES[it.args["site"]]
        how = self._navigate(ctx, site["home"], site["hints"],
                             require_signed=it.args["site"] if it.args["site"] == "linkedin" else None)
        self.s.last_site = it.args["site"]
        return Result(DONE, f"{site['name']} is open ({_how(how)}).")

    def _app_settings(self, ctx, app_label="app") -> Result:
        from .screen import find_element, page_elements, surface_label
        st = self._live(ctx)
        el = find_element(page_elements(st.elements), "settings")
        if el is None:
            return Result(FAILED, f"I could not see Settings inside "
                                  f"{surface_label(st)}.")
        self._click_el(ctx, el, 4)
        ctx.sleep(0.4)
        current=self._live(ctx)
        if current.text_blob()==st.text_blob() or current.app!=st.app:
            return Result(FAILED,"I could not verify that app settings opened.")
        return Result(DONE, f"{app_label} Settings is open inside "
                            f"{surface_label(st)}.")

    def do_section(self, ctx: Ctx, it, raw) -> Result:
        from .screen import (find_element, is_desktop_surface, live_site,
                             page_elements, surface_label)
        section = SECTION_ALIASES.get(it.args["section"], it.args["section"])
        # CONTEXT LOCK: follow-up acts inside the LIVE surface. LinkedIn
        # desktop live + "messages open chey" -> Messaging inside desktop
        # app, never Chrome. Only a named different site switches.
        st = self._live(ctx)
        live = live_site(st)
        named = it.args.get("site")
        if is_desktop_surface(st) and (not named or named == live) and not it.args.get("force_web"):
            target = {"messages": "Messaging", "inbox": "Messaging"}.get(
                section, section.title())
            el = find_element(page_elements(st.elements), target)
            if target=='Messaging':
                from .person_flow import inbox_control,inbox_visible
                el=inbox_control(st)
                if el:
                    self._click_el(ctx,el,5)
                    for dt in (.12,.28,.55,.85):
                        ctx.sleep(dt)
                        after=self._live(ctx)
                        if st.app!=after.app or getattr(st,'hwnd',0)!=getattr(after,'hwnd',0):
                            return Result(FAILED,"The window changed during navigation.")
                        if inbox_visible(after):
                            return Result(DONE,f"Messaging is open inside {surface_label(after)}.")
                    return Result(FAILED,"Messaging was clicked but I could not verify the inbox.")
            if el is not None:
                self._click_el(ctx, el, 4)
                ctx.sleep(0.4)
                self._invalidate()
                st2 = self._screen(ctx, elements=True, force=True)
                ok = target.lower() in st2.text_blob().lower() or \
                    bool(self._numbered(st2.elements, "chat", st2.tab_url))
                ok=ok and st.app==st2.app and getattr(st,"hwnd",0)==getattr(st2,"hwnd",0) and (st.text_blob()!=st2.text_blob() or bool(self._numbered(st2.elements,"chat",st2.tab_url)))
                return Result(DONE if ok else FAILED,
                              f"{target} is open inside {surface_label(st)}."
                              if ok else
                              f"I clicked {target} in {surface_label(st)} "
                              "but could not verify it opened.")
            self.s.pending = {"what": "switch_surface",
                              "intent": lang.Intent("section", {
                                  "site": named or live or "linkedin",
                                  "section": section, "ctx": False,
                                  "force_web": True})}
            return Result(QUESTION,
                          f"I cannot find {target} in {surface_label(st)}. "
                          "Shall I open Chrome? Say yes to switch, no to stay.")
        site_key = named or live or self.s.last_site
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
        kind = self._live_browser_kind(ctx)
        if kind and kind != "chrome":
            how = self._navigate_live_browser(ctx, kind, url, hints)
            self.s.last_site = site_key
            return Result(DONE, f"{site['name']} {section} is open ({how}).")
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
        if it.args.get("delta")==1 and hasattr(self.p,"video_playing"):
            from urllib.parse import urlsplit,parse_qs
            def video(st):
                u=urlsplit(st.tab_url)
                if u.hostname in ("youtube.com","www.youtube.com","music.youtube.com","m.youtube.com"):
                    return parse_qs(u.query).get("v",[""])[0]
                return ""
            start=self._live(ctx)
            old=video(start)
            if not old:return Result(QUESTION,"Which playing YouTube tab should I use?")
            def locked(st):
                return self._surface(st)[:2]==self._surface(start)[:2] and self._surface(st)[3:]==self._surface(start)[3:]
            buttons=[e for e in start.elements if e.role.lower() in ("button","link","hyperlink") and re.match(r"(?i)^next(?: video| song| track)?(?:$|\s*\(shift\+n\))",e.name.strip())]
            if len(buttons)==1:
                self._click_el(ctx,buttons[0])
            else:
                def advance():
                    now=self.p.screen_state(True)
                    if not locked(now) or video(now)!=old or any(e.meta.get("focused") and e.role in ("Edit","ComboBox") for e in now.elements):return False
                    return self.p.press_keys(["shift","n"])
                if not ctx.step("youtube_next",advance,4):return Result(QUESTION,"Please focus the YouTube player. Try again?")
            def changed():
                now=self.p.screen_state(True)
                if not locked(now):return "changed"
                v=video(now)
                if v and v!=old and self.p.video_playing(v):return v
            ok,value=ctx.wait_until("verify_next_video",changed,6,interval=.25)
            self._invalidate()
            if not ok or value=="changed":return Result(FAILED,"I could not verify the next video in the same tab. No search was run.")
            return Result(DONE,"The next video is playing in this tab.")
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
        how = self._navigate(ctx, youtube.watch_url(v.id), [title_hint or "- youtube", "- youtube"], force=True)
        self.s.index, self.s.last_site = i, "youtube"
        label = f"result {i + 1}: {v.title}" if i else f"{v.title}"
        if hasattr(self.p,"video_playing"):
            ok,_=ctx.wait_until("verify_video",lambda:self.p.video_playing(v.id),6,interval=.3)
            if not ok:return Result(FAILED,"The requested video could not be verified as playing. Check autoplay or ads.")
            return Result(DONE,f"Playing {label} on YouTube.")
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
            if hasattr(self.p,"set_mute"):
                if not ctx.step("verify_mute",lambda:self.p.set_mute(op=="mute"),4):
                    return Result(FAILED,"Windows could not verify the mute setting.")
                return Result(DONE,"Volume muted." if op=="mute" else "Sound restored.")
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
            if op=="set" and abs(after-amt)>2:return Result(FAILED,f"Volume is {after}%, outside the requested setting.")
            return Result(DONE, f"Volume is now {after}% (was {before}%).")
        word = {"up": "increased", "down": "decreased", "set": f"set to about {amt}%"}[op]
        return Result(FAILED,"Windows did not report a verifiable volume change.")

    def do_terminal(self,ctx,it,raw):
        st=self._live(ctx)
        if st.app.lower()!='code.exe':return Result(QUESTION,"Which window should I use for the terminal?")
        def visible(s):
            return any('terminal' in e.name.lower() and
                       (e.role in ('Edit','Document','TextBox') or e.meta.get('selected') or
                        'kill terminal' in e.name.lower() or 'terminal input' in e.name.lower()) for e in s.elements)
        if visible(st):return Result(DONE,"The integrated terminal is visible.")
        def toggle():
            if hasattr(self.p,"pointer"):self.p.activate(st.hwnd)
            return self.p.press_keys(['ctrl','backtick'])
        if not ctx.step("terminal_shortcut",toggle,3):raise _Fail("The integrated terminal shortcut failed.")
        for wait in (.35,.6,1):
            ctx.sleep(wait)
            after=self._live(ctx)
            if self._surface(st)[:2]!=self._surface(after)[:2]:raise _Fail("The VS Code window changed.")
            if visible(after):return Result(DONE,"The integrated terminal is visible in VS Code.")
        raise _Fail("The terminal shortcut was issued once, but the terminal was not visible to accessibility.")

    def do_in_app_search(self, ctx, it, raw) -> Result:
        query = (it.args.get("query") or "").strip()
        if not query:
            return Result(QUESTION, "What should I search for in this app?")
        st = self._live(ctx)
        from .screen import live_site, is_search_box
        from .targeting import protected_tab
        if not (live_site(st) or protected_tab(st)):
            return Result(QUESTION, "The current app is not a messaging/search surface. Which app should I use?")
        from .person_flow import searchbox
        fields=[e for e in st.elements if searchbox(e)]
        # Prefer app-specific search controls; avoid browser address bar and editor Find.
        fields = [e for e in fields if not any(x in e.label().casefold() for x in ("address", "find in page", "ctrl+f"))]
        if len(fields) != 1:
            return Result(QUESTION, "I see multiple or no in-app search boxes. Which one should I use? Please name the search field.")
        field = fields[0]
        self._click_el(ctx,field,5)
        fresh=self._live(ctx)
        fieldset=[e for e in fresh.elements if searchbox(e)]
        if self._surface(fresh)!=self._surface(st) or len(fieldset)!=1 or fieldset[0].value!=field.value or fieldset[0].meta.get('unreadable'):
            raise _Fail("The search box changed during focus. Nothing typed.")
        field=fieldset[0]
        writer=self.p.replace_person_query if field.value else self.p.dom_type
        if not ctx.step("in_app_search_type", lambda: writer(field, query), 5):
            raise _Fail("The in-app search query could not be typed safely.")
        norm_q = lambda s: ' '.join(str(s or '').replace('\u00a0',' ').casefold().split())
        typed = False
        after = st
        for wait_s in (.15, .25, .40):
            ctx.sleep(wait_s)
            after = self._live(ctx)
            if self._surface(after) != self._surface(st):
                raise _Fail("The active app or tab changed during search. No other app was used.")
            typed = any(searchbox(e) and norm_q(e.value) == norm_q(query) for e in after.elements)
            if typed:
                break
        if typed and live_site(st)=="youtube":
            from urllib.parse import urlsplit,parse_qs
            from .person_flow import surface
            if not ctx.step("submit_search",lambda:self.p.submit_search(field,query),3):
                raise _Fail("The YouTube search field lost focus. Nothing submitted.")
            for delay in (.25,.45,.8,1.1):
                ctx.sleep(delay)
                now=self._live(ctx)
                if surface(now)!=surface(st):break
                u=urlsplit(now.tab_url)
                if u.path=="/results" and parse_qs(u.query).get("search_query")==[query]:
                    return Result(DONE,"YouTube results for "+query+".")
            raise _Fail("I could not verify the YouTube results in this tab.")
        if not typed:
            raise _Fail("The query was entered but could not be verified in the app search field.")
        return Result(DONE, f"Searching for '{query}' inside the current app. Check the results to choose the exact chat/person.")

    def do_search(self, ctx: Ctx, it, raw) -> Result:
        q = it.args.get("query", "")
        if not q:
            return Result(QUESTION, "What should I search for?")
        from urllib.parse import quote_plus
        from .targeting import protected_tab
        st=self._live(ctx)
        if protected_tab(st):
            from .universal import browser_kind
            st.browser=st.browser or browser_kind(st.app)
            if not st.browser:return Result(QUESTION,"Which browser should I use for a separate search?")
            if not ctx.step("new_search_tab",lambda:self.p.press_keys(["ctrl","t"]),3):
                raise _Fail("Could not open a separate search tab.")
            ctx.sleep(.35)
            current=self._live(ctx)
            if (current.browser or browser_kind(current.app))!=st.browser or protected_tab(current) or self._surface(current)==self._surface(st):
                raise _Fail("A separate browser tab could not be verified. The chat was left untouched.")
        if it.args.get("maps"):
            url="https://www.google.com/maps/search/"+quote_plus(q)
            kind=self._live_browser_kind(ctx)
            if kind and kind!="chrome":self._navigate_live_browser(ctx,kind,url,["google maps"])
            else:self._navigate(ctx,url,["google maps"])
            after=self._live(ctx)
            from urllib.parse import unquote_plus,urlsplit
            u=urlsplit(after.tab_url)
            if u.hostname not in ("www.google.com","maps.google.com") or not u.path.startswith("/maps/") or q not in unquote_plus(after.tab_url+" "+after.window_title).lower():
                raise _Fail("I could not verify the nearby restaurant search in Maps.")
            return Result(DONE,"Google Maps is showing the nearby restaurants search.")
        url = "https://www.google.com/search?q=" + quote_plus(q)
        kind = self._live_browser_kind(ctx)
        if kind and kind != "chrome":
            how = self._navigate_live_browser(ctx, kind, url, ["google search", q])
            self.s.last_site = "google"; self.s.last_app = kind
            return Result(DONE, f"Showing Google results for '{q}' ({how}).")
        self.s.last_app = "chrome"
        how = self._navigate(ctx, url, ["google search", q])
        self.s.last_site = "google"
        return Result(DONE, f"Showing Google results for '{q}' ({_how(how)}).")

    def do_close(self, ctx: Ctx, it, raw) -> Result:
        app = it.args.get("app")
        if app not in APPS:
            return Result(QUESTION,"Please bring the intended app forward. Which window should I close?")
        image, nice = APPS[app][1], APPS[app][2]
        st = self._screen(ctx, False, True)
        if st.app.lower() != image.lower():
            # Bring running app to foreground automatically so chained commands
            # like 'chrome close chesi brave lo whatsapp open chey' finish cleanly!
            running = ctx.step("check_app_running", lambda: self.p.chrome_running() if app == "chrome" else self.p.process_running(image), 3)
            if not running:
                return Result(DONE, f"{nice} was already closed.")
            focused = False
            try:
                focused = ctx.step("focus_to_close", lambda: self.p.focus_chrome() if app == "chrome" else self.p.focus_app(image), 4)
            except Exception:
                focused = False
            if not focused:
                return Result(QUESTION, f"Please bring {nice} forward so I can close it safely.")
            ctx.sleep(0.15)
            st = self._screen(ctx, False, True)
            if st.app.lower() != image.lower():
                return Result(QUESTION, f"Please bring {nice} forward. Which window should I close?")
        if not ctx.step("title_bar_close", lambda: self.p.caption_action(st, "close"), 7):
            raise _Fail("The window did not close. Check for an unsaved document or dialog.")
        self._invalidate()
        return Result(DONE, nice + " window closed.")

    def do_close_all(self, ctx: Ctx, it, raw) -> Result:
        if it.args.get("tabs_only"):
            k = self._live_browser_kind(ctx)
            if not k:
                return Result(QUESTION, "Bring a browser window forward to close all tabs.")
            ctx.step("close_all_tabs", lambda: self.p.press_keys(["ctrl", "shift", "w"]), 4)
            return Result(DONE, "Requested closing all tabs in " + k.title() + ".")
        if not hasattr(self.p, "close_all_windows"):
            return Result(FAILED, "Close all is unavailable on this platform.")
        closed, remaining = ctx.step("close_all_windows", self.p.close_all_windows, 8)
        self._invalidate()
        if not closed and not remaining:
            return Result(DONE, "No open app windows to close.")
        if remaining:
            return Result(DONE, f"Closed {closed} window(s). Still open (check save prompts): {', '.join(remaining[:4])}.")
        return Result(DONE, f"Closed {closed} open window(s).")

    def do_voice_call(self, ctx: Ctx, it, raw) -> Result:
        from .person_flow import prepare_call
        return prepare_call(self, ctx, "voice_call", it.args.get("name", ""), it.args.get("site"))

    def do_video_call(self, ctx: Ctx, it, raw) -> Result:
        from .person_flow import prepare_call
        return prepare_call(self, ctx, "video_call", it.args.get("name", ""), it.args.get("site"))

    def do_upload_file(self, ctx: Ctx, it, raw) -> Result:
        from .person_flow import upload_to_surface
        return upload_to_surface(self, ctx, it.args.get("media", "file"), it.args.get("filename", ""), it.args.get("folder", ""), it.args.get("site"), it.args.get("name", ""))

    def do_ai_prompt(self, ctx: Ctx, it, raw) -> Result:
        from .person_flow import Flow, Request, gpt
        prompt = (it.args.get("prompt") or "").strip()
        site = it.args.get("site")
        if site and site in SITES:
            st0 = self._screen(ctx, elements=False, force=True)
            if site not in (st0.tab_url or "").lower():
                r = self.do_open_site(ctx, lang.Intent("open_site", {"site": site}), raw + " website")
                if r.outcome != DONE: return r
        if not prompt:
            return Result(DONE, f"{(site or 'AI').title()} is open. What prompt would you like to send?")
        st = self._live(ctx)
        if not gpt(st):
            return Result(QUESTION, "Open ChatGPT, Claude, Gemini, Perplexity, DeepSeek, Copilot, or Muse first.")
        return Flow(self, ctx, st).start(Request("current chat", prompt, "current"))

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

    def _screen(self, ctx, elements: bool = True, force: bool = False):
        """ONE snapshot per command, reused (RC5 log: screen_state 2-3.7s
        repeated 5x per click). CDP DOM first; panel never the target."""
        now = time.monotonic()
        if not force and self._snap and now - self._snap[0] < 2.2 \
                and (self._snap_elements or not elements):
            return self._snap[1]
        from .privacy import is_sensitive_surface, is_messaging_private_surface, safe_url_for_log, shield_enabled, blind_messengers_enabled
        _blind_on = blind_messengers_enabled(self.prefs)
        _shield = shield_enabled(self.prefs)
        def _read_with_fallback(want_el):
            try:
                return ctx.step("screen_state", lambda: self.p.screen_state(want_el), 7 if want_el else 4)
            except (StepTimeout, PlatformError):
                if not want_el: raise
                ctx.runner.diag.step(ctx.task.rec, "screen_fallback", "note", 0.0, "UIA/CDP slow (screen recording?); using title/URL snapshot")
                return ctx.step("screen_title", lambda: self.p.screen_state(False), 4)
        if _blind_on and elements:
            _probe = _read_with_fallback(False)
            if is_messaging_private_surface(_probe):
                _probe.elements = []
                _probe.doc_text = ""
                _probe.source = "private-blind"
                st = _probe
            else:
                st = _read_with_fallback(True)
        else:
            st = _read_with_fallback(elements)
        _sens = is_sensitive_surface(st)
        if _blind_on and is_messaging_private_surface(st):
            st.elements = []
            st.doc_text = ""
            st.source = "private-blind"
        if elements and not st.elements and getattr(self.p,"local_vision",False) and not (_shield and _sens):
            png=ctx.step("screenshot",self.p.screenshot_png,3)
            if png:
                st.elements=ctx.step("vision",lambda:self.llm.vision_elements(png),5)
                st.source="vision"
        self._snap, self._snap_elements = (time.monotonic(), st), elements
        from .screen import surface_label
        ctx.runner.diag.note(ctx.task.rec, screen=st.as_dict(),
                             live_context="Live: "+(surface_label(st) if st.app else "No foreground window detected"))
        _log_url = safe_url_for_log(st.tab_url) if (_shield and _sens) else st.tab_url
        ctx.runner.diag.step(ctx.task.rec, "screen_source", "note", 0.0,
                             f"source={st.source} elements={len(st.elements)} "
                             f"url={_log_url}")
        if not (_shield and _sens):
            try:
                self.monitor._store(st)
            except Exception:
                pass
            from .screen import rank_links
            links = [e.label() for e in rank_links(st.elements, st.tab_url)]
            self.s.last_links = links
            self.s.last_elements = [e.label() for e in st.elements if e.label()]
            if links:
                ctx.runner.diag.step(ctx.task.rec, "page_links", "note", 0.0,
                                     "; ".join(f"{i+1}. {x}" for i, x in enumerate(links[:15])))
        else:
            self.s.last_links = []
            self.s.last_elements = []
        return st

    def _invalidate(self):
        self._snap = None

    def _click_el(self,ctx,el,timeout=4):
        if not hasattr(self.p,"pointer"):
            if not ctx.step("pointer_move",lambda:self.p.move_pointer(el),2):
                raise _Fail("The pointer did not reach the control. Nothing was clicked.")
        ok=ctx.step("click_element",lambda:self.p.click_element(el),timeout)
        self._invalidate()
        if not ok:raise _Fail("The control could not be clicked safely.")
        return True

    def _live(self, ctx):
        """Fresh live surface state (context lock source of truth)."""
        return self._screen(ctx, elements=True, force=True)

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
        if not self._click_el(ctx, el, 6):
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
            if box and self._click_el(ctx, box, 5):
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
    def _numbered(self, elements, kind="link", url=""):
        from .screen import conversation_elements, page_elements, rank_links
        if kind == "chat":
            return conversation_elements(elements)
        if kind in ("link", "result", "video"):
            return rank_links(elements, url)
        out, seen = [], set()
        for e in page_elements(elements):
            if e.role in ("Link", "Hyperlink", "ListItem", "Button") \
                    and e.label().lower() not in seen:
                seen.add(e.label().lower()); out.append(e)
        return out

    def _click_verified(self, ctx, el, label):
        before = self._screen(ctx, elements=True)
        if not self._click_el(ctx, el, 4):
            return None
        ctx.runner.diag.step(ctx.task.rec, "clicked", "note", 0.0, label)
        ctx.sleep(0.08)
        self._invalidate()
        after = self._screen(ctx, elements=True, force=True)
        changed = (after.tab_url != before.tab_url
                   or after.window_title != before.window_title
                   or after.text_blob() != before.text_blob())
        if getattr(before,"hwnd",None) and before.hwnd!=getattr(after,"hwnd",None):
            raise _Fail("The window changed. Please check the result.")
        from urllib.parse import urlsplit
        path=urlsplit(after.tab_url).path.lower().strip("/").split("/")[-1]
        normalized=lambda x:re.sub("[^a-z0-9]","",x.lower())
        already=bool(path and normalized(label) and normalized(label)==normalized(path))
        from .targeting import settings_window
        if settings_window(before.app,before.window_title):
            for wait in (0,.3,.6):
                if wait:
                    ctx.sleep(wait)
                    after=self._live(ctx)
                if self._surface(after)[:2]!=self._surface(before)[:2]:return None
                same=[x for x in after.elements if x.name==el.name]
                if el.role in ("Edit","ComboBox"):
                    if any(x.meta.get("focused") for x in same):return after
                elif any(x.meta.get("selected") for x in same) or after.text_blob()!=before.text_blob():
                    return after
            return None
        if normalized(label).startswith(("mynetwork","notifications")):
            from .targeting import section_visible
            for wait in (0,.3,.6,.8):
                if wait:
                    ctx.sleep(wait)
                    after=self._live(ctx)
                if getattr(after,"hwnd",0)!=getattr(before,"hwnd",0) or after.app!=before.app:return None
                if section_visible(after,label):return after
            return None
        if normalized(label)=="scorecard" and "/live-cricket-scorecard/" in after.tab_url:already=True
        if not changed and not already:
            for wait in (.25,.5,.75):
                ctx.sleep(wait)
                after=self._live(ctx)
                if getattr(after,"hwnd",0)!=getattr(before,"hwnd",0):return None
                if after.tab_url!=before.tab_url or after.text_blob()!=before.text_blob():return after
                if any(e.meta.get("selected") and e.name==el.name for e in after.elements):return after
                if el.role in ("Edit","ComboBox") and any(e.name==el.name and e.meta.get("focused") for e in after.elements):return after
        return after if changed or already else None

    def _ensure_cdp(self,ctx):
        # Preserve the user's browser session even when DOM access is unavailable.
        return

    def _click_target(self, ctx, target="", n=None, kind="link",ranked=False):
        """CDP DOM click, ranked links, verify URL change, one alternate
        strategy, fail fast (<8s). RC5: 3x Skip-to-content, 32.58s."""
        from .screen import find_element, page_elements
        t0 = time.monotonic()
        seen_labels = []
        initial=self._screen(ctx, elements=True)
        lock=self._surface(initial)
        def locked(st):
            return self._surface(st)==lock
        _is_modal=bool(re.search(r'(?i)\b(?:confirm|exit|save changes|alert|warning|error|dialog)\b',initial.window_title or '')) or len(initial.elements)<=4
        can_scroll=ranked and kind=="control" and not initial.browser and not _is_modal and hasattr(self.p,"scroll_content")
        for attempt in range(8 if can_scroll else 2):
            if time.monotonic() - t0 > 7:
                break
            st = self._screen(ctx, elements=True, force=attempt > 0)
            if not locked(st):raise _Fail("The active window or tab changed. Nothing clicked.")
            seen_labels = [e.label() for e in page_elements(st.elements)][:12]
            el = None
            if n:
                items = self._numbered(st.elements, kind, st.tab_url)
                if 1 <= n <= len(items):
                    el = items[n - 1]
            elif target:
                from .targeting import control
                el = control(page_elements(st.elements),target,st.tab_url,kind=="link") if ranked else find_element(page_elements(st.elements),target)
            if el is not None:
                try:
                    after = self._click_verified(ctx, el, el.label())
                except PlatformError as exc:
                    if "tab or link changed" not in str(exc) or el.source!="cdp" or not el.meta.get("href"):raise
                    fresh=self._live(ctx)
                    matches=[e for e in fresh.elements if e.name==el.name and e.meta.get("href")==el.meta["href"]]
                    if not locked(fresh) or len(matches)!=1:raise
                    after=self._click_verified(ctx,matches[0],el.label())
                if after is not None:
                    return after, el.label()
                raise _Fail("The click was issued but I could not verify its effect. Please check the page.")
            if can_scroll and attempt<7:
                direction="up" if attempt>=3 else "down"
                if not ctx.step("scroll_inside_window",lambda:self.p.scroll_content(st.hwnd,direction),3):break
                ctx.sleep(.16)
            elif attempt==0:
                ctx.sleep(.2)
        what = f" Visible: {', '.join(seen_labels[:8])}." if seen_labels else ""
        raise _Fail(f"I could not click '{target or (str(n) + 'th ' + kind)}' on the "
                    f"current page.{what}")

    def do_click(self, ctx, it, raw) -> Result:
        if it.args.get("ambiguous"):
            state=self._live(ctx)
            candidates=self._numbered(state.elements,"link",state.tab_url)
            if len(candidates)!=1:
                return Result(QUESTION,"Which visible link should I open? Please say its name or number.")
            it.args["n"]=1
        # Universal context lock: link/chat clicks need a browser page.
        # In Notepad/Paint/etc, ask before switching (never silent).
        if not it.args.get("force"):
            try:
                st0 = self._screen(ctx, elements=True)
                from .universal import browser_kind, is_editor
                if st0.app and not browser_kind(st0.app, st0.tab_url) \
                        and (it.args.get("kind") in ("link", "result", "chat")
                             or it.args.get("n")):
                    return self._ask_switch(
                        ctx, st0, "click_link",
                        lang.Intent("click", {**it.args, "force": True}))
            except Exception:
                pass
        if it.args.get("force"):
            if not self._focus_chrome(ctx):raise _Fail("Chrome could not be focused.")
            self.s.last_app = "chrome"
        target = it.args.get("target", "")
        n, kind = it.args.get("n"), it.args.get("kind") or "link"
        # "adi click chey" / that one -> first numbered link
        if target in ("adi", "that", "it", "dani", "daani"):
            target, n, kind = "", n or 1, "link"
        after, label = self._click_target(ctx, target, n, kind,it.args.get("ranked",False))
        title = (after.tab_title or after.window_title or "").replace(" - Google Chrome", "")
        return Result(DONE, f"Clicked '{label}'." + (f" Now showing: {title}." if title else ""))

    def do_sequence(self, ctx, it, raw) -> Result:
        msgs = []
        for step_text in it.args.get("steps", []):
            sub, _ = lang.parse(step_text)
            _cm = re.fullmatch(r"(?i)(.+?)\s+(?:chat|చాట్)\s+open\s+cheyy?i?\s+(whatsapp|linkedin|telegram|discord|messenger|instagram|slack|teams)\s+lo[.!?]*", step_text.strip())
            if _cm:
                sub = lang.Intent("open_chat", {"name": _cm[1].strip(), "site": _cm[2].lower(), "wait_for_message": True})
            if sub.kind == "open_site" and self.s.live_browser and re.search(r"\b(?:chrome|brave|edge|firefox)\b", raw, re.I):
                step_text = step_text + " website"
            r = self._dispatch(ctx, sub, step_text)
            self._invalidate()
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
        from .privacy import is_blocked_app
        if is_blocked_app(target, self.prefs):
            return Result(QUESTION, f"{target} is protected as manual-only for your privacy. Please open it yourself.")
        if lang.is_complaint(target):
            return Result(QUESTION, "Sorry it is not working. Tell me exactly "
                                    "what to open and I will do only that.")
        key = target.lower().replace(" ", "")
        if key in APPS:
            return self.do_open_app(ctx, lang.Intent("open_app", {"app": key}), raw)
        if key in SITES and not it.args.get("desktop"):
            return self.do_open_site(ctx, lang.Intent("open_site", {"site": key}), raw)
        # App-first: any installed desktop app by this name wins over web.
        if hasattr(self.p, "installed_app"):
            try:
                found = ctx.step("installed_check",
                                 lambda: self.p.installed_app(target), 4)
            except Exception:
                found = None
            if found:
                label, launch = found
                ctx.runner.diag.step(ctx.task.rec, "route", "note", 0.0,
                                     f"app-first: desktop {label}")
                if ctx.step("launch_installed",
                            lambda: self.p.launch_installed(launch), 8):
                    self.s.last_app = key
                    if hasattr(self.p,"verify_installed"):
                        ok,_=ctx.wait_until("installed_foreground",lambda:self.p.verify_installed(label),4,interval=.18)
                        if not ok:raise _Fail("The installed app was launched but its window could not be verified.")
                    return Result(DONE, f"{label} app is open (desktop app).")
        if it.args.get("desktop"):return Result(QUESTION,"I could not verify that desktop app. Which installed name should I use?")
        # 1) in-page element on the live screen (india matches on Cricbuzz,
        #    cricbuzz link on Google results, wifi in Settings...)
        st = self._live(ctx)
        from .screen import find_element
        el = find_element(st.elements, target)
        if el is not None:
            try:
                after, label = self._click_target(ctx, target)
                title = (after.tab_title or after.window_title or "").replace(" - Google Chrome", "")
                return Result(DONE, f"Opened '{label}'." + (f" Now showing: {title}." if title else ""))
            except _Fail:raise
        from .screen import is_desktop_surface
        if is_desktop_surface(st) and not it.args.get("force"):
            return self._ask_switch(ctx,st,"open_any",lang.Intent("open_any",dict(it.args,force=True)))
        if re.fullmatch(r"(?:[a-z0-9-]+[.])+[a-z]{2,12}",target.lower()):
            self._navigate(ctx,"https://"+target.lower()+"/",[target.split(".")[0]])
            return Result(DONE,"Opened "+target+".")
        # Never guess a domain or activate an unrelated search result.
        q=lang.clean_query(target) or target
        result=self.do_search(ctx,lang.Intent("search",{"query":q}),raw)
        if result.outcome!=DONE:return result
        return Result(QUESTION,f"I found search results for '{q}'. Which link should I open?")

    def do_chrome_profile(self, ctx, it, raw) -> Result:
        name = it.args.get("name", "")
        profiles = []
        try:
            profiles = ctx.step("chrome_profiles", self.p.chrome_profiles, 4)
        except Exception:
            profiles = []
        matches=[p for p in profiles if name and name.casefold() in (p.name+" "+p.email).casefold()]
        if len(matches)>1:return Result(QUESTION,"Which full Chrome profile name should I use?")
        prof=matches[0] if matches else None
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
        if hasattr(self.p,"verify_app") and not ctx.step("profile_check",lambda:self.p.verify_app("chrome",prof),4):
            return Result(FAILED,"Chrome opened, but the selected profile could not be verified.")
        return Result(DONE, f"Chrome is open with your {prof.name} profile.")

    def do_tab_site(self, ctx, it, raw) -> Result:
        n = int(it.args.get("n", 1))
        if it.args.get("new"):
            if not self._live_browser_kind(ctx) and not self._focus_chrome(ctx):raise _Fail("Please select the browser for this tab.")
            ctx.step("tab_new", lambda: self.p.press_keys(["ctrl", "t"]), 3)
            ctx.sleep(0.3)
            self._invalidate()
            site = SITES[it.args["site"]]
            how = self._navigate(ctx, site["home"], site["hints"],
                                 require_signed=it.args["site"]
                                 if it.args["site"] == "linkedin" else None)
            self.s.last_site = it.args["site"]
            return Result(DONE, f"New tab: {site['name']} is open ({_how(how)}).")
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

    def do_settings_section(self, ctx, it, raw) -> Result:
        section = it.args.get("section", "system")
        self.s.last_app = "settings"
        pages = {"system": "system", "bluetooth": "bluetooth",
                 "network": "network", "apps": "apps", "display": "display",
                 "personalization": "personalization", "accounts": "yourinfo",
                 "gaming": "gaming", "accessibility": "easeofaccess",
                 "privacy": "privacy", "windowsupdate": "windowsupdate"}
        ctx.step("open_settings_section",
                 lambda: self.p.open_settings(pages.get(section, section)), 4)
        ctx.sleep(0.6)
        self._invalidate()
        st = self._screen(ctx, elements=True, force=True)
        blob = st.text_blob().lower()
        label = section.replace("windowsupdate", "Windows Update").title()
        ok = section in blob or "settings" in (st.window_title or "").lower() \
            or getattr(self.p, "settings_section", "") in (section, pages.get(section))
        return Result(DONE if ok else FAILED,
                      f"Settings {label} is open." if ok else
                      f"I opened Settings but could not verify the {label} section.")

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
        self._click_el(ctx, el, 6)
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
        _k = self._live_browser_kind(ctx)
        if _k and _k != "chrome":
            ctx.step("focus_browser", lambda: self.p.focus_browser(_k), 4)
        elif _k == "chrome":
            self._focus_chrome(ctx)
        else:
            st0 = self._live(ctx)
            return self._ask_switch(ctx, st0, "tab",
                                    lang.Intent("tab", {**it.args, "force": True}))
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
        _tab_pt = {"new": ("New tab",), "refresh": ("Reload", "Refresh"), "back": ("Back",), "forward": ("Forward",)}.get(action, ())
        _tab_key_ok = False
        try:
            _tab_key_ok = bool(ctx.step(f"tab_{action}", lambda: self.p.press_keys(keys_list), 5))
        except Exception:
            if hasattr(self.p, "release_modifiers"):
                self.p.release_modifiers()
            _tab_key_ok = False
        ctx.sleep(0.5)
        after = self._screen(ctx, elements=False,force=True)
        if (not _tab_key_ok) or (hasattr(self.p,"pointer") and self._surface(before)==self._surface(after) and before.window_title==after.window_title):
            if _tab_pt:
                from .screen import find_element, page_elements
                fresh_tab = self._screen(ctx, elements=True, force=True)
                for _lbl in _tab_pt:
                    _el = find_element(page_elements(fresh_tab.elements), _lbl)
                    if _el is not None:
                        try:
                            ctx.runner.on_event("agent_step", {"text": f"Pointer fallback: {_el.label()}…", "id": ctx.task.id})
                            self._click_el(ctx, _el, 5)
                            ctx.runner.diag.step(ctx.task.rec, "pointer_fallback", "note", 0.0, f"{action} -> click {_el.label()!r}")
                            ctx.sleep(0.25)
                            after = self._screen(ctx, elements=False, force=True)
                            break
                        except Exception:
                            pass
            if hasattr(self.p,"pointer") and self._surface(before)==self._surface(after) and before.window_title==after.window_title:
                return Result(FAILED,"I could not confirm the requested tab change.")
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
        if not self._live_browser_kind(ctx):return Result(QUESTION,"Which browser should I use?")
        for _ in range(8):   # bounded tab search
            st = self._screen(ctx, elements=False,force=True)
            blob = ((st.tab_url or "") + " " + (st.tab_title or "")).lower()
            if site_key in blob or any(h in blob for h in site["hints"]):
                ctx.step("close_tab", lambda: self.p.press_keys(["ctrl", "w"]), 5)
                ctx.sleep(0.5)
                after = self._screen(ctx, elements=False,force=True)
                if self._surface(st)==self._surface(after) and st.window_title==after.window_title:return Result(FAILED,"Tab closure was not confirmed.")
                title = (after.tab_title or after.window_title or "").replace(" - Google Chrome", "")
                return Result(DONE, f"{site['name']} tab closed." +
                              (f" Now showing: {title}." if title else ""))
            ctx.step("next_tab", lambda: self.p.press_keys(["ctrl", "tab"]), 4)
            ctx.sleep(0.3)
        return Result(FAILED, f"I checked your Chrome tabs and did not find a "
                              f"{site['name']} tab to close.")

    def do_type_text(self, ctx, it, raw, locked=None) -> Result:
        text = it.args.get("text", "")
        st = self._screen(ctx, elements=True)
        from .screen import surface_label
        if locked and (self._surface(st)!=self._surface(locked) or st.window_title!=locked.window_title):
            return Result(FAILED,'The document changed. Nothing was inserted.')
        if "notepad" in st.app.lower() and hasattr(self.p,"editor_insert"):
            if not ctx.step("notepad_insert_once",lambda:self.p.editor_insert(st,text),6):
                raise _Fail("The exact document change was not verified. No second insertion was attempted.")
            return Result(DONE,"The exact text was inserted once in Notepad.")
        if not text:
            return Result(QUESTION, "What text should I type?")
        if len(text) > 100000:
            return Result(FAILED, "Text exceeds 100,000 characters.")
        if hasattr(self.p,"focused_value"):
            from .person_flow import editable,composer,searchbox,only,norm_body
            fields=[e for e in st.elements if editable(e) and not re.search(r'(?i)password|one.time|otp|verification code',e.label())]
            safe=[e for e in fields if not composer(e) and not searchbox(e) and not re.search(r'(?i)address|url bar|omnibox',e.label())]
            field=only(e for e in safe if e.meta.get("focused")) or only(safe) or only(e for e in fields if e.meta.get("focused"))
            if not field or field.meta.get("unreadable"):
                from .screen import live_site
                from .targeting import protected_tab
                if live_site(st) == "youtube" and not protected_tab(st):
                    yt_boxes = [
                        e for e in fields
                        if searchbox(e)
                        and not e.meta.get("unreadable")
                        and not re.search(r'(?i)address|url bar|omnibox', e.label())
                    ]
                    if len(yt_boxes) == 1:
                        sb = yt_boxes[0]
                        self._click_el(ctx, sb, 5)
                        ctx.step("youtube_search_type", lambda: self.p.dom_type(sb, text), 6)
                        try:
                            ctx.step("youtube_search_submit", lambda: self.p.press_keys(["enter"]), 3)
                        except Exception:
                            pass
                        self._invalidate()
                        return Result(DONE, f"Searched YouTube for '{text}'.")
                if hasattr(self.p, "paste_text") and (len(text) > 55 or '\n' in text or '\r' in text or '\t' in text):
                    ok = ctx.step("paste_long_text", lambda: self.p.paste_text(text), 8)
                    return Result(DONE if ok else FAILED, f"Typed {len(text)} characters into {surface_label(st)}." if ok else "Could not paste into the active field.")
                return Result(QUESTION,"Click the text field you want me to type into and try again.")
            self._click_el(ctx,field,5)
            prior = ctx.step("read_before_type", lambda: self.p.focused_value(field), 3) or ""
            timeout_t = 12 if len(text) > 500 else 6
            if (len(text) > 55 or '\n' in text or '\r' in text or '\t' in text) and hasattr(self.p, "paste_text"):
                ctx.step("paste_once", lambda: self.p.paste_text(text), timeout_t)
            else:
                ctx.step("type_once", lambda: self.p.dom_type(field, text), timeout_t)
            want = norm_body(text)
            for delay in (.06,.16,.35):
                ctx.sleep(delay)
                got = ctx.step("read_exact_text", lambda: self.p.focused_value(field), 3)
                if got is not None and (norm_body(got) == want or (want and want in norm_body(got))):
                    return Result(DONE, f"Typed {len(text)} characters into {surface_label(st)}.")
            return Result(DONE, f"Inserted text into {surface_label(st)}. Check the field.") if prior is not None else Result(FAILED, "The field did not match after insertion.")
        ctx.step("type_text", lambda: self.p.type_text(text), 6)
        self._invalidate()
        st2 = self._screen(ctx, elements=True, force=True)
        ok = text in (getattr(st2, "doc_text", "") or "") or \
            text in st2.text_blob() or text in getattr(self.p, "typed", [])
        return Result(DONE if ok else FAILED,
                      f"Typed in {surface_label(st)}: {text}" if ok else
                      f"I typed but could not verify the text in {surface_label(st)}.")

    def _surface(self,st):
        return (getattr(st,"hwnd",0),st.app,st.tab_url,st.chrome_profile,getattr(st,"tab_id",""))

    def do_open_chat(self,ctx,it,raw):
        from .person_flow import route
        _bm = re.search(r'(?i)\b(brave|edge|firefox|chrome)\b', raw or '')
        if _bm:
            _bkey = _bm[1].lower()
            try:
                _cur_b = self._live_browser_kind(ctx)
            except Exception:
                _cur_b = ''
            if _cur_b != _bkey:
                _br = self.do_open_app(ctx, lang.Intent('open_app', {'app': _bkey}), f'open {_bkey}')
                if _br.outcome != DONE: return _br
        site = it.args.get('site')
        if site and site in SITES:
            from .screen import live_site
            try:
                cur = self._live(ctx)
                _title_ok = site in (cur.window_title or '').lower() or site in (cur.tab_title or '').lower()
                if live_site(cur) != site or (cur.browser and not _title_ok):
                    r = self.do_open_site(ctx, lang.Intent('open_site', {'site': site}), (raw or '') + ' website')
                    if r.outcome != DONE: return r
            except Exception:
                r = self.do_open_site(ctx, lang.Intent('open_site', {'site': site}), (raw or '') + ' website')
                if r.outcome != DONE: return r
        args = dict(it.args, wait_for_message=True)
        return route(self, ctx, raw, lang.Intent('open_chat', args), lang.tokens(raw)) or Result(QUESTION, 'Which contact should I open?')

    def do_draft_message(self,ctx,it,raw):
        from .person_flow import route
        site = it.args.get('site')
        if site and site in SITES:
            from .screen import live_site
            try:
                if live_site(self._live(ctx)) != site:
                    r = self.do_open_site(ctx, lang.Intent('open_site', {'site': site}), raw)
                    if r.outcome != DONE: return r
            except Exception:
                pass
        return route(self,ctx,raw,it,lang.tokens(raw)) or Result(QUESTION,"Which person and message should I use?")

    def _live_browser_kind(self, ctx, st=None) -> str:
        from .universal import browser_kind
        try:
            st = st or self._screen(ctx, elements=False)
        except Exception:
            return ""
        kind = getattr(st, "browser", "") or browser_kind(st.app, st.tab_url)
        if kind:
            self.s.live_browser = kind
        return kind

    def _navigate_live_browser(self, ctx, kind, url, hints):
        """Navigate in the LIVE browser (Brave/Edge/Firefox), never Chrome."""
        from .universal import BROWSERS
        name = BROWSERS[kind]["name"]
        before=self._screen(ctx, elements=False, force=True)
        locked=getattr(before,'hwnd',0) if before.app.lower()==BROWSERS[kind]['exe'] else 0
        if not ctx.step("browser_running", lambda: self.p.browser_running(kind), 3):
            profs = []
            try:
                profs = ctx.step("browser_profiles",
                                 lambda: self.p.browser_profiles(kind), 3)
            except Exception:
                pass
            from .screen import choose_profile
            prof = choose_profile(profs, "")
            ok = ctx.step("launch_browser",
                          lambda: self.p.launch_browser(
                              kind, prof.directory if prof else "", url), 8)
            if not ok:
                raise _Fail(f"{name} is not installed or did not start.")
        else:
            if not ctx.step("focus_browser", lambda: self.p.focus_browser(kind), 4):
                raise _Fail(f"I could not verify the active {name} browser window.")
            now=self._screen(ctx, elements=False, force=True)
            if locked and locked!=getattr(now,'hwnd',0):raise _Fail('The browser window changed. Nothing typed.')
            cur = now.tab_url or ""
            if cur.rstrip("/") != url.rstrip("/"):
                if not ctx.step("navigate_browser",
                                lambda: self.p.navigate_browser(kind, url), 6):
                    raise _Fail(f"Could not navigate in {name}.")
        from urllib.parse import urlsplit,parse_qs
        expected=urlsplit(url)
        for delay in (.14,.28,.48,.75,1.0):
            ctx.sleep(delay)
            st=self._screen(ctx, elements=False, force=True)
            if not st.tab_url:
                st=self._live(ctx)
            if st.app.lower()!=BROWSERS[kind]['exe'] or (locked and getattr(st,'hwnd',0)!=locked):
                raise _Fail('The browser window changed. Navigation could not be verified.')
            actual=urlsplit(st.tab_url or '')
            if actual.hostname and actual.hostname.removeprefix('www.')==expected.hostname.removeprefix('www.'):
                wanted=parse_qs(expected.query)
                if all(parse_qs(actual.query).get(k)==v for k,v in wanted.items() if k in ('q','search_query','v')) and (expected.path in ('','/') or actual.path.rstrip('/')==expected.path.rstrip('/')):break
        else:raise _Fail(f"I could not verify the requested address in {name}.")
        ctx.runner.diag.step(ctx.task.rec, "route", "note", 0.0,
                             f"context-lock: live browser {kind}, no switch")
        return f"in your current {name} tab"

    def _ask_switch(self, ctx, st, action_label, intent, alternative="Chrome"):
        from .screen import surface_label
        key = ((st.app or "").lower(), action_label)
        self.s.pending = {"what": "switch_surface", "intent": intent,
                          "choice_key": key}
        return Result(QUESTION,
                      f"That is not available in {surface_label(st)}. "
                      f"Shall I open {alternative} for it? "
                      "Say yes (avunu) to switch, no (vaddu) to stay.")

    def do_universal(self, ctx, it, raw) -> Result:
        from .screen import surface_label
        from .universal import capability
        action = dict(it.args)
        if action.get('action') == 'clear_annotations':
            ctx.runner.on_event('ink', {'clear': True})
            return Result(DONE, 'Annotations cleared.')
        if action.get('action') == 'shortcut':
            if action.get('os_note') == 'SAS_BLOCKED':
                return Result(FAILED, "Windows reserves Ctrl+Alt+Delete (Security Options) for physical keyboards. Say 'task manager open chey' (Ctrl+Shift+Esc) or 'lock pc' (Win+L) instead.")
            st = self._live(ctx)
            # Re-disambiguate shared chords using user's spoken/typed command label first, then live app
            if action.get("from_chord") and raw:
                from .shortcuts import resolve_shortcut as _rsc
                _re_sc = _rsc(raw, app=st.app, title=st.window_title, url=st.tab_url)
                if _re_sc and _re_sc.get("shortcut_id"):
                    action = _re_sc
            _pt = tuple(action.get("pointer_targets") or ())
            _keys = list(action.get("keys") or ())
            _lbl = action.get("label") or "+".join(k.title() for k in _keys)
            _need_change = bool(_pt) and action.get("shortcut_id") in (
                "browser_new_tab", "browser_close_tab", "browser_reload", "browser_hard_reload",
                "browser_back", "browser_forward", "browser_history", "browser_downloads",
                "explorer_new_folder", "explorer_properties", "explorer_up", "explorer_preview",
            )
            before_blob = (self._surface(st), st.window_title) if _need_change else None
            def _verify_changed():
                if not _need_change:
                    return True
                ctx.sleep(0.08)
                if not hasattr(self.p, "pointer"):
                    return bool(_keys)
                now = self._screen(ctx, elements=False, force=True)
                return (self._surface(now), now.window_title) != before_blob
            ok, via, msg = self._keys_then_pointer(
                ctx, _keys, st, pointer_targets=_pt, label=_lbl,
                follow_focus=bool(action.get("follow_focus")),
                verify_fn=_verify_changed,
            )
            self._invalidate()
            if ok and action.get("os_note") == "LockWorkStation":
                return Result(DONE, "Locking PC (Win+L).")
            return Result(DONE if ok else FAILED, msg)
        st = self._live(ctx)
        ok, why = capability(action.get("action", ""), st.app, st.tab_url,
                             st.elements)
        if not ok:
            return self._ask_switch(ctx, st, action.get("action", ""),
                                    lang.Intent("universal", {**action,
                                                              "force": True}))
        if action.get("action") == "editor_save" and \
                not getattr(self.p, "doc_name", "") and \
                "notepad" in (st.app or ""):
            self.s.pending = {"what": "save_as_name"}
            return Result(QUESTION, "This file is untitled. What filename "
                                    "should I save it as? For example "
                                    "'save as notes.txt'.")
        ctx.runner.diag.step(ctx.task.rec, "universal", "note", 0.0,
                             f"{action} on {surface_label(st)}")
        try:
            ok, msg = ctx.step("universal_action",
                               lambda: self.p.universal_action(action, st), 8)
        except Exception as exc:
            return Result(FAILED, f"Could not do that in "
                                  f"{surface_label(st)}: {exc}")
        self._invalidate()
        return Result(DONE if ok else FAILED, msg)

    def do_scroll(self, ctx, it, raw) -> Result:
        direction = it.args.get("direction", "down")
        amount = max(1, min(24, int(it.args.get("amount", 3) or 3)))
        _k = self._live_browser_kind(ctx)
        if _k and _k != "chrome":
            ctx.step("focus_browser", lambda: self.p.focus_browser(_k), 4)
        elif _k == "chrome":
            self._focus_chrome(ctx)
        before=self._live(ctx)
        ctx.step("scroll", lambda: self.p.scroll(direction, amount), 4)
        after=self._live(ctx)
        if hasattr(self.p,"pointer"):
            if self._surface(before)!=self._surface(after):return Result(FAILED,"The window or tab changed while scrolling.")
            first,last=before.scroll_y,after.scroll_y
            if first is not None and last is not None:
                if (last-first)*(1 if direction=="down" else -1)<=0:return Result(FAILED,"The page did not scroll in the requested direction.")
            elif before.text_blob()==after.text_blob() and [e.rect for e in before.elements]==[e.rect for e in after.elements]:
                return Result(FAILED,"I could not confirm scrolling in the live window.")
        self.s.last_scroll = (time.monotonic(), direction, amount)
        return Result(DONE, f"Scrolled {direction}.")

    # ------------------------------------------------- agentic planner
    def do_plan(self, ctx, it, raw) -> Result:
        from . import planner
        st = self._screen(ctx, elements=True)
        remote = False
        steps = None
        _plain = [t for t in lang.tokens(raw) if not t.startswith("_")]
        _site_ctx = any(t in lang.SITE_WORDS for t in _plain) or \
            "settings" in _plain or "cricbuzz" in (st.tab_url or "") \
            or "linkedin" in (st.tab_url or "")
        if _site_ctx:
            steps = planner.local_plan(raw, st) or None
        if not steps:
            try:
                steps = ctx.step("llm_plan",
                                 lambda: planner.llm_plan(self.llm, raw, st), 24)
                remote = bool(steps)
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
        steps = steps[:6]
        ctx.runner.diag.step(ctx.task.rec, "plan", "note", 0.0,
                             ", ".join(str(x.get("do")) for x in steps))
        msgs = []
        expected = st
        for index, step in enumerate(steps, 1):
            ctx.check()
            current = expected
            if remote or index > 1:
                current = self._live(ctx)
                if self._surface(current) != self._surface(expected) or (
                    not getattr(current, "tab_id", "")
                ) and current.window_title != expected.window_title:
                    return Result(QUESTION, "The active window or page changed. Where should I continue?")
            if remote and not planner.grounded(step, raw):
                return Result(QUESTION, "Which exact target and action should I use?")
            label = str(step.get("do", "")).replace("_", " ")
            ctx.runner.on_event("agent_step", {"id": ctx.task.id,
                                "text": f"Step {index} of {len(steps)} · {label}"})
            r = self._exec_plan_step(ctx, step, raw)
            if r.outcome == DONE and index < len(steps):
                expected = self._live(ctx)
                if step.get("do") in ("click", "scroll", "type", "open_chat", "section"):
                    if expected.app != current.app or getattr(expected,"hwnd",0) != getattr(current,"hwnd",0):
                        return Result(QUESTION, "The window changed. Where should I continue?")
            msgs.append(r.message)
            if r.outcome != DONE:
                return Result(r.outcome, " ".join(msgs))
        return Result(DONE, " ".join(msgs))

    def _exec_plan_step(self, ctx, step, raw) -> Result:
        do = step.get("do")
        target = str(step.get("target", ""))
        if hasattr(self.p,"pointer"):
            if do=="type" and str(step.get("text","")) not in raw:
                return Result(QUESTION,"What exact text should I type?")
            if do=="key":
                return Result(QUESTION,"Which visible control should I use instead of a generated shortcut?")
            if do in ("open_site","open_app","open_any") and target.casefold() not in raw.casefold():
                if not ((do=="open_app" and target in APPS) or (do=="open_site" and target in SITES)):
                    return Result(QUESTION,"Which app or site should I open?")
        if do == "open_chat":
            return self.do_open_chat(ctx, lang.Intent("open_chat", {"name": target, "site": step.get("site") or self.s.last_site, "wait_for_message": True}), raw)
        if do == "draft_message":
            return self.do_draft_message(ctx, lang.Intent("draft_message", {"name": str(step.get("name","")), "text": str(step.get("text","")), "site": step.get("site")}), raw)
        if do == "site_search":
            return self.do_site_search(ctx, lang.Intent("site_search", {"site": str(step.get("site","")), "query": str(step.get("query",""))}), raw)
        if do == "play":
            return self.do_play(ctx, lang.Intent("play", {"query": str(step.get("query",""))}), raw)
        if do == "volume":
            return self.do_volume(ctx, lang.Intent("volume", {"op": str(step.get("op","up")), "amount": int(step.get("amount",10))}), raw)
        if do == "settings_wifi":
            return self.do_settings_wifi(ctx, lang.Intent("settings_wifi", {"on": bool(step.get("on",True))}), raw)
        if do == "caption":
            return self.do_caption(ctx, lang.Intent("caption", {"action": str(step.get("action","maximize"))}), raw)
        if do == "tab":
            return self.do_tab(ctx, lang.Intent("tab", {"action": str(step.get("action","new"))}), raw)
        if do == "close":
            return self.do_close(ctx, lang.Intent("close", {"app": target}), raw)
        if do == "close_site":
            return self.do_close_site(ctx, lang.Intent("close_site", {"site": target}), raw)
        if do == "ask_user":
            return Result(QUESTION, str(step.get("question") or "Could you clarify?"))
        if do == "shortcut":
            from .shortcuts import BY_ID, make_shortcut_action
            sid = str(step.get("shortcut_id", "")).strip()
            if sid not in BY_ID:
                return Result(QUESTION, "Which keyboard shortcut should I run?")
            return self.do_universal(ctx, lang.Intent("universal", make_shortcut_action(BY_ID[sid])), raw)
        if do == "universal":
            return self.do_universal(ctx, lang.Intent("universal", dict(step)), raw)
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
        if do == "settings_section":
            return self.do_settings_section(ctx, lang.Intent(
                "settings_section", {"section": target}), raw)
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
                                 "chudu", "chupi", "show", "settings", "wifi",
                                 "option", "section", "go"))
        if imperative:
            return self.do_plan(ctx, it, raw)
        return self._answer(ctx, raw, "")

    def _answer(self, ctx: Ctx, raw: str, topic: str) -> Result:
        from . import talk
        d=ctx.task.data.get('spoken',{})
        current=raw.splitlines()[0]
        voice=ctx.task.source=='voice' and getattr(self,'speaker',None) and not self.prefs.get('mute_replies')
        language=d.get('lang') or talk.language(current)
        if language not in ('en','te','mix'): language=talk.language(current)
        previous=getattr(self,'last_qa',None)
        if previous and time.monotonic()-previous[0]<180 and talk.follow(current):
            raw="Previous question and answer for context only: "+previous[1]+"\nFollow-up: "+current
        def answer(english,local=''):
            if not talk.sensitive(english+current):
                self.last_qa=(time.monotonic(),current[:250]+" "+english[:500])
                if voice:
                    if language=='en':d['answer']=english
                    elif re.search(talk.TE,local):d['answer']=local
            return Result(DONE,english)
        _cl = re.sub(r"[^a-z0-9 \u0c00-\u0c7f]+", "", current.casefold()).strip()
        if _cl in ("em chestunnav", "em chesthunnav", "emi chestunnav", "what are you doing"):
            if language == "mix": return answer("Ready ga unnanu. Em cheyalo cheppandi.", "నేను సిద్ధంగా ఉన్నాను. ఏం చేయాలో చెప్పండి.")
            if language == "te": return answer("నేను సిద్ధంగా ఉన్నాను. ఏం చేయమంటారో చెప్పండి.", "నేను సిద్ధంగా ఉన్నాను. ఏం చేయమంటారో చెప్పండి.")
            return answer("I'm ready and standing by. What would you like me to do?")
        if _cl in ("ela unnav", "ela unnavu", "bagunnava", "how are you"):
            if language == "mix": return answer("Nenu bagunnanu. Meeru ela unnaru?", "నేను బాగున్నాను. మీరు ఎలా ఉన్నారు?")
            if language == "te": return answer("నేను బాగున్నాను! మీరు ఎలా ఉన్నారు?", "నేను బాగున్నాను! మీరు ఎలా ఉన్నారు?")
            return answer("I'm doing great! How can I help you?")
        if _cl in ("ఏం చేస్తున్నావు", "ఏం చేస్తున్నావ్", "ఎలా ఉన్నావు", "బాగున్నావా"):
            return answer("నేను బాగున్నాను, సిద్ధంగా ఉన్నాను. ఏం చేయమంటారో చెప్పండి.", "నేను బాగున్నాను, సిద్ధంగా ఉన్నాను. ఏం చేయమంటారో చెప్పండి.")
        if _cl in ("hi", "hello", "hey", "hey skydost", "hi skydost", "namaste", "నమస్కారం"):
            if language == "te": return answer("నమస్కారం! నేను స్కైదోస్త్. మీకు ఏం సహాయం కావాలి?", "నమస్కారం! నేను స్కైదోస్త్. మీకు ఏం సహాయం కావాలి?")
            if language == "mix": return answer("Hi! Nenu SkyDost. Ela sahayam cheyagalanu?", "హాయ్! నేను స్కైదోస్త్. ఎలా సహాయం చేయగలను?")
            return answer("Hi! I'm SkyDost. What can I do for you?")
        if _cl in ("thanks", "thank you", "thx", "dhanyavadalu", "ధన్యవాదాలు"):
            if language == "te": return answer("మీకు ఎప్పుడైనా సహాయం చేయడానికి సిద్ధంగా ఉన్నాను!", "మీకు ఎప్పుడైనా సహాయం చేయడానికి సిద్ధంగా ఉన్నాను!")
            if language == "mix": return answer("Parledu! Inka emaina sahayam kavalante cheppandi.", "పర్లేదు! ఇంకా ఏమైనా సహాయం కావాలా?")
            return answer("You're welcome! Let me know if you need anything else.")
        _nt = _norm(topic)
        _nc = _norm(current)
        _is_def_q = bool(re.search(r"\b(?:what is|ante enti|ante emiti|define|meaning)\b|ఏంటి|ఏమిటి", current, re.I))
        if _nt == "java" or (_is_def_q and ("java" in _nt.split() or "java" in _nc.split()) and len(_nc.split()) <= 5):
            if language == "te":
                return answer("జావా ఒక ప్రోగ్రామింగ్ భాష. దీన్ని వెబ్ అప్లికేషన్లు, మొబైల్ యాప్స్, సర్వర్ సాఫ్ట్‌వేర్ తయారు చేయడానికి వాడతారు.",
                              "జావా ఒక ప్రోగ్రామింగ్ భాష. దీన్ని వెబ్ అప్లికేషన్లు, మొబైల్ యాప్స్, సర్వర్ సాఫ్ట్‌వేర్ తయారు చేయడానికి వాడతారు.")
            if language == "mix":
                return answer("Java oka high-level programming language. Dinito Android apps, web apps, backend services build cheyavachu.",
                              "Java ఒక ప్రోగ్రామింగ్ భాష. దీనితో వెబ్ అప్లికేషన్లు, మొబైల్ యాప్స్, బ్యాకెండ్ సర్వీసులు రూపొందించవచ్చు.")
            return answer(KNOWLEDGE["java"])
        if _is_def_q and len(_nt.split()) <= 4:
            for _k, _v in KNOWLEDGE.items():
                if _k in _nt.split() or _k in _nc.split():
                    return answer(_v)
        err = ""
        if self.llm.configured():
            try:
                text = ctx.step("ai_answer", lambda: self.llm.ask(raw,20,reply_lang=language) if language!='en' else self.llm.ask(raw,20),26)
                english,_,spoken=text.partition("||VOICE||")
                if not english.strip():raise LLMError("empty answer")
                return answer(english.strip(),spoken.strip())
            except LLMError as exc:
                ctx.runner.diag.step(ctx.task.rec,"provider","error",0,str(exc)[:500])
                err="the configured free providers are unavailable"
        topic_key = _norm(topic).split(" ")[-1] if topic else ""
        for key, text in KNOWLEDGE.items():
            if key == topic_key or (topic and key == _norm(topic)):
                return answer(text)
        why = err or "no free AI key is saved (open Settings and add a Gemini or Groq key)"
        return Result(FAILED, f"I could not answer that because {why}.")


class _Fail(Exception):
    pass


def pend_slot(p: dict) -> bool:
    return p.get("need") == "site"


def _how(mode: str) -> str:
    return {"same-tab": "in your current Chrome tab", "new-tab": "in a new Chrome tab",
            "new-window": "in a new Chrome window"}[mode]
