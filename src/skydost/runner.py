"""Bounded commands with reusable step workers and revoked execution leases.

Timed-out Python threads cannot be killed. Their guarded input lease is revoked;
completed native calls cannot be undone. A replacement worker handles new work.
"""
from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass
from typing import Callable

DONE, FAILED, QUESTION = "done", "failed", "question"


@dataclass
class Result:
    outcome: str
    message: str


class StepTimeout(Exception):
    def __init__(self, name: str, seconds: float, what: str = "step") -> None:
        super().__init__(f"{name} did not finish within {seconds:.0f}s")
        self.step, self.seconds, self.what = name, seconds, what


class Cancelled(Exception):
    pass


class Task:
    def __init__(self, tid: int, text: str | None, source: str,
                 rec: dict, deadline_s: float) -> None:
        self.id = tid
        self.text = text            # None => voice task, text comes from mic
        self.source = source
        self.rec = rec
        self.cancel = threading.Event()
        self.finished = False
        self.started = 0.0
        self.deadline_s = deadline_s
        self.deadline = 0.0
        self.waiting_on: str | None = None
        self.data: dict = {}


class StepWorker:
    """One serial worker and COM apartment per healthy execution generation."""
    def __init__(self):
        self.jobs=queue.Queue()
        self.closed=threading.Event()
        threading.Thread(target=self.run,daemon=True,name='skydost-step-session').start()

    def close(self):
        self.closed.set()
        self.jobs.put(None)

    def run(self):
        import sys
        initialized=False
        if sys.platform=='win32':
            import ctypes
            initialized=ctypes.windll.ole32.CoInitializeEx(None,0) in (0,1)
            try:ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
            except Exception:pass
        try:
            while not self.closed.is_set():
                job=self.jobs.get()
                if job is None:break
                fn,box,done,valid,report=job
                from .pointer import scope,check
                scope.valid=lambda: not self.closed.is_set() and valid()
                scope.report=report
                try:
                    check()
                    box['v']=fn()
                except BaseException as exc:box['e']=exc
                finally:
                    scope.valid=lambda:False
                    done.set()
        finally:
            if initialized:ctypes.windll.ole32.CoUninitialize()


