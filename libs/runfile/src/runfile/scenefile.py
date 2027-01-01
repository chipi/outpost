"""A scene's description (phase 5 item 2, the operator's decision of 2026-11-22): what the world is, not a robot's or a machine's,
so it is versioned in the repository at scenes/<id>/scene.json. The Observatory's scene shape (`id`, `name`, `kind`, `frame`,
`bounds`, `boxes`, `hazards`) plus `rooms`. The runner's evaluator, guard and scores read it for the scene they run; the Observatory's
data folder holds a copy (`observatory scene <id>`). A run records `describe()` beside `evaluator_profile`, so the evaluator's map is as
traceable as its limits, and `changed_since` says when the file has changed after the run.

    sc = scenefile.load("apartment")       # SceneError when there is none, or it is not a scene
    sc.room_of((x, y)), sc.room_area("corridor"), sc.drop_geoms(), sc.bounds

A scene may have `objects`, optional: the things in the world a perception process is asked to find, each `{id, kind, label, colour [r, g, b, a] in 0 to 1,
pose {x, y, yaw}, size_m [x, y, z]}` in the world frame (agreed with the computer vision session, 2026-12-26). The world builder (libs/mujoco) adds each as a coloured box geom
named `obj/<id>` standing on the floor; the runner's perception check reads the same list as its only truth source (`objects_of` here is the one reader that checks the shape).
An object may have `parts`, what it looks like and what is touched: each {shape "box", "cylinder" (upright) or "ball", at [x, y, z] its middle in the object's own frame with z from the
floor, size [x, y, z], colour}, inside the object's `size_m`, which stays what the truth and the maps go by. The simulators build the first as `obj/<id>` and the others as
`obj/<id>/1` and on (`object_shapes`); an object without `parts` is one box.
A drop is the scene's own (`hazards` of kind `drop`): a scene with none has none, nothing is added.

What a world looks like, all optional (RFC-0063): a box's `colour` [r, g, b, a] and `shape` "cylinder" (upright, `hx` its radius; maps and distances take it as its box, which holds it),
`markings` (flat paint {name, cx, cy, hx, hy, yaw, colour}, never an obstacle) and `ground` {kind, colour}. `carried` is what a simulator's converter calls first: it refuses a scene that
holds anything the converters do not know, so that nothing of a world is left out without a word.

Where a robot starts in the world is the world's (RFC-0048 point 2): `starts`, optional, maps a robot's id, or `default`, to
[x, y, yaw] in the scene's frame. A content scene's older single `start` reads as every robot's (kept one release)."""

from __future__ import annotations

import math

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

SCENE_VERSION = 1      # RFC-0033 gap 3; a file without it is version 1 (every scene written before 2026-12-02)
REPOSITORY = Path(__file__).resolve().parents[4] / "scenes"     # libs/runfile/src/runfile -> the repository's scenes/
HAZARD_KINDS = ("drop",)
FIELDS = ("id", "name", "kind", "frame", "bounds", "boxes", "hazards", "rooms")
DEFAULT_START = "default"
CARRIED_FIELDS = (*FIELDS, "starts", "start", "objects", "markings", "ground", "floors", "scene_version", "made")
BOX_FIELDS = ("name", "cx", "cy", "z0", "z1", "hx", "hy")
MARKING_FIELDS = ("name", "cx", "cy", "hx", "hy", "yaw", "colour")
OBJECT_FIELDS = ("id", "kind", "label", "colour", "pose", "size_m")
PART_FIELDS = ("shape", "at", "size", "colour")
PART_SHAPES = ("box", "cylinder", "ball")


class SceneError(ValueError):
    """No scene file, or one that is not a scene: said with its path."""


@dataclass(frozen=True)
class Room:
    name: str
    x0: float
    x1: float
    y0: float
    y1: float

    def holds(self, p, inset: float = 0.0) -> bool:
        return self.x0 + inset <= p[0] <= self.x1 - inset and self.y0 + inset <= p[1] <= self.y1 - inset


