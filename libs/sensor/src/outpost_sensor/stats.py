"""Numbers computed at the source (ADR-0042 decision 6): per stream the rate and the drops, and for
depth the fill rate and the depth's mean and spread in a region. A page never recomputes them.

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
        self._arrivals: deque[float] = deque()

    def restart(self) -> None:
        """The device's streams were restarted: its sequence numbers may continue or begin anywhere, so the next frame sets the baseline and is no gap."""
        self.last_sequence = None

    def record(self, sequence: int, arrived_s: float, depth: np.ndarray | None = None) -> None:
        """`arrived_s` is the host's monotonic clock; `depth` is passed for a depth frame."""
        if self.last_sequence is not None and sequence > self.last_sequence + 1:
            self.drops += sequence - self.last_sequence - 1
        self.last_sequence = sequence
        self.frames += 1
        self._arrivals.append(arrived_s)
        while self._arrivals[0] < arrived_s - self.window_s:
            self._arrivals.popleft()
        if depth is not None:
            self.fill = fill_rate(depth)

    def rate_hz(self) -> float:
        """Frames per second over the window: (n - 1) intervals between the first and last arrival."""
        if len(self._arrivals) < 2:
            return 0.0
        return (len(self._arrivals) - 1) / (self._arrivals[-1] - self._arrivals[0])

    def snapshot(self) -> dict:
        out = {"frames": self.frames, "drops": self.drops, "rate_hz": round(self.rate_hz(), 3)}
        if self.fill is not None:
            out["fill"] = round(self.fill, 6)
        return out


def fill_rate(depth: np.ndarray) -> float:
    return float(np.count_nonzero(depth)) / depth.size


def region_stats(depth: np.ndarray, x0: int, y0: int, x1: int, y1: int) -> dict:
    """Fill, mean and spread of the depth in [x0, x1) x [y0, y1), clipped to the image."""
    height, width = depth.shape
    x0, x1 = max(0, x0), min(width, x1)
    y0, y1 = max(0, y0), min(height, y1)
    area = max(0, x1 - x0) * max(0, y1 - y0)
    if area == 0:
        return {"pixels": 0, "valid": 0, "fill": None, "mean_mm": None, "std_mm": None}
    patch = depth[y0:y1, x0:x1]
    valid = patch[patch > 0].astype(np.float64)
    out = {"pixels": area, "valid": int(valid.size), "fill": valid.size / area, "mean_mm": None, "std_mm": None}
    if valid.size:
        out["mean_mm"] = float(valid.mean())
        out["std_mm"] = float(valid.std())
    return out
