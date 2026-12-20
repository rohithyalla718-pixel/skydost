"""SkyDost panel (Tkinter - ships with Python, no extra GUI install)."""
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
COLORS = {"Ready": "#1f9d55", "Listening": "#2b6cb0", "Working": "#d69e2e"}
STATUS_TEXT = {"Working": "SkyDost is Working.........", "Listening": "Listening...", "Ready": "Ready"}


def run() -> int:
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
    platform = WindowsPlatform()
    monitor = LiveMonitor(platform, prefs,
                          on_change=lambda st: events.put(("live", {})))
    asst = Assistant(platform, LLM(keys), Transcriber(keys), recorder, prefs,
                     Session(), monitor=monitor)
    monitor.start()
    runner = Runner(asst, diag, lambda k, d: events.put((k, d)))

    root = tk.Tk()
    root.title(f"SkyDost {__version__}")
    root.geometry("460x560")
    root.minsize(380, 440)
    root.attributes("-topmost", bool(prefs.get("rc2_topmost")))
    try:
        root.iconbitmap(str(ASSETS / "skydost.ico"))
    except Exception:
        pass
    root.report_callback_exception = lambda *a: diag.note({}, ui_error=str(a[1]))

    head = tk.Frame(root, padx=10, pady=8); head.pack(fill="x")
    try:
        img = tk.PhotoImage(file=str(ASSETS / "skydost-icon.png"))
        img = img.subsample(max(1, img.width() // 40))
        tk.Label(head, image=img).pack(side="left"); root._img = img
    except Exception:
        pass
    tk.Label(head, text="SkyDost", font=("Segoe UI", 15, "bold")).pack(side="left", padx=8)
    chip = tk.Label(head, text="Ready", fg="white", bg=COLORS["Ready"],
                    font=("Segoe UI", 10, "bold"), padx=12, pady=3)
    chip.pack(side="right")

    live = tk.Label(root, text="Live: monitoring your laptop...",
                    font=("Segoe UI", 9), fg="#4a5568", anchor="w", padx=12)
    live.pack(fill="x")
    log = tk.Text(root, wrap="word", state="disabled", font=("Segoe UI", 10),
                  padx=10, pady=8, relief="flat", bg="#f7f7f8")
    log.pack(fill="both", expand=True, padx=10)
    for tag, col in (("you", "#2b6cb0"), ("done", "#1f9d55"), ("failed", "#c53030"),
                     ("question", "#b7791f"), ("sys", "#718096")):
        log.tag_config(tag, foreground=col)
    log.tag_config("b", font=("Segoe UI", 10, "bold"))

    def put(prefix: str, text: str, tag: str) -> None:
        log.config(state="normal")
        log.insert("end", prefix, (tag, "b")); log.insert("end", text + "\n\n", (tag,))
        log.config(state="disabled"); log.see("end")

    bar = tk.Frame(root, padx=10, pady=8); bar.pack(fill="x")
    entry = tk.Entry(bar, font=("Segoe UI", 11)); entry.pack(side="left", fill="x", expand=True, ipady=4)
    entry.focus_set()

    def send(_e=None) -> None:
        text = entry.get().strip()
        if not text:
            return
        entry.delete(0, "end")
        put("You: ", text, "you")
        runner.submit(text, "typed")

    def mic() -> None:
        if runner.status == "Listening":
            recorder.finish.set(); return
        put("Listening...", "", "sys")
        runner.submit(None, "voice")

    def export() -> None:
        try:
            have = ", ".join(keys.available()) or "none"
            p = diag.export(extra=f"Keys saved for: {have}   (key values are never exported)")
            put("Diagnostic log saved: ", str(p), "sys")
            try:
                subprocess.Popen(["explorer", "/select,", str(p)])
            except OSError:
                pass
        except OSError as exc:
            put("Could not save the log: ", str(exc), "failed")

    def settings() -> None:
        win = tk.Toplevel(root); win.title("SkyDost settings"); win.geometry("420x430")
        win.transient(root)
        tk.Label(win, text="Free AI keys (saved on this PC only)", font=("Segoe UI", 10, "bold")).pack(pady=(12, 4))
        status = tk.Label(win, justify="left", font=("Consolas", 9))
        status.pack()

        def refresh() -> None:
            lines = []
            for p in PROVIDERS:
                k = keys.get(p)
                lines.append(f"{p:<11} {'••••' + k[-4:] if k else 'not set'}")
            status.config(text="\n".join(lines))
        refresh()
        row = tk.Frame(win); row.pack(pady=10)
        prov = ttk.Combobox(row, values=PROVIDERS, width=11, state="readonly"); prov.set("gemini")
        prov.pack(side="left", padx=4)
        ent = tk.Entry(row, width=30, show="•"); ent.pack(side="left", padx=4)

        def save() -> None:
            k = clean_key(ent.get())
            if len(k) < 16:
                messagebox.showwarning("SkyDost", "That key looks too short.", parent=win); return
            p = detect_provider(k) or prov.get()
            where = keys.set(p, k); ent.delete(0, "end"); refresh()
            messagebox.showinfo("SkyDost", f"Saved {p} key ({where}).", parent=win)
        tk.Button(win, text="Save key", command=save).pack()
        tk.Label(win, text="Exact Chrome profile (LinkedIn signed in here)",
                 font=("Segoe UI", 10, "bold")).pack(pady=(14, 2))
        try:
            profs = platform.chrome_profiles()
        except Exception:
            profs = []
        labels = ["Auto (signed-in profile)"] + [
            f"{p.name or p.directory} ({p.directory})" for p in profs]
        prof_box = ttk.Combobox(win, values=labels, width=34, state="readonly")
        cur = str(prefs.get("rc3_chrome_profile") or "")
        prof_box.set(next((labels[i + 1] for i, p in enumerate(profs)
                           if p.directory == cur), labels[0]))
        prof_box.pack()
        def save_profile(_e=None):
            i = prof_box.current()
            prefs.set("rc3_chrome_profile", profs[i - 1].directory if i > 0 else "")
        prof_box.bind("<<ComboboxSelected>>", save_profile)
        st = tk.BooleanVar(value=bool(prefs.get("rc2_same_tab")))
        tk.Checkbutton(win, text="Open pages in the Chrome tab that is already open",
                       variable=st, command=lambda: prefs.set("rc2_same_tab", st.get())).pack(pady=(14, 0))
        mon = tk.BooleanVar(value=bool(prefs.get("rc4_monitor", True)))
        tk.Checkbutton(win, text="Live laptop monitoring (local only, passwords never read)",
                       variable=mon,
                       command=lambda: prefs.set("rc4_monitor", mon.get())).pack(pady=(10, 0))
        tp = tk.BooleanVar(value=bool(prefs.get("rc2_topmost")))
        tk.Checkbutton(win, text="Keep SkyDost on top", variable=tp,
                       command=lambda: (prefs.set("rc2_topmost", tp.get()),
                                        root.attributes("-topmost", tp.get()))).pack()

    entry.bind("<Return>", send)
    for text, cmd in (("Send", send), ("Mic", mic), ("Stop", runner.stop),
                      ("Export log", export), ("Settings", settings)):
        tk.Button(bar, text=text, command=cmd, padx=6).pack(side="left", padx=(4, 0))
    last_esc = [0.0]

    def esc(_e=None) -> None:
        if time.monotonic() - last_esc[0] < 1.0:
            runner.stop(); put("Stopped.", "", "sys")
        last_esc[0] = time.monotonic()
    root.bind("<Escape>", esc)


    # Ctrl+Shift+Space anywhere = talk to SkyDost (RC3)
    def _hotkey_thread():
        try:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.windll.user32
            MOD_CONTROL, MOD_SHIFT, VK_SPACE, WM_HOTKEY = 0x2, 0x4, 0x20, 0x0312
            if not user32.RegisterHotKey(None, 1, MOD_CONTROL | MOD_SHIFT, VK_SPACE):
                events.put(("sys", {"text": "Ctrl+Shift+Space is used by another app; "
                                            "use the Mic button."}))
                return
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY:
                    events.put(("hotkey", {}))
        except Exception:
            pass
    import threading as _th
    _th.Thread(target=_hotkey_thread, daemon=True, name="skydost-hotkey").start()

    put("SkyDost ready. ", "Ctrl+Shift+Space to talk. Try: Chrome open chey  |  LinkedIn open chey  |  Telugu songs play chey", "sys")
    if not keys.available():
        put("Tip: ", "add a free Gemini or Groq key in Settings for voice and answers.", "sys")

    def pump() -> None:
        try:
            while True:
                kind, d = events.get_nowait()
                if kind == "live":
                    live.config(text=monitor.context_line())
                elif kind == "status":
                    s = d["status"]; chip.config(text=STATUS_TEXT.get(s, s), bg=COLORS.get(s, "#555"))
                elif kind == "hotkey":
                    mic()
                elif kind == "sys":
                    put("Note: ", d["text"], "sys")
                elif kind == "heard":
                    put("Heard: ", d["text"], "you")
                elif kind == "result":
                    tag = d["outcome"]
                    label = {"done": "Done: ", "failed": "Failed: ", "question": "Question: "}[tag]
                    msg = d["message"]
                    if msg.startswith("Failed: "):
                        msg = msg[8:]
                    put(label, msg, tag)
        except queue.Empty:
            pass
        except Exception as exc:  # never let a display error stop the panel
            diag.note({}, ui_error=str(exc))
        finally:
            root.after(80, pump)

    pump()
    root.protocol("WM_DELETE_WINDOW", lambda: (monitor.stop(), runner.shutdown(), root.destroy()))
    root.mainloop()
    return 0
