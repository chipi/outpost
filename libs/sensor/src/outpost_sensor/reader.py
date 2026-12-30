"""The reader: the one owner of a device. It opens it, serves the browser's face, and pumps frames
to the channels while it computes the stats. The control seam (`control.py`) drives it."""

import logging
import re
import shutil
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path

from outpost_sensor import compare
from outpost_sensor.device import (
    DetectionSet, Device, DeviceError, Frame, ImuSample, PoseSample, ReadingSample, StreamMode, base_kind, check_detection_set, validate_available_modes, validate_origins,
    validate_settings,
)
from outpost_sensor.net import LOOPBACK
from outpost_sensor.recorder import DEFAULT_MIN_FREE_BYTES, Recorder
from outpost_sensor.stats import StreamStats, region_stats
from outpost_sensor.stream import BrowserFace, model_metadata
from outpost_sensor.vocabulary import validate_capabilities

log = logging.getLogger("outpost_sensor")
TICK_S = 0.5  # how often the stats and the calibration are published
POLL_S = 0.05


NAME = re.compile(r"[a-z0-9][a-z0-9-]*")  # the Workshop's reader-name rule (apps/workshop seam.NAME): a name the Workshop cannot hold cannot be listed there
RESERVED_NAMES = ("belief", "truth", "depth", "map", "tf", "miniview")  # channel roots the run format owns: a sensor must never shadow /depth/raw


def check_name(name: str) -> None:
    """Raise ValueError saying why `name` may not be a sensor's name, the root of its channels (`/<name>/depth`)."""
    if not (isinstance(name, str) and NAME.fullmatch(name)):
        raise ValueError(f"the sensor's name {name!r} must be lower case letters, digits and hyphens, starting with a letter or a digit (the Workshop's rule)")
    if name in RESERVED_NAMES:
        raise ValueError(f"the sensor's name {name!r} is reserved: {', '.join(RESERVED_NAMES)} are channel roots of the run format")


@dataclass(frozen=True)
class Region:
    stream: str
    x0: int
    y0: int
    x1: int
    y1: int