@dataclass(frozen=True)
class Scene:
    raw: dict
    path: Path | None
    bounds: tuple
    rooms: tuple
    drops: tuple

    @property
    def id(self) -> str:
        return self.raw["id"]

    def room_of(self, p, inset: float = 0.0) -> str | None:
        """The first room holding p (rooms share their walls: the file's order decides there), at least `inset` in from its walls."""
        return next((r.name for r in self.rooms if r.holds(p, inset)), None)

    def room_area(self, name: str) -> float:
        """A room's floor: its rectangle less the part of every drop inside it."""
        r = next(r for r in self.rooms if r.name == name)
        area = (r.x1 - r.x0) * (r.y1 - r.y0)
        for d in self.drops:
            w = min(r.x1, d["x1"]) - max(r.x0, d["x0"])
            h = min(r.y1, d["y1"]) - max(r.y0, d["y0"])
            if w > 0 and h > 0:
                if d.get("yaw", 0.0):
                    raise SceneError(f"{self.path}: the drop {d['name']} is turned; a room's area takes a drop along its axes")
                area -= w * h
        return area

    def start_for(self, robot: str) -> tuple | None:
        """Where `robot` starts in this world (`start_of`)."""
        return start_of(self.raw, robot, str(self.path) if self.path else f"scene {self.id!r}")

    def drop_geoms(self) -> list:
        """The drops as box geoms (the simulator layout's shape, no height): what the guard and the evaluator measure distance to."""
        return [{"name": d["name"], "type": "box", "pos": [(d["x0"] + d["x1"]) / 2, (d["y0"] + d["y1"]) / 2, 0.0],
                 "size": [(d["x1"] - d["x0"]) / 2, (d["y1"] - d["y0"]) / 2, 0.0], "yaw": d.get("yaw", 0.0)} for d in self.drops]


