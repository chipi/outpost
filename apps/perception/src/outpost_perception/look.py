"""What the camera sees, by name, for a person who watches the live picture. The model is the robot's own, the one its goals ask, and the question is theirs too. It is apart from the goal's asks
(`ask.Asker`): nothing here is recorded, reaches the navigator or its memory, or ends or pays for a goal.

While a goal asks, the picture shows the goal's own latest answer, and nothing more is asked. With no goal `seen` answers at once with the latest boxes and starts the next ask when none is out: at most
one in PERIOD_S, only while a page calls, only when the view is another than the one already answered for (a robot that stands costs one ask), and only until the day's money is spent (`Day`).

Beside them, `standing`: what stands on the floor, from the distance picture alone (stands.py), new at every call and with no name. No model is asked for it."""

import json
import threading
import time
from pathlib import Path

from outpost_perception import colour, convert, imageclient, stands
from outpost_perception.ask import PRICE_ASSUMED_USD

MAX_AGE_MS = 500        # the picture is the robot's own last render when it is this young: who watches takes no view from the navigator (libs/runner/CONTRACT.md)
PERIOD_S, PERIOD_MAX_S = 5.0, 60.0       # chosen: from one ask to the next at the least, so at most 12 a minute, and one at a time; doubled for each ask in a row without an answer
WIDEST = 3.0            # chosen: a box over this many times as wide as the profile says a listed thing is, at its distance, is something else of that colour
MOVED_M = 0.05          # chosen: the view is another when as many distances as the least thing has (stands.LEAST_PX) changed by more than this
BESIDE_PX = 8           # chosen: a point this near what stands there is on it
POINT_M, POINT_PX = 0.05, 12        # chosen: half the width drawn round a point on nothing that stands apart: of a thing with no size in the profile, and of one with no distance


class Day:
    """What the live picture spent today, kept in a file so that a restarted process goes on from it. A file that cannot be read counts as a day's money spent: said, never guessed at."""

    def __init__(self, path: Path | None, limit_usd: float, say=lambda m: None, today=lambda: time.strftime("%Y-%m-%d")):
        self.path, self.limit_usd, self._say, self._today = path, limit_usd, say, today
        self._kept = {"day": today(), "usd": 0.0}
        if path is not None and path.exists():
            try:
                kept = json.loads(path.read_text())
                self._kept = {"day": str(kept["day"]), "usd": float(kept["usd"])}
            except (OSError, ValueError, KeyError, TypeError) as exc:
                say(f"look: what today's looks cost cannot be read, so none is asked today: {path}: {exc}")
                self._kept["usd"] = limit_usd

    def spent(self) -> float:
        return self._kept["usd"] if self._kept["day"] == self._today() else 0.0

    def allows(self, usd: float) -> bool:
        return usd == 0 or self.spent() + usd <= self.limit_usd

    def add(self, usd: float) -> None:
        self._kept = {"day": self._today(), "usd": round(self.spent() + usd, 6)}
        if self.path is None or not usd:
            return
        try:
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(json.dumps(self._kept))
            tmp.replace(self.path)
        except OSError as exc:
            self._say(f"look: what today's looks cost could not be kept: {exc}")


