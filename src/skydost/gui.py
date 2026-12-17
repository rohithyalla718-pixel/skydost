"""SkyDost floating pill — Siri-style voice assistant overlay for Windows.

A small always-on-top pill sits at the bottom of the screen. Click the mic
(or press Ctrl+Shift+Space), speak in Telugu/English, and SkyDost runs the
task, asking Approve/Stop on the pill before every action. No terminal.
"""
from __future__ import annotations

import queue
import threading
import time
import tkinter as tk


class Pill:
    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.configure(bg="#111827")
        width, height = 460, 92
        x = (self.root.winfo_screenwidth() - width) // 2
        y = self.root.winfo_screenheight() - height - 70
        self.root.geometry(f"{width}x{height}+{x}+{y}")

        self.status = tk.Label(
            self.root, text="SkyDost ready mowa — mic click chesi matladu",
            bg="#111827", fg="#e5e7eb", font=("Segoe UI", 11), wraplength=430)
        self.status.pack(pady=(10, 4))

        row = tk.Frame(self.root, bg="#111827")
        row.pack()
        self.mic = tk.Button(row, text="🎙 Matladu", command=self.start_listen,
                             bg="#2563eb", fg="white", font=("Segoe UI", 11, "bold"),
                             relief="flat", padx=14, pady=4)
        self.mic.pack(side="left", padx=4)
        self.approve_btn = tk.Button(row, text="Approve", command=lambda: self.decide(True),
                                     bg="#16a34a", fg="white", relief="flat", padx=12, pady=4)
        self.stop_btn = tk.Button(row, text="Stop", command=lambda: self.decide(False),
                                  bg="#dc2626", fg="white", relief="flat", padx=12, pady=4)
        tk.Button(row, text="✕", command=self.root.destroy, bg="#374151",
                  fg="white", relief="flat", padx=8, pady=4).pack(side="left", padx=4)

        self.events: queue.Queue = queue.Queue()
        self.decision: queue.Queue = queue.Queue()
        self.root.bind_all("<Control-Shift-space>", lambda e: self.start_listen())
        self.root.after(100, self.poll)

    def set_status(self, text: str) -> None:
        self.events.put(("status", text))

    def decide(self, ok: bool) -> None:
        self.decision.put(ok)

    def poll(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "status":
                    self.status.config(text=payload)
                elif kind == "ask":
                    self.status.config(text=payload)
                    self.approve_btn.pack(side="left", padx=4)
                    self.stop_btn.pack(side="left", padx=4)
                elif kind == "hide_ask":
                    self.approve_btn.pack_forget()
                    self.stop_btn.pack_forget()
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def ask(self, prompt: str) -> bool:
        self.events.put(("ask", prompt))
        ok = self.decision.get()
        self.events.put(("hide_ask", None))
        return ok

    def start_listen(self) -> None:
        threading.Thread(target=self.worker, daemon=True).start()

    def worker(self) -> None:
        try:
            from .voice import listen
            from .local_commands import parse_local
            from .agent import execute

            self.set_status("Vintunna mowa... beep vachhaka matladu")
            task = listen()
            self.set_status(f"Vinnadi: {task}")
            actions = parse_local(task)
            if actions is None:
                self.set_status(
                    "Ee task local ga teliyadu mowa. Vision mode ki "
                    "terminal nunchi run chey, leda 'Notepad open chey' "
                    "lanti command cheppu.")
                return
            for action in actions:
                if action.type == "done":
                    break
                if not self.ask(f"Cheyyana? {action.describe()}"):
                    self.set_status("Aapesav mowa. Malli mic click chey.")
                    return
                time.sleep(1)
                execute(action)
                time.sleep(1.2)
            self.set_status("Ayipoyindi mowa! Malli matladalante mic click chey.")
        except Exception as exc:  # keep pill alive on any failure
            self.set_status(str(exc))


def main() -> None:
    Pill().root.mainloop()


if __name__ == "__main__":
    main()
