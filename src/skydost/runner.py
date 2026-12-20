"""Task lifecycle: the part RC1 got wrong.

Guarantees (all enforced here, not left to individual commands):

* Every task ends exactly once with DONE, FAILED or QUESTION.
* Every blocking operation runs through ``Ctx.step`` / ``Ctx.wait_until``:
  it runs in its own daemon thread and the task thread waits with a hard
  timeout.  A hung step is *abandoned* (never joined) and the task fails
  with the step name and the time it waited.
* A supervisor thread watches the running task.  If a handler hangs
  somewhere outside a step, the supervisor force-finishes the task,
  abandons that worker thread and starts a fresh one, so the NEXT command
  still runs.  Stop uses the same recovery.
* Status always returns to "Ready" after a task ends.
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


class Ctx:
    """What a handler may use to touch the outside world."""

    def __init__(self, task: Task, runner: "Runner") -> None:
        self.task, self.runner = task, runner

    @property
    def text(self) -> str | None:
        return self.task.text

    # -- primitives --------------------------------------------------------
    def check(self) -> None:
        if self.task.cancel.is_set():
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

        def target() -> None:
            try:
                box["v"] = fn()
            except BaseException as exc:  # noqa: BLE001 - reported to caller
                box["e"] = exc
            finally:
                done.set()

        self.task.waiting_on = name
        threading.Thread(target=target, daemon=True,
                         name=f"step-{name}").start()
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
            self.task.waiting_on = None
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
                  _short(value))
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
                last = self._run_bounded(name, probe, call_timeout)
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
            self.sleep(interval)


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
        self.on_event = on_event or (lambda kind, data: None)
        self.task_deadline = task_deadline
        self.grace = grace
        self.timeout_scale = timeout_scale
        self.status = "Ready"
        self.current: Task | None = None
        self._q: "queue.Queue[Task]" = queue.Queue()
        self._lock = threading.RLock()
        self._gen = 0
        self._tid = 0
        self._pending = 0
        self._alive = True
        self._idle = threading.Event()
        self._idle.set()
        self._spawn_worker()
        threading.Thread(target=self._supervise, daemon=True,
                         name="skydost-watchdog").start()

    # -- public ------------------------------------------------------------
    def submit(self, text: str | None, source: str = "typed") -> Task:
        with self._lock:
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
        with self._lock:
            task = self.current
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
        self._alive = False
        with self._lock:
            self._gen += 1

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
            if task.finished:
                continue
            self._run(task, gen)

    def set_status(self, status: str) -> None:
        self._set_status(status)

    def _set_status(self, status: str) -> None:
        self.status = status
        self.on_event("status", {"status": status})

    def _run(self, task: Task, gen: int) -> None:
        with self._lock:
            self.current = task
            task.started = time.monotonic()
            task.deadline = task.started + task.deadline_s
        self._set_status("Working")
        ctx = Ctx(task, self)
        waited = None
        try:
            res = self.dispatcher(ctx)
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
            task.finished = True
            if self.current is task:
                self.current = None
            self.diag.finish(task.rec, res.outcome, res.message, ended, waited)
            self._pending -= 1
            empty = self._pending <= 0
        self.on_event("result", {"id": task.id, "outcome": res.outcome,
                                 "message": res.message, "ended_by": ended})
        if empty:
            self._set_status("Ready")
            self._idle.set()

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
            self._gen += 1             # old worker exits when it returns
            self.current = None
        self._finish(task, Result(FAILED, msg),
                     "cancel_forced" if why == "stop" else "watchdog", waited)
        with self._lock:
            self._spawn_worker()
            idle = self._pending <= 0
        if idle:
            self._idle.set()
            self._set_status("Ready")

    def _supervise(self) -> None:
        while self._alive:
            time.sleep(0.2)
            with self._lock:
                task = self.current
            if task and not task.finished and task.started and \
                    time.monotonic() > task.deadline + self.grace:
                self._force(task, "watchdog")
