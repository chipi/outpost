"""The Workshop's model tools, W1a: hold a unit's colour frame and ask a model about it (RFC-0055, PRD-007 FR12; the gateway is RFC-0052's `outpost_modelgate`).

Configured when the lab's installation file has a `gateway` block (runfile.installation) and its key file passes the mode check. Not configured, and the Workshop has no
`ModelDesk`: every route of `api.py` that reaches it is the 404 any unknown path gets, and the unit's answer has no `model_tools`.

What this module decides (each is one place to change):
 - a held frame lives in memory: at most HELD_MAX, each for HELD_TTL_S; the people tick is the ask's, never stored with the frame;
 - the key is read for each live call (`read_key_file(path, var="LITELLM_API_KEY")`) and dropped; startup only checks the file's rules with `os.stat`;
 - every call, replays and refusals too, is one line of `<state>/calls/calls.jsonl` (mode 0600): the unit, the frame, what was asked and the gateway's call record,
   which holds no key, no header and no picture. A replay is answered from the earliest live answer of the same request key in that file (RFC-0052 section 4);
 - the agreement of the model's answer with the camera's own boxes is computed here (IoU 0.5 for boxes, a point inside a box for points)."""
import base64
import hashlib
import json
import os
import stat
import threading
import time
from collections import OrderedDict
from pathlib import Path

from outpost_modelgate import Gateway, ModelEntry, Registry, redact
from outpost_modelgate.keyfile import KeyFileError, read_key_file

from . import framegrab

KEY_VAR = "LITELLM_API_KEY"
HELD_MAX = 8
HELD_TTL_S = 15 * 60
VISION_TIMEOUT_S = 60       # ER 2 thinks by default; the library's 20 s was set for a faster model (scripts/experiments/b2_vision.py)
LONGEST_SIDE_PX = 2048          # the library's 1,024 would refuse a camera's 1080p colour frame; proposed, unmeasured, to be checked against each model's page (RFC-0052 section 1)
MAX_LABELS = 50
IOU_MATCH = 0.5
SEGMENTS = {"point": "vision.point", "box": "vision.detect"}
COORD_WORDS = {"yx1000": "Answers in 0 to 1000, y then x; the page shows pixels.", "xy1000": "Answers in 0 to 1000, x then y; the page shows pixels.", "pixels": "Answers in pixels."}


class DeskError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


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
            matched.append({"item": it, "camera": camera[best]})
        rows.append({"item": it, "camera": None if best is None else camera[best]})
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
            fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as f:
                f.write(text)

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
    """The gateway's `cache`: the earliest live answer of a request key in the calls file (RFC-0052 section 4: the first answer is the one a replay gives)."""

    def __init__(self, calls: CallsFile):
        self.calls = calls

    def lookup(self, sha: str):
        for row in self.calls.lines():
            rec = row.get("record") or {}
            if rec.get("request_sha256") == sha and rec.get("mode") == "live" and rec.get("status") == "answer":
                return {"items": rec["answer"]["items"]}
        return None

    def original(self, sha: str):
        for row in self.calls.lines():
            rec = row.get("record") or {}
            if rec.get("request_sha256") == sha and rec.get("mode") == "live" and rec.get("status") == "answer":
                return {k: rec.get(k) for k in ("latency_ms", "tokens_in", "tokens_out", "cost_usd", "started_at_ns")}
        return None


