"""The reader's recorder (RFC-0042 section 3.5, ADR-0042 decisions 8 and 9): the reader, which owns the device, writes the streams the
desk is looking at to an MCAP file, decimated, capped, with the unit, link, settings and calibration in its metadata. The page writes
nothing, and `outpost-sensor view` does not record.

Frames come from the reader's pump thread and are queued to a writer thread of their own, so a slow disk drops recorded frames (counted)
and never slows the live stream. Each recording has its own foxglove Context, so what is recorded is decimated independently of what
the browser face publishes."""

import json
import logging
import os
import platform
import queue
import re
import shutil
import struct
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import foxglove
from foxglove import channels as fc
from foxglove.mcap import MCAPWriteOptions
from mcap.exceptions import McapError
from mcap.reader import make_reader

from runfile import keys, mcapio
from runfile.sensors import part_entry

from outpost_sensor import CONTRACT, runwriter
from outpost_sensor.stream import PhoneStatusChannel, StatsChannel, camera_calibration, model_metadata, open_channels

log = logging.getLogger("outpost_sensor")

MAX_S = 300.0  # RFC-0042 section 3.5: five minutes until measured otherwise; a longer one is refused, not clamped
DEFAULT_DECIMATE_HZ = 5.0
DEFAULT_MIN_FREE_BYTES = 2_000_000_000  # 2 GB (10^9 bytes): below it a recording stops and a new one is refused
CHECK_S = 1.0  # how often the cap's neighbours (free space, the streams still running) are looked at
QUEUE_FRAMES = 16
FLUSH_S = 0.5  # a frame is on disk at most this long after it reached the host: a follower of the growing file (the runner's merge) drops what comes late
STOP_WAIT_S = 5.0  # how long a stop waits for the writer to finish the file; a stuck writer is reported, not waited for
MAX_NOTE = 500
# Uncompressed: the viewer's file source reads the chunks in the browser, which has no zstd or lz4, and the standard library has neither
# (libs/web/viewer/CONTRACT.md). The cost is disk, which the cap and the free-space minimum bound. Lichtblick reads either.
COMPRESSION = None
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\.mcap")

REASONS = {
    "stopped": "stopped by the controller",
    "cap": "reached its duration cap",
    "low_disk": "free space fell under the minimum",
    "streams_stopped": "a recorded stream was stopped",
    "write_error": "the file could not be written",
    "reader_closed": "the reader closed",
}
_STOP = object()