class Look:
    def __init__(self, cfg, image_path, gateway, key: str | None, model: str, day: Day, free: bool = False, goal=lambda: None, clock=time.monotonic, image=imageclient.image, say=lambda m: None):
        """`goal`: None while no goal asks, else (its latest answer's items or None, the picture they are of, its vocabulary): what is shown then."""
        self.cfg, self.image_path, self.gateway, self.key, self.model = cfg, image_path, gateway, key, model
        self.day, self.free, self.goal = day, free, goal
        self._clock, self._image, self._say = clock, image, say
        self._lock = threading.Lock()
        self._out, self._after, self._missed, self._dearest = None, float("-inf"), 0, None
        self._answered = None           # (the labels, the distances read) of the view the latest answer is of
        self.latest = {"status": "starting", "boxes": []}

    def labels(self, names) -> list:
        """`names` and the everyday things. The profile's own coloured things are asked for only when named: offered with every picture they were 11 of the 15 wrong names the free model gave
        ("red cube" for a red mug; 47 things in 40 pictures, 2026-12-31)."""
        known, out = set(), []
        for n in (*names, *self.cfg.lookalikes) if names or self.cfg.lookalikes else [k.replace("_", " ") for k in self.cfg.vocabulary]:
            if (k := convert.normalise(n).removesuffix("s")) not in known:
                known.add(k)
                out.append(n)
        return out

    def seen(self, names=()) -> dict:
        """The latest boxes, `{status, model, boxes, captured_at_ns?, width?, height?, reason?, standing?}`, and the next ask on its way. `names`: what this home calls its things, asked for beside the profile's."""
        now, standing = self._now()
        return {**self._named(names, now), **standing}

    def _now(self) -> tuple:
        """(the robot's last view or None, `{standing: {captured_at_ns, width, height, boxes}}` of it): None and {} when there is no distance picture."""
        try:
            got = self._image(self.image_path, max_age_ms=MAX_AGE_MS)
        except imageclient.ImageError:
            return None, {}
        if got["status"] != "answer" or not got.get("depth"):
            return None, {}
        return got, {"standing": {**_picture(got), "boxes": self._stands(got)}}

    def _stands(self, got: dict) -> list:
        return stands.boxes(got["depth"]["values"], got["frame"]["width"], got["frame"]["height"], got["intrinsics"], self.cfg.mount)

    def _named(self, names, now: dict | None) -> dict:
        going = self.goal()
        if going is not None:
            items, got, vocabulary = going
            with self._lock:            # an answer from before the goal is of a view long gone when it ends
                self.latest, self._answered = {"status": "starting", "boxes": []}, None
            if items is None:
                return {"status": "unavailable", "reason": "goal_asking", "boxes": [], "model": self.model}
            return {"status": "answer", "model": self.model, **_picture(got), "boxes": self._boxes(items, got, vocabulary)}
        labels = self.labels(names)
        with self._lock:
            same = self._answered is not None and now is not None and self._answered[0] == labels and not _moved(self._answered[1], _read(now))
            if same:                    # the view is the one the answer is of, so the answer is of this picture too
                return {**self.latest, **_picture(now), "model": self.model}
            if self._out is None and self._clock() >= self._after:
                if not self.day.allows(self._price()):
                    return {"status": "unavailable", "reason": "day_spent", "limit_usd": self.day.limit_usd, "boxes": [], "model": self.model}
                self._after = self._clock() + PERIOD_S
                self._out = threading.Thread(target=self._ask, args=(labels,), name="look", daemon=True)
                self._out.start()
            return {**self.latest, "model": self.model}

    def _price(self) -> float:
        return (0.0 if self.free else PRICE_ASSUMED_USD) if self._dearest is None else self._dearest

    def _ask(self, labels: list) -> None:
        try:
            got = self._once(labels)
        except Exception as exc:        # noqa: BLE001 - whatever failed is for the log; the page is told there is no answer
            self._say(f"look: {type(exc).__name__}: {exc}")
            got = {"status": "unavailable", "reason": "failed", "boxes": []}
        read = got.pop("read", None)
        with self._lock:
            self._answered = (labels, read) if read is not None else None
            self._missed = 0 if got["status"] == "answer" else self._missed + 1
            if self._missed:
                self._after = self._clock() + min(PERIOD_S * 2 ** self._missed, PERIOD_MAX_S)
            self.latest, self._out = got, None

    def _once(self, labels: list) -> dict:
        none = lambda reason: {"status": "unavailable", "reason": reason, "boxes": []}
        try:
            got = self._image(self.image_path, max_age_ms=MAX_AGE_MS)
        except imageclient.ImageError as exc:
            self._say(f"look: no frame: {exc}")
            return none("no_frame")
        if got["status"] != "answer":
            return none("no_frame")
        frame = got["frame"]
        if frame["origin"] != "sim":        # ADR-0028 decision 6, as `ask.Asker`: a remote model is given the simulator's pictures alone
            return none("refused")
        doc, record = self.gateway.call({"contract_version": 1, "segment": self.cfg.segment, "frame": frame, "query": {"labels": labels}}, key=self.key, meta={})
        if record["mode"] == "live":
            named = record.get("cost_usd")
            self.day.add(self._price() if named is None else named)
            self._dearest = self._dearest if named is None else max(named, self._dearest or 0.0)
        if doc["status"] != "answer":
            return none(doc["reason"])
        items = colour.sift([_middle(i) for i in doc["items"]], frame, self.cfg.vocabulary, self.cfg.colour, convert.kind_of)[0]
        return {"status": "answer", **_picture(got), "boxes": self._boxes(items, got, self.cfg.vocabulary), "read": _read(got)}

    def _boxes(self, items: list, got: dict, vocabulary: dict) -> list:
        """The answer's things as boxes, each with the distance the depth picture gives in its middle. A model that points gets the box of what stands under its point, or one of the thing's own size;
        a listed thing's name on something far wider than that thing is left out."""
        depth, intr, out = (got.get("depth") or {}).get("values"), got["intrinsics"], []
        w, h = got["frame"]["width"], got["frame"]["height"]
        there = self._stands(got) if depth is not None else []
        for i in map(_middle, items):
            kind = convert.kind_of(i["label"], vocabulary)
            z = convert.depth_at(depth, w, h, i["x"], i["y"]) if depth is not None else None
            b = i.get("box") or min((s for s in there if s["x0"] - BESIDE_PX <= i["x"] <= s["x1"] + BESIDE_PX and s["y0"] - BESIDE_PX <= i["y"] <= s["y1"] + BESIDE_PX),
                                    key=lambda s: (s["x1"] - s["x0"]) * (s["y1"] - s["y0"]), default=None)
            if b is None:
                size = (vocabulary.get(kind) or self.cfg.unlisted or {"radius_m": POINT_M})["radius_m"]
                half = POINT_PX if z is None else size * intr["fx"] / z
                b = {"x0": max(0, i["x"] - half), "y0": max(0, i["y"] - half), "x1": min(w, i["x"] + half), "y1": min(h, i["y"] + half)}
            if kind and z is not None and (b["x1"] - b["x0"]) * z / intr["fx"] > WIDEST * 2 * vocabulary[kind]["radius_m"]:
                continue
            at = None if z is None else convert.at_depth(self.cfg.mount, intr, i["x"], i["y"], z)
            out.append({**({} if at is None else {"at": [round(at[0], 3), round(at[1], 3)]}), "label": i["label"], "confidence": i.get("confidence"), "distance_m": None if z is None else round(z, 2),
                        **{k: round(float(b[k]), 1) for k in ("x0", "y0", "x1", "y1")}})
        return out


def _picture(got: dict) -> dict:
    return {"captured_at_ns": got["frame"]["captured_at_ns"], "width": got["frame"]["width"], "height": got["frame"]["height"]}


def _middle(i: dict) -> dict:
    b = i.get("box")
    return i if b is None else {**i, "x": (b["x0"] + b["x1"]) / 2, "y": (b["y0"] + b["y1"]) / 2}


def _read(got: dict) -> list | None:
    """The distances of every STEP-th pixel, to tell one view from another; None with no distance picture, and then no view is taken for the same."""
    depth, w = (got.get("depth") or {}).get("values"), got["frame"]["width"]
    return None if depth is None else [mm for v in range(0, got["frame"]["height"], stands.STEP) for mm in depth[v * w:(v + 1) * w:stands.STEP]]


def _moved(a: list, b: list) -> bool:
    return len(a) != len(b) or sum(abs(p - q) > MOVED_M * 1000 for p, q in zip(a, b)) >= stands.LEAST_PX
