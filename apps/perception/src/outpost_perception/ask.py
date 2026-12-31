"""One ask of a model, and the loop that makes them (RFC-0053 3.2's reason table, 3.8.1, 3.9).

`Asker.ask_once()` takes one frame from the image socket, asks the gateway for it (`vision.point` or `vision.detect`, the labels the profile's vocabulary names), converts the answer, and writes
the call record and the result to the recording. Every failure is one state, never an exception: a result of status `unavailable` with a reason and no detection, which a consumer reads as no
information and never as nothing there. `Loop` makes asks at `period_s` start to start (`moving_period_s` while the navigator says the robot is driving, `pace`), never two in flight, from the goal's first moment (`record.start`) to its end (`record.stop`, Q27).

Nothing here reads the scene or the truth: the prompt is the vocabulary, the frame is the camera's, the numbers are the profile's.
"""

import base64
import struct
import threading
import time
import zlib
from collections import OrderedDict
from hashlib import sha256
from pathlib import Path

from outpost_modelgate import Gateway
from runfile import perceptioncontract as pc
from runfile import steppedclock

from outpost_perception import colour, convert, cutout, imageclient, runclock
from outpost_perception.config import Config

PRICE_ASSUMED_USD = 0.01    # what a call is taken to cost before a reply has named a price, and one whose reply names none: chosen, about four times robot-er2's 0.0024 USD of 2026-12-28

BACKOFF_CAP = 10        # RFC-0053 3.2: after `unavailable`, the period doubled per failure in a row, at most 10 periods
PICTURES_KEPT = 200     # small pictures of things held for a reader, the oldest dropped: about 2 MB
LOOK_S = 0.05           # how often a stepped run's loop looks at the pace and the goal's end while it waits for the next ask


def depth_png(width: int, height: int, values: list) -> bytes:
    """A 16-bit greyscale PNG of row-major uint16 values (filter 0 on every scanline; PNG's samples are big-endian)."""
    raw = b"".join(b"\x00" + struct.pack(f">{width}H", *values[y * width:(y + 1) * width]) for y in range(height))

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 16, 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")