class Refused(Exception):
    """A refusal of the control seam (-32000), its reason in `code`."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def default_state_folder() -> Path:
    """The platform's per-user state folder, `outpost` under it: XDG_STATE_HOME or ~/.local/state on Linux, ~/Library/Application Support
    on macOS."""
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    return base / "outpost"


def _utc(ts: float | None = None) -> datetime:
    return datetime.fromtimestamp(time.time() if ts is None else ts, timezone.utc)


def _json(v) -> str:
    return json.dumps(v, sort_keys=True, separators=(",", ":"))


@dataclass
class _Session:
    path: Path
    context: object
    writer: object
    streams: list
    channels: dict
    calibration: object
    stats: object
    phone_status: object  # the phone's status channel, or None for a device that sends none
    max_s: float
    decimate_hz: float  # 0: every frame
    note: str
    t0: float
    started_ns: int
    min_free: int
    q: queue.Queue = field(default_factory=lambda: queue.Queue(QUEUE_FRAMES))
    due: dict = field(default_factory=dict)
    frames: dict = field(default_factory=dict)
    dropped: int = 0
    open: bool = True
    reason: str = "stopped"
    free: int | None = None
    done: threading.Event = field(default_factory=threading.Event)
    stopping: threading.Event = field(default_factory=threading.Event)  # the writer finishes what is queued and ends: a stop that could not queue _STOP
    thread: threading.Thread | None = None
    sink: runwriter.RunSink | None = None  # a run's writer (RFC-0042's amendment, A2); None for the plain file
    next_check: float = 0.0
    unflushed_ns: int | None = None  # the arrival of the oldest message written and not yet flushed to the file


class Recorder:
    def __init__(self, reader, recordings: Path | None = None, state: Path | None = None, min_free: int = DEFAULT_MIN_FREE_BYTES,
                 disk_usage=shutil.disk_usage, clock=time.monotonic, runs: Path | None = None, runs_why: str = ""):
        self.reader = reader
        self.runs = Path(runs) if runs is not None else None  # `layout.runs` of the installation: where a recording with a `run` header goes
        self.runs_why = runs_why
        self.configured = Path(recordings) if recordings is not None else None
        self.state = Path(state) if state is not None else None
        self.min_free = int(min_free)
        self._disk_usage = disk_usage
        self._clock = clock
        self._lock = threading.Lock()
        self._session: _Session | None = None
        self._last: dict | None = None
        self._compactor: threading.Thread | None = None  # the thread of the last run, which may still be compacting after its stop was answered

    # ---- where
    @property
    def folder(self) -> Path:
        """Where recordings go: the `--recordings` folder, else `recordings` in the state folder (`--state`, else the platform's)."""
        return self.configured if self.configured is not None else (self.state or default_state_folder()) / "recordings"

    def _ready_folder(self) -> Path:
        """The folder to write into. A folder that was set and is not there is reported, never created (an unplugged disk looks like this);
        the default is created."""
        f = self.folder
        if self.configured is not None:
            if not f.is_dir():
                raise Refused("no_such_folder", f"the recordings folder {f} does not exist (it is set with --recordings and is not created: is the disk plugged in?)")
            return f
        try:
            f.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise Refused("write_failed", f"the default recordings folder {f} cannot be created: {e}") from None
        return f

    def _free(self, folder: Path) -> int:
        return self._disk_usage(folder).free

    def _check_space(self, folder: Path) -> int:
        free = self._free(folder)
        if free < self.min_free:
            raise Refused("low_disk", f"{free} bytes are free on the disk of {folder}; the minimum to record is {self.min_free}")
        return free

    def _new_path(self, folder: Path, now: datetime) -> Path:
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", self.reader.name)
        stem = f"{safe}-{now:%Y%m%dT%H%M%SZ}"
        path, n = folder / f"{stem}.mcap", 1
        while path.exists():  # never overwritten: a second one in the same second is numbered
            n += 1
            path = folder / f"{stem}-{n}.mcap"
        return path

    # ---- what goes in the header
    def _header(self, kind: str, streams: list, decimate_hz: float, max_s: float | None, note: str, now: datetime, dump=None) -> dict:
        r = self.reader
        try:
            sdk = version("outpost-sensor")
        except PackageNotFoundError:
            sdk = ""
        h = {
            "kind": kind, "sensor": r.name, "created_utc": now.isoformat(timespec="milliseconds"), "streams": _json(streams),
            "decimate_hz": "full" if kind == "record" and not decimate_hz else (str(decimate_hz) if kind == "record" else ""),
            "max_s": "" if max_s is None else str(max_s), "note": note, "reader.contract": str(CONTRACT), "reader.version": sdk,
            "compression": "none", "host.os": platform.platform(),  # a session records the SDK (unit.sdk), the firmware (unit.firmware) and the host's OS
        }
        for k, v in r.identity.to_dict().items():
            h[f"unit.{k}"] = "" if v is None else str(v)
        for k, v in r.link.to_dict().items():
            h[f"link.{k}"] = "" if v is None else str(v)
        h["calibration.sha256"] = r.calibration_sha256
        h["calibration"] = _json(r.calibration)
        caps = r.current_capabilities()
        h["capabilities"] = _json(caps)
        h["capability_origins"] = _json(r.current_capability_origins())  # each value's origin: the device, or the maker's document with its quote
        if any(r.modes[s].kind == "detections" for s in streams):  # the model is named in the header as well as in each message
            h["model.sha256"], h["model.name"] = str(caps.get("model.sha256", "")), str(caps.get("model.name", ""))
        h["settings"] = _json({s.name: s.value for s in r.current_settings()})
        if dump is not None:  # the maker's own dump of the settings in force is the file's attachment `dump.name`; its hash is here (R10)
            h["settings_dump.sha256"], h["settings_dump.format"], h["settings_dump.name"] = dump.sha256, dump.format, dump.name
        h["modes"] = _json({s: r.modes[s].to_dict() for s in streams})  # what was started: R8, a session records the resolution, rate and format it ran
        return h

    @staticmethod
    def _attach(writer, dump) -> None:
        if dump is not None:
            ns = time.time_ns()
            writer.attach(log_time=ns, create_time=ns, name=dump.name, media_type=dump.media_type, data=dump.data)

    def _open(self, path: Path, streams: list, phone_status: bool = False):
        ctx = foxglove.Context()
        writer = foxglove.open_mcap(str(path), context=ctx, writer_options=MCAPWriteOptions(compression=COMPRESSION))
        try:
            channels, calibration, stats, status = self._channels(ctx, streams, phone_status)
        except BaseException:
            writer.close()
            raise
        return ctx, writer, channels, calibration, stats, status  # the Context must live as long as its channels do

    def _channels(self, ctx, streams: list, phone_status: bool = False):
        name = self.reader.name
        channels = open_channels(name, [self.reader.modes[s] for s in streams], ctx, list(self.reader.modes.values()), model_metadata(self.reader.current_capabilities()))
        calibration = fc.CameraCalibrationChannel(f"/{name}/calibration", context=ctx)
        stats = StatsChannel(name, ctx)
        status = PhoneStatusChannel(name, ctx) if phone_status and self.reader.device.offers_status else None
        return channels, calibration, stats, status

    def _streams(self, params_streams) -> list:
        if not isinstance(params_streams, list) or not params_streams or not all(isinstance(n, str) for n in params_streams):
            raise ValueError("param 'streams' must be a non-empty list of stream names")
        streams = list(dict.fromkeys(params_streams))
        for n in streams:
            if n not in self.reader.modes:
                raise ValueError(f"no stream {n!r}; the device offers {sorted(self.reader.modes)}")
        running = self.reader.active()
        for n in streams:
            if n not in running:
                raise Refused("not_running", f"stream {n!r} is not running: start it first (the recorder keeps the streams the desk is looking at)")
        return streams

    # ---- record
    def start(self, streams, max_s=None, decimate_hz=None, note=None, run=None) -> dict:
        streams = self._streams(streams)
        for key, v in (("max_s", max_s), ("decimate_hz", decimate_hz)):
            if v is not None and (not isinstance(v, (int, float)) or isinstance(v, bool) or v != v or v < 0 or (key == "max_s" and v <= 0)):
                raise ValueError(f"param {key!r} must be a number" + (" above 0" if key == "max_s" else " (0 records every frame)"))
        max_s = MAX_S if max_s is None else float(max_s)
        if max_s > MAX_S:
            raise ValueError(f"param 'max_s' is at most {MAX_S:g} seconds (RFC-0042: five minutes until measured otherwise)")
        decimate_hz = DEFAULT_DECIMATE_HZ if decimate_hz is None else float(decimate_hz)
        if note is not None and (not isinstance(note, str) or len(note) > MAX_NOTE):
            raise ValueError(f"param 'note' must be a string of at most {MAX_NOTE} characters")
        if run is not None and note is not None:
            raise ValueError("param 'note' is not given with 'run': the note is run.session.note")
        header = runwriter.check_header(run, "explore", MAX_NOTE) if run is not None else None
        with self._lock:
            if self._session is not None:
                raise Refused("already_recording", f"already recording {self._session.path.name}: stop it first")
            if header is not None:
                s = self._open_run(header, streams, max_s, decimate_hz, "explore")
                path = s.path
            else:
                folder = self._ready_folder()
                free = self._check_space(folder)
                now = _utc()
                path = self._new_path(folder, now)
                dump = self.reader.current_dump()
                plain = self._header("record", streams, decimate_hz, max_s, note or "", now, dump)
                try:
                    ctx, writer, channels, calibration, stats, status = self._open(path, streams, phone_status=True)
                except Exception as e:
                    raise Refused("write_failed", f"{path} cannot be written: {e}") from None
                try:
                    writer.write_metadata("outpost.recording", plain)
                    self._attach(writer, dump)
                    writer.flush()  # the answer to record.start is the signal that the file and its header are on disk (the runner writes its run record after it)
                except Exception as e:
                    writer.close()
                    raise Refused("write_failed", f"{path} cannot be written: {e}") from None
                s = _Session(path, ctx, writer, streams, channels, calibration, stats, status, max_s, decimate_hz, note or "", self._clock(), time.time_ns(), self.min_free,
                             free=free)
            s.next_check = s.t0 + CHECK_S
            self._session, self._last = s, None
            s.thread = threading.Thread(target=self._work, args=(s,), name=f"recorder-{self.reader.name}", daemon=True)
            s.thread.start()
        self.on_tick(self.reader.stats_message(), self.reader.calibration_for(streams))  # the first frame of the file shows the numbers and the cloud's calibration
        return {**self.status(), "path": str(path.absolute())}

    def _runs_folder(self) -> Path:
        if self.runs is None:
            raise Refused("no_runs_folder", self.runs_why or "this reader has no runs folder: start it with --installation (the installation's `data` names it)")
        return self.runs

    def _version(self) -> str:
        try:
            return version("outpost-sensor")
        except PackageNotFoundError:
            return ""

    def _run_record(self, header: dict, streams: list, decimate_hz, max_s, dump, now: datetime, started_ns: int) -> dict:
        """The run record of a desk recording: the Workshop's header, the reader's measured part of `session`, and one `parts` entry, from the same header
        the plain file keeps (so `part_entry`'s digest is the one the runner's merge makes of a recording)."""
        v = self._version()
        plain = self._header("record", streams, decimate_hz, max_s, "", now, dump)
        entry = part_entry(Path(mcapio.FINAL), {"outpost.recording": plain}, set())
        mine = runwriter.reader_session(self.reader, streams, decimate_hz, max_s, dump, v, CONTRACT, platform.platform())
        return runwriter.run_record(header, started_ns, {**header["session"], **mine}, [entry], v)

    def _open_run(self, header: dict, streams: list, max_s: float, decimate_hz: float, role: str) -> _Session:
        """A run opened under the recorder's lock: the folder and space checked, the record built and validated, the run's one writer made. A refusal
        leaves nothing on disk."""
        runs = self._runs_folder()
        run_dir = runs.joinpath(*keys.split_key(header["key"]))
        free = self._free_of(runs)
        if free < self.min_free:
            raise Refused("low_disk", f"{free} bytes are free on the disk of {runs}; the minimum to record is {self.min_free}")
        ctx = foxglove.Context()
        channels, _, stats, status = self._channels(ctx, streams, phone_status=True)
        runwriter.check_streams(self.reader.name, channels)
        now, started_ns = _utc(), time.time_ns()
        dump = self.reader.current_dump()
        record = self._run_record(header, streams, decimate_hz, max_s, dump, now, started_ns)
        try:
            sink = runwriter.RunSink(run_dir, record)
        except mcapio.WriterBusy as e:
            raise Refused("run_exists", str(e)) from None
        except OSError as e:
            raise Refused("write_failed", f"{run_dir} cannot be written: {e}") from None
        try:
            sink.write_dump(dump)
        except OSError as e:
            sink.abandon()
            raise Refused("write_failed", f"{run_dir} cannot be written: {e}") from None
        return _Session(run_dir, ctx, None, streams, channels, None, stats, status, max_s, decimate_hz, header["session"]["note"], self._clock(), started_ns,
                        self.min_free, free=free, sink=sink)

    def _free_of(self, folder: Path) -> int:
        return self._free(runwriter.nearest_existing(folder))

    def recording_streams(self) -> set:
        """The streams of the recording now, or none."""
        s = self._session
        return set(s.streams) if s is not None and s.open else set()

    def stop(self) -> dict:
        with self._lock:
            s = self._session
        if s is None:
            raise Refused("not_recording", "nothing is being recorded")
        s.reason = "stopped"
        self._end(s)
        return self.status()

    def close(self) -> None:
        with self._lock:
            s = self._session
        if s is not None:
            s.reason = "reader_closed"
            self._end(s)
        c = self._compactor
        if c is not None and c is not threading.current_thread():
            c.join(runwriter.COMPACT_WAIT_S)

    def _end(self, s: _Session) -> None:
        """Ask the writer to finish and wait a bounded time. A blocking put on a full queue behind a stuck writer would hold the control handler,
        and the controller with it; the event ends the writer once it has drained what is queued."""
        s.stopping.set()
        try:
            s.q.put_nowait(_STOP)
        except queue.Full:
            pass
        if not s.done.wait(STOP_WAIT_S):
            log.error("the recording %s did not finish within %s s of the stop: its writer is stuck", s.path, STOP_WAIT_S)

    def on_frame(self, frame) -> None:
        """The pump thread's call for every frame the reader got. Cheap: a decimation test and a queue put."""
        s = self._session
        if s is None or not s.open or frame.stream not in s.channels:
            return
        if s.decimate_hz:
            now = self._clock()
            fps = self.reader.modes[frame.stream].fps
            period, due = 1.0 / s.decimate_hz, s.due.get(frame.stream)
            if due is not None and now + (0.5 / fps if fps else 0.0) < due:  # half a frame early still counts: the rate is the average
                return
            s.due[frame.stream] = (now if due is None or due + period < now else due) + period  # a stall restarts the schedule, never bursts
        try:
            s.q.put_nowait((frame, time.time_ns()))
        except queue.Full:
            s.dropped += 1

    def on_tick(self, stats: dict, calibration) -> None:
        """Every reader tick: the stats message and the calibration of each image stream recorded, as the browser face publishes them.
        `calibration` is a list of (stream, Intrinsics)."""
        s = self._session
        if s is None or not s.open:
            return
        item = ("stats", stats, [(n, k) for n, k in calibration if n in s.channels], time.time_ns())
        try:
            s.q.put_nowait(item)
        except queue.Full:
            pass

    def on_phone_status(self, status: dict) -> None:
        """The pump thread's call for every status message of a device that sends one. Never decimated: it is about 1 Hz, and the recording is of the phone's state while a run went."""
        s = self._session
        if s is None or not s.open or s.phone_status is None:
            return
        try:
            s.q.put_nowait(("phone_status", status, time.time_ns()))
        except queue.Full:
            pass

    def _write_run(self, s: _Session, item) -> None:
        """An item as a sensor message of the run: the bytes the channel's message encodes to, at the item's arrival time."""
        sink, name = s.sink, self.reader.name
        if len(item) == 2:
            frame, ns = item
            ch = s.channels[frame.stream]
            sink.sensor(ns, ch.topic, ch.schema, ch.metadata, ch.encode(frame))
            s.frames[frame.stream] = s.frames.get(frame.stream, 0) + 1
        elif item[0] == "phone_status":
            _, status, ns = item
            ch = s.phone_status
            sink.sensor(ns, ch.topic, ch.schema, ch.metadata, ch.encode(status))
        else:
            _, stats, calibration, ns = item
            for stream, k in calibration:
                sink.sensor(ns, f"/{name}/calibration", "foxglove.CameraCalibration", {}, camera_calibration(name, stream, k).encode())
            sink.sensor(ns, s.stats.topic, s.stats.schema, s.stats.metadata, s.stats.encode(stats))

    def _write(self, s: _Session, item) -> None:
        if s.sink is not None:
            return self._write_run(s, item)
        if len(item) == 2:
            frame, log_ns = item
            s.channels[frame.stream].log(frame, log_time=log_ns)
            s.frames[frame.stream] = s.frames.get(frame.stream, 0) + 1
        elif item[0] == "phone_status":
            _, status, log_ns = item
            s.phone_status.log(status, log_time=log_ns)
        else:
            _, stats, calibration, log_ns = item
            for stream, k in calibration:
                s.calibration.log(camera_calibration(self.reader.name, stream, k), log_time=log_ns)
            s.stats.log(stats, log_time=log_ns)
        if s.unflushed_ns is None:
            s.unflushed_ns = log_ns

    def _flush_due(self, s: _Session, force: bool = False) -> None:
        """Close the open chunk and flush the file once its oldest message is FLUSH_S old (by arrival), so a reader of the growing file sees
        frames within that bound and not only when the chunk fills. The writer's flush ends the chunk, so one costs a chunk's overhead, not an fsync."""
        if s.unflushed_ns is not None and (force or time.time_ns() - s.unflushed_ns >= FLUSH_S * 1e9):
            s.writer.flush()
            s.unflushed_ns = None

    def _check(self, s: _Session) -> str | None:
        """The cap's neighbours, once a second: free space, and the recorded streams still running."""
        try:
            s.free = self._free(s.path.parent)
        except OSError:
            return "write_error"
        if s.free < s.min_free:
            return "low_disk"
        if not set(s.streams) <= set(self.reader.active()):
            return "streams_stopped"
        return None

    def _work(self, s: _Session) -> None:
        reason, error = s.reason, None
        beat_every = mcapio.HEARTBEAT_S / 3  # the writer's own timer: a run with nothing arriving still grows, whatever else the reader does
        next_beat = self._clock() + beat_every
        try:
            while True:
                wait = 0.2 if s.unflushed_ns is None else min(0.2, max(0.0, FLUSH_S - (time.time_ns() - s.unflushed_ns) / 1e9))
                try:
                    item = s.q.get(timeout=wait)
                except queue.Empty:
                    item = None
                    if s.stopping.is_set():
                        reason = s.reason
                        break
                if item is _STOP:
                    reason = s.reason
                    break
                if item is not None:
                    self._write(s, item)
                self._flush_due(s)
                now = self._clock()
                if s.sink is not None and now >= next_beat:
                    next_beat = now + beat_every
                    s.sink.heartbeat(time.time_ns(), now)
                if now - s.t0 >= s.max_s:
                    reason = "cap"
                    break
                if now >= s.next_check:
                    s.next_check = now + CHECK_S
                    why = self._check(s)
                    if why:
                        reason = why
                        break
        except Exception as e:
            log.exception("recording %s failed", s.path)
            reason, error = "write_error", repr(e)
        finally:
            self._finish(s, reason, error)

    def _finish_run(self, s: _Session, reason: str, error: str | None) -> None:
        """The run's end: `end` on disk and the stop answered first; the compaction, which holds the live file and its copy together, after, on this thread."""
        s.open = False
        sink, elapsed = s.sink, self._clock() - s.t0
        why = REASONS.get(reason, reason)
        skipped = None
        if reason == "write_error":
            sink.abandon()  # no end on a file that could not be written: `observatory repair` closes it as stopped
        else:
            try:
                live = (sink.dir / mcapio.LIVE).stat().st_size
                free = self._free(sink.dir)
                skipped = f"not compacted: {free} bytes free is less than the live file's {live} bytes" if free < live else None
                sink.end({"reason": reason, "why": why, "stopped_utc": _utc().isoformat(timespec="milliseconds"), "duration_s": round(elapsed, 3),
                          "frames": dict(s.frames), "dropped_frames": s.dropped, **({"error": error} if error else {}), **({"compaction": skipped} if skipped else {})})
                if skipped:
                    sink.release()
            except Exception:
                log.exception("run %s could not be ended cleanly", sink.key)
                sink.abandon()
                reason, error = "write_error", error or "the end record could not be written"
        with self._lock:
            self._last = {"name": sink.dir.name, "run": sink.key, "reason": reason, "why": REASONS.get(reason, reason), "error": error, "streams": s.streams,
                          "frames": dict(s.frames), "dropped_frames": s.dropped, "duration_s": round(elapsed, 3), "reordered": sink.reordered, "bytes": None,
                          "note": s.note, "compacting": reason != "write_error" and skipped is None}
            last = self._last
            self._session, self._compactor = None, threading.current_thread()
        s.done.set()
        if not last["compacting"]:
            last["compaction"] = skipped
            return
        failed = sink.compact()
        try:
            size = sum(p.stat().st_size for p in sink.dir.glob("run*.mcap"))
        except OSError:
            size = None
        with self._lock:
            last.update(compacting=False, bytes=size, compaction=failed)

    def _finish(self, s: _Session, reason: str, error: str | None) -> None:
        if s.sink is not None:
            return self._finish_run(s, reason, error)
        s.open = False
        elapsed = self._clock() - s.t0
        try:
            s.writer.write_metadata("outpost.recording.end", {
                "reason": reason, "why": REASONS.get(reason, reason), "stopped_utc": _utc().isoformat(timespec="milliseconds"), "duration_s": f"{elapsed:.3f}",
                "frames": _json(s.frames), "dropped_frames": str(s.dropped), **({"error": error} if error else {})})
            s.writer.close()
        except Exception:
            log.exception("recording %s could not be closed cleanly", s.path)
        try:
            size = s.path.stat().st_size
        except OSError:
            size = None
        with self._lock:
            self._last = {"name": s.path.name, "reason": reason, "why": REASONS.get(reason, reason), "error": error, "streams": s.streams, "frames": dict(s.frames),
                          "dropped_frames": s.dropped, "duration_s": round(elapsed, 3), "bytes": size, "note": s.note}
            self._session = None
        s.done.set()

    # ---- snapshot
    def snapshot(self, streams, run=None) -> dict:
        """The current frame of each named stream, one message per channel, in a file of its own: the same folder, rules and metadata. With a `run` header
        (role `snapshot`, RFC-0042's amendment, A5) the file is a run instead."""
        streams = self._streams(streams)
        if run is not None:
            return self._snapshot_run(streams, runwriter.check_header(run, "snapshot", MAX_NOTE))
        with self._lock:
            folder = self._ready_folder()
            self._check_space(folder)
            frames = {}
            for n in streams:
                f = self.reader.latest_frame(n)
                if f is None:
                    raise Refused("no_frame", f"stream {n!r} has not delivered a frame yet")
                frames[n] = f
            now = _utc()
            path = self._new_path(folder, now)
            dump = self.reader.current_dump()
            header = self._header("snapshot", streams, 0, None, "", now, dump)
            try:
                ctx, writer, channels, calibration, stats, _ = self._open(path, streams)
            except Exception as e:
                raise Refused("write_failed", f"{path} cannot be written: {e}") from None
        try:
            writer.write_metadata("outpost.recording", header)
            self._attach(writer, dump)
            ns = time.time_ns()
            for n, f in frames.items():
                channels[n].log(f, log_time=ns)
            for stream, k in self.reader.calibration_for(streams):
                calibration.log(camera_calibration(self.reader.name, stream, k), log_time=ns)
            stats.log(self.reader.stats_message(), log_time=ns)
            writer.write_metadata("outpost.recording.end", {"reason": "snapshot", "why": "a snapshot", "stopped_utc": _utc().isoformat(timespec="milliseconds"),
                                                            "frames": _json({n: 1 for n in streams})})
        finally:
            writer.close()
        return {"name": path.name, "bytes": path.stat().st_size, "streams": streams, "folder": str(folder)}

    def _snapshot_run(self, streams: list, header: dict) -> dict:
        """A snapshot as a run: one record time, one message per channel plus the calibration and the stats, `end`, compacted at once (it is a few
        megabytes, and the compaction holds no more than twice that)."""
        with self._lock:
            runs = self._runs_folder()
            run_dir = runs.joinpath(*keys.split_key(header["key"]))
            free = self._free_of(runs)
            if free < self.min_free:
                raise Refused("low_disk", f"{free} bytes are free on the disk of {runs}; the minimum to record is {self.min_free}")
            frames = {}
            for n in streams:
                f = self.reader.latest_frame(n)
                if f is None:
                    raise Refused("no_frame", f"stream {n!r} has not delivered a frame yet")
                frames[n] = f
            name, ctx = self.reader.name, foxglove.Context()
            channels, _, stats, _ = self._channels(ctx, streams)
            runwriter.check_streams(name, channels)
            now, ns = _utc(), time.time_ns()
            dump = self.reader.current_dump()
            record = self._run_record(header, streams, 0, None, dump, now, ns)
            calibration = self.reader.calibration_for(streams)
            message = self.reader.stats_message()
            try:
                sink = runwriter.RunSink(run_dir, record)
            except mcapio.WriterBusy as e:
                raise Refused("run_exists", str(e)) from None
            except OSError as e:
                raise Refused("write_failed", f"{run_dir} cannot be written: {e}") from None
            try:
                sink.write_dump(dump)
                for n, f in frames.items():
                    ch = channels[n]
                    sink.sensor(ns, ch.topic, ch.schema, ch.metadata, ch.encode(f))
                for stream, k in calibration:
                    sink.sensor(ns, f"/{name}/calibration", "foxglove.CameraCalibration", {}, camera_calibration(name, stream, k).encode())
                sink.sensor(ns, stats.topic, stats.schema, stats.metadata, stats.encode(message))
                live = (sink.dir / mcapio.LIVE).stat().st_size
                free = self._free(run_dir)
                skipped = f"not compacted: {free} bytes free is less than the live file's {live} bytes" if free < live else None
                sink.end({"reason": "snapshot", "why": "a snapshot", "stopped_utc": _utc().isoformat(timespec="milliseconds"), "frames": {n: 1 for n in streams},
                          "dropped_frames": 0, **({"compaction": skipped} if skipped else {})})
            except Exception as e:
                sink.abandon()  # no end: `observatory repair` closes it as stopped
                raise Refused("write_failed", f"{run_dir} cannot be written: {e}") from None
            if skipped:
                sink.release()
            else:
                skipped = sink.compact()
            size = sum(p.stat().st_size for p in sink.dir.glob("run*.mcap"))
        return {"name": sink.dir.name, "run": sink.key, "bytes": size, "streams": streams, "folder": str(runs), "compaction": skipped}

    # ---- what is there
    def status(self) -> dict:
        s = self._session
        folder = self.folder
        out = {"recording": s is not None, "folder": str(folder), "folder_set": self.configured is not None, "folder_exists": folder.is_dir(),
               "runs_folder": str(self.runs) if self.runs is not None else None, "compacting": bool(self._last and self._last.get("compacting")),
               "min_free_bytes": self.min_free, "max_s": MAX_S, "default_decimate_hz": DEFAULT_DECIMATE_HZ, "last": self._last,
               "fault": self.reader.fault}
        if s is not None:
            try:
                size = (s.path / mcapio.LIVE if s.sink is not None else s.path).stat().st_size
            except OSError:
                size = None
            if s.sink is not None:
                out["run"] = s.sink.key
            out.update(name=s.path.name, streams=s.streams, elapsed_s=round(self._clock() - s.t0, 3), cap_s=s.max_s, decimate_hz=s.decimate_hz,
                       frames=dict(s.frames), dropped_frames=s.dropped, bytes=size, free_bytes=s.free, note=s.note)
        return out

    def list(self) -> list:
        """The recordings in the folder, newest first: {name, bytes, kind, created, duration_s, streams, note, serial}, or {name, bytes, error}
        for a file that is not a finished recording of this reader's. A folder that was set and is not there is refused; a default one that
        is not there yet holds nothing."""
        folder = self.folder
        if not folder.is_dir():
            if self.configured is not None:
                raise Refused("no_such_folder", f"the recordings folder {folder} does not exist (it is set with --recordings and is not created: is the disk plugged in?)")
            return []
        current = self._session.path.name if self._session is not None else None
        out = []
        for p in folder.iterdir():
            if not (p.is_file() and not p.is_symlink() and NAME.fullmatch(p.name)):  # a link could name a file outside the folder
                continue
            try:
                size, mtime = p.stat().st_size, p.stat().st_mtime
            except OSError:
                continue
            if p.name == current:
                out.append({"name": p.name, "bytes": size, "recording": True, "created": _utc(mtime).isoformat(timespec="milliseconds")})
                continue
            try:
                with open(p, "rb") as f:
                    reader = make_reader(f)
                    summary = reader.get_summary()
                    if summary is None or summary.statistics is None:
                        raise ValueError("no summary: the file was not finished")
                    meta = {m.name: m.metadata for m in reader.iter_metadata()}
                head, end = meta.get("outpost.recording", {}), meta.get("outpost.recording.end", {})
                out.append({"name": p.name, "bytes": size, "kind": head.get("kind"), "created": head.get("created_utc") or _utc(mtime).isoformat(timespec="milliseconds"),
                            "duration_s": round((summary.statistics.message_end_time - summary.statistics.message_start_time) / 1e9, 3), "streams": json.loads(head.get("streams") or "[]"),
                            "note": head.get("note", ""), "serial": head.get("unit.serial"), "reason": end.get("reason"),
                            "settings_dump": {"sha256": head["settings_dump.sha256"], "format": head.get("settings_dump.format")} if head.get("settings_dump.sha256") else None})
            except (McapError, OSError, ValueError, EOFError, struct.error) as e:  # a file that is not a finished recording is listed with why, not hidden
                out.append({"name": p.name, "bytes": size, "error": str(e)})
        return sorted(out, key=lambda r: (r.get("created") or "", r["name"]), reverse=True)

    def recording_path(self, name: str) -> Path:
        """The file of a recording the reader's recordings server may send: a finished regular file of this folder and nothing else. Raises Refused."""
        if self._session is not None and self._session.path.name == name:
            raise Refused("recording_in_progress", f"{name} is being written")
        path = self.folder / name
        # the name cannot climb out (the server matches NAME), but a link in the folder can point anywhere: a recording is a regular file of this folder, never a link to one
        if not NAME.fullmatch(name) or path.is_symlink() or not path.is_file() or path.resolve().parent != self.folder.resolve():
            raise Refused("no_such_recording", f"no recording {name!r} in {self.folder}")
        return path
