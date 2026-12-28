"""The NXT's gate program: Mission Control's gate socket, and optionally a web UI to drive the NXT, watch and record its sensors, and manage programs on the brick.
Started as `outpost-gate --robot nxt-shooterbot` (outpost_brick.cli); this module is its body.

    outpost-gate --robot nxt-shooterbot --bind 127.0.0.1:8001 --page 127.0.0.1:8000   # real brick over USB
    outpost-gate --robot nxt-shooterbot --bind 127.0.0.1:8001 --page 127.0.0.1:8000 --fake   # no hardware; a simulated brick with made-up readings
    outpost-gate --robot nxt-shooterbot --env mujoco --bind 127.0.0.1:8001 --world scenes/apartment/scene.json   # a simulated brick driving in a world, on MuJoCo (RFC-0037, ADR-0039: needs `make sync-gate`)
    ... --truth-port 8100   # also the simulator's truth, read-only and nothing else, on a port of its own (GET /api/sim/truth, /api/sim/geometry)

The page's HTTP API (--page) and the gate socket (JSON-RPC 2.0 in the gate protocol, outpost_brick/gate.py; --bind) front one Controller: one lock,
one deadman, one STOP. Mission Control uses the socket.
"""

import argparse
import collections
import hmac
import json
import math
import os
import queue
import signal
import threading
import urllib.parse
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from outpost_gate import GateError, Lease, Server
from outpost_gate.args import parse_bind
from outpost_gate.names import load_names
from robotgate import PROTOCOL
from runfile import clock, lag, steppedclock
from runfile.clock import time
from runfile.adapters import nxt as nxt_run

from outpost_brick import config as config_mod
from outpost_brick import deadman, diag
from outpost_brick.config import SENSOR_TYPES, Config
from outpost_brick.gate import Gate
from outpost_brick.recorder import RUNS_DIR, Recorder
from outpost_brick.robot import LINK_BACKENDS, FakeRobot, NxtRobot, SimRobot
from outpost_mujoco.world import WorldParams

TRUTH_TOKEN_ENV = "OUTPOST_TRUTH_TOKEN"

INDEX_HTML = (Path(__file__).parent / "static" / "index.html").read_bytes()

# The page resends the drive command every 200 ms while a button is held. If those stop
# (button released without a stop, tab closed, wifi dropped), the watchdog stops the motors.
WATCHDOG_SECONDS = 0.6
CLOCK_UP_S = 2.0             # a stepped clock runs this long by itself, for the first samples, and then stands until a goal
MAX_UPLOAD_BYTES = 256 * 1024
EVENTS_FILE = "events.jsonl"  # the simulated brick logs to events-fake.jsonl instead
# Commands that move the robot, start something that does, or change what is on the brick: they pass the exclusive
# lock (RFC-0017). Config, connect and the reads stay open. An upload carries the file as its body, so its session is
# the `session` query parameter; every other call has it in its JSON body.
NO_LEASE_HINT = "(gate.acquire on the gate socket, or POST /api/lock with action acquire); STOP stays open"
LOCKED_PATHS = ("/api/drive", "/api/fire", "/api/program/start", "/api/program/stop", "/api/files/upload", "/api/files/delete")


