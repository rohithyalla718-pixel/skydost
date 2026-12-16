"""Global hotkey approval so approving never steals window focus.

Terminal approval forces the user to click the terminal, which moves
focus away from the target app (Run dialog, Notepad, ...) and typed
text lands in the terminal. Ctrl+Shift+Home = approve, Ctrl+Shift+End = stop, polled through
Win32 GetAsyncKeyState — no extra dependency.
"""

from __future__ import annotations

import time

VK_CONTROL = 0x11
VK_SHIFT = 0x10
VK_HOME = 0x24
VK_END = 0x23


def wait_hotkey(timeout: float = 600.0, poll: float = 0.05):
    """True on Ctrl+Shift+Home, False on Ctrl+Shift+End, None on timeout."""
    import ctypes

    user32 = ctypes.windll.user32  # type: ignore[attr-defined]

    def down(vk: int) -> bool:
        return bool(user32.GetAsyncKeyState(vk) & 0x8000)

    def combo(vk: int) -> bool:
        return down(VK_CONTROL) and down(VK_SHIFT) and down(vk)

    # Ignore keys already held when the prompt appears.
    while combo(VK_HOME) or combo(VK_END):
        time.sleep(poll)
    deadline = time.time() + timeout
    next_reminder = time.time() + 30
    while time.time() < deadline:
        if combo(VK_HOME):
            return True
        if combo(VK_END):
            return False
        if time.time() >= next_reminder:
            print("  ... Ctrl+Shift+Home kosam wait chesthunna mowa (Ctrl+Alt+S = stop)")
            next_reminder = time.time() + 30
        time.sleep(poll)
    return None


def hotkey_ask(prompt: str):
    print(f"{prompt}  [Ctrl+Shift+Home = approve, Ctrl+Shift+End = stop]  (terminal click cheyyaku)")
    result = wait_hotkey()
    if result is None:
        print("  10 nimishalu approval raaledu, anduke aagipoyindi mowa.")
    elif result is False:
        print("  Stop kottav, anduke aagipoyindi mowa.")
    return result
