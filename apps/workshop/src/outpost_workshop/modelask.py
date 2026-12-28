"""The Workshop's model tools, W1a: hold a unit's colour frame and ask a model about it (RFC-0055, PRD-007 FR12; the gateway is RFC-0052's `outpost_modelgate`).

Configured when the lab's installation file has a `gateway` block (runfile.installation) and its key file passes the mode check. Not configured, and the Workshop has no
`ModelDesk`: every route of `api.py` that reaches it is the 404 any unknown path gets, and the unit's answer has no `model_tools`.

What this module decides (each is one place to change):
 - a held frame lives in memory: at most HELD_MAX, each for HELD_TTL_S; the PAGE uploads the picture it shows and the camera's boxes it shows over it (RFC-0055 section 2.1), so the pair
   the person saw is the pair held; the people tick is the ask's, never stored with the frame; the origin is the server's, from the reader's device (a fake one is not a real frame);
 - the key is read for each live call (`read_key_file(path, var="LITELLM_API_KEY")`) and dropped; startup only checks the file's rules with `os.stat`;
 - every call, replays and refusals too, is one line of `<state>/calls/calls.jsonl` (mode 0600): the unit, the frame, what was asked and the gateway's call record,
   which holds no key, no header and no picture. A replay is answered from the earliest live answer of the same request key in that file (RFC-0052 section 4);
 - the agreement of the model's answer with the camera's own boxes is computed here (IoU 0.5 for boxes, a point inside a box for points)."""
import base64
import hashlib
import json
import math
import os
import statistics
import stat
import struct
import sys
import threading
import time
from array import array
from collections import OrderedDict
from pathlib import Path

from outpost_modelgate import Gateway, ModelEntry, Registry, redact
from outpost_modelgate.keyfile import KeyFileError, read_key_file

from . import datasets as datasets_mod

KEY_VAR = "LITELLM_API_KEY"
HELD_MAX = 8
HELD_TTL_S = 15 * 60
FRAME_BODY_MAX = 4 << 20   # the frames route's own body limit (RFC-0055 section 2.1); every other route keeps 1 MiB
VISION_TIMEOUT_S = 60       # ER 2 thinks by default; the library's 20 s was set for a faster model (scripts/experiments/b2_vision.py)
LONGEST_SIDE_PX = 2048          # the library's 1,024 would refuse a camera's 1080p colour frame; proposed, unmeasured, to be checked against each model's page (RFC-0052 section 1)
MAX_LABELS = 50
MAX_LABEL_CHARS = 200
MAX_BOXES = 200
IOU_MATCH = 0.5
SEGMENTS = {"point": "vision.point", "box": "vision.detect"}
PATCH = 5                  # Find in 3D reads the PATCH x PATCH pixels centred on the model's point (RFC-0055 section 4)
PATCH_NEEDED = 13          # of the 25, at least this many must be valid: proposed, unmeasured (RFC-0055 section 4)
DEPTH_MAX_PIXELS = 1280 * 800   # the largest depth image a frame may carry (2 MB of samples, 2.7 MB in base64: the frames route's 4 MiB must also hold the JPEG); the OAK's is 640 x 400
PAIR_SLACK_S = 0.001            # a device's timestamps are rounded: a gap of exactly one frame interval may read a nanosecond over
PAIR_GAP_NO_RATE_S = 0.1  # how far apart in time a depth and a colour frame may be when the reader gives no rate: proposed, unmeasured
DEPTH_UNIT_M = 0.001   # a reader's 16UC1 depth is millimetres (libs/sensor/CONTRACT.md), 0 is no reading
COORD_WORDS = {"yx1000": "Answers in 0 to 1000, y then x; the page shows pixels.", "xy1000": "Answers in 0 to 1000, x then y; the page shows pixels.", "pixels": "Answers in pixels."}


class DeskError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def jpeg_size(data: bytes) -> tuple:
    """(width, height) from the first start-of-frame marker of a JPEG, or raises ValueError."""
    if data[:2] != b"\xff\xd8":
        raise ValueError("not a JPEG")
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7 or marker == 0xFF:
            i += 1 if marker == 0xFF else 2
            continue
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return w, h
        i += 2 + struct.unpack(">H", data[i + 2:i + 4])[0]
    raise ValueError("no frame header")


