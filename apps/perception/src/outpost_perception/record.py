"""The process's recording for one goal (RFC-0053 Q21, Q22, 3.5 step c3): a plain MCAP file the referee gives to the official run as a part, followed while it is written (`runfile.mcapio.PartFollower`).

Two channels, `/perception/calls` (`outpost.ModelCall`, one record per call, RFC-0052 section 2.1) and `/perception/answers` (`outpost.PerceptionAnswer`, one message per finished ask, RFC-0053 3.8.6),
each message logged at its completion time so the merge places both by the same rule. The file is written with the `mcap` package's writer and `runfile`'s schemas, not `runfile.mcapio.Recorder`
(which writes an official run); no chunking and a flush after each message, so a half-written file is readable. Its `outpost.recording` metadata names the keys `runfile.sensors.part_entry` reads,
as `outpost_sensor`'s recorder writes them, with this program's name in `reader.program`.
"""

import json
import platform
import threading
import time
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from mcap.writer import Writer
from runfile import modelcallmsg, perceptionmsg, sensors, wire

from outpost_perception import CONTROL_CONTRACT, PROTOCOL

SENSOR = "perception"
STREAMS = ("answers", "calls")
CAP_S = 300.0           # the reader's own cap on one recording (RFC-0053 Q3): a longer ask for one is refused as a reader's is


def program_version() -> str:
    try:
        return version("outpost-perception")
    except PackageNotFoundError:
        return "0.0.0"


class Refused(Exception):
    """The recording cannot start or the file cannot be written: said to the controller as a refusal, never skipped."""


class Recording:
    def __init__(self, folder, segment: str, clock_ns=time.time_ns, stand_in: bool = False, stepped: bool = False):
        self.stepped = stepped            # `clock_ns` is a stepped run's, which starts at one fixed date: the file is named by, and says, when it was really made
        self.stand_in = stand_in          # the gateway answers from a test's fake: the file says so, since a call record's `live` only says a call went out
        self.folder, self.segment, self._clock = Path(folder), segment, clock_ns
        self.path: Path | None = None
        self._fh = self._writer = None
        self._channels: dict = {}
        self._lock = threading.Lock()
        self.messages = {"calls": 0, "answers": 0}

    @property
    def open(self) -> bool:
        return self._writer is not None

    def start(self, max_s: float | None = None) -> Path:
        with self._lock:
            if self._writer is not None:
                raise Refused("a recording is already running")
            if max_s is not None and not 0 < max_s <= CAP_S:
                raise ValueError(f"max_s {max_s!r} is not above 0 and at most {CAP_S:g} s (the cap of one recording)")
            now = self._clock()
            stamp = datetime.fromtimestamp(now / 1e9, tz=timezone.utc)
            try:
                self.folder.mkdir(parents=True, exist_ok=True)
                made = time.time_ns() if self.stepped else now
                self.path = self.folder / f"{datetime.fromtimestamp(made / 1e9, tz=timezone.utc):%Y%m%dT%H%M%S}-{made % 1_000_000_000 // 1_000_000:03d}-{SENSOR}.mcap"
                self._fh = open(self.path, "wb")
                self._writer = Writer(self._fh, use_chunking=False)
                self._writer.start()
                self._writer.add_metadata("outpost.recording", self.header(stamp, now, max_s))
                for stream, schema in (("calls", "outpost.ModelCall"), ("answers", "outpost.PerceptionAnswer")):
                    topic = sensors.topic(SENSOR, stream)
                    name, enc, data, meta = wire.sensor_schema({"topic": topic, "schema": schema, "data": b""})
                    self._channels[stream] = self._writer.register_channel(topic, "protobuf", self._writer.register_schema(name, enc, data), meta)
                self._fh.flush()
            except OSError as exc:
                self._close_quietly()
                raise Refused(f"{self.path} cannot be written: {exc}") from None
            self.messages = {"calls": 0, "answers": 0}
            return self.path

    def header(self, stamp: datetime, now_ns: int, max_s: float | None) -> dict:
        """What `part_entry` reads (kind, sensor, reader.version, reader.program, host.os, decimate_hz, streams) and the keys the sensor recorder's own header names beside them."""
        return {"kind": "record", "sensor": SENSOR, "created_utc": stamp.isoformat(timespec="milliseconds"), "streams": json.dumps(list(STREAMS)), "decimate_hz": "full",
                "max_s": "" if max_s is None else str(max_s), "note": "", "reader.contract": str(CONTROL_CONTRACT), "reader.version": program_version(), "reader.program": PROTOCOL,
                "compression": "none", "host.os": platform.platform(), "started_at_ns": str(now_ns), "perception.segment": self.segment,
                **({"perception.stand_in": "true"} if self.stand_in else {}), **({"real_started_at_ns": str(time.time_ns())} if self.stepped else {})}

    def _write(self, stream: str, topic_data: bytes, log_time: int) -> bool:
        with self._lock:
            if self._writer is None:
                return False
            try:
                self._writer.add_message(self._channels[stream], log_time, topic_data, log_time)
                self._fh.flush()
            except OSError as exc:
                raise Refused(f"{self.path} cannot be written: {exc}") from None
            self.messages[stream] += 1
            return True

    def write_call(self, record: dict) -> bool:
        """One call record (the gateway's), logged at its completion time. False when the recording has ended: a call that finishes after the goal's `record.stop` is not written."""
        return self._write("calls", modelcallmsg.encode(record, frame_id=modelcallmsg.FRAME_ID), modelcallmsg.completed_ns(record))

    def write_answer(self, result: dict) -> bool:
        """One finished ask's result, logged at `answered_at_ns`."""
        return self._write("answers", perceptionmsg.encode(result), result["answered_at_ns"] if result.get("answered_at_ns") is not None else self._clock())

    def stop(self) -> dict:
        """The file closed whole (a footer, an `outpost.recording.end` record); what was written."""
        with self._lock:
            if self._writer is None:
                return {"path": str(self.path) if self.path else None, "messages": dict(self.messages)}
            try:
                self._writer.add_metadata("outpost.recording.end", {"reason": "stopped", "stopped_utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                                                                    "messages": json.dumps(self.messages)})
                self._writer.finish()
            except OSError as exc:
                raise Refused(f"{self.path} cannot be closed: {exc}") from None
            finally:
                self._close_quietly()
            return {"path": str(self.path), "messages": dict(self.messages)}

    def _close_quietly(self) -> None:
        fh, self._fh, self._writer, self._channels = self._fh, None, None, {}
        if fh is not None:
            try:
                fh.close()
            except OSError:
                pass
