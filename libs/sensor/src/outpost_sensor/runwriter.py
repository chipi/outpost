"""A Workshop recording as a run (RFC-0042's amendment of 2026-12-22, A1, A2 and A5): the header the Workshop gives, checked; the run record the reader builds
from it and its own measurements; and the writer's side of one run, a `runfile` Recorder with the time clamp and the end record.

The reader never mints identity: the key, robot, scene, kind and the Workshop's part of `session` are data it is given and refuses when they are not what a
desk run is. Everything here is called from the recorder's writer thread or, before it exists, under the recorder's lock; a `runfile` Recorder is not
thread-safe, so a `RunSink` has exactly one writer."""

import json
import re
from pathlib import Path

from runfile import keys, mcapio, sensors, validate

HEADER_KEYS = ("key", "robot", "scene", "kind", "session")
HEADER_OPTIONAL = ("provenance",)       # the Workshop knows the unit and its page, so it gives their provenance (RFC-0043 section 3.4); the reader writes it as given
WORKSHOP_SESSION = ("role", "bench", "note", "units", "preset")
READER_SESSION = ("device", "link", "settings", "settings_dump", "modes", "capabilities", "capability_origins", "calibration_sha256", "model", "reader", "recording")
ROLES = ("explore", "snapshot")
DUMP_FOLDER = "settings-dump"
COMPACT_WAIT_S = 30.0  # how long a closing reader waits for a compaction already running; the live file is intact if it is cut short


def check_header(run, role: str, max_note: int) -> dict:
    """The Workshop's header of a run as the reader will use it: {key, robot, scene, kind, session: {role, bench, note, units, preset}}, every default filled.
    Raises ValueError saying what is wrong: the reader gives `uuid`, `started_at_ns`, `writer` and `parts`, and its own part of `session`, and takes no
    other from the caller."""
    if not isinstance(run, dict):
        raise ValueError("param 'run' must be an object: {key, robot, scene, kind, session}")
    extra = sorted(set(run) - set(HEADER_KEYS) - set(HEADER_OPTIONAL))
    if extra:
        raise ValueError(f"run: {extra} are the reader's to give (uuid, started_at_ns, writer, parts) or not a run record's field; the header holds {list(HEADER_KEYS)} and, optionally, {list(HEADER_OPTIONAL)}")
    for k in ("key", "robot", "scene", "kind"):
        if k not in run:
            raise ValueError(f"run: {k!r} is missing")
    try:
        first = keys.split_key(run["key"])[0]
    except ValueError as e:
        raise ValueError(f"run.key: {e}") from None
    if run["kind"] != "bench":
        raise ValueError(f"run.kind is {run['kind']!r}: the reader writes desk recordings, kind 'bench'")
    robot = run["robot"]
    if not (isinstance(robot, dict) and robot == {"name": sensors.STAND}):
        raise ValueError(f"run.robot is {robot!r}: a desk recording's robot is {{'name': {sensors.STAND!r}}}")
    if first != sensors.STAND:
        raise ValueError(f"run.key {run['key']!r} starts with {first!r}: a desk recording's key is {sensors.STAND}/<bench>/<run>")
    if not isinstance(run["scene"], str) or not run["scene"]:
        raise ValueError("run.scene must be a non-empty string")
    s = run.get("session")
    if not isinstance(s, dict):
        raise ValueError("run.session must be an object: the Workshop's part of the session (role, bench, note, units, preset)")
    mine = sorted(set(s) & set(READER_SESSION))
    if mine:
        raise ValueError(f"run.session: {mine} are the reader's own measurements; the Workshop gives {list(WORKSHOP_SESSION)}")
    unknown = sorted(set(s) - set(WORKSHOP_SESSION))
    if unknown:
        raise ValueError(f"run.session: no such key {unknown}; the Workshop gives {list(WORKSHOP_SESSION)}")
    got = s.get("role", role)
    if got not in ROLES or got != role:
        raise ValueError(f"run.session.role is {got!r}: this call writes a {role!r}")
    if s.get("bench") is not None and not isinstance(s["bench"], str):
        raise ValueError("run.session.bench must be text or null")
    note = s.get("note", "")
    if not isinstance(note, str) or len(note) > max_note:
        raise ValueError(f"run.session.note must be a string of at most {max_note} characters")
    units = s.get("units", [])
    if not (isinstance(units, list) and all(isinstance(u, dict) and isinstance(u.get("label"), str) and isinstance(u.get("sensor"), str) for u in units)):
        raise ValueError("run.session.units must be a list of {label, sensor}, both text")
    preset = s.get("preset")
    if preset is not None and not (isinstance(preset, dict) and isinstance(preset.get("name"), str) and isinstance(preset.get("sha256"), str)):
        raise ValueError("run.session.preset must be null or {name, sha256}, both text")
    prov = run.get("provenance")
    if prov is not None:
        why = validate.provenance_error(prov)
        if why:
            raise ValueError(f"run.{why}")
    return {"key": run["key"], "robot": dict(robot), "scene": run["scene"], "kind": "bench",
            "session": {"role": role, "bench": s.get("bench"), "note": note, "units": units, "preset": preset}, **({"provenance": prov} if prov is not None else {})}