class ModelDesk:
    def __init__(self, base_url: str, key_file, models: dict, state: Path, *, clock_ns=time.time_ns, grab=framegrab.grab):
        entries = [ModelEntry(alias=alias, provider_model_id=alias, adapter="openai", base_url=base_url, segments=tuple(SEGMENTS.values()), coords=coords,
                              max_side_px=LONGEST_SIDE_PX, timeout_s={"vision": VISION_TIMEOUT_S}) for alias, coords in models.items()]
        first = next(iter(models))
        self.models = dict(models)
        self.key_file = Path(key_file)
        self.calls = CallsFile(state)
        self.replays = _Replays(self.calls)
        self.gateway = Gateway(Registry(entries, {s: first for s in SEGMENTS.values()}), self.replays, clock_ns=clock_ns)
        self._clock_ns = clock_ns
        self._grab = grab
        self._held = OrderedDict()   # frame id -> {unit, jpeg, ...}
        self._lock = threading.Lock()
        self._spend = None
        self._n = 0

    @classmethod
    def from_installation(cls, gw, state: Path):
        """(a desk, None) for the installation's `gateway` block, or (None, why the machine offers no model); the caller prints the why."""
        if gw is None:
            return None, None
        why = key_problem(gw.key_file)
        if why:
            return None, why
        try:
            return cls(gw.base_url, gw.key_file, gw.models, state), None
        except ValueError as e:
            return None, str(e)

    # ---- what the page learns from a unit's answer ----
    def tools(self, kinds: list) -> dict | None:
        """The `model_tools` of a unit's answer, or None when the unit has no colour stream (a unit with no picture has nothing to hold)."""
        if "image" not in kinds:
            return None
        first = next(iter(self.models))
        return {"contract_version": 1, "tools": ["compare"], "timeout_s": VISION_TIMEOUT_S,
                "models": [{"alias": a, "segments": list(SEGMENTS.values()), "default": a == first, "note": COORD_WORDS[c]} for a, c in self.models.items()],
                "camera_detector": "detections" in kinds, "score": False, "spend": self._spend}

    # ---- hold ----
    def _sweep(self, now_ns: int) -> None:
        for fid in [f for f, h in self._held.items() if h["expires_at_ns"] <= now_ns]:
            del self._held[fid]
        while len(self._held) > HELD_MAX:
            self._held.popitem(last=False)

    def hold(self, label: str, ws_url: str | None, detector: bool) -> dict:
        """Hold the unit's latest colour frame; `detector` is whether the unit's sensor page provides detections (RFC-0055's `camera_detector`), not whether the reader happens to advertise a channel."""
        if not ws_url:
            raise DeskError(409, "no_browser_face", "this unit's reader has no browser address (`ws` in the installation file), so its picture cannot be held")
        try:
            got = self._grab(ws_url, want_boxes=detector)
        except framegrab.GrabError as e:
            raise DeskError(409, "no_frame", str(e)) from None
        except OSError as e:
            raise DeskError(502, "reader_unreachable", f"the reader's browser face could not be reached: {e}") from None
        now = self._clock_ns()
        sha = hashlib.sha256(got.jpeg).hexdigest()
        with self._lock:
            self._n += 1
            fid = f"{label}-{now // 1_000_000}-{self._n}"
            self._held[fid] = {"unit": label, "jpeg": got.jpeg, "sha256": sha, "width": got.width, "height": got.height, "captured_at_ns": got.captured_at_ns,
                               "boxes": got.boxes if detector else [], "detector": detector, "expires_at_ns": now + HELD_TTL_S * 1_000_000_000}
            self._sweep(now)
        return {"frame": {"id": fid, "sha256": sha, "width": got.width, "height": got.height, "captured_at_ns": got.captured_at_ns, "origin": "real",
                          "held_at_ns": now, "image": "data:image/jpeg;base64," + base64.b64encode(got.jpeg).decode()},
                "expires_at_ns": now + HELD_TTL_S * 1_000_000_000,
                "camera": {"detector": detector, "model": got.model if detector else None, "boxes": got.boxes if detector else []}}

    def _frame(self, label: str, fid) -> dict:
        with self._lock:
            self._sweep(self._clock_ns())
            h = self._held.get(fid) if isinstance(fid, str) else None
        if h is None or h["unit"] != label:
            raise DeskError(404, "no_such_frame", f"no held frame {fid!r} for {label}: it has expired, or was never held; hold the frame again")
        return h

    # ---- ask ----
    def ask(self, label: str, body) -> dict:
        if not isinstance(body, dict):
            raise DeskError(400, "bad_request", "the body must be a JSON object")
        segment, labels, mode = body.get("segment"), body.get("labels"), body.get("mode", "live")
        if segment not in SEGMENTS.values():
            raise DeskError(400, "bad_request", "segment must be vision.point or vision.detect")
        if not (isinstance(labels, list) and 1 <= len(labels) <= MAX_LABELS and all(isinstance(x, str) and x.strip() for x in labels)):
            raise DeskError(400, "bad_request", f"labels must be a list of 1 to {MAX_LABELS} non-empty strings")
        if mode not in ("live", "replay"):
            raise DeskError(400, "bad_request", "mode must be live or replay")
        if not isinstance(body.get("people_checked"), bool):
            raise DeskError(400, "bad_request", "people_checked must be true or false")
        alias = body.get("model") or next(iter(self.models))
        if alias not in self.models:
            raise DeskError(422, "unknown_model", f"model {alias!r} is not one of {sorted(self.models)}")
        held = self._frame(label, body.get("frame"))
        if not body["people_checked"]:
            raise DeskError(409, "people_not_confirmed", "a real frame is sent to a cloud model only after a person confirms there is no one in it (RFC-0052 section 10); nothing was sent")
        key = None
        if mode == "live":
            try:
                key = read_key_file(self.key_file, var=KEY_VAR)
            except KeyFileError as e:
                raise DeskError(503, "key_unreadable", str(e)) from None
        request = {"contract_version": 1, "segment": segment, "model": alias, "mode": mode,
                   "frame": {"id": body["frame"], "width": held["width"], "height": held["height"], "encoding": "jpeg", "data": base64.b64encode(held["jpeg"]).decode(),
                             "captured_at_ns": held["captured_at_ns"], "origin": "real", "people_checked": True},
                   "query": {"labels": [x.strip() for x in labels]}}
        meta = {}
        doc, record = self.gateway.call(request, key=key, meta=meta)
        secrets = (key,) if key else ()
        asked = {"segment": segment, "labels": request["query"]["labels"]}
        call_id = f"{record['request_sha256']}-{record['started_at_ns']}"
        self.calls.append({"id": call_id, "unit": label, "frame_id": body["frame"], "at_ns": self._clock_ns(), "asked": asked, "record": record}, secrets)
        with self._lock:
            if "key_spend_usd" in meta:
                self._spend = {"key_spend_usd": meta["key_spend_usd"], "key_max_budget_usd": meta.get("key_max_budget_usd")}
            spend = self._spend
        out = dict(doc)
        out.update(call_id=call_id, cost_usd=record.get("cost_usd"), spend=spend, original=None, compare=None,
                   what_was_sent={"segment": segment, "labels": asked["labels"], "model": alias, "frame": body["frame"], "origin": "real", "people_checked": True,
                                  "image_bytes": len(held["jpeg"])})
        if doc["status"] == "answer":
            if mode == "replay":
                out["original"] = self.replays.original(record["request_sha256"])
            if held["detector"]:
                out["compare"] = compare(doc["items"], held["boxes"])
        return out

    # ---- the calls ----
    def calls_on(self, label: str, frame_id) -> dict:
        rows = [r for r in self.calls.lines() if r.get("unit") == label and r.get("frame_id") == frame_id]
        return {"frame": frame_id, "calls": [{"id": r["id"], "at_ns": r["at_ns"], "model": r["record"]["model"], "asked": r["asked"], "mode": r["record"]["mode"],
                                              "status": r["record"]["status"], "reason": r["record"]["reason"], "latency_ms": r["record"]["latency_ms"],
                                              "n_items": len((r["record"].get("answer") or {}).get("items") or []), "cost_usd": r["record"].get("cost_usd")} for r in rows]}

    def call(self, label: str, call_id: str) -> dict:
        for r in self.calls.lines():
            if r.get("unit") == label and r.get("id") == call_id:
                return {"id": call_id, "unit": label, "frame_id": r["frame_id"], "asked": r["asked"], "record": r["record"]}
        raise DeskError(404, "no_such_call", f"no call {call_id!r} for {label} in the Workshop's calls file")