def patch_depth(depth: dict, x: float, y: float) -> dict:
    """The PATCH x PATCH pixels of a held depth image centred on the pixel that holds the point (x, y), in the picture's pixels. A pixel is valid when it is inside the image and above 0; the
    patch is {col, row, valid (count), needed, patch (PATCH lists of PATCH booleans, row by row), depth_m (the median of the valid pixels, or None when fewer than PATCH_NEEDED are valid)}.
    The depth is read at the colour pixel's own index: the caller has checked that the two images are the same size and that the reader says they are aligned. Never scaled, never interpolated."""
    w, h, u16, scale = depth["width"], depth["height"], depth["u16"], depth["scale"]
    col, row = min(w - 1, max(0, math.floor(x))), min(h - 1, max(0, math.floor(y)))
    half, cells, values = PATCH // 2, [], []
    for r in range(row - half, row + half + 1):
        line = []
        for c in range(col - half, col + half + 1):
            v = u16[r * w + c] if 0 <= r < h and 0 <= c < w else 0
            line.append(v > 0)
            if v > 0:
                values.append(v)
        cells.append(line)
    ok = len(values) >= PATCH_NEEDED
    return {"col": col, "row": row, "valid": len(values), "needed": PATCH_NEEDED, "patch": cells, "depth_m": statistics.median(values) * scale if ok else None}


def project(u: float, v: float, z: float, k: dict) -> dict:
    """The pinhole's position of the pixel (u, v) at the depth z (metres), in the camera's frame: x right, y down, z forward, and the distance from the camera. k is {fx, fy, cx, cy} in pixels of the
    same image. Distortion is ignored (RFC-0055 section 4)."""
    x, y = (u - k["cx"]) * z / k["fx"], (v - k["cy"]) * z / k["fy"]
    return {"x_m": x, "y_m": y, "z_m": z, "distance_m": math.sqrt(x * x + y * y + z * z)}


def find3d_refusal(depth_size, colour_size, facts: dict):
    """(code, message) of why Find in 3D cannot run for a depth image and a colour picture of these sizes `(w, h)` with what the reader says (`facts`: aligned, why, intrinsics), or None.
    One rule for the route (the held frame's sizes) and for the page's `model_tools.find3d` (the reader's offered sizes)."""
    if depth_size != colour_size:
        return ("depth_not_aligned", f"the depth image is {depth_size[0]} x {depth_size[1]} and the colour picture {colour_size[0]} x {colour_size[1]}: a depth pixel is read at the colour pixel's own index, "
                                     "so two sizes cannot be read together, and the server does not scale an index")
    if facts is None:   # the sizes alone, before the reader is asked
        return None
    if not facts["aligned"]:
        return ("depth_not_aligned", facts["why"])
    k = facts["intrinsics"]
    if k is None:
        return ("intrinsics_unknown", "the reader does not publish this camera's colour intrinsics where the Workshop can read them (its `calibration.read` has no `color` entry), so a pixel cannot be turned into a position")
    if (k["width"], k["height"]) != tuple(colour_size):
        return ("intrinsics_unknown", f"the reader's colour intrinsics are for {k['width']} x {k['height']} and the picture is {colour_size[0]} x {colour_size[1]}: the camera is in another mode than when the frame was held")
    return None


def color_intrinsics(calibration) -> dict | None:
    """The colour stream's {width, height, fx, fy, cx, cy} out of a reader's `calibration.read` answer, or None when it does not give them in that shape: the fake and the realsense driver publish
    `calibration["color"]` as an Intrinsics (libs/sensor `Intrinsics.to_dict`); the OAK's `calibration` is depthai's own EEPROM JSON, which has none, so there is nothing to read there."""
    cal = (calibration or {}).get("calibration") if isinstance(calibration, dict) else None
    c = cal.get("color") if isinstance(cal, dict) else None
    if not isinstance(c, dict):
        return None
    out = {k: c.get(k) for k in ("width", "height", "fx", "fy", "cx", "cy")}
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in out.values()) or out["fx"] <= 0 or out["fy"] <= 0:
        return None
    return out


def is_fake_device(identity) -> bool:
    """Whether a reader's device is a stand-in: the fake driver says so in its identity (maker Fake, an SDK named fake-...). Only the fake is recognised today (RFC-0055 question 6 is answered in part)."""
    ident = identity if isinstance(identity, dict) else {}
    return str(ident.get("maker", "")).lower() == "fake" or str(ident.get("sdk", "")).lower().startswith("fake")


