"""Command line entry point:  python -m skydost.cli [--execute] "task" """

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import sys

from .actions import parse_action
from .safety import risk_reason

DEMO_ACTIONS = [
    {"type": "key", "key": "win+r", "reason": "open Run dialog"},
    {"type": "type", "text": "notepad", "reason": "type app name"},
    {"type": "key", "key": "enter", "reason": "launch Notepad"},
    {"type": "type", "text": "hello mowa", "reason": "type the note"},
    {"type": "done", "reason": "note typed"},
]


def demo(task: str) -> None:
    print(f"Demo task: {task}")
    print("(offline, no API key, mouse will NOT move)\n")
    for raw in DEMO_ACTIONS:
        action = parse_action(json.dumps(raw))
        risk = risk_reason(action, task)
        flag = f"  [RISKY: {risk}]" if risk else ""
        print(f"  -> {action.describe()}{flag}")
    print("\nDemo OK. Set SKYDOST_API_KEY + SKYDOST_MODEL for the real loop.")


def check() -> None:
    """Report the local setup. Prints whether keys are set, never values."""
    print(f"Python   : {sys.version.split()[0]} ({sys.executable})")
    print(f"Platform : {platform.system()} {platform.release()}")
    for module, label in [("mss", "screenshot"), ("PIL", "Pillow"),
                          ("pyautogui", "mouse/keyboard")]:
        found = importlib.util.find_spec(module) is not None
        print(f"{label:9}: {'installed' if found else 'NOT installed'}")
    for var in ("SKYDOST_API_KEY", "SKYDOST_MODEL", "SKYDOST_BASE_URL"):
        print(f"{var:18}: {'set' if os.environ.get(var) else 'not set'}")
    print("\nCheck OK. Demo needs none of the optional packages above.")


def main() -> None:
    parser = argparse.ArgumentParser(prog="skydost")
    parser.add_argument("task", nargs="?", default="Notepad open chesi hello type chey",
                        help="what to do, in Telugu/Hinglish/English")
    parser.add_argument("--execute", action="store_true",
                        help="actually control the PC (default: dry-run)")
    parser.add_argument("--max-steps", type=int, default=15)
    parser.add_argument("--approve", choices=["terminal", "hotkey"],
                        default="terminal",
                        help="hotkey = F8 approve / F9 stop, focus stays on target app")
    parser.add_argument("--countdown", type=int, default=3,
                        help="seconds after approval to refocus the target app")
    parser.add_argument("--demo", action="store_true",
                        help="offline demo of the action pipeline")
    parser.add_argument("--check", action="store_true",
                        help="report Python/packages/env setup (no secrets shown)")
    parser.add_argument("--voice", action="store_true",
                        help="listen to the microphone for the task (Telugu/English)")
    parser.add_argument("--local-first", action="store_true",
                        help="run instant local sequence if it matches, else model")
    parser.add_argument("--local", action="store_true",
                        help="try instant local commands first (no model call)")
    args = parser.parse_args()
    if args.voice:
        from .voice import listen

        for attempt in range(1, 4):
            try:
                args.task = listen()
                break
            except RuntimeError as exc:
                print(exc, flush=True)
                if attempt == 3:
                    raise
                print("Malli try cheddam mowa...", flush=True)
        print(f"Voice lo vinnadi: {args.task!r}", flush=True)

    if args.check:
        check()
        return
    if args.demo:
        demo(args.task)
        return
    if args.local:
        from .local_commands import parse_local

        actions = parse_local(args.task)
        if actions is None:
            print("No local command matched; this needs the vision model.")
            return
        for action in actions:
            print(f"  -> {action.describe()}")
        print("Local plan only (no model call). Execution needs --execute flow.")
        return

    if args.local_first:
        from .local_commands import parse_local

        actions = parse_local(args.task)
        if actions is not None:
            print("Local sequence match ayindi — model call ledu, quota ledu.")
            from .agent import execute as run_action
            from .safety import risk_reason
            import time as _time

            ask = input
            if args.approve == "hotkey":
                from .approval import hotkey_ask
                ask = hotkey_ask
            for action in actions:
                print(f"  -> {action.describe()}", flush=True)
                if action.type == "done":
                    break
                if not args.execute:
                    continue
                answer = ask("Execute this action?")
                if not (answer is True or str(answer).strip().lower() == "y"):
                    print("Skipped by user.")
                    return
                if args.countdown > 0:
                    print(f"  {args.countdown}s lo target app click chey...")
                    _time.sleep(args.countdown)
                run_action(action)
                _time.sleep(1.5)
            print("Local sequence ayipoyindi mowa.")
            return

    from .agent import run
    from .providers import Provider

    ask = input
    if args.approve == "hotkey":
        from .approval import hotkey_ask
        ask = hotkey_ask
    run(args.task, Provider(), execute_actions=args.execute,
        max_steps=args.max_steps, countdown=args.countdown, ask=ask)


if __name__ == "__main__":
    main()
