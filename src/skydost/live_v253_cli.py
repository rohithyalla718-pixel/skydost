"""Standalone terminal Gemini Live (v2.5.3) voice loop wired directly to RC39 Assistant.

Run with:  python -m skydost.live_v253_cli  (or START_SKYDOST_LIVE_V253.bat)
Gives the exact same terminal feel as skydost_v2_5_3 with ALL RC39 capabilities:
PDF shortcuts, label-first switching, Keys-First -> Pointer-Navigate, CDP messaging,
YouTube playback check, and Windows Credential Manager / .env key lookup.
"""
from __future__ import annotations

import argparse
import sys
import time

from .assistant import Assistant, Session
from .diag import Diag
from .keys import KeyStore, Prefs
from .llm import LLM, Transcriber
from .monitor import LiveMonitor
from .runner import DONE, Runner
from .v253_voice import (
    LiveCmd,
    V253LiveController,
    check_env_key_shadow,
    resolve_gemini_key,
)
from .voice import Recorder


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="skydost.live_v253_cli")
    ap.add_argument("--no-audio-out", action="store_true", help="Disable live 24 kHz audio playback")
    ap.add_argument("--max-session-sec", type=int, default=600, help="Auto-stop cap in seconds")
    args = ap.parse_args(argv)

    if not sys.platform.startswith("win"):
        print("SkyDost live desktop control requires Windows.")
        return 2

    warn = check_env_key_shadow()
    if warn:
        print(f"[ENV WARN] {warn}", flush=True)

    from .platform_win import WindowsPlatform
    diag, keys, prefs = Diag(), KeyStore(), Prefs()
    recorder = Recorder()
    platform = WindowsPlatform()
    monitor = LiveMonitor(platform, prefs)
    asst = Assistant(platform, LLM(keys), Transcriber(keys), recorder, prefs, Session(), monitor=monitor)
    monitor.start()

    def _on_runner_event(kind: str, data: dict) -> None:
        if kind == "result":
            print(f"\n[RC40:{data.get('outcome')}] {data.get('message')}", flush=True)

    runner = Runner(asst, diag, _on_runner_event)

    def _dispatch_cmds(cmds: list[LiveCmd], raw_text: str) -> None:
        for cmd in cmds:
            if cmd.kind == "done":
                if cmd.text:
                    print(f"\n[SkyDost] {cmd.text}", flush=True)
                continue
            if cmd.kind == "label":
                print(f"\n[Step] {cmd.text}", flush=True)
                continue
            if cmd.kind == "wait":
                time.sleep(max(0, min(5000, int(cmd.text or "0"))) / 1000.0)
                continue
            if cmd.kind in ("stop", "hangup"):
                ctrl.stop()
                return
            t = runner.submit(cmd.text, "v253_live")
            t.data["v253_live"] = True
            runner.wait_idle(60)
            if cmd.wait_window:
                time.sleep(0.25)

    def _on_live_event(kind: str, data: dict) -> None:
        if kind == "v253_transcript" and data.get("has_cmd") is False:
            print(f"\n[Live] {data.get('text')}", flush=True)
        elif kind == "fallback":
            print(f"[Live] {data.get('text')}", flush=True)
        elif kind == "v253_error":
            print(f"\n[Live error:{data.get('category')}] {data.get('message')}", flush=True)
        elif kind == "sys":
            print(f"\n[Live] {data.get('text')}", flush=True)

    ctrl = V253LiveController(
        get_api_key_fn=lambda: resolve_gemini_key(keys),
        on_commands=_dispatch_cmds,
        on_event=_on_live_event,
        play_audio=not args.no_audio_out,
        max_session_sec=int(args.max_session_sec),
    )

    if not ctrl.start(mic=True):
        print(ctrl.last_error or "Could not start Gemini Live session.")
        monitor.stop()
        runner.shutdown()
        return 1

    print("SkyDost RC40 continuous Gemini Live (v2.5.3) running. Press Ctrl+C to stop.", flush=True)
    try:
        while ctrl.active:
            time.sleep(0.2)
    except KeyboardInterrupt:
        print("\nStopping...", flush=True)
    finally:
        ctrl.stop()
        monitor.stop()
        runner.shutdown()
        if hasattr(platform, "release_modifiers"):
            platform.release_modifiers()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
