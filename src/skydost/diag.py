"""Diagnostics: every command leaves one record that says what was heard,
what it was understood as, each step with its duration, where it waited,
and exactly why it ended.  One click exports it as a readable text file."""
from __future__ import annotations

import json
import re

def redact(s):
    from .privacy import redact_text
    return redact_text(s)

import os
import platform
import sys
import threading
import time
from collections import deque
from pathlib import Path

HOME = Path.home() / ".skydost"


class Diag:
    def __init__(self, log_dir: Path | None = None, keep: int = 300) -> None:
        self.dir = Path(log_dir) if log_dir else HOME / "logs"
        self._lock = threading.Lock()
        self._recent: deque[dict] = deque(maxlen=keep)
        self._seq = 0
        self.write_files = True

    # -- record lifecycle -------------------------------------------------
    def begin(self, source: str, heard: str) -> dict:
        with self._lock:
            self._seq += 1
            rec = {"id": self._seq, "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                   "t0": time.monotonic(), "source": source, "heard": heard,
                   "normalized": "", "intent": None, "steps": [],
                   "outcome": None, "message": "", "ended_by": None,
                   "waited_on": None, "seconds": None}
            self._recent.append(rec)
            return rec

    def note(self, rec: dict, **fields) -> None:
        with self._lock:
            rec.update(fields)

    def step(self, rec: dict, name: str, status: str, seconds: float,
             note: str = "") -> None:
        with self._lock:
            rec["steps"].append({"step": name, "status": status,
                                 "sec": round(seconds, 2), "note": note})

    def finish(self, rec: dict, outcome: str, message: str, ended_by: str,
               waited_on: str | None = None) -> None:
        with self._lock:
            from .privacy import redact_message_for_log
            rec.update(outcome=outcome, message=redact_message_for_log(message), ended_by=ended_by,
                       waited_on=waited_on,
                       seconds=round(time.monotonic() - rec["t0"], 2))
            line = {k: v for k, v in rec.items() if k != "t0"}
        if self.write_files:
            try:
                self.dir.mkdir(parents=True, exist_ok=True)
                path = self.dir / f"skydost-{time.strftime('%Y%m%d')}.jsonl"
                with open(path, "a", encoding="utf-8") as fh:
                    fh.write(redact(json.dumps(line, ensure_ascii=False)) + "\n")
            except OSError:
                pass

    # -- export ------------------------------------------------------------
    def recent(self, n: int = 50) -> list[dict]:
        with self._lock:
            return [dict(r) for r in list(self._recent)[-n:]]

    def render(self, n: int = 60, extra: str = "") -> str:
        lines = ["SkyDost diagnostic log", "=" * 60,
                 f"Exported : {time.strftime('%Y-%m-%d %H:%M:%S')}",
                 f"Python   : {sys.version.split()[0]} ({platform.platform()})",
                 f"Frozen   : {bool(getattr(sys, 'frozen', False))}"]
        if extra:
            lines.append(extra)
        lines.append("")
        recs = self.recent(n)
        if not recs:
            lines.append("(no commands recorded yet)")
        for r in recs:
            ctx = r.get("screen") or {}
            prof = r.get("chrome_profile") or {}
            lines += [f"--- #{r['id']}  {r['ts']}  [{r['source']}]",
                      f"context    : app={ctx.get('app') or 'unavailable'} profile={prof.get('name') or ctx.get('chrome_profile_name') or 'unavailable'} "
                      f"({prof.get('directory') or 'unavailable'}) tab={ctx.get('tab_url') or 'not exposed'} "
                      f"title={ctx.get('tab_title','')!r} via {ctx.get('source','')}",
                      f"live       : {r.get('live_context') or 'Live: waiting for the foreground window'}",
                      f"heard      : {r['heard']!r}",
                      f"normalized : {r['normalized']}",
                      f"intent     : {json.dumps(r['intent'], ensure_ascii=False)}"]
            if r.get("source")=="voice":
                lines.append("voice      : requested={} actual={} language={} decision={}".format(
                    r.get("voice_model","unknown"),r.get("voice_provider","unknown"),
                    r.get("speech_language","unknown"),r.get("voice_decision","no transcript")))
                lines.append("fallbacks  : "+", ".join(r.get("voice_fallbacks",[])) if r.get("voice_fallbacks") else "fallbacks  : none")
                lines.append("mic        : "+json.dumps(r.get("audio_stats",{})))
            if r["steps"]:
                slow = max(r["steps"], key=lambda item:item["sec"])
                lines.append(f"longest step: {slow['step']} ({slow['sec']:.2f}s)")
            for s in r["steps"]:
                lines.append(f"  step {s['step']:<22} {s['status']:<8} "
                             f"{s['sec']:>6.2f}s  {s['note']}")
            lines += [f"outcome    : {r['outcome']}  ({(r['seconds'] or 0)}s)",
                      f"message    : {r['message']}",
                      f"ended by   : {r['ended_by']}"
                      + (f"   waited on: {r['waited_on']}" if r["waited_on"] else ""),
                      ""]
        return redact("\n".join(lines))

    def export(self, dest_dir: Path | None = None, extra: str = "") -> Path:
        candidates = [dest_dir] if dest_dir else []
        candidates += [Path.home() / "Desktop", HOME]
        text = self.render(extra=extra)
        if not self.recent() and self.dir.exists():
            files=sorted(self.dir.glob("skydost-*.jsonl"))
            if files:
                with files[-1].open(encoding="utf-8",errors="replace") as handle:
                    text+="\nRecent local diagnostics\n"+redact("".join(deque(handle,maxlen=60)))
        name = f"SkyDost-diagnostics-{time.strftime('%Y%m%d-%H%M%S')}.txt"
        last: Exception | None = None
        for d in candidates:
            try:
                d = Path(d)
                d.mkdir(parents=True, exist_ok=True)
                p = d / name
                p.write_text(text, encoding="utf-8")
                return p
            except OSError as exc:
                last = exc
        raise OSError(f"could not write diagnostics: {last}")
