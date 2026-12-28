"""A file written behind the program that fills it: `write` hands the data over and returns, a thread writes it. For a program that drives a robot or samples one: a write to a busy disk can
stand still for seconds (the duck walked on with nobody steering for 1.2 to 4 s, 2026-12-28), and the loop must not stand still with it.

`flush` waits until everything handed over is in the file: for the end of a goal, before another program reads the log; never in a loop that drives. `close` flushes first. A write that failed,
or a disk so far behind that `limit` bytes wait, is raised (OSError) at the next write, flush or close: nothing is dropped in silence. What waits is lost if the process is killed; the
system's own cache kept that before. The thread ends when nothing came for IDLE_S and starts again with the next write; the interpreter waits for it at its exit."""

from __future__ import annotations

import collections
import threading

LIMIT = 64 * 1024 * 1024      # bytes that may wait: minutes of a run's log and recording
IDLE_S = 0.25


class Behind:
    def __init__(self, fh, limit: int = LIMIT):
        self._fh, self._limit = fh, limit
        self._cv = threading.Condition()
        self._waiting = collections.deque()
        self._held = 0                # what was handed over and is not in the file yet
        self._at = 0                  # how much was ever handed over: `tell` for a writer that began this file
        self._thread = None
        self._closed = False
        self.error = None

    def write(self, data) -> int:
        with self._cv:
            if self._closed:
                raise ValueError("write to a closed file")
            self._check()
            if self._held + len(data) > self._limit:
                self.error = OSError(f"the disk is {self._held} bytes behind, over the limit of {self._limit}: not written any more")
                self._waiting.clear()
                raise self.error
            self._waiting.append(data)
            self._held += len(data)
            self._at += len(data)
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="behind", daemon=False)
                self._thread.start()
            self._cv.notify_all()
        return len(data)

    def tell(self) -> int:
        return self._at

    def flush(self) -> None:
        with self._cv:
            self._cv.wait_for(lambda: self.error is not None or not self._held)
            self._check()

    def close(self) -> None:
        with self._cv:
            if self._closed:
                return
            self._closed = True
        try:
            self.flush()
        finally:
            self._fh.close()

    def _check(self) -> None:
        if self.error is not None:
            raise OSError(*self.error.args)

    def _run(self) -> None:
        while True:
            with self._cv:
                if not self._waiting and not self._cv.wait_for(lambda: self._waiting, IDLE_S):
                    self._thread = None
                    return
                parts = list(self._waiting)
                self._waiting.clear()
            try:
                self._fh.write(type(parts[0])().join(parts))
                self._fh.flush()
            except Exception as e:      # noqa: BLE001 - said to the program at its next write, flush or close
                with self._cv:
                    self.error = self.error or (e if isinstance(e, OSError) else OSError(f"{type(e).__name__}: {e}"))
                    self._waiting.clear()
                    self._thread = None
                    self._cv.notify_all()
                return
            with self._cv:
                self._held -= sum(len(p) for p in parts)
                self._cv.notify_all()