def checksum(raw: dict) -> str:
    """A scene's identity: sha256 of its JSON with sorted keys and no spacing. The version is the file's, not the world's: a scene
    written with it has the identity it had without it, so no recorded run reads as run on a changed scene."""
    world = {k: v for k, v in raw.items() if k != "scene_version"}
    return "sha256:" + hashlib.sha256(json.dumps(world, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def content_id(raw: dict) -> str:
    """A scene's id by its content. A world a person made (`made`: {world, version, site}, the world designer's, RFC-0063) is `world-` and 16 hex digits of all of it but its
    id: it is stored, fetched and sent on under that id, so the id may not be part of what it is made from. Any other keeps the id it always had."""
    if isinstance(raw.get("made"), dict):
        return "world-" + checksum({k: v for k, v in raw.items() if k != "id"}).split(":", 1)[1][:16]
    return _sent_id(raw)


def _sent_id(raw: dict) -> str:
    """The id of a scene that is sent by content (the host service's `up` and `place`): `scene-` and 16 hex digits of its checksum, so the same content is the same
    scene wherever it is sent from, and two contents that the sender gave one name are two scenes (the Observatory keeps a copy by id, and leaves a copy that is there)."""
    return "scene-" + checksum(raw).split(":", 1)[1][:16]


def with_content_id(raw: dict) -> dict:
    """The scene as sent, named by `content_id` (its folder's name, which `read` wants to be its id)."""
    return {**raw, "id": content_id(raw)}


def check_version(raw: dict, where: str) -> None:
    """A reader of scene.json takes version 1 (or none) and refuses another, naming it."""
    v = raw.get("scene_version", SCENE_VERSION)
    if v != SCENE_VERSION:
        raise SceneError(f"{where}: scene_version {v!r}, this reader reads {SCENE_VERSION}")


def _pose(where: str, v) -> tuple:
    if not (isinstance(v, list) and len(v) == 3 and all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in v)):
        raise SceneError(f"{where} must be [x, y, yaw] in metres and radians, not {v!r}")
    return tuple(float(x) for x in v)


def start_of(raw: dict, robot: str, where: str = "the scene") -> tuple | None:
    """Where `robot` starts in a scene, as a file or content holds it: `starts[robot]`, else `starts["default"]`, else the older
    single `start` (a content scene's, every robot's), else None (the caller's choice: the origin, or a placement). SceneError when
    one of them is not a pose, or `starts` is not a map."""
    starts = raw.get("starts")
    if starts is not None:
        if not isinstance(starts, dict) or not all(isinstance(k, str) and k for k in starts):
            raise SceneError(f"{where}: starts maps a robot's id or {DEFAULT_START!r} to [x, y, yaw], not {starts!r}")
        for key in (robot, DEFAULT_START):
            if key in starts:
                return _pose(f"{where}: starts[{key!r}]", starts[key])
    if raw.get("start") is not None:
        return _pose(f"{where}: start", raw["start"])
    return None


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _colour(who: str, c) -> None:
    """A distance sensor's rays pass through a thing that is fully clear, and the body does not: so none is."""
    if not (isinstance(c, list) and len(c) == 4 and all(_number(v) and 0 <= v <= 1 for v in c)):
        raise SceneError(f"{who}: colour is [r, g, b, a], each 0 to 1, not {c!r}")
    if c[3] == 0:
        raise SceneError(f"{who}: a colour with no opacity (its last number is 0) is one no sensor would see")


def carried(raw: dict, where: str = "the scene") -> None:
    """SceneError, naming it, for anything in the scene that a simulator's converter would leave out: a field nobody knows, a shape, a marking or a ground that is not one. `floors` (slabs)
    are the duck's converter's. A drop in `hazards` is a hole in the LEGO robots' floor too, but in a challenge room, whose floor is one plane and whose pits are the evaluator's."""
    check_version(raw, where)
    unknown = sorted(set(raw) - set(CARRIED_FIELDS))
    if unknown:
        raise SceneError(f"{where}: no simulator here can carry {', '.join(unknown)}")
    objects_of(raw, where)
    for b in raw.get("boxes") or []:
        who = f"{where}: box {b.get('name')!r}"
        extra, missing = sorted(set(b) - {*BOX_FIELDS, "yaw", "colour", "shape"}), [k for k in BOX_FIELDS if k not in b]
        if extra or missing:
            raise SceneError(f"{who}: " + (f"no simulator here can carry {', '.join(extra)}" if extra else f"no {', '.join(missing)}"))
        if "colour" in b:
            _colour(who, b["colour"])
        if b.get("shape", "box") not in ("box", "cylinder"):
            raise SceneError(f"{who}: a shape is box or cylinder, not {b['shape']!r}")
        if b.get("shape") == "cylinder" and abs(b["hx"] - b["hy"]) > 1e-6:
            raise SceneError(f"{who}: a cylinder is round, and this one is {2 * b['hx']:g} by {2 * b['hy']:g} m")
    marks = raw.get("markings", [])
    if not isinstance(marks, list):
        raise SceneError(f"{where}: markings is a list, not {marks!r}")
    for k in marks:
        if not isinstance(k, dict) or set(k) != set(MARKING_FIELDS) or not all(_number(k[f]) for f in ("cx", "cy", "hx", "hy", "yaw")):
            raise SceneError(f"{where}: a marking has exactly {list(MARKING_FIELDS)}, not {k!r}")
        _colour(f"{where}: marking {k['name']!r}", k["colour"])
    g = raw.get("ground")
    if g is not None:
        if not isinstance(g, dict) or set(g) != {"kind", "colour"}:
            raise SceneError(f"{where}: ground is {{kind, colour}}, not {g!r}")
        _colour(f"{where}: ground", g["colour"])


MARK_LOW, MARK_HIGH = 0.0002, 0.0008      # m: paint has a thickness so that a camera sees it; a later marking lies over an earlier one


def mark_top(i: int, n: int) -> float:
    """How high marking `i` of `n` reaches, under a millimetre."""
    return MARK_LOW + (MARK_HIGH - MARK_LOW) * (i + 1) / n


def objects_of(raw: dict, where: str = "the scene") -> list:
    """The scene's `objects` as given (a list of dicts), checked: each with exactly OBJECT_FIELDS, a text `id` (unique), `kind` and `label`, a `colour` of four numbers in 0 to 1, a `pose` with
    numeric `x`, `y` and `yaw`, and a `size_m` of three numbers above 0. [] for a scene with none; SceneError naming the object for a shape that is not that."""
    objs = raw.get("objects")
    if objs is None:
        return []
    if not isinstance(objs, list):
        raise SceneError(f"{where}: objects is a list of {{{', '.join(OBJECT_FIELDS)}}}, not {objs!r}")
    seen = set()
    for o in objs:
        who = f"{where}: object {o.get('id') if isinstance(o, dict) else o!r}"
        if not isinstance(o, dict) or set(o) - {"parts"} != set(OBJECT_FIELDS):
            raise SceneError(f"{who}: an object has exactly {list(OBJECT_FIELDS)}, and may have parts, not {sorted(o) if isinstance(o, dict) else o!r}")
        for k in ("id", "kind", "label"):
            if not (isinstance(o[k], str) and o[k]):
                raise SceneError(f"{who}: {k} must be a non-empty text")
        if o["id"] in seen or "/" in o["id"]:
            raise SceneError(f"{who}: an id is used once, and has no slash (the geom is `obj/<id>`)")
        seen.add(o["id"])
        _colour(who, o["colour"])
        pose = o["pose"]
        if not (isinstance(pose, dict) and set(pose) == {"x", "y", "yaw"} and all(_number(v) for v in pose.values())):
            raise SceneError(f"{who}: pose is {{x, y, yaw}} in metres and radians, not {pose!r}")
        size = o["size_m"]
        if not (isinstance(size, list) and len(size) == 3 and all(_number(v) and v > 0 for v in size)):
            raise SceneError(f"{who}: size_m is [x, y, z] in metres, each above 0, not {size!r}")
        if "parts" in o:
            _parts(who, o["parts"], size)
    return objs


def _parts(who: str, parts, whole: list) -> None:
    if not (isinstance(parts, list) and parts):
        raise SceneError(f"{who}: parts is a list of {{{', '.join(PART_FIELDS)}}} with at least one, not {parts!r}")
    three = lambda v: isinstance(v, list) and len(v) == 3 and all(_number(n) for n in v)
    for i, p in enumerate(parts):
        what = f"{who}, part {i}"
        if not isinstance(p, dict) or set(p) != set(PART_FIELDS) or not three(p["at"]) or not three(p["size"]) or min(p["size"]) <= 0:
            raise SceneError(f"{what}: a part has exactly {list(PART_FIELDS)}, `at` and `size` of three numbers, sizes above 0, not {p!r}")
        if p["shape"] not in PART_SHAPES:
            raise SceneError(f"{what}: a shape is {', '.join(PART_SHAPES)}, not {p['shape']!r}")
        x, y, z = p["size"]
        if p["shape"] != "box" and abs(x - y) > 1e-6 or p["shape"] == "ball" and abs(x - z) > 1e-6:
            raise SceneError(f"{what}: a {p['shape']} is round, and this one is {x:g} by {y:g} by {z:g} m")
        _colour(what, p["colour"])
        low, high = p["at"][2] - z / 2, p["at"][2] + z / 2
        if any(abs(p["at"][k]) + p["size"][k] / 2 > whole[k] / 2 + 1e-3 for k in (0, 1)) or low < -1e-3 or high > whole[2] + 1e-3:
            raise SceneError(f"{what}: it reaches outside the object's size_m, which the truth goes by")


def object_shapes(o: dict) -> list:
    """An object as the shapes a simulator builds, in the world: [{name, shape, pos [x, y, z] its middle, half [x, y, z], yaw, colour}], the first named `obj/<id>`."""
    p, yaw = o["pose"], o["pose"]["yaw"]
    c, s = math.cos(yaw), math.sin(yaw)
    parts = o.get("parts") or [{"shape": "box", "at": [0.0, 0.0, o["size_m"][2] / 2], "size": o["size_m"], "colour": o["colour"]}]
    return [{"name": f"obj/{o['id']}" + (f"/{i}" if i else ""), "shape": q["shape"], "pos": [p["x"] + c * q["at"][0] - s * q["at"][1], p["y"] + s * q["at"][0] + c * q["at"][1], q["at"][2]],
             "half": [v / 2 for v in q["size"]], "yaw": yaw, "colour": q["colour"]} for i, q in enumerate(parts)]


def _rect(where: str, d: dict) -> tuple:
    try:
        x0, x1, y0, y1 = (float(d[k]) for k in ("x0", "x1", "y0", "y1"))
    except (KeyError, TypeError, ValueError):
        raise SceneError(f"{where}: needs numbers x0, x1, y0, y1") from None
    if not (x0 < x1 and y0 < y1):
        raise SceneError(f"{where}: x0 < x1 and y0 < y1, not {x0, x1, y0, y1}")
    return x0, x1, y0, y1


def from_dict(raw: dict, path: Path | None = None) -> Scene:
    """A scene description, checked: every field there, the bounds the right way round, each room inside them and named once, each
    hazard of a known kind (a drop with its depth), each of `starts` a pose inside the bounds."""
    where = str(path) if path else f"scene {raw.get('id')!r}"
    check_version(raw, where)
    missing = [k for k in FIELDS if k not in raw]
    if missing:
        raise SceneError(f"{where}: no {', '.join(missing)}")
    b = raw["bounds"]
    if not (isinstance(b, list) and len(b) == 4 and all(isinstance(v, (int, float)) for v in b) and b[0] < b[1] and b[2] < b[3]):
        raise SceneError(f"{where}: bounds are [x0, x1, y0, y1] with x0 < x1 and y0 < y1, not {b}")
    for o in objects_of(raw, where):
        if not (b[0] <= o["pose"]["x"] <= b[1] and b[2] <= o["pose"]["y"] <= b[3]):
            raise SceneError(f"{where}: object {o['id']!r} ({o['pose']['x']}, {o['pose']['y']}) is outside the bounds {b}")
    if raw.get("starts") is not None:
        start_of(raw, DEFAULT_START, where)
        for key, v in raw["starts"].items():
            x, y, _ = _pose(f"{where}: starts[{key!r}]", v)
            if not (b[0] <= x <= b[1] and b[2] <= y <= b[3]):
                raise SceneError(f"{where}: starts[{key!r}] ({x}, {y}) is outside the bounds {b}")
    rooms, seen = [], set()
    for r in raw["rooms"]:
        x0, x1, y0, y1 = _rect(f"{where}: room {r.get('name')!r}", r)
        if r["name"] in seen:
            raise SceneError(f"{where}: the room {r['name']!r} is named twice")
        if x0 < b[0] or x1 > b[1] or y0 < b[2] or y1 > b[3]:
            raise SceneError(f"{where}: the room {r['name']!r} reaches outside the bounds {b}")
        seen.add(r["name"])
        rooms.append(Room(r["name"], x0, x1, y0, y1))
    drops = []
    for h in raw["hazards"]:
        if h.get("kind") not in HAZARD_KINDS:
            raise SceneError(f"{where}: the hazard {h.get('name')!r} has kind {h.get('kind')!r}; the kinds: {', '.join(HAZARD_KINDS)}")
        _rect(f"{where}: hazard {h.get('name')!r}", h)
        if not isinstance(h.get("depth"), (int, float)) or h["depth"] <= 0:
            raise SceneError(f"{where}: the drop {h.get('name')!r} needs a depth above 0")
        drops.append(h)
    return Scene(raw, path, tuple(b), tuple(rooms), tuple(drops))


def read(path: Path) -> Scene:
    path = Path(path)
    try:
        raw = json.loads(path.read_text())
    except FileNotFoundError:
        raise SceneError(f"no scene file {path}") from None
    except (OSError, json.JSONDecodeError) as e:
        raise SceneError(f"{path}: {e}") from None
    scene = from_dict(raw, path)
    if scene.id != path.parent.name:
        raise SceneError(f"{path}: its id {scene.id!r} is not its folder's ({path.parent.name!r})")
    return scene


def load(scene_id: str, root: Path = REPOSITORY) -> Scene:
    """scenes/<id>/scene.json under `root` (default: the repository's)."""
    path = Path(root) / scene_id / "scene.json"
    if not path.exists():
        raise SceneError(f"no scene file for {scene_id!r} at {path}")
    return read(path)


def describe(path: Path) -> dict:
    """Which scene file a run was evaluated by: {id, path, checksum}. Any scene file, a challenge's too (it has no rooms: not checked)."""
    raw = json.loads(Path(path).read_text())
    return {"id": raw.get("id"), "path": str(path), "checksum": checksum(raw)}


def provide(scene: Scene, data: Path) -> Path:
    """The scene's file in a data folder (data/scenes/<id>/scene.json, what `observatory scene <id>` writes and the Observatory draws),
    written when there is none. A copy already there is left alone: runs recorded its checksum (ADR-0034), and a changed scene is a
    decision to copy it again, not a side effect of a run."""
    p = Path(data) / "scenes" / scene.id / "scene.json"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(scene.raw, separators=(",", ":")))
    return p