def key_problem(path) -> str | None:
    """Why the key file would be refused, or None: keyfile.read_key_file's rules, checked with os.stat and without opening it (FR12.1: the key is read only when a call is made)."""
    path = os.fspath(path)
    if not os.path.isabs(path):
        return "the key file's path must be absolute"
    try:
        st = os.lstat(path)
    except OSError as e:
        return f"cannot stat the key file: {e.strerror}"
    if not stat.S_ISREG(st.st_mode):
        return "the key file is not a regular file"
    if st.st_mode & 0o077:
        return f"the key file is group- or world-accessible (mode {st.st_mode & 0o777:04o}); it must be 0600"
    if st.st_uid != os.geteuid():
        return "the key file is not owned by the user running the Workshop"
    return None


def iou(a: dict, b: dict) -> float:
    w, h = min(a["x1"], b["x1"]) - max(a["x0"], b["x0"]), min(a["y1"], b["y1"]) - max(a["y0"], b["y0"])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    union = (a["x1"] - a["x0"]) * (a["y1"] - a["y0"]) + (b["x1"] - b["x0"]) * (b["y1"] - b["y0"]) - inter
    return inter / union if union > 0 else 0.0


def inside(x: float, y: float, b: dict) -> bool:
    return b["x0"] <= x <= b["x1"] and b["y0"] <= y <= b["y1"]


def compare(items: list, camera: list) -> dict:
    """The model's items against the camera's own boxes, one camera box for one item at most.

    A box item takes the untaken camera box it overlaps most, at IoU 0.5 or more; a point item takes the smallest untaken camera box that contains it. Items are taken in the order the model
    gave them. Returns {matched: [{item, camera}], only_camera: [camera box], only_model: [item], rows: [{item, camera or None}] in the model's order}; each `camera` is the box with
    its label, confidence and distance."""
    same = lambda it, c: it["label"].strip().lower() == str(c["label"]).strip().lower()  # noqa: E731  (geometry decides a match; the labels are said beside it, never required)
    taken, matched, only_model, rows = set(), [], [], []
    for it in items:
        best, best_score = None, None
        for j, c in enumerate(camera):
            if j in taken:
                continue
            if "box" in it:
                score = iou(it["box"], c["box"])
                ok = score >= IOU_MATCH
            else:
                ok = inside(it["x"], it["y"], c["box"])
                score = -((c["box"]["x1"] - c["box"]["x0"]) * (c["box"]["y1"] - c["box"]["y0"]))   # the smallest box that holds the point
            if ok and (best is None or score > best_score):
                best, best_score = j, score
        if best is None:
            only_model.append(it)
        else:
            taken.add(best)
            matched.append({"item": it, "camera": camera[best], "same_label": same(it, camera[best])})
        rows.append({"item": it, "camera": None if best is None else camera[best], "same_label": None if best is None else same(it, camera[best])})
    return {"matched": matched, "only_camera": [c for j, c in enumerate(camera) if j not in taken], "only_model": only_model, "rows": rows}


