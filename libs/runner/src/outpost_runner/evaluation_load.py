"""The load record of an evaluation (RFC-0045 Amendment 1 item 4, changed by the operator's decision of 2026-12-20): the machine's load is recorded, never a limit.

`LoadGuard.watch` samples the 1-minute load every `interval` s while a seed runs and keeps the peak; `with_peak` puts it in the seed's row. An evaluation neither waits for the load to
drop nor sets a seed aside for it: the lag guard (`challenge.lagged`, `no_verdict` `lag`) decides whether a run says anything of the navigator, and the load stays in the record so that a
failure whose lag is high but under the limit shows the threshold needs tightening. Older records (`no_verdict` `load`, `verdict_under_load`) are still read by `evaluation compare`."""

from __future__ import annotations

import contextlib
import threading

SAMPLE_S = 1.0


class LoadGuard:
    def __init__(self, load, interval: float = SAMPLE_S):
        self.load, self.interval = load, interval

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


def with_peak(row: dict, peak: float) -> dict:
    """`row` with the seed's `load_peak`."""
    return {**row, "load_peak": peak}


def item_peak(rec: dict) -> float | None:
    peaks = [r["load_peak"] for r in rec["runs"] if r.get("load_peak") is not None]
    return max([*peaks, rec["load_start"], rec["load_end"]]) if peaks else None
