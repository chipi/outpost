"""The line a mapper stands behind (RFC-0069 section 4): movement and views in, the robot's place and a map out.

One JSON object a line, its `is` naming the kind. In: `start`, `moved`, `view`, `ask`. Out: one `answer` for each view, one `map`
for each `ask` of the map, one `home` for each `ask` of what to save. All lengths are metres, all angles radians, all times the
sender's nanoseconds: a mapper never reads a clock of its own. A view is in the robot's frame (x ahead, y left, z up from the
floor); a pose and a map are in the mapper's frame, which begins where the robot stood at the first movement."""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from typing import Protocol

VERSION = 1
STATES = ("ok", "unsure", "lost")
EVENTS = ("recognised", "put_right", "held", "lost", "found", "restarted")
WALL, FREE, UNSEEN = "#", ".", "?"


class LineError(ValueError):
    """A message that is not one of the line's."""


@dataclass(frozen=True)
class Start:
    """How far the movement may be off, from the robot's profile: a mapper told too little trusts the wheels and the gyro too much, and
    bends the map. `turn_per_s` is the gyro's drift while it does not turn, 0 for a robot that holds its heading then. `home` is a saved
    one to begin in, as the mapper gave it."""
    along_per_m: float
    turn_per_rad: float
    turn_per_m: float = 0.0
    turn_per_s: float = 0.0
    home: dict | None = None
    version: int = VERSION


@dataclass(frozen=True)
class Moved:
    """Where the wheels and the gyro say the robot is, in a frame of their own that is never put right."""
    t_ns: int
    x: float
    y: float
    yaw: float


@dataclass(frozen=True)
class View:
    """What one sensor measured at one instant. `points` were hit; along `free` the ray met nothing up to that point."""
    t_ns: int
    sensor: str
    origin: tuple[float, float, float]
    sigma_m: float
    points: list[tuple[float, float, float]]
    free: list[tuple[float, float, float]] = field(default_factory=list)


@dataclass(frozen=True)
class Ask:
    what: str           # "map" or "home"


@dataclass(frozen=True)
class Answer:
    """Where the robot is, as known when the view was taken in. `spread` is the covariance of x, y and yaw. `map` counts up each
    time the whole map was put right or begun again, so that who keeps a spot of an earlier map knows to ask again. A map begun again (the event
    `restarted`) is another map in a frame of its own: no spot of the one before is on it.
    `stands` are the places the map was drawn from, each [t_ns, x, y, yaw] and named by its time, as they lie with this pose; None when none is new, gone or moved since
    they were last said. What was seen near one moves with it. A mapper that keeps none says nothing."""
    t_ns: int
    pose: tuple[float, float, float]
    spread: list[list[float]]
    state: str
    map: int
    events: list[dict] = field(default_factory=list)
    stands: list[list] | None = None


@dataclass(frozen=True)
class Map:
    """Rows from the lowest y, one character a cell: `#` wall, `.` free, `?` not seen."""
    t_ns: int
    map: int
    res_m: float
    origin: tuple[float, float]
    width: int
    height: int
    cells: str


@dataclass(frozen=True)
class Home:
    """What to keep for the next day. `views` is the line's own, so another mapper can draw the home again; `own` is the mapper's."""
    mapper: str
    mapper_version: str
    views: list[dict]
    own: dict = field(default_factory=dict)


KINDS = {"start": Start, "moved": Moved, "view": View, "ask": Ask, "answer": Answer, "map": Map, "home": Home}
_NAMES = {c: n for n, c in KINDS.items()}


def _finite(v, where):
    if isinstance(v, float) and not math.isfinite(v):
        raise LineError(f"{where} is not a finite number")
    if isinstance(v, dict):
        for k, x in v.items():
            _finite(x, f"{where}.{k}")
    elif isinstance(v, (list, tuple)):
        for x in v:
            _finite(x, where)


def _rows(rows, n, where):
    if not isinstance(rows, (list, tuple)) or any(not isinstance(r, (list, tuple)) or len(r) != n for r in rows):
        raise LineError(f"{where} must be rows of {n} numbers")


def check(m):
    """The message itself, or a LineError that says what is wrong with it."""
    name = _NAMES.get(type(m))
    if name is None:
        raise LineError(f"not a message of the line: {type(m).__name__}")
    _finite(asdict(m), name)
    t = getattr(m, "t_ns", 0)
    if not isinstance(t, int) or isinstance(t, bool) or t < 0:
        raise LineError(f"{name}.t_ns must be whole nanoseconds, got {t!r}")
    if isinstance(m, Start) and m.version != VERSION:
        raise LineError(f"the line is version {VERSION}, the message is of {m.version!r}")
    if isinstance(m, View):
        _rows([m.origin], 3, "view.origin")
        _rows(m.points, 3, "view.points")
        _rows(m.free, 3, "view.free")
        if m.sigma_m <= 0:
            raise LineError("view.sigma_m must be above 0")
    if isinstance(m, Ask) and m.what not in ("map", "home"):
        raise LineError(f"ask.what is map or home, got {m.what!r}")
    if isinstance(m, Answer):
        _rows([m.pose], 3, "answer.pose")
        _rows(m.spread, 3, "answer.spread")
        if len(m.spread) != 3:
            raise LineError("answer.spread must be 3 by 3")
        if m.state not in STATES:
            raise LineError(f"answer.state is one of {', '.join(STATES)}, got {m.state!r}")
        if m.stands is not None:
            _rows(m.stands, 4, "answer.stands")
        for e in m.events:
            if not isinstance(e, dict) or e.get("what") not in EVENTS:
                raise LineError(f"an event's what is one of {', '.join(EVENTS)}, got {e!r}")
    if isinstance(m, Map):
        if m.res_m <= 0 or len(m.cells) != m.width * m.height:
            raise LineError(f"map: {m.width} by {m.height} cells said, {len(m.cells)} given")
        if set(m.cells) - {WALL, FREE, UNSEEN}:
            raise LineError("map.cells holds something other than wall, free and not seen")
    return m


def to_line(m) -> str:
    return json.dumps({"is": _NAMES[type(check(m))], **asdict(m)}, separators=(",", ":"), allow_nan=False)


def from_line(text: str):
    try:
        d = json.loads(text)
    except ValueError as exc:
        raise LineError(f"not JSON: {exc}") from None
    if not isinstance(d, dict) or d.get("is") not in KINDS:
        raise LineError(f"not a message of the line: {text[:80]!r}")
    cls = KINDS[d.pop("is")]
    try:
        return check(cls(**d))
    except TypeError as exc:
        raise LineError(str(exc)) from None


class Mapper(Protocol):
    """What the navigator, the recorder and the tests hold. Whatever stands behind it plays by the same words."""

    def start(self, start: Start) -> None: ...
    def moved(self, moved: Moved) -> None: ...
    def view(self, view: View) -> Answer: ...
    def map(self) -> Map: ...
    def home(self) -> Home: ...
    def close(self) -> None: ...
