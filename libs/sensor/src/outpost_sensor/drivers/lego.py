"""The `lego` driver (ADR-0042's amendment of 2026-12-23): the sensors of a LEGO robot, read through the robot's own gate. There is one device, the gate, reached at
`--serial HOST:PORT` (or a Unix socket's path, as `--gate` takes); it has one stream for each sensor the gate's `robot.state` lists under `sensors`, which is the NXT gate's shape
(`{port: {kind, value, label?}}`) and the EV3 gate's since the same amendment. The driver asks the gate for `hello`, `gate.who` and `robot.state`, all of which pass without a lease
(robotgate: READS), and for nothing else: no move, no lease, no simulator method. It reads what the robot's gate gives and never the simulator's truth (ADR-0022).

The gate stamps nothing, so a sample's `device_ns` is this driver's receipt of the gate's answer, and a stream's rate is the rate the driver polls at: the reader's measured rate for
it is the rate as delivered through the gate, not the sensor's own (RFC-0042: a LEGO sensor's own rate is not measurable on this path). The streams are fixed at `open`: a sensor
plugged in later is seen after the reader is started again.

A LEGO sensor has no serial. The device's serial is the gate's address, so the reader finds it the way it finds a phone, and the sensor's unit is the one the operator names by `where
{robot, port}` and confirms by the label on it (RFC-0042, "Unit confirmation"). Nothing here has run against a real brick."""

import json
import os
import socket
import time
from collections import deque

from robotgate import ProtocolError, check_protocol

from outpost_sensor.device import READING_ENCODING, Device, DeviceError, Driver, Identity, Link, ReadingSample, StreamMode, canonical_hash
from outpost_sensor.lease import PROBE_CLIENT, parse_address

POLL_HZ = 20.0       # libs/legoconnect's POLL_HZ: the rate the connector asks the gate at, the same path (RFC-0042's note on a LEGO sensor's rate)
TIMEOUT_S = 3.0      # one call's whole time: the connect, the write and every read of the reply together
TOKEN_ENV = "OUTPOST_HOST_TOKEN"      # the host service's name for its token, in the environment the reader is started with; a gate bound beyond loopback asks for it in `hello` (ADR-0040 decision 11), as libs/legoconnect's GateLink sends it
ULTRASONIC_NOTHING_CM = 255      # what the NXT gate says for no echo; the EV3 gate says null

# the gate's word for a sensor -> (the reader's kind, the stream's name before the port, our word for it)
SENSORS = {
    "ultrasonic": ("range", "range", "ultrasonic"),
    "infrared": ("range", "proximity", "infrared"),
    "color": ("colour", "colour", "colour"),
    "colour": ("colour", "colour", "colour"),
    "touch": ("touch", "touch", "touch"),
}


class LegoDriver(Driver):
    kinds = ("range", "colour", "touch")
    sdk = None
    address_help = "a LEGO robot's sensors are read through its gate, at the address you give: --serial HOST:PORT (the driver does not look for gates)"

    def detect(self) -> list:
        return []

    def device_at(self, serial: str) -> "LegoDevice":
        try:
            parse_address(serial)
        except ValueError as exc:
            raise ValueError(f"{serial!r} is not a gate's address (HOST:PORT or a Unix socket's path): {exc}") from None
        return LegoDevice(serial)


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


