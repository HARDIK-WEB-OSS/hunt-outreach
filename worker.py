"""Per-user background workers. They run inside the server process, so closing the browser tab doesn't stop them.

Each user has two lanes, and each lane runs one task at a time in order:
  "work": find jobs, find contacts, draft
  "send": the mailer (hours long, because of the 90-300 s gaps), so it never blocks drafting.
"""
import queue
import threading
import time
import uuid
from typing import Callable

from sysutil import keep_awake
from userctx import CURRENT, User

_lanes: dict[tuple[int, str], "Lane"] = {}
_tasks: dict[str, dict] = {}
_lock = threading.Lock()


class Lane:
    def __init__(self, uid: int, name: str):
        self.q: queue.Queue = queue.Queue()
        self.stop = threading.Event()
        self.t = threading.Thread(target=self._loop, name=f"user{uid}-{name}", daemon=True)
        self.t.start()

    def _loop(self) -> None:
        while True:
            item = self.q.get()
            if item is None:
                return
            item()


def submit(user: User, lane: str, kind: str, fn: Callable[[Callable[[float, str], None]], object],
           after: Callable[[], None] | None = None) -> str:
    """Queue fn(progress) for this user. Returns a task id the browser polls (it only sees its own tasks)."""
    tid = uuid.uuid4().hex[:12]
    rec = {"id": tid, "uid": user.id, "kind": kind, "lane": lane, "progress": 0.0, "message": "queued",
           "done": False, "error": "", "result": None, "started": time.time()}
    with _lock:
        _tasks[tid] = rec
        key = (user.id, lane)
        if key not in _lanes:
            _lanes[key] = Lane(user.id, lane)
        ln = _lanes[key]
    ln.stop.clear()

    def prog(f: float, m: str) -> None:
        rec.update(progress=round(f, 3), message=m)

    def run() -> None:
        token = CURRENT.set(user)
        rec["message"] = "starting…"
        try:
            with keep_awake():
                rec["result"] = fn(prog)
        except Exception as e:  # noqa: BLE001 - shown to the user verbatim
            rec["error"] = f"{type(e).__name__}: {e}"
        finally:
            try:
                if after:
                    after()
            finally:
                CURRENT.reset(token)
                rec["done"] = True
                rec["progress"] = 1.0

    ln.q.put(run)
    return tid


def get(uid: int, tid: str) -> dict | None:
    t = _tasks.get(tid)
    return t if t and t["uid"] == uid else None


def active(uid: int) -> list[dict]:
    return [t for t in _tasks.values() if t["uid"] == uid and not t["done"]]


def stop_event(uid: int, lane: str) -> threading.Event:
    with _lock:
        key = (uid, lane)
        if key not in _lanes:
            _lanes[key] = Lane(uid, lane)
        return _lanes[key].stop


def shutdown_user(uid: int) -> None:
    """Stop the user's lanes (used when the account is deleted)."""
    with _lock:
        for (u, name), ln in list(_lanes.items()):
            if u == uid:
                ln.stop.set()
                ln.q.put(None)
                del _lanes[(u, name)]
        for tid in [t for t, r in _tasks.items() if r["uid"] == uid]:
            _tasks.pop(tid, None)