def reader_session(reader, streams: list, decimate_hz, max_s, dump, version: str, contract: int, host_os: str) -> dict:
    """The reader's measured part of `session`: what its recorder puts in the plain file's `outpost.recording` metadata, as values and not as text."""
    caps = reader.current_capabilities()
    out = {
        "device": reader.identity.to_dict(), "link": reader.link.to_dict(),
        "settings": {s.name: s.value for s in reader.current_settings()},
        "settings_dump": {"sha256": dump.sha256, "format": dump.format, "name": dump.name} if dump is not None else None,
        "modes": {s: reader.modes[s].to_dict() for s in streams},
        "capabilities": caps, "capability_origins": reader.current_capability_origins(),
        "calibration_sha256": reader.calibration_sha256,
        "model": ({"sha256": str(caps.get("model.sha256", "")), "name": str(caps.get("model.name", ""))}
                  if any(reader.modes[s].kind == "detections" for s in streams) else None),
        "reader": {"version": version, "contract": contract, "host_os": host_os},
        "recording": {"decimate_hz": "full" if not decimate_hz else decimate_hz, "max_s": max_s, "streams": streams},
    }
    json.dumps(out)  # a value the run record cannot hold is found here, before anything is opened
    return out


def check_streams(name: str, channels: dict) -> None:
    """Each recorded stream must be a sensor channel of the run format, carrying the schema the format names: a stream the format does not know is refused
    before the run exists (ValueError)."""
    for stream, ch in channels.items():
        sc = sensors.channel(ch.topic)
        if sc is None or sc.stream != stream:
            raise ValueError(f"stream {stream!r} is not a sensor channel of the run format ({', '.join(sensors.STREAMS)})")
        if sc.schema != ch.schema:
            raise ValueError(f"stream {stream!r} carries {ch.schema}; the run format names {sc.schema} for it")


def run_record(header: dict, started_at_ns: int, session: dict, parts: list, version: str) -> dict:
    """The run record, checked by `runfile.validate` as the Observatory will check it. ValueError when it is not good."""
    rec = mcapio.new_run(header["key"], header["robot"], header["scene"], header["kind"], started_at_ns, "writer",
                         writer={"program": "outpost-sensor", "version": version}, parts=parts, session=session, provenance=header.get("provenance"))
    why = validate.check(0.0, "run", rec, 0.0)
    if why:
        raise ValueError(f"the run record is not valid: {why}")
    return rec


def nearest_existing(p: Path) -> Path:
    """`p`, or its closest parent that exists: the disk a folder not yet made will be on."""
    p = Path(p).absolute()
    while not p.exists() and p.parent != p:
        p = p.parent
    return p


def safe_name(name: str) -> str:
    n = re.sub(r"[^A-Za-z0-9._-]", "_", Path(str(name)).name).lstrip(".")
    return n or "settings-dump"


class RunSink:
    """One run's writer: the `runfile` Recorder, the clock clamp and the end record. Not thread-safe: the recorder's writer thread is its only caller."""

    def __init__(self, run_dir: Path, record: dict):
        self.dir = Path(run_dir)
        self.record = record
        self.rec = mcapio.Recorder(self.dir, record)  # WriterBusy when the run exists or has a writer
        self.base_ns = record["started_at_ns"]
        self.reordered = 0
        self.closed = False

    @property
    def key(self) -> str:
        return self.record["key"]

    def write_dump(self, dump) -> None:
        if dump is None:
            return
        folder = self.dir / DUMP_FOLDER
        folder.mkdir(exist_ok=True)
        (folder / safe_name(dump.name)).write_bytes(dump.data)

    def elapsed(self, ns: int) -> float:
        return (ns - self.base_ns) / 1e9

    def sensor(self, arrival_ns: int, topic: str, schema: str, metadata: dict, data: bytes) -> None:
        """One message at its arrival time, never before the last one written: three threads take the arrival time before the item is queued, so two
        items can reach the queue in the other order, and a run's time never goes back. Each clamp is counted."""
        t = self.elapsed(arrival_ns)
        if t < self.rec.last_t:
            t = self.rec.last_t
            self.reordered += 1
        self.rec.add(t, "sensor", {"topic": topic, "schema": schema, "metadata": metadata, "data": data})

    def heartbeat(self, now_ns: int, mono: float) -> bool:
        """`alive`, when nothing was written for HEARTBEAT_S by the monotonic clock `mono` reads (a test's clock is an offset of the real one)."""
        return self.rec.alive(max(self.elapsed(now_ns), self.rec.last_t), now=mono)

    def end(self, fields: dict) -> None:
        """The `end` record, the file closed. The verdict is `ended` for every reason the reader ends cleanly."""
        self.rec.add(self.rec.last_t, "end", {"verdict": "ended", **fields, "reordered": self.reordered})
        self.rec.flush()
        self.rec._fh.close()  # runfile's close() compacts at once; compaction here is the caller's decision (it needs free space)
        self.closed = True

    def release(self) -> None:
        """The writer is done and the run stays a closed live file: the lock would say a process still holds it."""
        (self.dir / mcapio.LOCK).unlink(missing_ok=True)

    def compact(self) -> str | None:
        """run.live.mcap to run.mcap: None when it ran, else why not. The live file is intact then (compact replaces atomically), the run stays closed with
        its `end`, which the catalog reads as ended, and `mcapio.compact` can finish it later, wherever the file is."""
        try:
            mcapio.compact(self.dir)
        except Exception as e:
            self.release()
            (self.dir / (mcapio.FINAL + ".tmp")).unlink(missing_ok=True)
            return f"not compacted: {type(e).__name__}: {e}"
        return None

    def abandon(self) -> None:
        """A write error: the file's state is unknown, so it gets no `end` and no compaction; `observatory repair` closes it as stopped."""
        try:
            self.rec._fh.close()
        finally:
            self.release()
