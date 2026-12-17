"""The agent loop: screenshot -> one action -> approve -> execute -> repeat."""

from __future__ import annotations

import io
import time

from .actions import Action, parse_action
from .safety import risk_reason


def take_screenshot() -> bytes:
    """PNG bytes of the primary monitor (requires the [windows] extras)."""
    import mss  # type: ignore
    from PIL import Image  # type: ignore

    with mss.mss() as sct:
        shot = sct.grab(sct.monitors[1])
        image = Image.frombytes("RGB", shot.size, shot.rgb)
    image.thumbnail((1280, 1280))  # smaller = fewer tokens, faster
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def execute(action: Action) -> None:
    """Run one approved action with PyAutoGUI (failsafe stays ON)."""
    import pyautogui  # type: ignore

    pyautogui.FAILSAFE = True  # slam mouse to top-left corner to abort
    width, height = pyautogui.size()

    def px(x: int, y: int) -> tuple[int, int]:
        return int(x / 1000 * width), int(y / 1000 * height)

    if action.type == "click":
        pyautogui.click(*px(action.x, action.y))
    elif action.type == "double_click":
        pyautogui.doubleClick(*px(action.x, action.y))
    elif action.type == "right_click":
        pyautogui.rightClick(*px(action.x, action.y))
    elif action.type == "open_url":
        import webbrowser
        webbrowser.open(action.text)
    elif action.type == "launch":
        import os
        import subprocess
        target = action.text
        if target.startswith("explorer "):
            subprocess.Popen(["explorer.exe", target.split(" ", 1)[1]])
        elif ":" in target and not target[1:3] == ":\\":
            os.startfile(target)  # protocol: whatsapp:, ms-settings:, ...
        else:
            subprocess.Popen([target], shell=True)
    elif action.type == "type":
        pyautogui.typewrite(action.text, interval=0.01)
    elif action.type == "key":
        key_map = {"win": "winleft", "windows": "winleft", "cmd": "winleft",
                   "escape": "esc", "return": "enter"}
        keys = [key_map.get(k.strip(), k.strip())
                for k in action.key.split("+")]
        pyautogui.hotkey(*keys) if len(keys) > 1 else pyautogui.press(keys[0])
    elif action.type == "scroll":
        pyautogui.scroll(action.amount * 100, *px(action.x, action.y))
    elif action.type == "wait":
        time.sleep(2)


def run(task: str, provider, execute_actions: bool = False,
        max_steps: int = 15, ask=input, countdown: int = 3,
        sleep=time.sleep) -> list[str]:
    history: list[str] = []
    for step in range(1, max_steps + 1):
        print(f"[{step}/{max_steps}] screenshot teesi model ki pampisthunna...",
              flush=True)
        screenshot = take_screenshot()
        action = parse_action(provider.next_action(task, screenshot, history))
        print(f"[{step}/{max_steps}] {action.describe()}", flush=True)
        if history[-2:] == [action.describe()] * 2:
            print("Same action 3 times — loop ani aapesthunna mowa.")
            break
        history.append(action.describe())

        if action.type == "done":
            print("Task complete.")
            break
        if not execute_actions:
            print("  dry-run: not executed. Re-run with --execute to act.")
            break

        risk = risk_reason(action, task)
        if risk:
            prompt = f"WARNING: this action {risk}. Type YES to execute: "
            answer = ask(prompt)
            approved = answer is True or str(answer).strip() == "YES"
        else:
            answer = ask("Execute this action?")
            approved = answer is True or str(answer).strip().lower() == "y"
        if not approved:
            print("Skipped by user.")
            break
        if countdown > 0:
            # Approval happens in the terminal, so give the user a moment
            # to click back into the target app before typing/clicking.
            print(f"  {countdown}s lo target app click chey "
                  "(avakaram lekapothe alaage unchu)...")
            sleep(countdown)
        execute(action)
        sleep(1.5)  # let the UI settle before the next screenshot
    else:
        print(f"Stopped at max steps ({max_steps}).")
    return history