def changed_since(recorded: dict | None, path: Path) -> bool | None:
    """Whether the scene file at `path` differs from the one a run recorded (`describe`); None when the run recorded none or there is
    no readable file: not known."""
    if not recorded or not recorded.get("checksum"):
        return None
    try:
        raw = json.loads(Path(path).read_text())
    except (OSError, json.JSONDecodeError):
        return None
    return checksum(raw) != recorded["checksum"]


def boxes_from_layout(layout: dict) -> list:
    """A simulator layout's colliding boxes and cylinders as a scene's boxes (a cylinder as its square), floors left out: how the
    apartment's boxes are made from robots/duck/sim/apartment_layout.json."""
    boxes = []
    for g in layout["geoms"]:
        if not g.get("collides") or str(g.get("name", "")).startswith("floor") or g.get("type") not in ("box", "cylinder"):
            continue
        hx, hy = (g["size"][0], g["size"][1]) if g["type"] == "box" else (g["size"][0], g["size"][0])
        hz = g["size"][2] if g["type"] == "box" else g["size"][1]
        boxes.append({"name": g.get("name", ""), "cx": g["pos"][0], "cy": g["pos"][1],
                      "z0": round(g["pos"][2] - hz, 4), "z1": round(g["pos"][2] + hz, 4),
                      "hx": hx, "hy": hy, "yaw": g.get("yaw", 0.0)})
    return boxes


