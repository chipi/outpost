"""What the camera sees, by name, for a person who watches the live picture: boxes from a free model, asked only while somebody asks for them. It is apart from the goal's asks (`ask.Asker`): nothing
here is recorded, reaches the navigator or its memory, or ends or pays for a goal. `seen` answers at once with the latest boxes and starts the next ask when none is out, so a page that calls it every
second has a model asked at most once in PERIOD_S, and with no page open nothing is asked.

Beside them, `standing`: what stands on the floor, from the distance picture alone (stands.py), new at every call and with no name. No model is asked for it, so it is there without one too.

The model is the profile's `look_model`, one the installation says costs nothing (`gateway.free`): a reply that names a price ends the looking until the process is started again."""

import threading
import time

from outpost_perception import colour, convert, imageclient, stands

MAX_AGE_MS = 500        # the picture is the robot's own last render when it is this young: who watches takes no view from the navigator (libs/runner/CONTRACT.md)
PERIOD_S, PERIOD_MAX_S = 5.0, 60.0       # chosen: from one ask to the next at the least, so at most 12 a minute, and one at a time; doubled for each ask in a row without an answer
WIDEST = 3.0            # chosen: a box over this many times as wide as the profile says a listed thing is, at its distance, is something else of that colour


class Look:
    def __init__(self, cfg, image_path, gateway=None, key: str | None = None, model: str | None = None, clock=time.monotonic, image=imageclient.image, say=lambda m: None):
        self.cfg, self.image_path, self.gateway, self.key, self.model = cfg, image_path, gateway, key, model
        self._clock, self._image, self._say = clock, image, say
        self._lock = threading.Lock()
        self._out, self._after, self._missed, self._priced = None, float("-inf"), 0, False
        self.latest = {"status": "starting", "boxes": []}
        self.held = lambda: False       # true while the look gives way: a goal asks the same model, whose server answers one at a time (measured 2026-12-30: a goal's ask took 1 s longer)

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
        standing = self._standing()
        if self.model is None:
            return {"status": "no_model", "boxes": [], **standing}
        return {**self._named(names), **standing}

    def _standing(self) -> dict:
        """`{standing: {captured_at_ns, width, height, boxes}}` of the robot's last view, or {} when there is no distance picture."""
        try:
            got = self._image(self.image_path, max_age_ms=MAX_AGE_MS)
        except imageclient.ImageError:
            return {}
        if got["status"] != "answer" or not got.get("depth"):
            return {}
        w, h = got["frame"]["width"], got["frame"]["height"]
        return {"standing": {"captured_at_ns": got["frame"]["captured_at_ns"], "width": w, "height": h, "boxes": stands.boxes(got["depth"]["values"], w, h, got["intrinsics"], self.cfg.mount)}}

    def _named(self, names) -> dict:
        if self.held():
            return {"status": "unavailable", "reason": "goal_asking", "boxes": [], "model": self.model}
        with self._lock:
            if self._out is None and not self._priced and self._clock() >= self._after:
                self._after = self._clock() + PERIOD_S
                self._out = threading.Thread(target=self._ask, args=(self.labels(names),), name="look", daemon=True)
                self._out.start()
            return {**self.latest, "model": self.model}

    def _ask(self, labels: list) -> None:
        try:
            got = self._once(labels)
        except Exception as exc:        # noqa: BLE001 - whatever failed is for the log; the page is told there is no answer
            self._say(f"look: {type(exc).__name__}: {exc}")
            got = {"status": "unavailable", "reason": "failed", "boxes": []}
        with self._lock:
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
        doc, record = self.gateway.call({"contract_version": 1, "segment": "vision.detect", "frame": frame, "query": {"labels": labels}}, key=self.key, meta={})
        if record.get("cost_usd"):
            self._priced = True
            self._say(f"look: {self.model} named a price: it is not asked again")
            return none("priced")
        if doc["status"] != "answer":
            return none(doc["reason"])
        return {"status": "answer", "captured_at_ns": frame["captured_at_ns"], "width": frame["width"], "height": frame["height"], "boxes": self._boxes(doc["items"], frame, got)}

    def _boxes(self, items: list, frame: dict, got: dict) -> list:
        """The answer's boxes, each with the distance the depth picture gives in its middle; a listed colour that is not in the box, or on something far wider than the listed thing, is left out."""
        depth, intr, out = (got.get("depth") or {}).get("values"), got["intrinsics"], []
        middles = [{**i, "x": (i["box"]["x0"] + i["box"]["x1"]) / 2, "y": (i["box"]["y0"] + i["box"]["y1"]) / 2} for i in items]
        for i in colour.sift(middles, frame, self.cfg.vocabulary, self.cfg.colour, convert.kind_of)[0]:
            b, kind = i["box"], convert.kind_of(i["label"], self.cfg.vocabulary)
            z = convert.depth_at(depth, frame["width"], frame["height"], i["x"], i["y"]) if depth is not None else None
            if kind and z is not None and (b["x1"] - b["x0"]) * z / intr["fx"] > WIDEST * 2 * self.cfg.vocabulary[kind]["radius_m"]:
                continue
            at = None if z is None else convert.at_depth(self.cfg.mount, intr, i["x"], i["y"], z)
            out.append({**({} if at is None else {"at": [round(at[0], 3), round(at[1], 3)]}), "label": i["label"], "confidence": i.get("confidence"), "distance_m": None if z is None else round(z, 2), **{k: round(float(b[k]), 1) for k in ("x0", "y0", "x1", "y1")}})
        return out
