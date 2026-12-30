"""The sensor reader as a program the host service starts (VIEWER-PLATFORM-PLAN steps 3 and 7; the reader's start contract is libs/sensor/CONTRACT.md, "Started by a host
service"). Programs, never imports: `libs/sensor/.venv/bin/outpost-sensor serve` is started with `start_daemon`, its pid file `outpost-sensor-<robot>.pid` and log
`outpost-sensor-<robot>.log` in the entry's folder, and nothing of `outpost_sensor` is imported (check_boundaries).

Who gets a reader (ADR-0042's amendment of 2026-12-22 (second), RFC-0043's amendment of the same day: defaults chosen by the agent, open for the operator to change): a `real`
entry whose robot's merged profile (the `real` variant) has a sensor that names a sensor page (`sensors.<id>.sensor`) whose page has a `driver` (runfile.sensorreaders). The device is
the page's driver, the serial the unit's on the sensor's port, and `--gate` is the robot's gate address, so a setting on the reader needs the Workshop to hold the gate's lease
(libs/sensor's lease rule; watching and recording do not). No setting is passed: the maker's defaults (no real camera is on a robot yet; the profile's `driver` settings are open, RFC-0043). A simulated entry never
gets a real reader (it may get the simulated camera's face, `outpost_host.face`, which asks `names_a_driver`).
A simulated robot whose depth camera is rendered (`declares_image`) gets the reader on that camera's image socket instead (device `simcamera`), so a page shows it as it shows a real one.
That row is for watching only and gives no control and no recordings address: whoever starts a goal records through every control address it finds, and a recording would render for the
whole drive. The registration's temporary `reader` switch, and the fake reader it
started, are gone.

A reader that cannot start does not fail the robot: the robot is up and the reader's row says `{state: "failed", reason}` (also for a profile that names more than one sensor with a
driver: one reader per robot is built, and none is picked by guess). `up` waits for the reader's address file and its control seam (hello contract 1, `streams.list`) within READY_S;
a process that exits first is the reason, with its own stderr line. `down` stops it: SIGTERM, then SIGKILL after the grace, only when the pid file's command line names
`outpost-sensor` and this entry's address file (a pid can be reused), and removes the address file a hard kill leaves. A restarted service adopts a running reader: the pid
file's process is still it, its address file names that pid, and its control seam answers hello (`adopt`). It takes no simulator lock and is given no claim to it."""

from __future__ import annotations

import json
import socket
import time
from pathlib import Path

from runfile import profile, registry, sensorreaders

from outpost_host.drivers import _profile, _repo_path, declares_image, start_daemon
from outpost_host.simulator import command_of, terminate

PROGRAM = "outpost-sensor"
SIM_CAMERA = "simcamera"        # libs/sensor's driver of the image socket
READY_S = 30.0                  # the contract's bound for the address file: chosen there, not measured
CONTRACT = 1
ADDRESS_FILE = "outpost-sensor.address.json"        # in the entry's folder; its path is the token a stop matches the command line by
STATE = "reader"                                    # the reader's own state folder under the entry's: its recordings are `reader/recordings`


def address_file(job) -> Path:
    return job.state / ADDRESS_FILE


def _name(job) -> str:
    return f"{PROGRAM}-{job.robot}"


