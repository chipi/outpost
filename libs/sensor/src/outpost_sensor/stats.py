"""Numbers computed at the source (ADR-0042 decision 6): per stream the rate and the drops, and for
depth the fill rate, the nearest valid pixel of the frame, and the depth's mean, spread and nearest pixel in a region. A page never recomputes them.

Drops are gaps in the device's own sequence numbers. Depth zero means no reading. Spread is the
population standard deviation (ddof 0) of the valid pixels, in millimetres."""

from collections import deque

import numpy as np

RATE_WINDOW_S = 2.0


class StreamStats:
    def __init__(self, window_s: float = RATE_WINDOW_S):
        self.window_s = window_s
        self.frames = 0
        self.drops = 0
        self.last_sequence: int | None = None
        self.fill: float | None = None  # depth only: share of nonzero pixels in the last frame
        self.exposure_us: float | None = None  # the latest frame's exposure time, where the driver knows it: None is "not given", never a zero
        self._arrivals: deque[float] = deque()

    def restart(self) -> None:
        """The device's streams were restarted: its sequence numbers may continue or begin anywhere, so the next frame sets the baseline and is no gap."""
        self.last_sequence = None

    def record(self, sequence: int, arrived_s: float, depth: np.ndarray | None = None, exposure_us: float | None = None) -> None:
        """`arrived_s` is the host's monotonic clock; `depth` is passed for a depth frame; `exposure_us` is the frame's exposure time when its driver gave one."""
        if self.last_sequence is not None and sequence > self.last_sequence + 1:
            self.drops += sequence - self.last_sequence - 1
        self.last_sequence = sequence
        self.frames += 1
        self._arrivals.append(arrived_s)
        while self._arrivals[0] < arrived_s - self.window_s:
            self._arrivals.popleft()
        if depth is not None:
            self.fill = fill_rate(depth)
        self.exposure_us = exposure_us

    def rate_hz(self) -> float:
        """Frames per second over the window: (n - 1) intervals between the first and last arrival."""
        if len(self._arrivals) < 2:
            return 0.0
        return (len(self._arrivals) - 1) / (self._arrivals[-1] - self._arrivals[0])

    def snapshot(self, depth: np.ndarray | None = None) -> dict:
        """`depth` is the stream's latest frame, given when the nearest pixel is wanted (the stats message, twice a second): it is a pass over the frame, not made for each one."""
        out = {"frames": self.frames, "drops": self.drops, "rate_hz": round(self.rate_hz(), 3)}
        if self.fill is not None:
            out["fill"] = round(self.fill, 6)
        if self.exposure_us is not None:
            out["exposure_us"] = self.exposure_us
        near = nearest(depth) if depth is not None else None
        if near:
            out["min_mm"], out["min_x"], out["min_y"] = near
        return out


def fill_rate(depth: np.ndarray) -> float:
    return float(np.count_nonzero(depth)) / depth.size


def nearest(depth: np.ndarray) -> tuple[int, int, int] | None:
    """(mm, x, y) of the nearest valid pixel, the first in reading order on a tie; None when no pixel reads (zero is no reading)."""
    valid = depth > 0
    flat = np.where(valid, depth, np.iinfo(depth.dtype).max)  # a zero must not win
    i = int(flat.argmin())
    if not valid.flat[i]:  # every valid pixel reads the dtype's largest value (a zero came first), or none is valid
        found = np.flatnonzero(valid)
        if not found.size:
            return None
        i = int(found[0])
    mm = int(depth.flat[i])
    y, x = divmod(i, depth.shape[1])
    return mm, x, y


def region_stats(depth: np.ndarray, x0: int, y0: int, x1: int, y1: int) -> dict:
    """Fill, mean, spread and the nearest pixel (`min_mm` at the image's own `min_x`, `min_y`) of the depth in [x0, x1) x [y0, y1), clipped to the image."""
    height, width = depth.shape
    x0, x1 = max(0, x0), min(width, x1)
    y0, y1 = max(0, y0), min(height, y1)
    area = max(0, x1 - x0) * max(0, y1 - y0)
    if area == 0:
        return {"pixels": 0, "valid": 0, "fill": None, "mean_mm": None, "std_mm": None,
                "min_mm": None, "min_x": None, "min_y": None}
    patch = depth[y0:y1, x0:x1]
    valid = patch[patch > 0].astype(np.float64)
    out = {"pixels": area, "valid": int(valid.size), "fill": valid.size / area, "mean_mm": None, "std_mm": None,
           "min_mm": None, "min_x": None, "min_y": None}
    if valid.size:
        out["mean_mm"] = float(valid.mean())
        out["std_mm"] = float(valid.std())
        mm, x, y = nearest(patch)
        out["min_mm"], out["min_x"], out["min_y"] = mm, x + x0, y + y0
    return out