class Controller:
    def __init__(self, config: Config, fake: bool, config_path: Path, link: str = "auto", miniview_data: Path | None = None,
                 takeover_names=(), world=None, odometry: tuple | None = None, odometry_source: str = "profile"):
        self.config = config
        self.odometry = odometry          # (sprocket_diameter_m, track_width_m) of the profile's localisation.odometry, or None: a recording has no pose
        self.odometry_source = odometry_source
        self.config_path = config_path
        self.fake = fake
        self.world = world                # an MjWorld: the simulated brick drives in it (--sim); fake is True with it
        self.link_pref = link
        self.robot = None
        self.error = None
        self.last_drive = 0.0
        self._lock = threading.Lock()
        self.recorder = Recorder(self, miniview_data=miniview_data)
        self.started = time.monotonic()
        self.connected_at = None
        self.connects = 0
        self.call_ms = collections.deque(maxlen=200)
        self.call_errors = 0
        self.last_call_error = None
        self.events = collections.deque(maxlen=500)
        self.event_seq = 0
        self._events_lock = threading.Lock()
        self._event_writes = queue.SimpleQueue()      # runs/events.jsonl's lines, written in order by one thread: never under a lock the command path takes
        self._event_writer = None
        self._last_drive_logged = (0, 0)
        # Why the brick last stopped itself, held until the next motion command or STOP: the brick's own flag is cleared by the
        # watchdog's stop 0.1 s after the deadman fires, and a poller at 2 Hz would miss it.
        self.stops = {"deadman_stop": False, "obstacle_stop": False}
        self.events_path = RUNS_DIR / ("events-sim.jsonl" if world else "events-fake.jsonl" if fake else EVENTS_FILE)
        self.lock = Lease(self._stop_motors, clock=lambda: time.monotonic(), takeover_names=takeover_names, event=self.event, no_lease_hint=NO_LEASE_HINT)

    def note_stops(self, state: dict | None, how: str = "sample") -> None:
        """Latch what robotd-lite's answer says (`state` is deadman.parse_state). The brick's own flags are cleared by its next D or S, and
        the watchdog's S comes 0.1 s after the deadman, so only a motion command (`drive`: it re-reads the flag from the answer to
        that command) or STOP lets go; a sample or the watchdog only adds. The watchdog firing with no obstacle flagged is a deadman
        stop (in direct drive it is the only one there is)."""
        flags = state or {}
        if how == "drive":
            self.stops.update(deadman_stop=False, obstacle_stop=bool(flags.get("obstacle_stop")))
            return
        if flags.get("obstacle_stop"):
            self.stops["obstacle_stop"] = True
        if flags.get("deadman_stop") or (how == "watchdog" and not self.stops["obstacle_stop"]):
            self.stops["deadman_stop"] = True

    def _stop_motors(self) -> None:
        self.stops.update(deadman_stop=False, obstacle_stop=False)
        if self.robot is not None:
            self.call(lambda r: r.stop())
            self._last_drive_logged = (0, 0)

    def event(self, kind: str, ok: bool = True, **detail) -> None:
        """One line in the command log: shown in the UI, appended to runs/events.jsonl."""
        with self._events_lock:
            self.event_seq += 1
            entry = {"seq": self.event_seq, "at": datetime.now().isoformat(timespec="milliseconds"),
                     "kind": kind, "ok": ok, **detail}
            self.events.append(entry)
            self.recorder.log_event(entry)
            if self._event_writer is None:
                self._event_writer = threading.Thread(target=self._write_events, daemon=True, name="events-writer")
                self._event_writer.start()
            self._event_writes.put((self.events_path, json.dumps(entry) + "\n"))

    def _write_events(self) -> None:
        while True:
            job = self._event_writes.get()
            if callable(job):
                job()
                continue
            path, line = job
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("a") as f:
                    f.write(line)
            except OSError:
                pass

    def flush_events(self, timeout: float | None = None) -> None:
        """Wait until every line of the command log made so far is in its file (at shutdown, and before the file is read)."""
        with self._events_lock:
            if self._event_writer is None:
                return
            done = threading.Event()
            self._event_writes.put(done.set)
        done.wait(timeout)

    def connect(self, link: str | None = None) -> None:
        """Connect if not connected. With a link ("auto", "usb", "bluetooth") different from the
        current one, stop the motors, close, and reconnect over that link."""
        with self._lock:
            if link is not None:
                if link not in LINK_BACKENDS:
                    raise ValueError(f"link must be one of {sorted(LINK_BACKENDS)}")
                self.link_pref = link
            robot = self.robot
            if robot is not None:
                wanted = {"auto": robot.link, "usb": "usb", "bluetooth": "bluetooth"}[self.link_pref]
                if robot.fake or wanted == robot.link:
                    return
                self.robot = None
                try:
                    robot.close()
                except Exception:
                    pass
            try:
                self.robot = (SimRobot(self.config, world=self.world) if self.world else FakeRobot(self.config)) if self.fake \
                    else NxtRobot(self.config, self.link_pref)
                self.error = None
                self.connected_at = time.monotonic()
                self.connects += 1
                self.event("connect", link=self.robot.link, detail=self.robot.link_detail, asked=self.link_pref)
                self.event("stop on connect", ok=not self.robot.running_on_connect,
                           were_running=self.robot.running_on_connect)
            except Exception as exc:
                self.error = f"{type(exc).__name__}: {exc}"
                self.event("connect", ok=False, asked=self.link_pref, error=self.error)
                return
        self.ensure_deadman()

    def sync_deadman(self) -> None:
        """Tell the robot whether robotd-lite is the running program."""
        robot = self.robot
        if robot is not None:
            self.call(lambda r: r.set_deadman(self.recorder.program == deadman.PROGRAM))

    def ensure_deadman(self) -> None:
        """In deadman drive mode, keep robotd-lite running whenever no other program runs: after
        connecting, and after a program stops."""
        if self.robot is None or self.config.drive_mode != "deadman":
            self.sync_deadman()
            return
        try:
            program = self.call(lambda r: r.current_program())
            if program is None:
                if deadman.PROGRAM not in {f["name"] for f in self.call(lambda r: r.list_files())}:
                    self.event("deadman start", ok=False,
                               error=f"{deadman.PROGRAM} is not on the brick: make build-brick-programs, "
                                     "then upload apps/nxt-web/build/robotd.rxe in Programs")
                else:
                    self.call(lambda r: r.start_program(deadman.PROGRAM))
                    program = deadman.PROGRAM
                    self.event("deadman start", program=program)
            self.recorder.program = program
            self.sync_deadman()
        except Exception as exc:
            self.event("deadman start", ok=False, error=f"{type(exc).__name__}: {exc}")

    def call(self, action):
        robot = self.robot
        if robot is None:
            raise RuntimeError("not connected")
        started = time.monotonic()
        try:
            result = action(robot)
            self.call_ms.append((time.monotonic() - started) * 1000)
            return result
        except (ValueError, FileNotFoundError):
            raise
        except Exception as exc:
            self.call_errors += 1
            self.last_call_error = f"{type(exc).__name__}: {exc}"
            # Link errors mean the brick was unplugged, switched off or out of range: drop it so
            # Connect can be retried.
            if not robot.fake and _is_link_error(exc):
                self.robot = None
                self.error = f"{type(exc).__name__}: {exc}"
                self.event("link lost", ok=False, link=robot.link, error=self.error)
            raise

    def link_test(self, n: int = 20) -> dict:
        times = []
        for _ in range(n):
            started = time.monotonic()
            self.call(lambda r: r.ping())
            times.append((time.monotonic() - started) * 1000)
        times.sort()
        return {"n": n, "median_ms": round(times[n // 2], 1), "min_ms": round(times[0], 1), "max_ms": round(times[-1], 1)}

    def diagnostics(self) -> dict:
        robot = self.robot
        calls = sorted(self.call_ms)
        now = time.monotonic()
        recent = [s for s in self.recorder.samples if s["t"] >= self.recorder.samples[-1]["t"] - 10] if self.recorder.samples else []
        rate = (len(recent) - 1) / (recent[-1]["t"] - recent[0]["t"]) if len(recent) > 1 and recent[-1]["t"] > recent[0]["t"] else None
        return {
            "connected": robot is not None,
            "link": robot.link if robot else None,
            "link_detail": robot.link_detail if robot else None,
            "link_pref": self.link_pref,
            "firmware": robot.firmware if robot else None,
            "connected_for_s": round(now - self.connected_at) if robot and self.connected_at else None,
            "connects": self.connects,
            "server_up_s": round(now - self.started),
            "error": self.error,
            "calls": {
                "n": len(calls),
                "median_ms": round(calls[len(calls) // 2], 1) if calls else None,
                "p90_ms": round(calls[int(len(calls) * 0.9)], 1) if calls else None,
                "max_ms": round(calls[-1], 1) if calls else None,
                "errors": self.call_errors,
                "last_error": self.last_call_error,
            },
            "samples_per_s": {"configured": self.config.sample_hz, "actual": round(rate, 2) if rate else None},
            "host": {"usb_nxt_present": diag.usb_present(), "bluetooth": diag.bluetooth()},
        }

    def status(self) -> dict:
        robot = self.robot
        rec = self.recorder.recording
        out = {
            "connected": robot is not None,
            "fake": self.fake,
            **({"simulator": {"engine": self.world.engine}} if self.world else {}),      # --sim: what simulates the brick, which `fake` does not say
            "error": self.error,
            "program": self.recorder.program,
            "recording": None if rec is None else {"name": rec["name"], "rows": rec["rows"], "miniview": self.recorder.run_status()},
        }
        if robot is not None:
            out.update(self.call(lambda r: r.info()))
            out.update(left=robot.left, right=robot.right, shots=getattr(robot, "shots", None))
            calls = sorted(self.call_ms)
            out.update(
                link=robot.link,
                link_detail=robot.link_detail,
                link_ms=round(calls[len(calls) // 2], 1) if calls else None,
            )
        # The sampler's newest readings, so a client that only polls /api/status (Mission Control) sees the sensors without a second
        # reader on the brick's link; each carries its kind from Setup. Empty while another program owns the brick.
        readings, age = self.recorder.latest_sensors()
        out["sensors"] = {port: {"kind": self.config.sensors.get(port), **reading} for port, reading in readings.items()}
        out["sensors_age_s"] = age
        # the tracks' counts of that same sample, for a client that dead-reckons (the LEGO connector, RFC-0038 section 3.4)
        out["tacho"] = self.recorder.latest_tacho()
        joints = self.joint_angles(out["tacho"])
        if joints:
            out["joints"] = joints
        out["motors"] = {"left": self.config.left, "right": self.config.right, "shooter": self.config.shooter}      # the port of each, which Setup may change
        out["stops"] = dict(self.stops)
        out["deadman"] = {
            "mode": self.config.drive_mode,
            "running": self.recorder.program == deadman.PROGRAM,
            "state": robot.deadman_state if robot is not None else None,
        }
        return out

    def joint_angles(self, tacho: dict | None) -> dict:
        """The angles the brick measures, in radians by the robot's URDF joint names: the tracks' motors (an inverted motor counts the other way
        round, so forward is positive) and the shooter's. A motor's count is its own shaft's: the gear to its sprocket is not measured, so these
        are the motors' angles. The idlers have no motor and no encoder, and the URDF does not couple them to a track: absent, not made up. The
        shooter's direction against its URDF axis is not checked."""
        if not tacho:
            return {}
        c = self.config
        ports = (("left", c.left, -1 if c.invert_left else 1), ("right", c.right, -1 if c.invert_right else 1), ("shooter", c.shooter, 1))
        return {name: round(math.radians(sign * tacho[port]), 5) for name, port, sign in ports if tacho.get(port) is not None}

    def drive(self, left: int, right: int) -> None:
        program = self.recorder.program
        if program and program != deadman.PROGRAM:
            raise RuntimeError(f"program {program} is running on the brick; stop it first")
        if not program and self.config.drive_mode == "deadman":
            raise RuntimeError(f"the deadman program {deadman.PROGRAM} is not running on the brick: "
                               "start it in Programs (upload apps/nxt-web/build/robotd.rxe first if it is not "
                               "listed), or choose direct drive in Setup")
        self.last_drive = time.monotonic()
        self.call(lambda r: r.drive(left, right))
        if left or right:
            self.note_stops(self.robot.deadman_state if self.robot is not None else None, "drive")
        # The page resends a held drive every 200 ms; log only changes, not every keepalive.
        if (left, right) != self._last_drive_logged:
            self._last_drive_logged = (left, right)
            self.event("drive", left=left, right=right)

    def stop(self, client: str) -> None:
        """STOP from anyone (the page over HTTP, a client of the gate socket): it ends the lease, then stops the tracks, held or not.
        The lease is ended even when the brick does not answer, which raises."""
        self.lock.stop_from(client)
        self.stops.update(deadman_stop=False, obstacle_stop=False)
        self.call(lambda r: r.stop())
        self._last_drive_logged = (0, 0)

    def save_config(self, data: dict) -> Config:
        new = Config.from_dict({**self.config.to_dict(), **data})
        self.recorder.stop()
        config_mod.save(new, self.config_path)
        self.config = new
        if self.robot is not None:
            self.call(lambda r: r.configure(new))
            self.ensure_deadman()
        return new

    def watchdog(self) -> None:
        while True:
            time.sleep(0.1)
            self.lock.tick()
            robot = self.robot
            if robot is None or (robot.left == 0 and robot.right == 0):
                continue
            if time.monotonic() - self.last_drive > WATCHDOG_SECONDS:
                try:
                    self.note_stops(self.call(lambda r: r.deadman_query()) if robot.deadman else None, "watchdog")
                    self.call(lambda r: r.stop())
                    self._last_drive_logged = (0, 0)
                    self.event("watchdog stop", detail=f"no drive command for {WATCHDOG_SECONDS} s")
                except Exception as exc:
                    self.event("watchdog stop", ok=False, error=f"{type(exc).__name__}: {exc}")


def _is_link_error(exc: Exception) -> bool:
    import usb.core

    return isinstance(exc, (usb.core.USBError, OSError)) and not isinstance(exc, FileNotFoundError)


def make_handler(controller: Controller):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            quiet = ("/api/drive", "/api/status", "/api/live")
            if not self.path.startswith(quiet):
                super().log_message(fmt, *args)

        def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, data) -> None:
            self._send(code, json.dumps(data).encode(), "application/json")

        def _attachment(self, name: str, data: bytes, ctype: str) -> None:
            self._send(200, data, ctype, {"Content-Disposition": f'attachment; filename="{name}"'})

        def _route(self):
            url = urllib.parse.urlsplit(self.path)
            return url.path, {k: v[-1] for k, v in urllib.parse.parse_qs(url.query).items()}

        def _body(self) -> bytes:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_UPLOAD_BYTES:
                raise ValueError(f"body too large ({length} bytes, limit {MAX_UPLOAD_BYTES})")
            return self.rfile.read(length)

        def _handle(self, fn) -> None:
            try:
                fn()
            except FileNotFoundError as exc:
                self._json(404, {"ok": False, "error": f"not found: {exc}"})
            except Exception as exc:
                self._json(409, {"ok": False, "error": f"{type(exc).__name__}: {exc}"})

        def do_GET(self):
            path, q = self._route()
            c = controller
            if path == "/":
                self._send(200, INDEX_HTML, "text/html; charset=utf-8")
            elif path == "/api/status":
                self._handle(lambda: self._json(200, c.status()))
            elif path in ("/api/live", "/api/events"):
                since = q.get("since", "0")
                if not since.isdigit():
                    self._json(400, {"ok": False, "error": f"since must be a whole number, not {since!r}"})
                elif path == "/api/live":
                    self._json(200, {"samples": c.recorder.since(int(since))})
                else:
                    self._json(200, {"events": [e for e in list(c.events) if e["seq"] > int(since)]})
            elif path == "/api/lock":
                self._json(200, c.lock.who())
            elif path == "/api/config":
                self._json(200, {"config": c.config.to_dict(), "sensor_types": SENSOR_TYPES})
            elif path == "/api/runs":
                self._json(200, {"runs": c.recorder.list_runs()})
            elif path == "/api/runs/download":
                ctype = "application/octet-stream" if q.get("name", "").endswith(".mcap") else "text/csv"
                self._handle(lambda: self._attachment(q["name"], c.recorder.run_path(q["name"]).read_bytes(), ctype))
            elif path == "/api/files":
                self._handle(lambda: self._json(200, {"files": c.call(lambda r: r.list_files())}))
            elif path == "/api/files/download":
                self._handle(lambda: self._attachment(q["name"], c.call(lambda r: r.download(q["name"])), "application/octet-stream"))
            elif path == "/api/diagnostics":
                self._handle(lambda: self._json(200, c.diagnostics()))
            elif path == "/api/events/download":
                c.flush_events(2.0)
                data = c.events_path.read_bytes() if c.events_path.exists() else b""
                self._attachment("events.jsonl", data, "application/x-ndjson")
            elif path == "/api/files/view":
                def view():
                    data = c.call(lambda r: r.download(q["name"]))
                    self._json(200, {"name": q["name"], "text": data.decode("ascii", errors="replace")})
                self._handle(view)
            else:
                self._json(404, {"error": "not found"})

        def do_POST(self):
            path, q = self._route()
            c = controller

            # Every command except drive goes into the command log (drive logs its own changes).
            kind = path.removeprefix("/api/").replace("/", " ")
            detail = {}

            def act():
                body = self._body()
                data = json.loads(body or b"{}") if path != "/api/files/upload" else None
                result = {"ok": True}
                if path == "/api/files/upload":
                    detail.update(name=q.get("name"), bytes=len(body))
                elif data:
                    detail.update({k: v for k, v in data.items() if k not in ("sensors", "session")})
                if path in LOCKED_PATHS:
                    c.lock.check(q.get("session") if data is None else data.get("session"), path)
                if path == "/api/lock":
                    result.update(lock_action(c.lock, data))
                elif path == "/api/connect":
                    c.connect(data.get("link"))
                    result["connected"] = c.robot is not None
                    if c.robot is None:
                        raise RuntimeError(c.error or "not connected")
                elif path == "/api/linktest":
                    result["linktest"] = c.link_test()
                    detail.update(result["linktest"])
                elif path == "/api/drive":
                    c.drive(int(data.get("left", 0)), int(data.get("right", 0)))
                elif path == "/api/stop":
                    c.stop(data.get("client") or "unnamed client")
                elif path == "/api/fire":
                    if not c.config.shooter_enabled:
                        raise RuntimeError("the shooter is switched off (Setup → Shooter enabled); its balls are small enough for a dog to swallow")
                    # robotd-lite drives only the tracks, so the shooter may fire under it.
                    if c.recorder.program and c.recorder.program != deadman.PROGRAM:
                        raise RuntimeError("a program is running on the brick; stop it first")
                    c.call(lambda r: r.fire())
                elif path == "/api/record/start":
                    result["already"] = c.recorder.recording is not None       # whoever started it stops it: Mission Control only ends its own
                    result["recording"] = c.recorder.start()["name"]
                elif path == "/api/record/stop":
                    done = c.recorder.stop()
                    result["recording"] = done and done["name"]
                elif path == "/api/config":
                    result["config"] = c.save_config(data).to_dict()
                elif path == "/api/files/upload":
                    c.call(lambda r: r.upload(q["name"], body))
                elif path == "/api/files/delete":
                    c.call(lambda r: r.delete(data["name"]))
                elif path == "/api/program/start":
                    c.call(lambda r: r.stop())
                    if c.recorder.program:
                        c.call(lambda r: r.stop_program())
                    c.call(lambda r: r.start_program(data["name"]))
                    c.recorder.program = data["name"]
                    c.sync_deadman()
                elif path == "/api/program/stop":
                    c.call(lambda r: r.stop_program())
                    c.recorder.program = None
                    c.sync_deadman()
                    c.call(lambda r: r.stop())
                    c.ensure_deadman()
                else:
                    self._json(404, {"error": "not found"})
                    return
                if path not in ("/api/drive", "/api/connect"):
                    c.event(kind, **detail)
                self._json(200, result)

            try:
                act()
            except FileNotFoundError as exc:
                if path not in ("/api/drive", "/api/connect"):
                    c.event(kind, ok=False, error=f"not found: {exc}", **detail)
                self._json(404, {"ok": False, "error": f"not found: {exc}"})
            except GateError as exc:
                if path not in ("/api/drive", "/api/connect"):
                    c.event(kind, ok=False, error=str(exc), lock=exc.code, **detail)
                self._json(409, {"ok": False, "error": str(exc), "lock": exc.code, **exc.data})
            except Exception as exc:
                if path not in ("/api/drive", "/api/connect"):
                    c.event(kind, ok=False, error=f"{type(exc).__name__}: {exc}", **detail)
                self._json(409, {"ok": False, "error": f"{type(exc).__name__}: {exc}"})

    return Handler


def lock_action(lock: Lease, data: dict) -> dict:
    """POST /api/lock {action: acquire | release | takeover | keepalive, client, session}."""
    action = data.get("action")
    client = data.get("client")
    if action in ("acquire", "takeover") and not (isinstance(client, str) and client):
        raise ValueError("client (the name of the program asking) is needed")
    if action == "acquire":
        return lock.acquire(client)
    if action == "takeover":
        return lock.takeover(client)
    if action == "release":
        lock.release(data.get("session"))
        return {}
    if action == "keepalive":
        return lock.keepalive(data.get("session"))
    raise ValueError("action must be acquire, release, takeover or keepalive")


def _raise_keyboard_interrupt(signum, frame):
    raise KeyboardInterrupt


def truth_server(host: str, port: int, get_robot) -> ThreadingHTTPServer:
    """The simulator's truth on a port of its own (ADR-0040 decision 10, amendment 2): GET /api/sim/truth and /api/sim/geometry, both read-only,
    and nothing else, so a navigator that holds the gate or the page cannot read it and the referee counts the connections to it (ADR-0022).
    The shapes are the EV3 gate's (apps/ev3-gate/ev3_sim.py). `get_robot` is called per request: the server is bound before the brick.
    With $OUTPOST_TRUTH_TOKEN set (the host service sets it, per `up`; never an argument), a request without `Authorization: Bearer <token>` is 401: the token
    is the referee's, and a navigator that finds the port still cannot read it (ADR-0022)."""
    token = os.environ.get(TRUTH_TOKEN_ENV)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if token and not hmac.compare_digest((self.headers.get("Authorization") or "").removeprefix("Bearer ").encode(), token.encode()):
                body = json.dumps({"error": "unauthorized"}).encode()
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            robot = get_robot()
            reads = {"/api/sim/truth": robot.sim_truth, "/api/sim/geometry": robot.sim_geometry} if robot is not None else {}
            read = reads.get(self.path.split("?", 1)[0])
            body = json.dumps(read() if read else {"error": "not found"}).encode()
            self.send_response(200 if read else 404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """The NXT's own flags, after outpost_gate.args.add_common (`--robot`, `--env`, `--bind`, `--fake`)."""
    parser.add_argument("--page", metavar="HOST:PORT", help="serve the NXT's page and API here (0.0.0.0 to reach it from a phone on the LAN); without it there is "
                        "the gate socket and nothing else")
    parser.add_argument("--truth-port", dest="truth_listen", type=int, help="with --env mujoco: serve the simulator's truth (GET /api/sim/truth, /api/sim/geometry, "
                        "read-only, nothing else) on this port of its own, on the --bind host (0: any free port, printed at start); without it there is no truth")
    parser.add_argument("--clock", type=Path, metavar="SOCK", help="with --env mujoco: a stepped run (RFC-0062): the simulated world's clock is everyone's, served on this Unix "
                        "socket for the connector, the navigator and the referee; it stands still between goals")
    parser.add_argument("--world", type=Path, help="the scene for --env mujoco, e.g. scenes/apartment/scene.json")
    parser.add_argument("--start", type=float, nargs=3, metavar=("X", "Y", "YAW_DEG"), default=(0.0, 0.0, 0.0),
                        help="the simulated robot's start pose: metres, metres, degrees counter-clockwise (default 0 0 0)")
    parser.add_argument("--profile", type=Path, help="the robot's profile file (default: the robot's own on this machine, the installation's or its registration's): its "
                        "localisation.odometry is the wheel geometry of a recording's pose, and with --env mujoco its sensors, footprint and locomotion are the world's")
    parser.add_argument("--config", type=Path, default=config_mod.CONFIG_PATH, help="port setup file")
    parser.add_argument("--data", type=Path, help="the lab data folder the recordings are written to as Observatory runs (default: $OBSERVATORY_DATA, else observatory/ in this program's data folder)")
    parser.add_argument("--takeover-names", type=Path, help="file of client names (one per line) that may take the control lock from its holder; empty: nobody")
    parser.add_argument("--link", choices=sorted(LINK_BACKENDS), default="auto",
                        help="auto tries USB, then Bluetooth (/dev/rfcomm*)")


def registry_variant(robot: str) -> str:
    """The profile variant this machine runs the robot in: the installation's `robots.<name>.variant`, else real (a gate that is no simulator and no test double)."""
    from runfile import registry

    return registry.variant(robot, "real")


def profile_odometry(args, parser: argparse.ArgumentParser, variant: str) -> tuple:
    """((sprocket_diameter_m, track_width_m) of the robot's profile in `variant`, a line for the log), from --profile or the robot's own on this machine. The
    pair is None, with the line saying why, when this machine registers no such robot or the profile names no geometry: a recording then has no pose. A
    --profile that cannot be read stops the start."""
    from runfile import registry

    try:
        path = args.profile or registry.profile_file(args.robot)
        found = nxt_run.profile_odometry(path, variant)
    except (OSError, ValueError, LookupError) as exc:
        if args.profile:
            parser.error(f"--profile {args.profile}: {exc}")
        return None, f"wheel geometry: none ({exc}); a recording has no pose"
    if found is None:
        return None, f"wheel geometry: {path} names none in its {variant} variant; a recording has no pose"
    return found, f"wheel geometry: {path} ({variant}): {found[0]} m sprocket, {found[1]} m track"


def world_profile(args, parser: argparse.ArgumentParser) -> Path:
    """The profile file the simulated world's numbers come from: --profile, else the robot's own on this machine (the installation's or its registration's)."""
    from runfile import registry

    try:
        return args.profile or registry.profile_file(args.robot)
    except (OSError, ValueError, LookupError) as exc:
        parser.error(f"the simulated world's numbers are the robot's profile's, and this machine has none for {args.robot!r}: {exc}")


def world_params(args, parser: argparse.ArgumentParser) -> WorldParams:
    """The simulated world's numbers: the robot's profile in the simulator's variant (RFC-0044 step 4d). A profile that cannot be read, or does not give the
    world what it needs, stops the start."""
    from runfile.profile import load_profile

    path = world_profile(args, parser)
    try:
        return WorldParams.from_profile(load_profile(path, "sim"))
    except (OSError, ValueError) as exc:
        parser.error(f"the simulated world's numbers are the profile's ({path}): {exc}")


def serve(args, parser: argparse.ArgumentParser) -> None:
    """The NXT's gate program: `args` are outpost_gate.args.add_common's and add_arguments'."""
    sim = args.env == "mujoco"
    if sim and (args.fake or not args.world):
        parser.error("--env mujoco takes --world and is not combined with --fake")
    if args.clock and not sim:
        parser.error("--clock only goes with --env mujoco: a real robot's time is real")
    if args.world and not sim:
        parser.error("--world only goes with --env mujoco")
    if args.truth_listen is not None and not sim:
        parser.error("--truth-port only goes with --env mujoco: a fake or a real brick has no truth")
    # bound first: a port in use stops the start before the brick is touched
    try:
        gate_host, gate_port = parse_bind(args.bind)
        page = parse_bind(args.page, "--page") if args.page else None
    except ValueError as exc:
        parser.error(str(exc))
    if page is not None and page[1] == gate_port != 0:
        parser.error("--page and --bind are the same port: give the gate socket a port of its own")
    try:
        gate = Server(gate_host, gate_port)
    except (OSError, ValueError) as exc:
        parser.error(f"the gate socket cannot listen on {gate_host}:{gate_port}: {exc} (--bind)")
    truth = None
    if args.truth_listen is not None:
        try:
            truth = truth_server(gate_host, args.truth_listen, lambda: controller.robot)
        except OSError as exc:
            parser.error(f"the truth port cannot listen on {gate_host}:{args.truth_listen}: {exc} (--truth-port)")
    world = None
    if args.clock:
        clock.use(steppedclock.SteppedClock(idle_after_s=CLOCK_UP_S))
        for name in (steppedclock.CONNECTOR, "gate-watchdog", "gate-recorder"):       # before the clock can be reached: time starts when all three are there, or one would join at a moment
            clock.current().expect(name)                                             # the machine chose
        steppedclock.serve(args.clock, clock.current())
    if sim:
        params = world_params(args, parser)
        x, y, yaw_deg = args.start
        start = (x, y, math.radians(yaw_deg))
        try:
            from outpost_mujoco.mj_world import MjWorld
        except ImportError as exc:
            parser.error(f"--env mujoco needs MuJoCo ({exc}): run `uv sync --extra mujoco` in robots/nxt-shooterbot (make sync-gate does)")
        try:
            world = MjWorld.from_scene(args.world, params, start)
        except FileNotFoundError as exc:
            parser.error(str(exc))

    variant = "sim" if sim or args.fake else registry_variant(args.robot)
    odometry, odometry_line = profile_odometry(args, parser, variant)
    controller = Controller(config_mod.load(args.config), fake=args.fake or sim, world=world, config_path=args.config, link=args.link, miniview_data=args.data,
                            takeover_names=load_names(args.takeover_names), odometry=odometry, odometry_source=f"profile {variant}")
    controller.connect()
    gate.attach(Gate(controller))
    gate.serve_in_background()
    if truth is not None:
        threading.Thread(target=truth.serve_forever, name="truth", daemon=True).start()
        print(f"sim truth: {gate_host}:{truth.server_address[1]}  read-only, no lease", flush=True)
    lag.watch("outpost-gate")        # a stall of this process is said, with its time: the logs of one run are compared by it (the load stalls)
    clock.thread("gate-watchdog", controller.watchdog, expected=True).start()
    clock.thread("gate-recorder", controller.recorder.run_forever, expected=True).start()

    # The NXT's stock firmware has no deadman: a motor keeps its last command after this process
    # dies. SIGTERM (kill, systemd, a test harness) must take the same stop-the-motors path as Ctrl-C.
    signal.signal(signal.SIGTERM, _raise_keyboard_interrupt)

    server = ThreadingHTTPServer(page, make_handler(controller)) if page is not None else None
    robot = controller.robot
    via = f"{robot.link} ({robot.link_detail})" if robot else f"not connected: {controller.error}"
    what = 'SIM robot' if sim else 'FAKE robot' if args.fake else 'NXT'
    print(f"{what}: " + (f"http://{page[0]}:{server.server_address[1]}  via {via}" if server is not None else f"no page  via {via}"), flush=True)
    print(f"gate socket: {gate_host}:{gate.server_address[1]}  JSON-RPC 2.0, gate protocol {PROTOCOL}", flush=True)
    print(odometry_line, flush=True)
    try:
        if server is not None:
            server.serve_forever()
        else:
            threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        gate.shutdown()
        gate.server_close()
        if truth is not None:
            truth.shutdown()
            truth.server_close()
        controller.recorder.stop()
        controller.flush_events(10.0)
        if controller.robot is not None:
            controller.robot.close()
        print("stopped: motors idled", flush=True)