def _rpc(address: str, method: str, timeout: float = 3.0):
    """One JSON-RPC call to the reader's control seam (a line each way); the result, or None when it does not answer as the reader."""
    host, _, port = address.rpartition(":")
    try:
        with socket.create_connection((host, int(port)), timeout=timeout) as s:
            s.settimeout(timeout)
            s.sendall((json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": {}}) + "\n").encode())
            return json.loads(s.makefile().readline()).get("result")
    except (OSError, ValueError, AttributeError):
        return None


def _sensors_of(job, variant: str, units: bool = True) -> dict:
    """runfile.sensorreaders' answer for the robot's merged profile in `variant` ({sensor id: {sensor, page, driver, serial, port} or {sensor, page, reason}}; with `units` False the pages alone, no serial); {} for a robot with no
    registration or no profile of its own (LookupError: the fake, a robot that is registered by nothing). A profile that is malformed is an error, not an empty answer."""
    try:
        path = _profile(job)
    except registry.RegistrationError:
        raise
    except LookupError:
        return {}
    merged = profile.load_profile(path, variant).data
    if not units:       # a simulated robot has no units: only whether its pages are known and have a driver
        return sensorreaders.pages(merged.get("sensors"), sensorreaders.catalog_roots(job.installation, _repo_path("sensors")))
    return sensorreaders.for_robot(job.installation, job.robot, merged, _repo_path("sensors"))


def names_a_driver(job) -> bool:
    """Whether the robot's profile, in the simulator's variant, names a sensor page that has a driver: a robot with a camera on the real machine gets the simulated camera's face
    (outpost_host.face) in a simulator. Nothing is read for a `real` entry."""
    if job.environment == "real":
        return False
    try:
        return any("reason" not in row and row["driver"] not in sensorreaders.GATE_DRIVERS for row in _sensors_of(job, "sim", units=False).values())        # a row with a reason (a page-id typo, a page in two catalogs) is no camera we know
    except Exception:       # a profile or registration that cannot be read does not fail the up (it is the simulator's and the referee's to say): no face
        return False


def _plan(job, running=None) -> dict | None:
    """None: this entry has no reader. `{"device", "serial", "unit"}` to start one, or `{"reason"}` when the profile names one that cannot be started (with `unit` when the unit was found:
    a unit with no serial is a failure after it was found, and the row names it). `serial` None with `gate` True is a gate driver's (ADR-0042's amendment of 2026-12-23): its device is
    the robot's gate, whose address `_start` gives, and it is the one reader for every sensor of the robot that names such a page, real or simulated."""
    if job.environment != "real":
        try:        # a profile or registration that cannot be read does not fail a simulated up (it is the simulator's and the referee's to say), as `names_a_driver` has it
            found = {k: v for k, v in _sensors_of(job, "sim", units=False).items() if v.get("driver") in sensorreaders.GATE_DRIVERS}       # a simulated robot never gets a camera's reader
            declared = profile.load_profile(_profile(job), "sim").data.get("sensors") or {} if found else {}
        except Exception:
            return None
        for sid in sorted(found):       # the simulated brick puts a sensor in its `sensors` by the port the profile names, so with none the gate would list nothing and the reader would fail with no word about why
            if not (isinstance(declared.get(sid), dict) and isinstance(declared[sid].get("port"), str) and declared[sid]["port"]):
                return {"reason": f"sensors.{sid}: the profile names no port, so the simulated gate lists no reading for it"}
        if not found:
            image = _image_socket(job, running)
            return {"device": SIM_CAMERA, "serial": str(image), "unit": None, "view_only": True} if image is not None else None
    else:
        found = _sensors_of(job, "real")
    if not found:
        return None
    gates = {k: v for k, v in found.items() if v.get("driver") in sensorreaders.GATE_DRIVERS}
    if gates and len(gates) == len(found) and len({v["driver"] for v in gates.values()}) == 1:
        return {"device": next(iter(gates.values()))["driver"], "serial": None, "gate": True, "unit": None}
    if len(found) > 1:
        return {"reason": f"the profile names {len(found)} sensors with a driver ({', '.join(sorted(found))}); one reader per robot is built, and none is picked by guess"}
    (row,) = found.values()
    if "reason" in row:
        return {"reason": f"sensors.{row['sensor']}: {row['reason']}"}
    if not row["serial"]:      # no guessing on a robot: the first device found may be another one (the desk, with no --gate, keeps that)
        return {"reason": f"the unit at port {row['port']!r} has no serial: the reader would guess the device", "unit": row["unit"]}
    return {"device": row["driver"], "serial": row["serial"], "unit": row["unit"]}


def _image_socket(job, running) -> Path | None:
    """The image socket of a simulated robot whose profile declares a rendered depth camera, or None. Read from the running host as the image face reads it."""
    from outpost_host.imageface import _socket_of
    try:
        return _socket_of(job, running) if declares_image(_profile(job)) else None
    except Exception:       # as `_plan`: what cannot be read is the simulator's and the referee's to say
        return None


def _failed(job, reason: str, unit: dict | None = None) -> dict:
    """The failed row; `unit` (`{label, serial, model, page}`) only when the failure came after the unit was found, so the page can still name the camera that did not start."""
    return {job.robot: {job.robot: {"name": job.robot, "state": "failed", "reason": " ".join(str(reason).split())[:500], **({"unit": unit} if unit else {})}}}


def _read_address(job) -> dict | None:
    try:
        doc = json.loads(address_file(job).read_text())
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and doc.get("contract") == CONTRACT else None


def _unit_of(job) -> dict | None:
    """The unit `_plan` would find for the entry now (an adopted row's: the record keeps no unit); None when there is none or the profile or units cannot be read."""
    try:
        plan = _plan(job)
    except Exception:
        return None
    return plan.get("unit") if plan else None


def _sensors(job, doc: dict, unit: dict | None = None, view_only: bool = False) -> dict:
    """What the row and /status give for the robot's readers: `{<robot>: {<reader name>: {...}}}`, the reader's addresses, the folder its recordings go to (what the run's
    merge, TruthCopy.add_part, reads a recording from: the service and the runner are on one machine), and its device and contract as its address file states them. One
    reader per robot is all that is built (`_plan` refuses more); the shape holds several, and the folder here is then per reader."""
    if view_only:
        return {job.robot: {doc["name"]: {"name": doc["name"], "ws": doc["ws"], "device": doc.get("device"), "contract": doc["contract"]}}}
    return {job.robot: {doc["name"]: {"name": doc["name"], "ws": doc["ws"], "control": doc["control"], "recordings": doc["recordings"],
                                      "recordings_dir": str(job.state / STATE / "recordings"), "device": doc.get("device"), "contract": doc["contract"],
                                      **({"unit": unit} if unit else {})}}}


def _is_reader(job, pid: int) -> bool:
    """Whether `pid` is outpost-sensor started for this entry: a word of its command line is the program (by name: the address file's own name holds the text) and it names this entry's address file."""
    cmd = command_of(pid)
    return bool(cmd) and "<defunct>" not in cmd and any(Path(t).name == PROGRAM for t in cmd.split()) and str(address_file(job)) in cmd


class Reader:
    """`start(job, running)`, `stop(job)`, `record(job, sensors)` and `adopt(job, record)` as the service calls them. `program`: the reader's executable (default: libs/sensor's
    own venv's); a test names a stub."""

    def __init__(self, program: str | Path | None = None, ready_s: float = READY_S):
        self.program, self.ready_s = program, ready_s

    def start(self, job, running) -> dict | None:
        """The reader started for this entry, its sensors (see `_sensors`); None when the entry has no reader (nothing is started, nothing is written); or the failed row
        (`{state: "failed", reason}`) when its profile names one that cannot be started: the robot is up all the same (ADR-0042's amendment of 2026-12-22 (second), point 5)."""
        try:
            plan = _plan(job, running)
        except Exception as exc:        # a profile or a registration that cannot be read is the reader's row too: the robot's own up says its own errors
            return _failed(job, f"{type(exc).__name__}: {exc}")
        if plan is None:
            return None
        if "reason" in plan:
            job.report("the sensor reader cannot be started")
            return _failed(job, plan["reason"], plan.get("unit"))
        try:
            return self._start(job, running, plan)
        except Exception as exc:        # a camera that will not open, a program that is not built, a gate address that is missing: the robot stays up
            try:
                self.stop(job)
            except Exception:
                pass
            return _failed(job, str(exc), plan.get("unit"))

    def _start(self, job, running, plan: dict) -> dict:
        gate = running.addresses.get("gate") if running is not None else None
        if not gate:
            raise RuntimeError("the robot's gate has no address, so the reader's lease rule has no gate to ask")
        program = Path(self.program) if self.program else _repo_path("libs", "sensor", ".venv", "bin", PROGRAM)
        self.stop(job)
        address = address_file(job)
        state = job.state / STATE
        state.mkdir(parents=True, exist_ok=True)
        serial = str(gate) if plan.get("gate") else plan["serial"]       # a gate driver's device is the gate itself
        merged = profile.load_profile(_profile(job), "real" if job.environment == "real" else "sim").data
        streams = sensorreaders.record_plan(merged.get("sensors"))["streams"]       # the profile's `record_streams`: the reader runs them from the start, so a goal's recording has them (RFC-0053 Q1)
        argv = [str(program), "serve", "--device", plan["device"], *(["--serial", serial] if serial else []), "--gate", str(gate), "--name", job.robot,
                "--ws-port", "0", "--control-port", "0", "--recordings-port", "0", "--state", str(state), "--address-file", str(address),
                *(["--start", ",".join(streams)] if streams else [])]
        job.report("starting the sensor reader")
        proc = start_daemon(argv, job.state, _name(job), program=str(address))
        end = time.monotonic() + self.ready_s
        while time.monotonic() < end:
            code = proc.poll()
            if code is not None:
                raise RuntimeError(f"{PROGRAM} exited {code}: {self._line(job)}")
            doc = _read_address(job)
            if doc is not None and doc.get("pid") == proc.pid and self._ready(doc):
                return _sensors(job, doc, plan.get("unit"), plan.get("view_only", False))
            time.sleep(0.2)
        raise RuntimeError(f"{PROGRAM} did not answer within {self.ready_s:g} s (its address file {address}): {self._line(job)}")

    @staticmethod
    def _ready(doc: dict) -> bool:
        """The control seam answers: hello gives contract 1 and `streams.list` answers (the device is open)."""
        hello = _rpc(doc["control"], "hello")
        if not (isinstance(hello, dict) and hello.get("protocol") == PROGRAM and hello.get("contract") == CONTRACT):
            return False
        return isinstance(_rpc(doc["control"], "streams.list"), dict)

    @staticmethod
    def _line(job) -> str:
        """The reader's own words: its last `outpost-sensor:` line on stderr (the log has stderr and stdout together), else the end of the log."""
        try:
            lines = [ln.strip() for ln in (job.state / f"{_name(job)}.log").read_text().splitlines() if ln.strip()]
        except OSError:
            return "no log"
        said = [ln for ln in lines if ln.startswith(f"{PROGRAM}:")]
        return (said[-1] if said else " | ".join(lines)[-400:]) or "no output"

    @staticmethod
    def failure(sensors) -> str | None:
        """The reason of the first failed reader row in `sensors` (as `start` returns them), or None when every reader runs (or there is none)."""
        return next((r.get("reason") or "failed" for rows in (sensors or {}).values() for r in rows.values() if isinstance(r, dict) and r.get("state") == "failed"), None)

    def record(self, job, sensors: dict | None = None) -> dict:
        """What up.json keeps so that a later service looks for this reader: no address (the address file has them), no secret. A reader that failed to start is kept as the failure
        (`failed`), so the row survives a restart of the service and nothing is looked for."""
        reason = self.failure(sensors)
        if reason:
            return {"name": job.robot, "failed": reason}
        view_only = any("control" not in r for rows in (sensors or {}).values() for r in rows.values())
        return {"name": job.robot, "address_file": str(address_file(job)), **({"view_only": True} if view_only else {})}

    def stop(self, job) -> None:
        """The entry's reader stopped, whether or not the profile names a camera now (the pid file says there is one): SIGTERM, SIGKILL after the grace, reaped; only
        a process that is outpost-sensor for this entry is signalled. Its address file goes with it (a killed reader leaves it); a reader that would not go keeps it."""
        pid_file = job.state / f"{_name(job)}.pid"
        if pid_file.exists():
            try:
                pid = int(pid_file.read_text().strip() or 0)
            except ValueError:
                pid = 0
            if not _is_reader(job, pid):
                pid_file.unlink(missing_ok=True)       # a pid that is somebody else's now: its record goes, the process is not signalled
            elif not terminate(pid_file, str(address_file(job))):
                return
        address_file(job).unlink(missing_ok=True)

    def adopt(self, job, record) -> dict | None:
        """The sensors of the reader an earlier service left running, or None when it is not (still) that reader: the pid file's process is outpost-sensor for this
        entry, its address file names the same pid, and its control seam answers hello. Nothing is signalled here. A record of a failure adopts the failed row."""
        if isinstance(record, dict) and record.get("failed"):
            return _failed(job, record["failed"], _unit_of(job))
        try:
            pid = int((job.state / f"{_name(job)}.pid").read_text().strip() or 0)
        except (OSError, ValueError):
            return None
        doc = _read_address(job)
        if doc is None or doc.get("pid") != pid or not _is_reader(job, pid):
            return None
        hello = _rpc(doc["control"], "hello")
        if not (isinstance(hello, dict) and hello.get("protocol") == PROGRAM and hello.get("contract") == CONTRACT):
            return None
        return _sensors(job, doc, _unit_of(job), isinstance(record, dict) and record.get("view_only") is True)