class Asker:
    def __init__(self, config: Config, image_path, gateway: Gateway, key: str, recording, clock_ns=time.time_ns, image=imageclient.image, say=lambda m: None, keep_frames=None, keep_depth=False,
                 run_clock=None, free=False):
        """`run_clock`: a stepped run's (`runclock.RunClock`), then `clock_ns` is its own; None on real time. `free`: the installation says the model costs nothing (`gateway.free`)."""
        self.free = free
        self.run_clock = run_clock
        self.pictures = OrderedDict()       # {sha256: PNG}, the control seam's `picture` answers from it
        clock_ns = clock_ns if run_clock is None else run_clock.time_ns
        self.cfg, self.image_path, self.gateway, self.key, self.recording = config, image_path, gateway, key, recording
        self._clock, self._image, self._say = clock_ns, image, say
        self.keep_frames = Path(keep_frames) if keep_frames else None      # a diagnostic, not a robot value: every frame sent is kept under its image_sha256
        self.keep_depth = keep_depth      # with it, the frame's depth too, beside the frame (`_keep`)
        self._lock = threading.Lock()
        self.too_near = []              # of the latest answer: named things nearer than the camera measures, for a navigator that asks (`served`)
        self.moving = False             # what the navigator last said (`pace`); standing until it says otherwise
        self.paced = threading.Event()  # set by a change of pace: the loop's wait is worked out again
        self._goal = 0                  # which goal an ask belongs to: one that comes back in the next goal is not its
        self.begin()

    def begin(self, max_s: float | None = None, max_usd: float | None = None, names=()) -> None:
        """A goal's first moment: the counters are the goal's (Q21). What ends its asks is its own time, `max_s` over the period, and its own money, `max_usd` (3.9.3 as amended 2026-12-29);
        None is no such limit, and `control.Control` lets no goal that may cost money start without one.
        `names`: things the goal looks for in its own words (`shoe`), asked for beside the vocabulary's kinds, for this goal only. One the vocabulary lists already is its row, colour check included."""
        own = {convert.normalise(n) for n in names if convert.kind_of(n, self.cfg.vocabulary) is None}
        if own and self.cfg.unlisted is None:
            raise ValueError("the profile's perception sensor has no `unlisted` size: it can look for its vocabulary's kinds only")
        self.vocabulary = {**self.cfg.vocabulary, **{k: {**self.cfg.unlisted, "depth_only": True} for k in sorted(own)}}
        one = {k.removesuffix("s") for k in self.vocabulary}        # `shoes` beside a goal's `shoe` would be the same thing under two names
        others = [n for n in self.cfg.lookalikes if convert.kind_of(n, self.vocabulary) is None and convert.normalise(n).removesuffix("s") not in one] if own else []
        self.labels = [k.replace("_", " ") for k in (*self.vocabulary, *others)]
        self._goal += 1
        self.seq = 0
        self.final = None                   # the reason of the last result when it was final
        self.latest = self.result("unavailable", "starting")
        self.cap = None if max_s is None else max(1, int(max_s // self.cfg.period_s))
        self.max_usd, self.dearest = max_usd, None      # the highest price a reply of this goal named
        self.counts = {"asks": 0, "answers": 0, "unavailable": {}, "unranged": 0, "calls": 0, "live_calls": 0, "cost_usd": 0.0, "unpriced": 0}
        self.refused_in_a_row = self.unavailable_in_a_row = 0
        self.budget = None
        self.view = None                    # (the items, the picture they are of) of the latest answer, for a person who watches (look.py); nothing here reads it
        self._inflight = None
        self._closed = False

    # ---- the result of one finished ask ---------------------------------------------------------------------------------------------------------------

    def result(self, status: str, reason: str | None, captured_at_ns=None, detections=(), dropped=(), final=False, answered=None) -> dict:
        """3.2's result as the socket serves it: `seq` is 0 before any ask has finished, then one more for every ask, answer or no-answer."""
        out = {"wall_ns": self._clock(), "seq": self.seq, "status": status, "final": bool(final), "captured_at_ns": captured_at_ns,
               "answered_at_ns": answered, "detections": list(detections), "dropped": list(dropped)}
        if reason is not None:
            out["reason"] = reason
        return out

    def _finish(self, status, reason, frame_id=None, sha=None, goal=None, **kw) -> dict:
        """The result of a finished ask, kept as `latest` and written to the recording with the ask's frame and request hash (3.8.6); None when the goal has ended under it."""
        with self._lock:
            if self._closed or goal not in (None, self._goal):
                return None
            self.seq += 1
            final = kw.pop("final", False) or pc.is_final(reason, self.refused_in_a_row)
            self.too_near = kw.pop("too_near", [])
            res = self.result(status, reason, answered=self._clock(), final=final, **kw)
            if status == "answer":
                self.counts["answers"] += 1
            else:
                self.counts["unavailable"][reason] = self.counts["unavailable"].get(reason, 0) + 1
            if final:
                self.final = reason or "answer"
            self.latest = res
            self.recording.write_answer({**{k: v for k, v in res.items() if k != "wall_ns"}, "frame_id": frame_id, "request_sha256": sha})
            return res

    def served(self, too_near: bool = False) -> dict:
        """`latest` as the seam's socket gives it now (3.2), with this request's own clock. After the goal's end it is `starting` again: an answer belongs to its goal, and the next goal's navigator
        may ask before its `record.start`."""
        with self._lock:
            if self._closed:
                return {**self.result("unavailable", "starting"), "seq": 0, **({"too_near": []} if too_near else {})}
            return {**self.latest, "wall_ns": self._clock(), **({"too_near": list(self.too_near)} if too_near else {})}

    def price(self) -> float:
        """What the next call is taken to cost: the dearest so far, a free model's 0 included, or while no reply has named a price PRICE_ASSUMED_USD, 0 for a model the installation says is free."""
        return (0.0 if self.free else PRICE_ASSUMED_USD) if self.dearest is None else self.dearest

    # ---- one ask --------------------------------------------------------------------------------------------------------------------------------

    def ask_once(self) -> dict | None:
        """One ask, finished: its result (also written), or None when the goal has ended under it (`stop`) and the result belongs to no recording."""
        if self.final is not None:
            return None
        if self.cap is not None and self.counts["asks"] >= self.cap:
            return self._finish("unavailable", "goal_cap", final=True)
        if self.max_usd is not None and self.counts["cost_usd"] + self.price() > self.max_usd:      # before the call: the limit is passed by at most what a call costs above the dearest before it
            return self._finish("unavailable", "mission_budget", final=True)
        self.counts["asks"] += 1
        goal, standing = self._goal, not self.moving
        try:
            got = self._image(self.image_path)
        except imageclient.ImageError as exc:
            self._say(f"no frame: {exc}")
            return self._finish("unavailable", "no_frame", goal=goal)
        if got["status"] == "unavailable":
            return self._finish("unavailable", "no_camera" if got["reason"] == "no_camera" else "no_frame", goal=goal)
        frame = got["frame"]
        captured = frame["captured_at_ns"]
        if frame["origin"] != "sim":      # ADR-0028 decision 6: a remote model is the simulator's; this process never sends another frame's origin
            self.refused_in_a_row += 1
            return self._finish("unavailable", "refused", captured_at_ns=captured, frame_id=frame["id"], goal=goal)
        request = {"contract_version": 1, "segment": self.cfg.segment, "frame": frame, "query": {"labels": self.labels}}
        started = self._clock()
        with self._lock:
            if self._closed or goal != self._goal:
                return None
            self._inflight = (request, started)
        meta = {}
        began = time.monotonic()
        doc, record = self.gateway.call(request, key=self.key, meta=meta)
        if self.run_clock is not None:      # the clock stood while the model worked: the answer arrives the stated delay later, and the record says so
            took = time.monotonic() - began
            self.run_clock.sleep(self.cfg.answer_delay_s)
            record = {**record, "latency_ms": round(self.cfg.answer_delay_s * 1000)}
        with self._lock:
            if self._closed or goal != self._goal:
                return None                 # the goal's recording ended while the call was out: `stop` wrote its `goal_ended`, and this answer is the goal's no more
            self._inflight = None
        if self.run_clock is not None:
            self.counts["real_call_s"] = round(self.counts.get("real_call_s", 0.0) + took, 3)
        self.counts["calls"] += 1
        self.counts["live_calls"] += record["mode"] == "live"
        if record["mode"] == "live":
            named = record.get("cost_usd")
            self.counts["cost_usd"] += self.price() if named is None else named
            self.counts["unpriced"] += named is None
            self.dearest = self.dearest if named is None else max(named, self.dearest or 0.0)
        if {"key_spend_usd", "key_max_budget_usd"} <= set(meta):
            self.budget = {"spent_usd": meta["key_spend_usd"], "max_usd": meta["key_max_budget_usd"]}
        self.recording.write_call(record)
        self._keep(frame, record, got.get("depth"))
        sha = record["request_sha256"]
        if doc["status"] != "answer":
            reason = doc["reason"]
            self.refused_in_a_row = self.refused_in_a_row + 1 if reason == "refused" else 0
            self.unavailable_in_a_row = self.unavailable_in_a_row + 1 if reason == "unavailable" else 0
            return self._finish("unavailable", reason, captured_at_ns=captured, frame_id=frame["id"], sha=sha, goal=goal)
        self.refused_in_a_row = self.unavailable_in_a_row = 0
        depth = (got.get("depth") or {}).get("values")
        evidence = {"frame_id": frame["id"], "answer_seq": self.seq + 1, "captured_at_ns": captured, "request_sha256": sha}
        items, off_colour, unread = colour.sift(doc["items"], frame, self.vocabulary, self.cfg.colour, convert.kind_of)
        if unread:
            self._say(f"the colours of {frame['id']} were not checked: {unread}")
        self.view = (items, got)
        too_near = []
        found, dropped, unranged = convert.detections(items, self.cfg.segment, self.vocabulary, got["intrinsics"], self.cfg.mount, depth, self.cfg.unscored_confidence,
                                                      self.cfg.assoc_m, doc["model"], evidence, near_m=self.cfg.range_min_m, far_m=self.cfg.range_m, too_near=too_near)
        dropped += off_colour
        self._cut_out(frame, found, got["intrinsics"]["fx"])
        self.counts["unranged"] += unranged
        if unranged:
            self._say(f"{unranged} item(s) of {frame['id']} had no depth and no ground range: not detections")
        return self._finish("answer", None, captured_at_ns=captured, detections=found, dropped=dropped, frame_id=frame["id"], sha=sha, goal=goal,
                            too_near=too_near if standing and not self.moving else [])      # the mount's tilt is a standing robot's

    def _cut_out(self, frame: dict, found: list, fx: float) -> None:
        """Each thing seen whole gets a small picture: its checksum and the thing's width in it go with the sighting, the picture itself to who asks for it."""
        try:
            picture = colour.rows(base64.b64decode(frame["data"])) if found and frame["encoding"] == "png" else None
        except colour.Unreadable:
            picture = None
        for det in found if picture else ():
            if det["evidence"].get("cut"):
                continue
            png, wide = cutout.cut(picture, det, fx)
            sha = sha256(png).hexdigest()
            det["evidence"]["picture"] = {"sha256": sha, "px": wide}
            self.pictures[sha] = png
            while len(self.pictures) > PICTURES_KEPT:
                self.pictures.popitem(last=False)

    def _keep(self, frame: dict, record: dict, depth: dict | None = None) -> None:
        """The frame the call carried, byte for byte, as `<image_sha256>.<png|jpg>` in the folder `keep_frames` names, so an answer can be checked against what the model saw; with `keep_depth` and a depth, `<image_sha256>.depth.png` beside it (16-bit greyscale, the uint16 millimetres). A failure to write is said, never raised."""
        if self.keep_frames is None or not record.get("image_sha256"):
            return
        try:
            self.keep_frames.mkdir(parents=True, exist_ok=True)
            path = self.keep_frames / f"{record['image_sha256']}.{'jpg' if frame['encoding'] == 'jpeg' else 'png'}"
            if not path.exists():
                path.write_bytes(base64.b64decode(frame["data"]))
            deep = self.keep_frames / f"{record['image_sha256']}.depth.png"
            if self.keep_depth and depth is not None and not deep.exists():
                deep.write_bytes(depth_png(depth["width"], depth["height"], depth["values"]))
        except (OSError, ValueError) as exc:
            self._say(f"could not keep frame {record['image_sha256'][:12]}: {exc}")

    def delay_s(self) -> float:
        """The start-to-start spacing of the next ask: the period (the longer one while the robot is driving), doubled per `unavailable` in a row, at most 10 periods."""
        return (self.cfg.moving_period_s if self.moving else self.cfg.period_s) * min(2 ** self.unavailable_in_a_row, BACKOFF_CAP)

    def pace(self, moving: bool) -> None:
        """What the navigator says of the robot: driving, or standing to look. It moves the next ask and starts none by itself; the cap and the back-off are as they were."""
        if moving != self.moving:
            self.moving = moving
            self.paced.set()

    # ---- the goal's end -------------------------------------------------------------------------------------------------------------------------

    def stop(self) -> dict:
        """`record.stop`: a call in flight is written as the no-answer `goal_ended` (Q27) and abandoned, at once (waiting out its timeout would hold the goal's end); the recording is closed whole.
        What the goal did: the counters and the reason it ended asking, if it did."""
        with self._lock:
            inflight, self._inflight, self._closed = self._inflight, None, True
        if inflight is not None:
            _, record = self.gateway.goal_ended(inflight[0], started_at_ns=inflight[1])
            self.counts["calls"] += 1
            if record["mode"] == "live":      # nobody hears its price any more, and the provider may still bill it
                self.counts["live_calls"] += 1
                self.counts["cost_usd"] += self.price()
                self.counts["unpriced"] += 1
            self.recording.write_call(record)
        return {**self.recording.stop(), "perception": {**self.counts, "final": self.final, "budget": self.budget}}


class Loop:
    """The asks of one goal: started at `record.start`, stopped at `record.stop`. One ask at a time in one thread; the next starts `delay_s` after the last one started, or when it finishes."""

    def __init__(self, asker: Asker, mono=time.monotonic):
        self.asker, self._clock = asker, asker.run_clock
        self._mono = mono if self._clock is None else self._clock.monotonic
        self._done = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = steppedclock.thread(time if self._clock is None else self._clock.fresh(), runclock.ASKS, self._run)
        self._thread.start()

    def _run(self) -> None:
        while not self._done.is_set():
            began = self._mono()
            try:
                res = self.asker.ask_once()
            except Exception as exc:        # noqa: BLE001 - an ask that raises is the process's own bug: said, and the loop ends rather than spend on a loop that cannot work
                self.asker._say(f"ask failed: {type(exc).__name__}: {exc}")
                self._gave_up()
                return
            if res is None or res["final"]:
                return
            if self._wait(began):
                return

    def _wait(self, began: float) -> bool:
        """Until the next ask is due, by the pace of now: a robot that comes to a stand is looked for at once when its last picture is a period old. True when the goal has ended."""
        while not self._done.is_set():
            self.asker.paced.clear()
            left = self.asker.delay_s() - (self._mono() - began)
            if left <= 0:
                return False
            if self._clock is None:
                self.asker.paced.wait(left)
            else:
                self._clock.sleep(min(left, LOOK_S))
        return True

    def _gave_up(self) -> None:
        """The loop's end after a bug of its own, as a final no-answer: without it the last result would stand, and the goal would read as one whose model went quiet."""
        try:
            self.asker._finish("unavailable", "unavailable", final=True)
        except Exception as exc:        # noqa: BLE001 - the recording itself may be what broke
            self.asker._say(f"the end of the asks could not be recorded: {type(exc).__name__}: {exc}")

    def stop(self) -> dict:
        self._done.set()
        self.asker.paced.set()
        out = self.asker.stop()
        if self._clock is None and self._thread is not None and self._thread is not threading.current_thread():      # a stepped run's thread ends at its next turn
            self._thread.join(timeout=0.3)      # a call in flight was written `goal_ended` and is abandoned (a daemon thread): its timeout is not waited for
        return out