class CallsFile:
    """`<state>/calls/calls.jsonl`: one JSON object a line, appended under a lock, read whole at the request (nothing is cached)."""

    def __init__(self, state: Path):
        self.folder = Path(state) / "calls"
        self.path = self.folder / "calls.jsonl"
        self._lock = threading.Lock()

    def append(self, line: dict, secrets=()) -> None:
        text = redact(json.dumps(line, ensure_ascii=False, sort_keys=True), secrets) + "\n"   # belt: a key that got into a line anyhow is not written
        with self._lock:
            self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            fd = os.open(self.path, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(fd, "a+b") as f:
                if f.tell() > 0:   # a line cut short by a crash must not take the next call's record with it
                    f.seek(-1, os.SEEK_END)
                    if f.read(1) != b"\n":
                        f.write(b"\n")
                f.write(text.encode("utf-8"))

    def lines(self) -> list:
        with self._lock:
            try:
                raw = self.path.read_text(encoding="utf-8")
            except FileNotFoundError:
                return []
        out = []
        for row in raw.splitlines():
            try:
                out.append(json.loads(row))
            except ValueError:
                continue   # a half-written last line is not a call
        return out


class _Replays:
    """The gateway's `cache`: the earliest live answer of a request key in the calls file (RFC-0052 section 4: the first answer is the one a replay gives). A stand-in's answers
    (`gateway.stand_in`) replay for a stand-in only: a fake's answer is never read back as a model's."""

    def __init__(self, calls: CallsFile, stand_in: bool = False):
        self.calls, self.stand_in = calls, stand_in

    def _first(self, sha: str):
        for row in self.calls.lines():
            rec = row.get("record") or {}
            if rec.get("request_sha256") == sha and rec.get("mode") == "live" and rec.get("status") == "answer" and bool(row.get("stand_in")) == self.stand_in:
                return rec
        return None

    def lookup(self, sha: str):
        rec = self._first(sha)
        return {"items": rec["answer"]["items"]} if rec else None

    def original(self, sha: str):
        rec = self._first(sha)
        return {k: rec.get(k) for k in ("latency_ms", "tokens_in", "tokens_out", "cost_usd", "started_at_ns")} if rec else None


class ModelDesk:
    def __init__(self, base_url: str, key_file, models: dict, state: Path, *, allow_test_frames: bool = False, stand_in: bool = False, clock_ns=time.time_ns, datasets: Path | None = None):
        entries = [ModelEntry(alias=alias, provider_model_id=alias, adapter="openai", base_url=base_url, segments=tuple(SEGMENTS.values()), coords=coords,
                              max_side_px=LONGEST_SIDE_PX, timeout_s={"vision": VISION_TIMEOUT_S}) for alias, coords in models.items()]
        first = next(iter(models))
        self.models = dict(models)
        self.key_file = Path(key_file)
        self.calls = CallsFile(state)
        self.stand_in = stand_in
        self.replays = _Replays(self.calls, stand_in)
        self.gateway = Gateway(Registry(entries, {s: first for s in SEGMENTS.values()}), self.replays, clock_ns=clock_ns)
        self._clock_ns = clock_ns
        self.allow_test_frames = allow_test_frames
        self._held = OrderedDict()   # frame id -> {unit, jpeg, ...}
        self._lock = threading.Lock()
        self._spend = None
        self._n = 0
        # W1c: the datasets live in `runfile.layout.datasets`, under the machine's data folder (RFC-0056 section 1); with no writable data folder there is no Label, and its routes are the 404 of an unknown path
        self.datasets = datasets_mod.Datasets(datasets, clock_ns) if datasets is not None and datasets_mod.Datasets.usable(datasets) else None

    @classmethod
    def from_installation(cls, gw, state: Path, datasets: Path | None = None):
        """(a desk, None) for the installation's `gateway` block, or (None, why the machine offers no model); the caller prints the why."""
        if gw is None:
            return None, None
        why = key_problem(gw.key_file)
        if why:
            return None, why
        try:
            return cls(gw.base_url, gw.key_file, gw.aliases, state, allow_test_frames=gw.allow_test_frames, stand_in=gw.stand_in, datasets=datasets), None
        except ValueError as e:
            return None, str(e)

    # ---- what the page learns from a unit's answer ----
    def tools(self, kinds: list) -> dict | None:
        """The `model_tools` of a unit's answer, or None when the unit has no colour stream (a unit with no picture has nothing to hold)."""
        if "image" not in kinds:
            return None
        first = next(iter(self.models))
        return {"contract_version": 1, "tools": ["compare"] + (["find3d"] if "depth_image" in kinds else []) + (["label"] if self.datasets is not None else []), "timeout_s": VISION_TIMEOUT_S,
                "models": [{"alias": a, "segments": list(SEGMENTS.values()), "default": a == first, "note": COORD_WORDS[c]} for a, c in self.models.items()],
                "camera_detector": "detections" in kinds, "score": False, "stand_in": self.stand_in, "spend": self._spend, "frame_upload_limit_bytes": FRAME_BODY_MAX}

    # ---- hold ----
    def _sweep(self, now_ns: int) -> None:
        for fid in [f for f, h in self._held.items() if h["expires_at_ns"] <= now_ns]:
            del self._held[fid]
        while len(self._held) > HELD_MAX:
            self._held.popitem(last=False)

    def hold(self, label: str, body, detector: bool, fake: bool) -> dict:
        """Hold the frame the page uploaded: `{encoding: "jpeg", width, height, data (base64), captured_at_ns, camera_boxes}`. `detector` is whether the unit's sensor page provides detections
        (RFC-0055's `camera_detector`); `camera_boxes` is a list of {label, confidence, distance_m, x0, y0, x1, y1} in the picture's pixels, or null when the page has not seen the detector's boxes
        (held as "not seen": no agreement is computed, never an empty list). `fake` is whether the reader's device is a stand-in: refused 422 `not_a_real_frame`, unless the installation allows test frames,
        and then the frame's origin is `sim`, never `real`."""
        if fake and not self.allow_test_frames:
            raise DeskError(422, "not_a_real_frame", "this unit's reader is a fake or simulated device, so its frame is not a real frame; a Workshop that sends test frames says so with `allow_test_frames` in its gateway settings")
        if not isinstance(body, dict):
            raise DeskError(400, "bad_request", "the body must be a JSON object")
        if body.get("encoding") != "jpeg":
            raise DeskError(400, "bad_request", "encoding must be jpeg")
        try:
            jpeg = base64.b64decode(body.get("data") if isinstance(body.get("data"), str) else "", validate=True)
            w, h = jpeg_size(jpeg)
        except (ValueError, struct.error):
            raise DeskError(400, "bad_request", "data must be a base64 JPEG") from None
        if (body.get("width"), body.get("height")) != (w, h):
            raise DeskError(400, "bad_request", f"width and height say {body.get('width')} x {body.get('height')} and the JPEG is {w} x {h}")
        at = body.get("captured_at_ns")
        if not (isinstance(at, int) and not isinstance(at, bool) and at >= 0):
            raise DeskError(400, "bad_request", "captured_at_ns must be a non-negative integer")
        boxes = None
        raw = body.get("camera_boxes")
        if detector and raw is not None:
            if not (isinstance(raw, list) and len(raw) <= MAX_BOXES):
                raise DeskError(400, "bad_request", f"camera_boxes must be null or a list of at most {MAX_BOXES} boxes")
            boxes = []
            for b in raw:
                ok = isinstance(b, dict) and all(isinstance(b.get(k), (int, float)) and not isinstance(b.get(k), bool) and b[k] == b[k] and abs(b[k]) < 1e7 for k in ("x0", "y0", "x1", "y1")) \
                    and isinstance(b.get("label"), str) and (b.get("confidence") is None or isinstance(b["confidence"], (int, float))) and (b.get("distance_m") is None or isinstance(b["distance_m"], (int, float)))
                if not ok:
                    raise DeskError(400, "bad_request", "a camera box is {label, confidence, distance_m, x0, y0, x1, y1}")
                boxes.append({"label": b["label"], "confidence": b.get("confidence"), "distance_m": b.get("distance_m"), "box": {k: float(b[k]) for k in ("x0", "y0", "x1", "y1")}})
        msha = body.get("camera_model_sha256")
        if msha is not None and not (isinstance(msha, str) and datasets_mod.SHA.fullmatch(msha)):
            raise DeskError(400, "bad_request", "camera_model_sha256 must be null or 64 lower-case hex characters (the checksum the detector's stream names)")
        depth = self._depth_of(body.get("depth"))
        cd = body.get("color_device_ns")
        if cd is not None and not (isinstance(cd, int) and not isinstance(cd, bool) and cd >= 0):
            raise DeskError(400, "bad_request", "color_device_ns must be a non-negative integer (the colour frame's time on the device's clock)")
        origin = "sim" if fake else "real"
        now = self._clock_ns()
        sha = hashlib.sha256(jpeg).hexdigest()
        with self._lock:
            self._n += 1
            fid = f"{label}-{now // 1_000_000}-{self._n}"
            self._held[fid] = {"unit": label, "jpeg": jpeg, "sha256": sha, "width": w, "height": h, "captured_at_ns": at, "boxes": boxes, "model_sha256": msha if boxes is not None else None, "detector": detector, "origin": origin, "depth": depth, "color_device_ns": cd,
                               "expires_at_ns": now + HELD_TTL_S * 1_000_000_000}
            self._sweep(now)
        return {"frame": {"id": fid, "sha256": sha, "width": w, "height": h, "captured_at_ns": at, "held_at_ns": now, "origin": origin,
                          "depth": None if depth is None else {"width": depth["width"], "height": depth["height"], "scale_m_per_unit": depth["scale"]}},
                "expires_at_ns": now + HELD_TTL_S * 1_000_000_000, "camera": {"detector": detector, "boxes": boxes}}

    @staticmethod
    def _depth_of(raw):
        """The depth image the page uploaded with the frame, `{encoding: "16UC1", width, height, data (base64, little-endian), scale_m_per_unit?}`, as {width, height, u16, scale}; None when the page sent none."""
        if raw is None:
            return None
        bad = lambda why: DeskError(400, "bad_request", f"depth {why}")  # noqa: E731
        if not isinstance(raw, dict) or raw.get("encoding") != "16UC1":
            raise bad("must be {encoding: \"16UC1\", width, height, data, scale_m_per_unit?}")
        w, h = raw.get("width"), raw.get("height")
        if not all(isinstance(n, int) and not isinstance(n, bool) and n >= 1 for n in (w, h)) or w * h > DEPTH_MAX_PIXELS:
            raise bad(f"width and height must be whole numbers from 1 with width x height at most {DEPTH_MAX_PIXELS} pixels")
        if raw.get("device_ns") is not None and not (isinstance(raw["device_ns"], int) and not isinstance(raw["device_ns"], bool) and raw["device_ns"] >= 0):
            raise bad("device_ns must be a non-negative integer (the frame's time on the device's clock)")
        scale = raw.get("scale_m_per_unit", DEPTH_UNIT_M)
        if not (isinstance(scale, (int, float)) and not isinstance(scale, bool) and 0 < scale <= 1):
            raise bad("scale_m_per_unit must be a number above 0 and at most 1 (the default is 0.001: millimetres)")
        try:
            data = base64.b64decode(raw.get("data") if isinstance(raw.get("data"), str) else "", validate=True)
        except ValueError:
            raise bad("data must be base64") from None
        if len(data) != w * h * 2:
            raise bad(f"data is {len(data)} bytes and {w} x {h} 16UC1 is {w * h * 2}")
        u16 = array("H")
        u16.frombytes(data)
        if sys.byteorder == "big":
            u16.byteswap()
        return {"width": w, "height": h, "u16": u16, "scale": float(scale), "device_ns": raw.get("device_ns")}

    def _frame(self, label: str, fid) -> dict:
        with self._lock:
            self._sweep(self._clock_ns())
            h = self._held.get(fid) if isinstance(fid, str) else None
        if h is None or h["unit"] != label:
            raise DeskError(404, "no_such_frame", f"no held frame {fid!r} for {label}: it has expired, or was never held; hold the frame again")
        return h

    # ---- ask ----
    @staticmethod
    def _not_blind(body: dict) -> None:
        """An ask aimed at a `heldout/` target (the optional `dataset` of the body) is refused before anything is read or sent: a held-out set is labelled blind (RFC-0056 section 1)."""
        if datasets_mod.blind(body.get("dataset")):
            raise DeskError(409, "blind_set", "a held-out set is labelled blind: a model's proposal is never shown on one. Nothing was sent")

    def ask(self, label: str, body) -> dict:
        if not isinstance(body, dict):
            raise DeskError(400, "bad_request", "the body must be a JSON object")
        self._not_blind(body)
        segment, labels, mode = body.get("segment"), body.get("labels"), body.get("mode", "live")
        if segment not in SEGMENTS.values():
            raise DeskError(400, "bad_request", "segment must be vision.point or vision.detect")
        if not (isinstance(labels, list) and 1 <= len(labels) <= MAX_LABELS and all(isinstance(x, str) and x.strip() and len(x.strip()) <= MAX_LABEL_CHARS for x in labels)):
            raise DeskError(400, "bad_request", f"labels must be a list of 1 to {MAX_LABELS} non-empty strings of at most {MAX_LABEL_CHARS} characters")
        if "*" in [x.strip() for x in labels] and len(labels) > 1:
            raise DeskError(400, "bad_request", "\"*\" (all objects) must be the only label")
        if mode not in ("live", "replay"):
            raise DeskError(400, "bad_request", "mode must be live or replay")
        if not isinstance(body.get("people_checked"), bool):
            raise DeskError(400, "bad_request", "people_checked must be true or false")
        alias = body.get("model") or next(iter(self.models))
        if alias not in self.models:
            raise DeskError(422, "unknown_model", f"model {alias!r} is not one of {sorted(self.models)}")
        held = self._frame(label, body.get("frame"))
        if held["origin"] != "sim" and not body["people_checked"]:
            raise DeskError(409, "people_not_confirmed", "a real frame is sent to a cloud model only after a person confirms there is no one in it (RFC-0052 section 10); nothing was sent")
        key = None
        if mode == "live":
            try:
                key = read_key_file(self.key_file, var=KEY_VAR)
            except KeyFileError as e:
                raise DeskError(503, "key_unreadable", str(e)) from None
        request = {"contract_version": 1, "segment": segment, "model": alias, "mode": mode,
                   "frame": {"id": body["frame"], "width": held["width"], "height": held["height"], "encoding": "jpeg", "data": base64.b64encode(held["jpeg"]).decode(),
                             "captured_at_ns": held["captured_at_ns"], "origin": held["origin"], **({"people_checked": True} if held["origin"] != "sim" else {})},
                   "query": {"labels": [x.strip() for x in labels]}}
        meta = {}
        doc, record = self.gateway.call(request, key=key, meta=meta)
        secrets = (key,) if key else ()
        asked = {"segment": segment, "labels": request["query"]["labels"]}
        call_id = f"{record['request_sha256']}-{record['started_at_ns']}"
        recorded, warning = True, None
        try:
            self.calls.append({"id": call_id, "unit": label, "frame_id": body["frame"], "at_ns": self._clock_ns(), "asked": asked, **({"stand_in": True} if self.stand_in else {}), "record": record}, secrets)
        except OSError as e:   # the call was made and paid for: the answer is still the person's, and they are told it was not written down
            recorded, warning = False, f"the call was made but its record could not be written ({e.strerror}); it will not be in the calls list"
        with self._lock:
            if "key_spend_usd" in meta:
                self._spend = {"key_spend_usd": meta["key_spend_usd"], "key_max_budget_usd": meta.get("key_max_budget_usd")}
            spend = self._spend
        out = dict(doc)
        out.update(call_id=call_id, recorded=recorded, warning=warning, cost_usd=record.get("cost_usd"), spend=spend, original=None, compare=None,
                   what_was_sent={"segment": segment, "labels": asked["labels"], "model": alias, "frame": body["frame"], "origin": held["origin"], "people_checked": held["origin"] != "sim",
                                  "image_bytes": len(held["jpeg"])})
        if doc["status"] == "answer":
            if mode == "replay":
                out["original"] = self.replays.original(record["request_sha256"])
            if held["detector"] and held["boxes"] is not None:
                out["compare"] = compare(doc["items"], held["boxes"])
        return out

    # ---- find in 3D (W1b) ----
    def find3d(self, label: str, body, facts) -> dict:
        """The model's point for one label, the depth under it and its position in the camera's frame (RFC-0055 section 4). `body` is {frame, label, model?, mode?, people_checked}; `facts()` is what
        the reader says, read only once the held frame has passed its own checks: {aligned: whether the reader says depth is aligned to colour, why: the words for it when not,
        intrinsics: color_intrinsics()'s answer or None, pair_interval_s and pair_interval_from: how far apart in time the depth and the colour frame may be, and where that number is from}.

        Refused before any model is asked (nothing is spent): the frame has no depth (409 `no_depth`); its depth and colour sizes differ, or the reader does not say they are aligned
        (422 `depth_not_aligned`: the server never scales an index); the reader gives no colour intrinsics at the colour's size (422 `intrinsics_unknown`); the two frames' device times differ by more than one frame interval, or are not given (409 `frames_not_paired`). Then one call to the gateway, as `ask`
        makes it (the people rule, the record, the replay), segment vision.point. Of the model's points only the first is located; one off the picture is 422 `point_outside_frame` (after the call, which is recorded). `find3d` of the answer is null for a no-answer."""
        if not isinstance(body, dict):
            raise DeskError(400, "bad_request", "the body must be a JSON object")
        self._not_blind(body)
        text = body.get("label")
        if not (isinstance(text, str) and text.strip() and len(text.strip()) <= MAX_LABEL_CHARS and text.strip() != "*" and "," not in text):
            raise DeskError(400, "bad_request", f"label must be one object to find: a non-empty string of at most {MAX_LABEL_CHARS} characters, not \"*\", with no comma")
        held = self._frame(label, body.get("frame"))
        depth = held["depth"]
        if depth is None:
            raise DeskError(409, "no_depth", "this frame was held without a depth image: switch the Depth stream on in the live view, then hold a new frame")
        why = find3d_refusal((depth["width"], depth["height"]), (held["width"], held["height"]), None)
        if why:
            raise DeskError(422, why[0], why[1])
        known = facts()
        why = find3d_refusal((depth["width"], depth["height"]), (held["width"], held["height"]), known)
        if why:
            raise DeskError(422, why[0], why[1])
        dt, ct = depth["device_ns"], held["color_device_ns"]
        gap = known["pair_interval_s"]
        if dt is None or ct is None:
            raise DeskError(409, "frames_not_paired", "the page did not send the capture times of the depth and colour frames, so they cannot be shown to be of the same moment: hold the frame again")
        if abs(dt - ct) / 1e9 > gap + PAIR_SLACK_S:
            raise DeskError(409, "frames_not_paired", f"the depth frame and the colour frame were taken {abs(dt - ct) / 1e6:.0f} ms apart, more than one frame interval ({gap * 1000:.0f} ms, {known['pair_interval_from']}, and 1 ms for timestamp rounding): hold the frame again")
        k = known["intrinsics"]
        out = self.ask(label, {"frame": body.get("frame"), "segment": SEGMENTS["point"], "labels": [text.strip()], "model": body.get("model"), "mode": body.get("mode", "live"),
                               "people_checked": body.get("people_checked")})
        out["compare"], out["find3d"] = None, None
        if out["status"] != "answer":
            return out
        if not out["items"]:
            out["find3d"] = {"state": "nothing"}
            return out
        item = out["items"][0]
        if not (0 <= item["x"] < held["width"] and 0 <= item["y"] < held["height"]):   # the call was made and is recorded; no pixel is guessed for a point off the picture
            raise DeskError(422, "point_outside_frame", f"the model's point ({item['x']:.1f}, {item['y']:.1f}) is outside the {held['width']} x {held['height']} picture, so there is no pixel to read a depth at (the call is in the calls list)")
        found = patch_depth(depth, item["x"], item["y"])
        read = {"width": depth["width"], "height": depth["height"], "scale_m_per_unit": depth["scale"], "col": found["col"], "row": found["row"], "patch": found["patch"], "valid": found["valid"], "needed": found["needed"]}
        res = {"item": item, "intrinsics": {**k, "source": "the reader's calibration.read, colour stream"}, "depth": {**read, "median_m": found["depth_m"]}, "position": None, "distance_m": None, "camera": None,
               "provenance": {"point": ["model"], "depth": ["device", "derived"], "position": ["derived"], "distance": ["derived"], "camera": ["device"], "difference": ["derived"]}}
        if found["depth_m"] is None:
            res["state"] = "hole"
            out["find3d"] = res
            return out
        p = project(item["x"], item["y"], found["depth_m"], k)
        res["state"], res["position"], res["distance_m"] = "found", {k2: p[k2] for k2 in ("x_m", "y_m", "z_m")}, p["distance_m"]
        if held["detector"] and held["boxes"] is not None:
            cam = compare([item], held["boxes"])["rows"][0]["camera"]
            if cam is not None:   # a detector gives a distance along its axis only (libs/sensor/CONTRACT.md), so only Z is compared; a box with no distance is not compared
                d = cam["distance_m"]
                res["camera"] = {"label": cam["label"], "confidence": cam["confidence"], "box": cam["box"], "distance_m": d, "difference_cm": {"z": None if d is None else (p["z_m"] - d) * 100}}
        out["find3d"] = res
        return out

    # ---- label (W1c) ----
    def label(self, label: str, body) -> dict:
        """Save a person's decisions on a held frame into a dataset's draft (RFC-0056 section 2). `body` is {frame, dataset, people_checked, boxes: [{class, x0, y0, x1, y1, state, proposer, edited, call?}]}.
        The people tick is sent again here (RFC-0056 open question 3): a missing or false one is `409 people_not_confirmed`, and this holds for a test frame too. Nothing leaves the machine."""
        if not isinstance(body, dict):
            raise DeskError(400, "bad_request", "the body must be a JSON object")
        try:
            name = datasets_mod.check_name(body.get("dataset"))
            held = self._frame(label, body.get("frame"))
            if body.get("people_checked") is not True:
                raise DeskError(409, "people_not_confirmed", "a frame is saved to a dataset only after a person confirms there is no one in it (RFC-0056 section 5); nothing was saved")
            boxes = datasets_mod.parse_boxes(body.get("boxes"), held["width"], held["height"], self.models)
            return self.datasets.save(label, name, held, boxes)
        except datasets_mod.DatasetError as e:
            raise DeskError(e.status, e.code, e.message) from None

    def dataset_call(self, fn, *args):
        try:
            return fn(*args)
        except datasets_mod.DatasetError as e:
            raise DeskError(e.status, e.code, e.message) from None

    # ---- the calls ----
    def calls_on(self, label: str, frame_id) -> dict:
        rows = [r for r in self.calls.lines() if r.get("unit") == label and r.get("frame_id") == frame_id]
        return {"frame": frame_id, "calls": [{"id": r["id"], "at_ns": r["at_ns"], "model": r["record"]["model"], "asked": r["asked"], "mode": r["record"]["mode"], "stand_in": bool(r.get("stand_in")),
                                              "status": r["record"]["status"], "reason": r["record"]["reason"], "latency_ms": r["record"]["latency_ms"],
                                              "n_items": len((r["record"].get("answer") or {}).get("items") or []), "cost_usd": r["record"].get("cost_usd")} for r in rows]}

    def call(self, label: str, call_id: str) -> dict:
        for r in self.calls.lines():
            if r.get("unit") == label and r.get("id") == call_id:
                return {"id": call_id, "unit": label, "frame_id": r["frame_id"], "asked": r["asked"], "stand_in": bool(r.get("stand_in")), "record": r["record"]}
        raise DeskError(404, "no_such_call", f"no call {call_id!r} for {label} in the Workshop's calls file")