class LegoDevice(Device):
    autostart = True       # reading the gate needs no lease and changes nothing; the lease rule would refuse a start with `lease_not_held` where nobody holds the robot
    found_by = "named by the gate's address it was started with (--serial); the driver does not look for gates, so this is the operator's word, not a discovery"

    def __init__(self, address: str, poll_hz: float = POLL_HZ, timeout: float = TIMEOUT_S):
        self.serial = address
        self.timeout = timeout
        self.kind, self.target = parse_address(address)
        self.poll_hz = poll_hz
        self._sock = None
        self._buffer = b""
        self._id = 0
        self._hello: dict | None = None
        self._ports: dict[str, dict] = {}          # stream name -> {port, gate_kind, kind, mode}
        self._left_out: dict[str, str] = {}
        self._modes: dict[str, StreamMode] = {}
        self._active: list[str] = []
        self._pending: deque = deque()
        self._sequence: dict[str, int] = {}
        self._pressed: dict[str, bool | None] = {}
        self._edges: dict[str, int] = {}
        self._next = 0.0

    # ---- the gate
    def _connect(self):
        if self.kind == "unix":
            sock = socket.socket(socket.AF_UNIX)
            sock.settimeout(self.timeout)
            sock.connect(self.target)
        else:
            sock = socket.create_connection(self.target, timeout=self.timeout)
        sock.settimeout(self.timeout)
        return sock

    def _call(self, method: str, params: dict | None = None):
        if self._sock is None:
            raise DeviceError("device not open")
        self._id += 1
        end = time.monotonic() + self.timeout        # one deadline for the write and every read, so a gate that answers a byte at a time cannot hold the call open

        def left() -> float:
            remaining = end - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"no answer within {self.timeout:g} s")
            return remaining

        try:
            self._sock.settimeout(left())
            self._sock.sendall((json.dumps({"jsonrpc": "2.0", "id": self._id, "method": method, "params": params or {}}) + "\n").encode())
            while True:
                while b"\n" not in self._buffer:
                    self._sock.settimeout(left())
                    chunk = self._sock.recv(4096)
                    if not chunk:
                        raise ConnectionError("the gate closed the connection")
                    self._buffer += chunk
                line, _, self._buffer = self._buffer.partition(b"\n")
                reply = json.loads(line)
                if isinstance(reply, dict) and reply.get("id") == self._id:
                    break
        except (OSError, ValueError) as exc:
            raise DeviceError(f"the gate at {self.serial} did not answer {method}: {type(exc).__name__}: {exc}") from None
        if "error" in reply:
            raise DeviceError(f"the gate at {self.serial} refused {method}: {reply['error']}")
        return reply.get("result")

    def open(self) -> None:
        try:
            self._sock = self._connect()
        except OSError as exc:
            raise DeviceError(f"cannot connect to the gate at {self.serial}: {type(exc).__name__}: {exc}") from None
        self._buffer = b""
        try:
            token = os.environ.get(TOKEN_ENV)
            self._hello = self._call("hello", {"client": PROBE_CLIENT, **({"token": token} if token else {})}) or {}
            try:
                check_protocol(self._hello, f"the gate at {self.serial}")
            except ProtocolError as exc:
                raise DeviceError(str(exc)) from None
            state = self._call("robot.state") or {}
            self._classify(state.get("sensors") or {})
            if not self._modes:
                raise DeviceError(f"the gate at {self.serial} lists no sensor this driver reads ({sorted(set(self._left_out.values())) or 'its robot.state has no `sensors`'})")
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        try:
            if self._sock is not None:
                self._sock.close()
        except OSError:
            pass
        self._sock = None
        self._active, self._pending = [], deque()

    def _classify(self, sensors: dict) -> None:
        self._ports, self._left_out, modes = {}, {}, []
        for port, reading in sorted(sensors.items()):
            word = reading.get("kind") if isinstance(reading, dict) else None
            if word not in SENSORS:
                self._left_out[str(port)] = str(word)
                continue
            kind, prefix, ours = SENSORS[word]
            name = f"{prefix}{port}"
            self._ports[name] = {"port": str(port), "gate_kind": word, "kind": kind, "ours": ours}
            modes.append(StreamMode(name, kind, 0, 0, max(1, round(self.poll_hz)), READING_ENCODING))
        self._modes = {m.name: m for m in modes}

    def _need(self) -> dict:
        if self._hello is None or self._sock is None:
            raise DeviceError("device not open")
        return self._hello

    # ---- what it is
    def identity(self) -> Identity:
        h = self._need()
        return Identity("LEGO", f"sensors on {h.get('name') or 'a robot'}'s gate", self.serial, str(h.get("version") or "unknown"), "", f"gate protocol {h.get('protocol', 0)}")

    def link(self) -> Link:
        self._need()
        return Link(None, None, None, "gate", self.serial)

    def calibration(self) -> tuple[dict, str]:
        self._need()
        return {}, canonical_hash({})      # a LEGO sensor has no factory calibration to read

    def telemetry(self) -> dict | None:
        if self._hello is None:
            return None
        return {"gate": self._hello.get("name"), "ports": {p["port"]: {"kind": p["ours"], "stream": n} for n, p in self._ports.items()}, "left_out": dict(self._left_out)}

    def capabilities(self) -> dict:
        self._need()
        return {"identity.maker": "LEGO", "identity.model": self.identity().model, "link.kind": "gate"}

    def settings(self) -> list:
        return []      # nothing here is written to the robot: a setting is a write, and the Workshop's writes need the gate's lease

    def streams(self) -> list[StreamMode]:
        return list(self._modes.values())

    # ---- reading
    def start(self, names: list[str], modes: dict | None = None) -> None:
        self._need()
        for n in names:
            self.mode(n)
        self._active = list(dict.fromkeys(names))
        self._pending = deque()
        self._sequence = {n: 0 for n in self._active}
        self._pressed = {n: None for n in self._active}
        self._edges = {n: 0 for n in self._active}
        self._next = time.monotonic()

    def stop(self) -> None:
        self._active, self._pending = [], deque()

    def read(self, timeout: float):
        if self._pending:
            return self._pending.popleft()
        if not self._active:
            time.sleep(min(timeout, 0.05))
            return None
        wait = self._next - time.monotonic()
        if wait > timeout:
            time.sleep(timeout)
            return None
        if wait > 0:
            time.sleep(wait)
        period = 1.0 / self.poll_hz
        self._next = max(self._next + period, time.monotonic())
        state = self._call("robot.state") or {}
        ns = time.time_ns()
        sensors = state.get("sensors") or {}
        for n in self._active:
            info = self._ports[n]
            self._sequence[n] += 1
            mode, valid, values = self._reading(n, info, sensors.get(info["port"]))
            self._pending.append(ReadingSample(n, self._sequence[n], ns, mode, valid, values, info["kind"]))
        return self._pending.popleft()

    def _reading(self, stream: str, info: dict, r) -> tuple:
        """(mode, valid, values) of the gate's reading of one port: what it says, in its own words, with nothing converted."""
        r = r if isinstance(r, dict) else {}
        v = r.get("value")
        word = info["gate_kind"]
        if word == "ultrasonic":
            ok = _number(v) and v < ULTRASONIC_NOTHING_CM
            return "US-DIST-CM", ok, (("distance", float(v), "cm", None),) if ok else ()
        if word == "infrared":
            mode = r.get("mode") or "IR-PROX"
            ok = _number(v) and mode == "IR-PROX"       # the gate does not set an infrared sensor's mode beside an ultrasonic: in another mode the value is not a proximity
            return mode, ok, (("proximity", float(v), "level", None),) if ok else ()
        if word == "touch":
            if not _number(v):
                return "TOUCH", False, ()
            pressed = bool(v)
            if self._pressed[stream] is not None and pressed != self._pressed[stream]:
                self._edges[stream] += 1
            self._pressed[stream] = pressed
            return "TOUCH", True, (("pressed", 1.0 if pressed else 0.0, None, None), ("edges", float(self._edges[stream]), None, None))
        mode = r.get("mode") or ("COLOR" if "label" in r else "")
        if not _number(v):
            return mode, False, ()
        if mode in ("COL-COLOR", "COLOR"):
            return mode, True, (("colour_id", float(v), None, r.get("label")),)
        if mode == "COL-AMBIENT":
            return mode, True, (("ambient", float(v), "%", None),)
        if mode == "COL-REFLECT":
            return mode, True, (("reflected", float(v), "%", None),)
        return mode, False, ()      # a mode the gate did not set and this driver has no value for (COL-RAW-REFLECT, RGB-RAW...)
