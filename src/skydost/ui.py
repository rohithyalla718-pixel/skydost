"""SkyDost floating avatar (Tkinter - ships with Python, no extra GUI install)."""
from __future__ import annotations

import os
import queue
import subprocess
import sys
import time
from pathlib import Path

from . import __version__
from .assistant import Assistant, Session
from .diag import Diag
from .keys import PROVIDERS, KeyStore, Prefs, clean_key, detect_provider
from .llm import LLM, Transcriber
from .monitor import LiveMonitor
from .runner import DONE, FAILED, QUESTION, Runner
from .voice import Recorder

ASSETS = Path(__file__).parent / "assets"
from .avatar import Dock

def run() -> int:
    import ctypes
    try:ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:pass
    import tkinter as tk
    from tkinter import ttk, messagebox

    if not sys.platform.startswith("win"):
        print("SkyDost controls Windows. Run it on a Windows laptop "
              "(use `python -m skydost --gate` here for the simulation).")
        return 2

    from .platform_win import WindowsPlatform
    diag, keys, prefs = Diag(), KeyStore(), Prefs()
    events: "queue.Queue[tuple]" = queue.Queue()
    recorder = Recorder()
    recorder.focus=True
    platform = WindowsPlatform()
    monitor = LiveMonitor(platform, prefs,
                          on_change=lambda st: events.put(("live", {})))
    asst = Assistant(platform, LLM(keys), Transcriber(keys), recorder, prefs,
                     Session(), monitor=monitor)
    monitor.start()
    runner = Runner(asst, diag, lambda k, d: events.put((k, d)))

    from .talk import Speaker
    asst.speaker=runner.speaker=Speaker(prefs,lambda text:events.put(("speech_note",{"text":text})))
    runner.speaker.followup=lambda gen:events.put(("followup",{"gen":gen}))
    root = tk.Tk()
    root.withdraw()
    root.title(f"SkyDost {__version__}")
    try:
        root.iconbitmap(str(ASSETS / "skydost.ico"))
    except Exception:
        pass
    root.report_callback_exception = lambda *a: diag.note({}, ui_error=str(a[1]))

    def export() -> None:
        try:
            have = ", ".join(keys.available()) or "none"
            p = diag.export(extra=f"Keys saved for: {have}   (key values are never exported)")
            dock.notice("Diagnostic log saved to "+str(p))
            try:
                subprocess.Popen(["explorer", "/select,", str(p)])
            except OSError:
                pass
        except OSError as exc:
            dock.notice("Could not save the log. "+str(exc))

    from .wake import Wake
    wake=Wake(lambda k,d:events.put((k,d)))
    if not prefs.get("rc25_voice_defaults"):
        prefs.set("voice_sarvam", False)
        prefs.set("rc25_voice_defaults", True)
    if not prefs.get("rc40_voice_defaults"):
        prefs.set("voice_model", "v253-gemini-live-1")
        prefs.set("v253_auto_fallback", True)
        prefs.set("rc40_voice_defaults", True)
    from .v253_voice import (
        V253LiveController,
        V253_MODEL_ID,
        check_env_key_shadow,
        resolve_gemini_key,
    )
    _env_warn = check_env_key_shadow()
    if _env_warn:
        diag.note({}, env_warning=_env_warn)
    def settings() -> None:
        try:
            dock.animation_paused=True   # rc29 avatar: no redraws while settings open
        except Exception:
            pass
        wake.stop()
        runner.speaker.stop()
        BG, CARD, INP, FG, SUB, ACC, OK = '#0b1120', '#111c33', '#1e293b', '#f8fafc', '#94a3b8', '#38bdf8', '#34d399'
        dialog = tk.Toplevel(root, bg=BG)
        dialog.title(f"SkyDost AI Agent Control Hub • {__version__}")
        dialog.geometry("640x" + str(min(780, root.winfo_screenheight() - 80)))
        scroll = tk.Scrollbar(dialog)
        scroll.pack(side="right", fill="y")
        viewport = tk.Canvas(dialog, bg=BG, yscrollcommand=scroll.set, highlightthickness=0)
        viewport.pack(fill="both", expand=True)
        scroll.config(command=viewport.yview)
        win = tk.Frame(viewport, bg=BG, padx=16, pady=12)
        content = viewport.create_window((0, 0), window=win, anchor="nw")
        win.bind("<Configure>", lambda e: viewport.configure(scrollregion=viewport.bbox("all")))
        viewport.bind("<Configure>", lambda e: viewport.itemconfigure(content, width=e.width))
        dialog.bind("<MouseWheel>", lambda e: viewport.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        dialog.transient(root)

        tk.Label(win, text="SkyDost AI Agent", bg=BG, fg=FG, font=("Segoe UI", 16, "bold")).pack(anchor='w')
        tk.Label(win, text="English  •  Tenglish  •  Telugu   |   Ctrl+Shift+Space to talk   |   Double-Esc to stop",
                 bg=BG, fg=ACC, font=("Segoe UI", 9, "bold")).pack(anchor='w', pady=(0, 10))

        def section(title):
            f = tk.Frame(win, bg=CARD, padx=14, pady=10, highlightthickness=1, highlightbackground='#1e293b')
            f.pack(fill='x', pady=6)
            tk.Label(f, text=title, bg=CARD, fg=ACC, font=("Segoe UI", 10, "bold")).pack(anchor='w', pady=(0, 6))
            return f

        c1 = section("AI PROVIDERS & KEYS (stored locally in Windows Credential Manager)")
        status = tk.Label(c1, justify="left", bg=CARD, fg=OK, font=("Consolas", 9))
        status.pack(anchor='w')
        def refresh() -> None:
            lines = []
            for p in PROVIDERS:
                k = keys.get(p)
                dot = '●' if k else '○'
                lines.append(f"{dot} {p:<11} {'••••' + k[-4:] if k else 'not set'}")
            status.config(text="\n".join(lines))
        refresh()
        row = tk.Frame(c1, bg=CARD); row.pack(fill='x', pady=(8, 2))
        prov = ttk.Combobox(row, values=PROVIDERS, width=12, state="readonly"); prov.set("gemini")
        prov.pack(side="left", padx=(0, 6))
        ent = tk.Entry(row, width=28, show="•", bg=INP, fg=FG, insertbackground=ACC, relief='flat')
        ent.pack(side="left", padx=(0, 6), ipady=4)
        def save() -> None:
            k = clean_key(ent.get())
            if len(k) < 16:
                messagebox.showwarning("SkyDost", "That key looks too short.", parent=win); return
            p = 'sarvam' if prov.get() == 'sarvam' else detect_provider(k) or prov.get()
            where = keys.set(p, k); ent.delete(0, "end"); refresh()
            messagebox.showinfo("SkyDost", f"Saved {p} key ({where}).", parent=win)
        tk.Button(row, text="Save key", command=save, bg='#0284c7', fg='white', relief='flat', padx=10, pady=4, cursor='hand2').pack(side='left')

        c2 = section("VOICE & AI BRAIN")
        from .live_voice import MODELS
        tk.Label(c2, text="Voice model (v253-gemini-live-1 = default continuous v2.5.3 voice & 24kHz audio · gemini-4-live = free-tier fallback · gpt-live-1.2 = paid OpenAI)", bg=CARD, fg=SUB, font=("Segoe UI", 9), wraplength=540, justify="left").pack(anchor='w')
        models = ttk.Combobox(c2, values=MODELS, state="readonly", width=32)
        models.set(prefs.get("voice_model") or MODELS[0])
        models.pack(anchor='w', pady=(2, 8))
        def _on_voice_model(_e=None):
            prefs.set("voice_model", models.get())
            from .live_voice import reset_cooldowns
            reset_cooldowns()
        models.bind("<<ComboboxSelected>>", _on_voice_model)
        tk.Label(c2, text="GPT-Live 1.2 speech eagerness (high=faster replies, low=more pause time)", bg=CARD, fg=SUB, font=("Segoe UI", 9)).pack(anchor='w')
        eager_box = ttk.Combobox(c2, values=("high", "medium", "low"), state="readonly", width=16)
        eager_box.set(prefs.get("gpt_live_eagerness") or "high")
        eager_box.pack(anchor='w', pady=(2, 8))
        eager_box.bind("<<ComboboxSelected>>", lambda _e: prefs.set("gpt_live_eagerness", eager_box.get()))
        tk.Label(c2, text="Agentic AI brain provider (auto fails over cleanly across all saved keys)", bg=CARD, fg=SUB, font=("Segoe UI", 9)).pack(anchor='w')
        ai_opts = ("auto", "gemini", "groq", "openai", "openrouter")
        ai_box = ttk.Combobox(c2, values=ai_opts, state="readonly", width=24)
        ai_box.set(prefs.get("ai_provider") or "auto")
        ai_box.pack(anchor='w', pady=(2, 8))
        def _on_ai_model(_e=None):
            prefs.set("ai_provider", ai_box.get())
            from .live_voice import reset_cooldowns
            reset_cooldowns()
        ai_box.bind("<<ComboboxSelected>>", _on_ai_model)
        tk.Label(c2, text="Frequent contacts & app names (comma-separated, biases Gemini Live / Groq / OpenAI)", bg=CARD, fg=SUB, font=("Segoe UI", 9), wraplength=540, justify="left").pack(anchor='w')
        names = tk.Entry(c2, width=48, bg=INP, fg=FG, insertbackground=ACC, relief='flat')
        names.insert(0, prefs.get("voice_names") or "")
        names.pack(anchor='w', pady=(2, 4), ipady=4)
        names.bind("<FocusOut>", lambda e: prefs.set("voice_names", names.get()))

        c3 = section("AGENT CONTROLS & CHROME PROFILE")
        try: profs = platform.chrome_profiles()
        except Exception: profs = []
        labels = ["Auto (your Chrome profile)"] + [f"{p.name or p.directory} ({p.directory})" for p in profs]
        prof_box = ttk.Combobox(c3, values=labels, width=36, state="readonly")
        cur = str(prefs.get("rc3_chrome_profile") or "")
        prof_box.set(next((labels[i + 1] for i, p in enumerate(profs) if p.directory == cur), labels[0]))
        prof_box.pack(anchor='w', pady=(0, 6))
        def save_profile(_e=None):
            i = prof_box.current()
            prefs.set("rc3_chrome_profile", profs[i - 1].directory if i > 0 else "")
        prof_box.bind("<<ComboboxSelected>>", save_profile)
        def checkbox(container, label, key, default=False):
            value = tk.BooleanVar(win, value=bool(prefs.get(key, default)))
            tk.Checkbutton(container, text=label, variable=value, bg=CARD, fg=FG, selectcolor=INP,
                           activebackground=CARD, activeforeground=ACC,
                           command=lambda: prefs.set(key, value.get())).pack(anchor='w')
        checkbox(c3, "Open pages in the active Chrome tab", "rc2_same_tab", True)
        checkbox(c3, "Live screen monitoring (local only, passwords never read)", "rc4_monitor", True)
        checkbox(c3, "Reopen mic after answers, numbered choices, and open_chat", "conversation", False)
        checkbox(c3, "Female neural voice (Neerja EN / Shruti TE via edge-tts, offline female SAPI fallback)", "online_replies", True)
        checkbox(c3, "Local wake word: Hey SkyDost (keeps mic active)", "wake", False)
        checkbox(c3, "Mute spoken replies", "mute_replies", False)
        checkbox(c3, "Wait 1.25s after voice before executing (click transcript to edit)", "edit_grace_enabled", False)
        checkbox(c3, "Preview speech only (no actions)", "voice_preview", False)
        checkbox(c3, "Conversation captions only (no actions)", "duo", False)
        checkbox(c3, "Live Gemini captions during Gemini direct", "stream_preview", False)
        checkbox(c3, "Auto-fallback to gemini-4-live if v253-gemini-live-1 hits quota/1011", "v253_auto_fallback", True)
        checkbox(c3, "Allow Sarvam fallback (off by default)", "voice_sarvam", False)

        cp = section("PRIVACY & SECURITY SHIELD")
        checkbox(cp, "Strict Privacy Shield (hide chats/secrets from logs & cloud AI — voice actions work)", "privacy_shield", True)
        checkbox(cp, "Blind Messenger Mode (manual-only inside chats — disables voice click/search/message)", "privacy_blind_messengers", False)
        checkbox(cp, "Instant user takeover (Esc×2 kill-switch & yield when you click/type mid-action)", "ff_takeover_enabled", True)
        tk.Label(cp, text="Private / locked contacts (comma-separated — SkyDost won't open, search or message them)", bg=CARD, fg=SUB, font=("Segoe UI", 9), wraplength=540, justify="left").pack(anchor='w', pady=(6, 0))
        priv_contacts = tk.Entry(cp, width=48, bg=INP, fg=FG, insertbackground=ACC, relief='flat')
        priv_contacts.insert(0, prefs.get("privacy_private_contacts") or "")
        priv_contacts.pack(anchor='w', pady=(2, 6), ipady=4)
        priv_contacts.bind("<FocusOut>", lambda e: prefs.set("privacy_private_contacts", priv_contacts.get()))
        tk.Label(cp, text="Manual-only blocked apps/sites (comma-separated, e.g. hdfc, phonepe, bitwarden)", bg=CARD, fg=SUB, font=("Segoe UI", 9), wraplength=540, justify="left").pack(anchor='w')
        priv_apps = tk.Entry(cp, width=48, bg=INP, fg=FG, insertbackground=ACC, relief='flat')
        priv_apps.insert(0, prefs.get("privacy_blocked_apps") or "")
        priv_apps.pack(anchor='w', pady=(2, 4), ipady=4)
        priv_apps.bind("<FocusOut>", lambda e: prefs.set("privacy_blocked_apps", priv_apps.get()))

        c4 = tk.Frame(win, bg=BG, pady=8)
        c4.pack(fill='x')
        sample = tk.StringVar(win, value="")
        tk.Label(win, textvariable=sample, bg=BG, fg=SUB, font=("Segoe UI", 9)).pack(anchor='w')
        def sample_voice():
            if runner.status != 'Ready': return
            runner.speaker.stop()
            sample.set("Playing English sample…")
            runner.speaker.say(dict(lang="en", answer="Hello. I am SkyDost AI Agent. Ready for your command."), "done", test=True)
        def sample_telugu():
            if runner.status != 'Ready': return
            runner.speaker.stop()
            sample.set('Playing Telugu sample…')
            runner.speaker.say(dict(lang='te', answer='నమస్కారం. నేను స్కై దోస్త్. మీకు ఎలా సహాయం చేయగలను?'), 'done', test=True)
        def save_names():
            prefs.set("voice_names", names.get())
            prefs.set("privacy_private_contacts", priv_contacts.get())
            prefs.set("privacy_blocked_apps", priv_apps.get())
            dialog.destroy()
        tk.Button(c4, text='Test Telugu voice', command=sample_telugu, bg=INP, fg=FG, relief='flat', padx=12, pady=6, cursor='hand2').pack(side='left', padx=(0, 8))
        tk.Button(c4, text="Test English voice", command=sample_voice, bg=INP, fg=FG, relief='flat', padx=12, pady=6, cursor='hand2').pack(side='left', padx=(0, 8))
        tk.Button(c4, text="Save & Close", command=save_names, bg='#10b981', fg='#052e16', font=("Segoe UI", 9, "bold"), relief='flat', padx=16, pady=6, cursor='hand2').pack(side='right')
        dialog.bind("<Destroy>", lambda e: setattr(dock, "animation_paused", False) if e.widget is dialog else None)
        dialog.protocol("WM_DELETE_WINDOW", save_names)

    from .skydive_compat import InkMarks, MarkBox, ink_color as _skydive_hex
    _ink_marks = InkMarks()
    _ink_win = [None]
    def _clear_ink():
        _ink_marks.clear()
        if _ink_win[0] is not None:
            try: _ink_win[0].destroy()
            except Exception: pass
            _ink_win[0] = None
    def _render_ink():
        _ink_marks.prune(time.monotonic())
        items = _ink_marks.items()
        if not items:
            _clear_ink(); return
        if _ink_win[0] is None:
            w = tk.Toplevel(root); w.withdraw(); w.overrideredirect(True)
            w.attributes('-topmost', True)
            w.configure(bg='#010203')
            if root.tk.call('tk', 'windowingsystem') == 'win32':
                w.attributes('-transparentcolor', '#010203')
            sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
            w.geometry(f'{sw}x{sh}+0+0')
            cv = tk.Canvas(w, bg='#010203', highlightthickness=0, bd=0)
            cv.pack(fill='both', expand=True)
            w._cv = cv
            w.update_idletasks()
            try:
                u = ctypes.windll.user32
                h = ctypes.c_void_p(u.GetParent(w.winfo_id()) or w.winfo_id())
                u.SetWindowLongW(h, -20, u.GetWindowLongW(h, -20) | 0x08000000 | 0x80 | 0x20)
            except Exception:
                pass
            w.deiconify()
            _ink_win[0] = w
        cv = _ink_win[0]._cv
        cv.delete('all')
        for m in items:
            col = _skydive_hex(m.get('color'), 'white' if m.get('text') else 'blue')
            xy = m.get('xy') or []
            if m.get('text') and len(xy) >= 2:
                cv.create_text(xy[0], xy[1], text=m['text'], fill=col, font=('Segoe UI', -max(14, int(m.get('size', 24))), 'bold'), anchor='nw')
            elif len(xy) >= 4:
                cv.create_line(*xy, fill=col, width=max(2, int(m.get('size', 4))), capstyle='round', joinstyle='round')
        nxt = _ink_marks.next_expiry()
        if nxt is not None:
            delay_ms = max(80, int((nxt - time.monotonic()) * 1000) + 20)
            root.after(delay_ms, _render_ink)
    def _handle_ink(data):
        if data.get('clear'):
            _clear_ink(); return
        now = time.monotonic()
        if data.get('text') and len(data.get('xy') or []) >= 2:
            x, y = data['xy'][0], data['xy'][1]
            _ink_marks.add_caption(data, MarkBox(x, y, x + 220, y + 40), now)
        else:
            _ink_marks.add_stroke(data, now)
        _render_ink()
    badges=[]
    def numbers(items):
        for badge in badges:badge.destroy()
        badges.clear()
        import ctypes
        for n,(l,t,r,b) in items:
            badge=tk.Toplevel(root);badge.withdraw();badge.overrideredirect(True)
            badge.attributes('-topmost',True)
            tk.Label(badge,text=str(n),bg='#7c3aed',fg='#ffffff',font=('Segoe UI',-15,'bold'),highlightthickness=2,highlightbackground='#38bdf8').pack(fill='both',expand=True)
            badge.update_idletasks()
            u=ctypes.windll.user32
            h=ctypes.c_void_p(u.GetParent(badge.winfo_id()) or badge.winfo_id())
            u.SetWindowLongW(h,-20,u.GetWindowLongW(h,-20)|0x08000000|0x80|0x20)
            badge.deiconify()
            u.SetWindowPos(h,-1,int(l),int(t),max(30,len(str(n))*14+10),27,0x10)
            badges.append(badge)
        if badges:
            first=badges[0]
            root.after(30000,lambda:numbers([]) if badges and badges[0] is first else None)
    from .interrupt_guard import UserInputMonitor
    _input_mon = UserInputMonitor(
        on_takeover=lambda _why: events.put(('sys_stop', {'reason': _why})),
        on_kill=lambda _why: events.put(('sys_stop', {'reason': _why})),
        enabled=bool(prefs.get('ff_takeover_enabled', True)),
    )
    if prefs.get('ff_takeover_enabled', True):
        _input_mon.start()
    _v253_ctrl_ref = [None]
    def _v253_dispatch(cmds, raw_text):
        for cmd in cmds:
            if dock.closed:
                return
            if cmd.kind == "done":
                if cmd.text:
                    events.put(("v253_transcript", {"text": cmd.text, "has_cmd": False}))
                continue
            if cmd.kind == "label":
                events.put(("agent_step", {"text": cmd.text}))
                continue
            if cmd.kind == "wait":
                time.sleep(max(0, min(5000, int(cmd.text or "0"))) / 1000.0)
                continue
            if cmd.kind in ("stop", "hangup"):
                events.put(("v253_stop_req", {}))
                return
            t = runner.submit(cmd.text, "v253_live")
            t.data["v253_live"] = True
            runner.wait_idle(60)
            if cmd.wait_window:
                time.sleep(0.08)
    def _v253_tool(command):
        if dock.closed:
            return {"outcome": "failed"}
        task = runner.submit(command, "v253_live")
        task.data["v253_live"] = True
        while not task.finished and not dock.closed:
            time.sleep(0.02)
        return {"outcome": task.data.get("outcome", "failed")}
    _v253_ctrl = V253LiveController(
        on_tool=_v253_tool,
        get_api_key_fn=lambda: resolve_gemini_key(keys),
        on_commands=_v253_dispatch,
        on_event=lambda k, d: events.put((k, d)),
        play_audio=not bool(prefs.get("mute_replies", False)),
    )
    _v253_ctrl_ref[0] = _v253_ctrl
    _v253_fallback_once = [False]
    def shutdown():
        try:
            _v253_ctrl.stop()
            _input_mon.stop()
            wake.stop()
            monitor.stop()
            runner.shutdown()
            if hasattr(platform, 'release_modifiers'): platform.release_modifiers()
        finally:
            root.destroy()

    asst.edit_grace=True
    dock=Dock(root,runner,recorder,export,settings,shutdown,prefs=prefs)  # rc29 avatar: prefs for reduced-motion/pos
    dock.sleep_mic=wake.stop
    dock.events_pending=lambda:not events.empty()  # rc29 avatar: events before animation
    def _v253_toggle():
        if prefs.get("voice_model") != V253_MODEL_ID or prefs.get("duo") or prefs.get("voice_preview"):
            return False
        if _v253_fallback_once[0]:
            _v253_fallback_once[0] = False
            return False
        if _v253_ctrl.active:
            _v253_ctrl.stop()
            dock.motion.set('Rest', time.monotonic())
            dock.notice('Gemini Live paused. Double-click or Ctrl+Shift+Space to talk.')
            return True
        if runner.status != 'Ready':
            return True
        _v253_ctrl.play_audio = not bool(prefs.get("mute_replies", False))
        wake.stop()
        runner.speaker.stop()
        if not _v253_ctrl.start(mic=True):
            if prefs.get("v253_auto_fallback", True):
                dock.notice("GEMINI_API_KEY missing for v253-gemini-live-1 — using fallback voice mode.")
                return False
            dock.notice(_v253_ctrl.last_error or "Could not start Gemini Live.")
        return True
    dock.v253_toggle = _v253_toggle
    dock.v253_stop = _v253_ctrl.stop
    def standby():
        if dock.closed:return
        if not prefs.get("wake"):
            if wake.proc:wake.stop()
            wake.failed=False
        elif not _v253_ctrl.active and runner.status=='Ready' and not dock.box and runner.speaker.proc is None and not any(w is not dock.card and w is not dock.context_win and w not in dock.frame_windows and w not in badges and isinstance(w,tk.Toplevel) and w.winfo_viewable() for w in root.winfo_children()):
            wake.arm()
        elif wake.proc:wake.stop()
        root.after(400,standby)
    root.after(1200,standby)
    dock.hide_badges=lambda:(numbers([]), _clear_ink())
    def cancel_choices():
        asst.s.numbers=None
        asst.s.person_pending=None
        asst.s.pending=None
    dock.cancel_choices=cancel_choices
    def poll_escape(down=False):
        if dock.closed:return
        pressed=bool(ctypes.windll.user32.GetAsyncKeyState(27)&0x8000)
        if pressed and not down:dock.escape()
        root.after(25,lambda:poll_escape(pressed))
    poll_escape()

    # Ctrl+Shift+Space anywhere = talk to SkyDost (RC3)
    def _hotkey_thread():
        try:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.windll.user32
            MOD_CONTROL, MOD_SHIFT, VK_SPACE, WM_HOTKEY = 0x2, 0x4, 0x20, 0x0312
            if not user32.RegisterHotKey(None, 1, MOD_CONTROL | MOD_SHIFT, VK_SPACE):
                events.put(("sys", {"text": "Ctrl+Shift+Space is used by another app; "
                                            "double-click the avatar."}))
                return
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY:
                    events.put(("hotkey", {}))
        except Exception:
            pass
    import threading as _th
    _th.Thread(target=_hotkey_thread, daemon=True, name="skydost-hotkey").start()

    def pump():
        if dock.closed:return
        try:
            for _ in range(64):
                kind,data=events.get_nowait()
                if kind in ('partial','agent_step','transcript') and 'id' in data and (not runner.current or runner.current.id!=data['id']):continue
                if kind=='wake':
                    if data['token']==wake.token and runner.status=='Ready' and prefs.get('wake') and runner.speaker.proc is None:dock.mic()
                elif kind=='wake_error':dock.notice("Local wake unavailable. Double-click or press Ctrl+Shift+Space.")
                elif kind=='sys_stop':
                    if runner.status == 'Working':
                        dock.stop()
                        dock.notice('Paused — ' + str(data.get('reason') or 'user input detected'))
                elif kind=='ink':
                    _handle_ink(data)
                elif kind=='badges':
                    numbers(data['items'])
                    dock.set_choices(data.get('labels', []))
                elif kind=='followup':
                    if data['gen']==runner.speaker.generation and prefs.get("conversation") and runner.status=='Ready' and not dock.box and not dock.motion.stopped and not prefs.get('duo') and not any(w is not dock.card and w not in badges and isinstance(w,tk.Toplevel) and w.winfo_viewable() for w in root.winfo_children()):
                        dock.mic()
                elif kind=='speech_note':
                    if runner.status=='Ready':dock.notice(data['text'])
                elif kind=='v253_stop_req':
                    _v253_ctrl.stop()
                    dock.motion.set('Rest', time.monotonic())
                elif kind=='v253_error':
                    _cat = data.get('category', 'error')
                    _msg = str(data.get('message') or '')[:140]
                    diag.note({}, ui_note=f"v253_error({_cat}): {_msg}")
                    if _cat in ('usage_limit', 'access', 'entitlement') and prefs.get('v253_auto_fallback', True):
                        _v253_fallback_once[0] = True
                        dock.notice(f"Gemini Live ({_cat}) — next Mic press uses fallback voice (gemini-4-live / Groq / Local).")
                    else:
                        dock.notice(f"Gemini Live {_cat}: {_msg}")
                elif kind=='sys':
                    diag.note({},ui_note=data.get('text',''))
                else:dock.event(kind,data)
        except queue.Empty:
            pass
        except Exception as exc:
            diag.note({},ui_error=str(exc))
        finally:
            if not dock.closed:
                _input_mon.enabled = bool(prefs.get('ff_takeover_enabled', True))
                _input_mon.armed = (runner.status == 'Working')
                if _v253_ctrl.active and runner.status=='Ready' and events.empty():
                    dock.motion.set('Listening',time.monotonic())
                elif runner.status=='Ready' and events.empty():
                    dock.motion.set('Rest',time.monotonic())
                    dock.voice_bars.reset()
                root.after(26,pump)
    pump()
    root.protocol("WM_DELETE_WINDOW",dock.quit)
    root.mainloop()
    return 0