class Reader:
    def __init__(self, device: Device, name: str, ws_port: int, host: str = LOOPBACK, *, recordings: Path | None = None, state: Path | None = None,
                 min_free_bytes: int = DEFAULT_MIN_FREE_BYTES, disk_usage=shutil.disk_usage,
                 runs: Path | None = None, runs_why: str = "", clock=time.monotonic, entrance=None):
        check_name(name)
        self.device = device
        self.name = name
        device.open()
        try:
            self.identity = device.identity()
            self.link = device.link()
            self.calibration, self.calibration_sha256 = device.calibration()
            if not self.calibration:
                self.calibration_sha256 = ""  # the hash of `{}` looks like a calibration's and says nothing: a device with none has no hash
            self.modes = {m.name: m for m in device.streams()}  # the mode each stream has now: the device's default until a start chooses another
            self.available = device.available_modes()
            validate_available_modes(list(self.modes.values()), self.available)
            self._multi = any(len(v) > 1 for v in self.available.values())  # only a device that offers a choice is given `modes` at start
            self._chosen: dict[str, StreamMode] = {}
            self.capabilities = device.capabilities()
            self.settings = device.settings()
            kinds = sorted({base_kind(m.kind) for m in self.modes.values()})  # a confidence image has its depth's terms
            validate_capabilities(self.capabilities, kinds)  # a driver that breaks the vocabulary is refused at open
            validate_origins(self.capabilities, device.capability_origins())  # and one that declares a value with no origin, or a document with no quote
            validate_settings(self.settings, kinds)
            if "detections" in kinds and self.capabilities.get("compute.inference") is not True:
                raise ValueError("the device offers a detections stream and does not declare compute.inference")
            self.face = BrowserFace(name, list(self.modes.values()), ws_port, host, model_metadata(self.capabilities), device.offers_status, entrance)
            self._intrinsics = {n: device.intrinsics(n) for n in self.modes}
            self._defaults = {s.name: s.value for s in self.settings}  # what the device had at open: a controller's changes revert to it
            self._changed: set[str] = set()
            self._active: list[str] = []
            self._stats: dict[str, StreamStats] = {}
            self._depth: dict[str, object] = {}  # the latest depth frame of each depth stream
            self._latest: dict[str, Frame | DetectionSet | ImuSample | PoseSample | ReadingSample] = {}  # the latest frame of each running stream: what a snapshot writes
            self._latest_ns: dict[str, int] = {}  # the host's wall clock when each of those arrived: the navigator's face stamps a detection set with it (CONTRACT.md, seam 7)
            self.refused: dict[str, str] = {}  # a stream whose messages were refused, and why: a detections stream that does not name its model
            self.fault: dict | None = None  # why the pump stopped the streams: {reason, time_ns}; cleared when streams are started again
            device.watched = self.watched
            self.recorder = Recorder(self, recordings, state, min_free_bytes, disk_usage, clock, runs, runs_why)
        except BaseException:
            try:
                if "face" in self.__dict__:  # made before the failure: its port is held until it is stopped
                    self.face.close()
            finally:
                device.close()
            raise
        self._regions: dict[int, Region] = {}  # by control connection id
        self._held: dict[int, dict] = {}  # by control connection id: the reading and the settings a connection held (`hold`)
        self._device_lock = threading.Lock()  # a read waits at most POLL_S, so start and stop wait that
        self._lock = threading.Lock()  # the stats and regions
        self._closing = threading.Event()
        self._thread = threading.Thread(target=self._pump, name=f"reader-{name}", daemon=True)
        self._thread.start()
        if device.autostart:
            try:
                self.start_streams(list(self.modes))
            except BaseException:      # the pump and the servers are already running: a reader that cannot start its streams is not left behind
                self.close()
                raise

    @property
    def ws_port(self) -> int:
        return self.face.port

    def watched(self, stream: str) -> bool:
        """Whether a browser is subscribed to the stream's channel or a recording is running on it."""
        return self.face.watched(stream) or stream in self.recorder.recording_streams()

    def active(self) -> list[str]:
        return list(self._active)

    def _choose(self, names: list[str], wanted: dict | None) -> dict[str, StreamMode]:
        """The mode of each non-detections stream in `names`: the one `wanted` (`{stream: {width, height, fps, encoding?}}`, an exact one of the
        stream's available modes) or the device's default. DeviceError says why a request is not one."""
        wanted = wanted or {}
        for n in wanted:
            if n not in names:
                raise DeviceError(f"a mode is asked for stream {n!r}, which is not among the streams to start {names}")
            if self.available[n][0].kind == "detections":
                raise DeviceError(f"stream {n!r} is a detections stream: its size is its image's, so its mode is not chosen")
        chosen = {}
        for n in names:
            options = self.available[n]
            if options[0].kind == "detections":
                continue
            want = wanted.get(n)
            if want is None:
                chosen[n] = options[0]
                continue
            found = next((m for m in options if all(want.get(k) == getattr(m, k) for k in ("width", "height", "fps")) and want.get("encoding", m.encoding) == m.encoding), None)
            if found is None:
                raise DeviceError(f"stream {n!r} has no mode {want}; it offers "
                                  f"{[f'{m.width} x {m.height}, {m.fps} fps, {m.encoding}' for m in options]}")
            chosen[n] = found
        return chosen

    def _start_device(self, names: list[str]) -> None:
        if self._multi:
            self.device.start(names, modes={n: self._chosen[n] for n in names if n in self._chosen})
        else:
            self.device.start(names)
        if self.device.intrinsics_on_start:  # the phone's intrinsics come with its frames, which `start` has seen by now
            self._intrinsics = {n: self.device.intrinsics(n) for n in self.modes}
        self._refresh_modes()

    def _refresh_modes(self) -> None:
        """The device's modes now (`Device.streams`): what a start chose, or what a setting changed. The face's detection channels follow the colour image's size
        and the calibration is per size, so both are read again. Called with the device lock held."""
        modes = {m.name: m for m in self.device.streams()}
        if modes == self.modes:
            return
        self._intrinsics = {n: self.device.intrinsics(n) for n in modes}
        self.modes = modes
        self.face.set_modes(list(modes.values()))

    def start_streams(self, names: list[str], modes: dict | None = None) -> list[str]:
        """Run exactly these streams (R8: only what a session names runs), counting from zero, each in the mode `modes` asks for or the device's default
        (R8, R16: resolution, rate and format are chosen per stream, from `available`)."""
        for n in names:
            if n not in self.modes:
                raise DeviceError(f"no stream {n!r}; the device offers {sorted(self.modes)}")
        names = list(dict.fromkeys(names))
        chosen = self._choose(names, modes)
        if self.recorder.recording_streams() & set(names) and any(self.modes[n] != chosen.get(n, self.modes[n]) for n in chosen):
            raise DeviceError("a recording is running on these streams: stop it before changing a stream's mode")
        with self._device_lock:
            self._chosen = chosen
            self._start_device(names)
        with self._lock:
            self.refused.clear()  # streams restart from zero, and a refusal is of the run that had it
            self.fault = None
            self._active = names
            self._stats = {n: StreamStats() for n in names}
            self._depth = {}
            self._latest, self._latest_ns = {}, {}
        return names

    def stop_streams(self, names: list[str] | None = None) -> list[str]:
        """Stop these streams, or all; the others keep running."""
        keep = [] if names is None else [n for n in self._active if n not in names]
        with self._device_lock:
            self.device.stop()
            if keep:
                self._start_device(keep)
        with self._lock:
            self._active = keep
            self._stats = {n: s for n, s in self._stats.items() if n in keep}
            for s in self._stats.values():
                s.restart()  # `device.start(keep)` restarted these, and a device's counter need not continue where it was
            self._depth = {n: d for n, d in self._depth.items() if n in keep}
            self._latest = {n: f for n, f in self._latest.items() if n in keep}
            self._latest_ns = {n: t for n, t in self._latest_ns.items() if n in keep}
            self.refused = {n: why for n, why in self.refused.items() if n in keep}
        return keep

    def latest_frame(self, stream: str) -> Frame | DetectionSet | None:
        with self._lock:
            return self._latest.get(stream)

    def latest_with_time(self, stream: str) -> tuple[Frame | DetectionSet, int] | None:
        """The latest frame of a stream and the host's time_ns when the reader received it, or None."""
        with self._lock:
            frame = self._latest.get(stream)
            return None if frame is None else (frame, self._latest_ns[stream])

    def calibration_for(self, streams: list[str]) -> list[tuple[str, object]]:
        """(stream, intrinsics) of each image stream (depth or colour) among these that has them: what the browser face publishes as the calibration,
        one message each."""
        return [(n, self._intrinsics[n]) for n in streams if self._intrinsics.get(n) is not None and self.modes[n].kind in ("depth_image", "image")]

    def current_capabilities(self) -> dict:
        with self._device_lock:
            return self.device.capabilities()

    def current_dump(self):
        """The maker's own dump of the settings in force (`Device.settings_dump`), or None; a dump the device cannot make is None and logged, not a failure
        of the recording that asked."""
        with self._device_lock:
            try:
                dump = self.device.settings_dump()
            except Exception:
                log.exception("the device's own settings dump could not be made")
                return None
        if dump is not None and not (isinstance(dump.data, bytes) and dump.data):
            log.error("the device's settings dump is not bytes: %r", type(dump.data))
            return None
        return dump

    def current_capability_origins(self) -> dict:
        with self._device_lock:
            return self.device.capability_origins()

    def current_settings(self) -> list:
        """The settings as the device has them now (`self.settings` is what it declared at open)."""
        with self._device_lock:
            return self.device.settings()

    def apply_settings(self, values: dict) -> None:
        """Apply settings the control seam has already checked; the controller's changes last until `revert_settings`."""
        with self._device_lock:
            restarted = self.device.apply(dict(values))
            self._changed.update(values)
            self._refresh_modes()  # a setting may change a stream's size (a decimation)
            if restarted:
                self._rebase()

    def revert_settings(self) -> None:
        """Put back what the device had at open, for every setting a controller changed (ADR-0042 decision 7: a desk session's settings
        end with the session). A device that refuses leaves the names to be tried again at the next release."""
        with self._device_lock:
            if not self._changed:
                return
            try:
                restarted = self.device.apply({n: self._defaults[n] for n in self._changed})
            except Exception:
                log.exception("settings could not be reverted: %s", sorted(self._changed))
                return
            self._changed.clear()
            self._refresh_modes()
            if restarted:
                self._rebase()

    def _rebase(self) -> None:
        """The device restarted its streams (`Device.apply` said so): a counter that continues or begins elsewhere is no gap."""
        with self._lock:
            for s in self._stats.values():
                s.restart()

    def set_region(self, owner: int, region: Region) -> None:
        mode = self.modes.get(region.stream)
        if mode is None or mode.kind != "depth_image":
            raise DeviceError(f"{region.stream!r} is not a depth stream; regions measure depth")
        with self._lock:
            self._regions[owner] = region

    def clear_region(self, owner: int) -> None:
        with self._lock:
            self._regions.pop(owner, None)
            self._held.pop(owner, None)  # a hold, like a region, is the connection's own

    def _reading_locked(self, owner: int) -> dict | None:
        name = next((n for n, s in self._stats.items() if s.fill is not None), None)  # the first depth stream that has delivered a frame
        if name is None:
            return None
        r = self._regions.get(owner)
        region = None
        if r is not None and r.stream == name and name in self._depth:
            region = {"x0": r.x0, "y0": r.y0, "x1": r.x1, "y1": r.y1, **region_stats(self._depth[name], r.x0, r.y0, r.x1, r.y1)}
        return compare.reading(name, self._stats[name].snapshot(), region)

    def hold(self, owner: int) -> dict:
        """Keep the numbers and the settings now as this connection's reference for `compare`; DeviceError when no depth frame has arrived."""
        settings = {s.name: s.value for s in self.current_settings()}
        with self._lock:
            now = self._reading_locked(owner)
            if now is None:
                raise DeviceError("nothing to hold: a depth stream must be running and have delivered a frame")
            self._held[owner] = {**now, "settings": settings, "time_ns": time.time_ns()}
            return {"held": True, "time_ns": self._held[owner]["time_ns"], "stream": now["stream"]}

    def release_hold(self, owner: int) -> None:
        with self._lock:
            self._held.pop(owner, None)

    def compare(self, owner: int) -> dict:
        """The numbers now beside the held ones (`compare.NUMBERS`): for each the live value and, with a hold, the held value, the difference and
        the verdict, and the settings that differ from the held ones. The reader measures and compares; a page draws."""
        settings = {s.name: s.value for s in self.current_settings()}
        with self._lock:
            now, held = self._reading_locked(owner), self._held.get(owner)
        out = {"stream": now["stream"] if now else None, "region": now["region"] if now else None, "rows": compare.compare(now, held), "held": None}
        if held is not None:
            out["held"] = {"time_ns": held["time_ns"], "stream": held["stream"], "region": held["region"], "settings": held["settings"],
                           "changed": [{"name": k, "was": held["settings"][k], "now": v} for k, v in settings.items() if k in held["settings"] and held["settings"][k] != v]}
        return out

    def stats_message(self) -> dict:
        with self._lock:
            regions = []
            for owner, r in self._regions.items():
                depth = self._depth.get(r.stream)
                if depth is not None:
                    regions.append({"id": owner, "stream": r.stream, "x0": r.x0, "y0": r.y0, "x1": r.x1, "y1": r.y1,
                                    **region_stats(depth, r.x0, r.y0, r.x1, r.y1)})
            return {
                "sensor": self.name,
                "time_ns": time.time_ns(),
                "streams": {n: s.snapshot(self._depth.get(n)) for n, s in self._stats.items()},
                "regions": regions,
                **({"fault": dict(self.fault)} if self.fault else {}),
            }

    def _on_frame(self, frame: Frame | DetectionSet | ImuSample | PoseSample | ReadingSample) -> None:
        depth = frame.data if self.modes[frame.stream].kind == "depth_image" else None
        with self._lock:
            stats = self._stats.get(frame.stream)
            if stats is None:  # a frame of a stream stopped a moment ago
                return
            if isinstance(frame, DetectionSet):
                try:
                    check_detection_set(frame)
                    if frame.model_sha256 != self.capabilities.get("model.sha256"):  # the channel's metadata names the declared model: another's boxes never go out under it
                        raise ValueError(f"detections #{frame.sequence} name the model {frame.model_sha256}, and the device declares model.sha256 {self.capabilities.get('model.sha256')!r}")
                except ValueError as e:  # nothing unnamed is published or recorded; the reason is kept for streams.list
                    if frame.stream not in self.refused:
                        log.error("detections stream %s refused: %s", frame.stream, e)
                    self.refused[frame.stream] = str(e)
                    return
                if any(a.confidence < b.confidence for a, b in zip(frame.boxes, frame.boxes[1:])):
                    frame = replace(frame, boxes=tuple(sorted(frame.boxes, key=lambda b: -b.confidence)))  # best first, whatever the device sent; stable, so ties keep its order
            # a model answers slower than the camera shoots, so its own numbers skip: counted by arrival, a detections stream has no gaps to call drops
            stats.record(stats.frames if isinstance(frame, DetectionSet) else frame.sequence, time.monotonic(), depth, getattr(frame, "exposure_us", None))
            if isinstance(frame, PoseSample):
                if frame.tracking != "normal":  # PoseInFrame has no field for the state: only a trusted pose is published or recorded, and why not is kept for streams.list
                    self.refused[frame.stream] = f"tracking is {frame.tracking}" + (f" ({frame.reason})" if frame.reason else "") + ": poses are published only while it is normal"
                    return
                self.refused.pop(frame.stream, None)
            if depth is not None:
                self._depth[frame.stream] = depth
            self._latest[frame.stream] = frame
            self._latest_ns[frame.stream] = time.time_ns()
        self.face.publish_frame(frame)
        self.recorder.on_frame(frame)

    def _tick(self) -> None:
        if not self._active:
            return
        message = self.stats_message()
        self.face.publish_stats(message)
        calibration = self.calibration_for(self._active)
        for stream, k in calibration:
            self.face.publish_calibration(stream, k)
        self.recorder.on_tick(message, calibration)

    def _pump(self) -> None:
        next_tick = time.monotonic() + TICK_S
        while not self._closing.is_set():
            try:
                with self._device_lock:
                    frame = self.device.read(POLL_S) if self._active else None
                    statuses = self.device.status_messages() if self._active else []
                for status in statuses:  # the device's own state: it follows the streams, so none is read while none runs
                    self.face.publish_phone_status(status)
                    self.recorder.on_phone_status(status)
                if frame is not None:
                    self._on_frame(frame)
                else:
                    time.sleep(0.005)  # lets start and stop take the device lock
                if time.monotonic() >= next_tick:
                    next_tick += TICK_S
                    self._tick()
            except Exception as e:  # a dead pump would leave streams.list saying active over a camera that delivers nothing
                self._fail(e)

    def _fail(self, error: Exception) -> None:
        """The device or a face raised in the pump: say so, and stop the streams. The pump keeps running, so a controller can start them again."""
        log.exception("the reader stopped reading")
        with self._device_lock:
            try:
                self.device.stop()
            except Exception:
                log.exception("the device did not stop after the fault")
        with self._lock:
            self.fault = {"reason": f"{type(error).__name__}: {error}", "time_ns": time.time_ns()}
            self._active = []
            self._stats, self._depth, self._latest, self._latest_ns = {}, {}, {}, {}
        time.sleep(POLL_S)  # a device that fails at once is not retried in a spin

    def close(self) -> None:
        """Stop the pump, the streams and the face, and release the device."""
        self._closing.set()
        self._thread.join()
        self.recorder.close()
        with self._device_lock:
            self.device.close()
        self.face.close()
