"""The load guard of an evaluation (RFC-0045 Amendment 1 item 4): a seed is judged only if the machine was quiet before it and stayed quiet during it.

`LoadGuard.wait` holds a seed back until the 1-minute load is under the limit (up to `wait_s`); `LoadGuard.watch` samples the load every `interval` s while a seed runs and keeps the peak.
A seed that could not start, or whose peak was at or over the limit, is `no_verdict` with the reason `load`: not an evaluation, not a fail, never counted. What its run would have said under
that load is kept beside it as `verdict_under_load`, for reading."""

from __future__ import annotations

import contextlib
import threading
import time

REASON = "load"
POLL_S = 5.0
SAMPLE_S = 1.0
JUDGED = ("pass", "fail", "refused")      # a verdict that the load can have caused; `missing` (it did not run) and `no_verdict` stay as they are


class LoadGuard:
    def __init__(self, load, limit: float = float("inf"), wait_s: float = 600.0, interval: float = SAMPLE_S, poll_s: float = POLL_S, sleep=time.sleep, clock=time.monotonic, say=print):
        self.load, self.limit, self.wait_s, self.interval, self.poll_s, self.sleep, self.clock, self.say = load, limit, wait_s, interval, poll_s, sleep, clock, say

    def wait(self, what: str) -> dict:
        """`{"ok", "load", "waited_s"}`: `ok` when the load is under the limit, after waiting for it up to `wait_s`."""
        t0 = self.clock()
        now = self.load()
        if now < self.limit:
            return {"ok": True, "load": now, "waited_s": 0.0}
        self.say(f"pass: {what}: the 1-minute load is {now:g}, at or over the limit {self.limit:g}: waiting up to {self.wait_s:g} s for it to drop", flush=True)
        while now >= self.limit and self.clock() - t0 < self.wait_s:
            self.sleep(self.poll_s)
            now = self.load()
        waited = round(self.clock() - t0, 1)
        self.say(f"pass: {what}: " + (f"the load is {now:g} after {waited:g} s: going on" if now < self.limit else f"the load is still {now:g} after {waited:g} s: set aside"), flush=True)
        return {"ok": now < self.limit, "load": now, "waited_s": waited}

    @contextlib.contextmanager
    def watch(self):
        """A `Peak` whose `.value` is the highest load read while the block ran: once at its start, every `interval` s in a thread, once at its end."""
        peak = Peak(self.load())
        stop = threading.Event()

        def sample():
            while not stop.wait(self.interval):
                peak.add(self.load())

        t = threading.Thread(target=sample, daemon=True)
        t.start()
        try:
            yield peak
        finally:
            stop.set()
            t.join()
            peak.add(self.load())


class Peak:
    def __init__(self, first: float):
        self.value = first

    def add(self, v: float) -> None:
        self.value = max(self.value, v)


def skipped(seed: int, tag: str, wait: dict, limit: float) -> dict:
    """The row of a seed that was never started: the load did not drop under the limit."""
    return {"seed": seed, "tag": f"{tag}/{seed}", "run": None, "verdict": "no_verdict", "no_verdict": REASON, "final_error_m": None, "load_peak": wait["load"], "load_wait_s": wait["waited_s"],
            "reason": f"the 1-minute load stayed at {wait['load']:g}, at or over the limit {limit:g}, for {wait['waited_s']:g} s: not run"}


def judged_under(row: dict, peak: float, limit: float, waited_s: float = 0.0) -> dict:
    """`row` with the seed's `load_peak`; set aside as `no_verdict` `load` when the peak reached the limit, its own verdict kept as `verdict_under_load`."""
    row = {**row, "load_peak": peak}
    if waited_s:
        row["load_wait_s"] = waited_s
    if peak >= limit and row.get("verdict") in JUDGED:
        row.update(verdict_under_load=row["verdict"], verdict="no_verdict", no_verdict=REASON)
    return row


def item_peak(rec: dict) -> float | None:
    peaks = [r["load_peak"] for r in rec["runs"] if r.get("load_peak") is not None]
    return max([*peaks, rec["load_start"], rec["load_end"]]) if peaks else None