class Ctx:
    """What a handler may use to touch the outside world."""

    def __init__(self, task: Task, runner: "Runner") -> None:
        self.task, self.runner = task, runner

    @property
    def text(self) -> str | None:
        return self.task.text

    # -- primitives --------------------------------------------------------
    def check(self) -> None:
        if self.task.cancel.is_set() or self.task.finished or not self.runner._alive:
            raise Cancelled()

    def sleep(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.check()
            time.sleep(min(0.05, max(0.0, end - time.monotonic())))

    def _run_bounded(self, name: str, fn: Callable, timeout: float):
        """Run fn in a daemon thread; wait at most `timeout`."""
        scaled = timeout * self.runner.timeout_scale
        box: dict = {}
        done = threading.Event()

        expiry=min(time.monotonic()+scaled,self.task.deadline)
        closed=threading.Event()
        self.check()
        worker=self.runner._step_worker
        valid=lambda:not closed.is_set() and not self.task.cancel.is_set() and not self.task.finished and self.runner._alive and time.monotonic()<expiry
        report=lambda msg:self.runner.diag.step(self.task.rec,"pointer","note",0.0,msg)
        self.task.waiting_on=name
        worker.jobs.put((fn,box,done,valid,report))
        t0 = time.monotonic()
        try:
            while not done.wait(0.04):
                self.check()
                now = time.monotonic()
                if now - t0 > scaled:
                    raise StepTimeout(name, scaled)
                if now > self.task.deadline:
                    raise StepTimeout(name, self.task.deadline_s, "task")
        finally:
            closed.set()
            self.task.waiting_on = None
            if not done.is_set():self.runner._retire_step_worker(worker)
        self.check()
        if time.monotonic()>expiry:raise StepTimeout(name,scaled)
        if "e" in box:
            raise box["e"]
        return box.get("v")

    def step(self, name: str, fn: Callable, timeout: float = 5.0):
        """Bounded, logged operation.  Re-raises fn's own exception."""
        t0 = time.monotonic()
        diag = self.runner.diag
        try:
            value = self._run_bounded(name, fn, timeout)
        except StepTimeout as exc:
            diag.step(self.task.rec, name, "TIMEOUT",
                      time.monotonic() - t0, f"waited {exc.seconds:.0f}s")
            raise
        except Cancelled:
            diag.step(self.task.rec, name, "CANCEL", time.monotonic() - t0)
            raise
        except Exception as exc:  # noqa: BLE001
            diag.step(self.task.rec, name, "ERROR", time.monotonic() - t0,
                      f"{type(exc).__name__}: {exc}")
            raise
        diag.step(self.task.rec, name, "ok", time.monotonic() - t0,
                  "[audio or transcript]" if name in ("listen","transcribe","voice_recognition") else _short(value))
        return value

    def wait_until(self, name: str, probe: Callable, timeout: float,
                   interval: float = 0.4, call_timeout: float = 3.0,
                   accept: Callable | None = None):
        """Poll probe() until accept(value) is truthy or `timeout` passes.

        Always bounded.  Returns (ok, last_value).  Never raises on timeout,
        so the caller decides what an unmet condition means."""
        accept = accept or bool
        scaled = timeout * self.runner.timeout_scale
        t0 = time.monotonic()
        last, tries, err = None, 0, ""
        while True:
            self.check()
            tries += 1
            try:
                remaining = scaled - (time.monotonic() - t0)
                if remaining <= 0: raise StepTimeout(name, scaled)
                last = self._run_bounded(name, probe, min(call_timeout, remaining / self.runner.timeout_scale))
                if accept(last):
                    self.runner.diag.step(self.task.rec, name, "ok",
                                          time.monotonic() - t0,
                                          f"{tries} checks, got {_short(last)}")
                    return True, last
            except StepTimeout:
                err = "probe hung"
            except Cancelled:
                raise
            except Exception as exc:  # noqa: BLE001
                err = f"{type(exc).__name__}: {exc}"
            if time.monotonic() - t0 >= scaled:
                self.runner.diag.step(
                    self.task.rec, name, "UNMET", time.monotonic() - t0,
                    f"{tries} checks in {scaled:.0f}s, last={_short(last)} {err}".strip())
                return False, last
            self.sleep(min(interval, max(0, scaled - (time.monotonic() - t0))))


def _short(v) -> str:
    s = repr(v)
    return s if len(s) <= 90 else s[:87] + "..."


class Runner:
    def __init__(self, dispatcher: Callable[[Ctx], Result], diag,
                 on_event: Callable[[str, dict], None] | None = None,
                 task_deadline: float = 75.0, grace: float = 4.0,
                 timeout_scale: float = 1.0) -> None:
        self.dispatcher = dispatcher
        self.diag = diag
        callback=on_event or (lambda kind,data:None)
        def safe_event(kind,data):
            try:callback(kind,data)
            except Exception:
                # A UI subscriber must not kill the command worker.
                pass
        self.on_event=safe_event
        self.task_deadline = task_deadline
        self.grace = grace
        self.timeout_scale = timeout_scale
        self.status = "Ready"
        self.current: Task | None = None
        self._q: "queue.Queue[Task]" = queue.Queue()
        self._lock = threading.RLock()
        self._gen = 0
        self._tid = 0
        self._stop_through = 0
        self._owner = threading.local()
        self._pending = 0
        self._alive = True
        self._idle = threading.Event()
        self._idle.set()
        self._step_worker=StepWorker()
        self._spawn_worker()
        threading.Thread(target=self._supervise, daemon=True,
                         name="skydost-watchdog").start()

    # -- public ------------------------------------------------------------
    def submit(self, text: str | None, source: str = "typed") -> Task:
        with self._lock:
            if not self._alive:raise RuntimeError("SkyDost has shut down.")
            self._tid += 1
            rec = self.diag.begin(source, text if text is not None else "(voice)")
            task = Task(self._tid, text, source, rec, self.task_deadline)
            self._pending += 1
            self._idle.clear()
            self._q.put(task)
        self.on_event("queued", {"id": task.id, "text": text, "source": source})
        return task

    def stop(self) -> None:
        """Cancel the running task and drop queued ones; always recovers."""
        if getattr(self,'speaker',None):self.speaker.stop()
        with self._lock:
            self._stop_through = self._tid
            task = self.current
            if task: task.cancel.set()
            try:
                while True:
                    queued = self._q.get_nowait()
                    self._finish(queued, Result(FAILED, "Cancelled before it started."),
                                 "cancel", None)
            except queue.Empty:
                pass
        if task is not None:
            task.cancel.set()
            threading.Timer(1.5, self._recover_if_stuck, args=(task, "stop")).start()

    def wait_idle(self, timeout: float = 120.0) -> bool:
        return self._idle.wait(timeout)

    def shutdown(self) -> None:
        self.stop()
        self._alive = False
        self._step_worker.close()
        with self._lock:
            if self.current:self.current.cancel.set()
            self._gen += 1

    def _retire_step_worker(self,worker):
        with self._lock:
            if self._step_worker is worker:
                worker.close()
                if self._alive:self._step_worker=StepWorker()

    # -- internals ---------------------------------------------------------
    def _spawn_worker(self) -> None:
        gen = self._gen
        threading.Thread(target=self._worker, args=(gen,), daemon=True,
                         name=f"skydost-worker-{gen}").start()

    def _worker(self, gen: int) -> None:
        while self._alive and gen == self._gen:
            try:
                task = self._q.get(timeout=0.2)
            except queue.Empty:
                continue
            with self._lock:
                if gen!=self._gen or not self._alive:
                    if not task.finished:self._q.put(task)
                    return
            if task.finished:continue
            self._run(task, gen)

    def set_status(self, status: str) -> None:
        owner = getattr(self._owner, "task", None)
        if owner is None or (owner is self.current and not owner.cancel.is_set()):
            self._set_status(status)

    def _set_status(self, status: str) -> None:
        self.status = status
        self.on_event("status", {"status": status})

    def _run(self, task: Task, gen: int) -> None:
        with self._lock:
            if task.id <= self._stop_through or not self._alive:
                self._finish(task, Result(FAILED, "Stopped."), "cancel", None)
                return
            self._owner.task = task
            self.current = task
            task.started = time.monotonic()
            task.deadline = task.started + task.deadline_s
        self._set_status("Working")
        ctx = Ctx(task, self)
        waited = None
        try:
            res = self.dispatcher(ctx)
            ctx.check()
            ended = "handler"
        except Cancelled:
            res, ended = Result(FAILED, "Stopped."), "cancel"
        except StepTimeout as exc:
            waited = f"{exc.step} ({exc.seconds:.0f}s)"
            res = Result(FAILED, f"Failed: '{exc.step}' did not respond within "
                                 f"{exc.seconds:.0f}s, so I stopped it. SkyDost is ready.")
            ended = "step_timeout" if exc.what == "step" else "task_deadline"
        except BaseException as exc:  # noqa: BLE001
            res = Result(FAILED, f"Failed: unexpected error - {type(exc).__name__}: {exc}")
            ended = "exception"
        if res is None:
            res = Result(FAILED, "Failed: the command returned no result.")
        self._finish(task, res, ended, waited or task.waiting_on)

    def _finish(self, task: Task, res: Result, ended: str,
                waited: str | None) -> None:
        with self._lock:
            if task.finished:
                return
            task.data["outcome"] = res.outcome
            task.finished = True
            if ended != "handler": task.cancel.set()
            if self.current is task:
                self.current = None
            try: self.diag.finish(task.rec,res.outcome,"[conversation omitted]" if task.data.get("captions") and res.outcome=="done" else res.message,ended,waited)
            except Exception: task.rec["log_error"] = True
            self._pending -= 1
            empty = self._pending <= 0
        if (task.source=='voice' or task.data.get('spoken',{}).get('explicit')) and task.source!='v253_live' and not task.data.get('v253_live') and not task.data.get('captions') and getattr(self,'speaker',None) and not task.cancel.is_set() and empty:
            d=task.data.get('spoken',{})
            d['opened']=res.outcome=='done' and d.get('kind') in ('open_app','open_site') and res.message.casefold().startswith(str(d.get('target') or '').casefold()+' is open')
            d['approval']=res.outcome=='question' and any(w in res.message.lower() for w in ('send','approve','confirm','delete','shutdown'))
            d['cancel']=d.get('cancel') or 'nothing was run' in res.message.lower()
            try:self.speaker.say(d,res.outcome)
            except Exception:pass
        self.on_event("result", {"id": task.id, "outcome": res.outcome,
                                 "message": res.message, "ended_by": ended})
        with self._lock:
            if self._pending == 0:
                self._set_status("Ready")
                if self._pending == 0: self._idle.set()

    def _recover_if_stuck(self, task: Task, why: str) -> None:
        with self._lock:
            if task.finished:
                return
        self._force(task, why)

    def _force(self, task: Task, why: str) -> None:
        """Handler is hung outside any step: finish it, replace the worker."""
        task.cancel.set()
        waited = task.waiting_on or "handler code"
        msg = ("Stopped." if why == "stop" else
               f"Failed: SkyDost stopped waiting on '{waited}' (watchdog). "
               "It is ready for the next command.")
        with self._lock:
            if task.finished or self.current is not task:return
            self._retire_step_worker(self._step_worker)
            self._gen += 1             # old worker exits when it returns
            self.current = None
        self._finish(task, Result(FAILED, msg),
                     "cancel_forced" if why == "stop" else "watchdog", waited)
        with self._lock:
            if self._alive:self._spawn_worker()


    def _supervise(self) -> None:
        while self._alive:
            time.sleep(0.2)
            with self._lock:
                task = self.current
            if task and not task.finished and task.started and \
                    time.monotonic() > task.deadline + self.grace:
                self._force(task, "watchdog")