def layout_from_boxes(raw: dict) -> dict:
    """A scene description's boxes as a simulator layout (`{"geoms": [...]}`, outpost_runner.scene.layout's rule, floors left out): the
    truth a recording is checked against when the scene is one the runner built, whose boxes are exactly what was simulated."""
    def g(b: dict) -> dict:
        hz = (b["z1"] - b["z0"]) / 2
        return {"name": b["name"], "type": "box", "pos": [b["cx"], b["cy"], b["z0"] + hz], "size": [b["hx"], b["hy"], hz],
                "yaw": b.get("yaw", 0.0), "collides": True}
    return {"scene": raw.get("id"), "geoms": [g(b) for b in raw.get("boxes") or ()]}


def describe_layout(path: Path) -> dict:
    """The simulator layout a run was simulated in, as the run records it (`evaluator_layout`): {name, path, checksum}. The checksum is
    the sha256 of the layout's JSON with sorted keys and no spacing, and names the copy `provide_layout` writes."""
    raw = json.loads(Path(path).read_text())
    return {"name": raw.get("scene"), "path": str(path), "checksum": _layout_checksum(raw)}


def _layout_checksum(raw: dict) -> str:
    return "sha256:" + hashlib.sha256(json.dumps(raw, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def provide_layout(recorded: dict, data: Path) -> Path:
    """The recorded layout's copy in a data folder (data/layouts/<sha256>.json), written when there is none: named by its content, so a
    layout that changes later is another file and a recorded run's is never rewritten (ADR-0034)."""
    p = Path(data) / "layouts" / (recorded["checksum"].split(":", 1)[1] + ".json")
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(json.loads(Path(recorded["path"]).read_text()), separators=(",", ":")))
        tmp.replace(p)
    return p


def recorded_layout(recorded: dict | None, data: Path) -> tuple:
    """(path, layout) of the layout a run recorded, from the data folder's copy; (None, None) when the run recorded none, the copy is
    missing or its content is not the recorded checksum."""
    sha = str((recorded or {}).get("checksum") or "")
    if not sha.startswith("sha256:") or not sha[7:].isalnum():
        return None, None
    p = Path(data) / "layouts" / (sha[7:] + ".json")
    try:
        raw = json.loads(p.read_text())
    except (OSError, ValueError):
        return None, None
    return (p, raw) if isinstance(raw, dict) and _layout_checksum(raw) == sha else (None, None)
