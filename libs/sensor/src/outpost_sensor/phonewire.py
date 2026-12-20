"""The phone wire, version 1 (apps/phone/WIRE.md, RFC-0046 amendment of 2026-12-20): one binary
message is a 4-byte big-endian header length, a UTF-8 JSON header and a payload. Standard library
only. Every refusal is a ValueError that names the field."""

import json
import math
import struct

WIRE = 1
TYPES = ("hello", "color", "depth", "depth_confidence", "imu", "pose", "status")
STARTABLE = TYPES[1:]
SAMPLES = TYPES[1:-1]  # the types that are a sensor's stream: `status` is the phone's state, not one
TRACKING = ("normal", "limited", "not_available")
THERMAL = ("nominal", "fair", "serious", "critical")  # ProcessInfo.ThermalState's four names
PLATFORMS = ("ios", "android")
_NO_PAYLOAD = ("hello", "imu", "pose", "status")


def _int(h: dict, key: str, minimum: int = 0) -> int:
    v = h.get(key)
    if isinstance(v, bool) or not isinstance(v, int) or v < minimum:
        raise ValueError(f"{key}: expected an integer >= {minimum}, got {v!r}")
    return v


def _num(v, key: str) -> float:
    # bool is an int in Python; JSON true is not a number here.
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"{key}: expected a finite number, got {v!r}")
    return v


def _nums(h: dict, key: str, n: int, nullable: bool = False) -> None:
    v = h.get(key)
    if v is None and nullable:
        return
    if not isinstance(v, list) or len(v) != n:
        raise ValueError(f"{key}: expected {n} numbers{' or null' if nullable else ''}, got {v!r}")
    for x in v:
        _num(x, key)


def _str(h: dict, key: str) -> None:
    if not isinstance(h.get(key), str):
        raise ValueError(f"{key}: expected a string, got {h.get(key)!r}")


def _non_negative(v, key: str) -> None:
    if _num(v, key) < 0:
        raise ValueError(f"{key}: expected a number >= 0, got {v!r}")


def _size_and_intrinsics(h: dict) -> tuple[int, int]:
    w, hh = _int(h, "width", 1), _int(h, "height", 1)
    for k in ("fx", "fy", "cx", "cy"):
        _num(h.get(k), k)
    return w, hh


def validate(header: dict, payload: bytes = b"") -> None:
    """Raise ValueError naming the field if the header (and the payload's size) breaks the wire."""
    if not isinstance(header, dict):
        raise ValueError(f"header: expected an object, got {type(header).__name__}")
    t = header.get("type")
    if t not in TYPES:
        raise ValueError(f"type: expected one of {list(TYPES)}, got {t!r}")
    _int(header, "seq")
    _int(header, "t_ns")
    if t in _NO_PAYLOAD and payload:
        raise ValueError(f"payload: {t} has none, got {len(payload)} bytes")

    if t == "hello":
        if header.get("wire") != WIRE or isinstance(header.get("wire"), bool):
            raise ValueError(f"wire: expected {WIRE}, got {header.get('wire')!r}")
        if header.get("platform") not in PLATFORMS:
            raise ValueError(f"platform: expected one of {list(PLATFORMS)}, got {header.get('platform')!r}")
        for k in ("model", "os", "app"):
            _str(header, k)
        streams = header.get("streams")
        if not isinstance(streams, dict):
            raise ValueError(f"streams: expected an object, got {streams!r}")
        for name, info in streams.items():
            if name not in STARTABLE:
                raise ValueError(f"streams: unknown type {name!r}")
            if not isinstance(info, dict):
                raise ValueError(f"streams.{name}: expected an object, got {info!r}")
            _num(info.get("hz"), f"streams.{name}.hz")
            if name in ("color", "depth", "depth_confidence"):
                _int(info, "width", 1)
                _int(info, "height", 1)
    elif t == "color":
        _size_and_intrinsics(header)
        if not payload.startswith(b"\xff\xd8"):
            raise ValueError("payload: expected a JPEG (no SOI marker)")
    elif t == "depth":
        w, h = _size_and_intrinsics(header)
        if len(payload) != w * h * 2:
            raise ValueError(f"payload: depth {w}x{h} needs {w * h * 2} bytes, got {len(payload)}")
    elif t == "depth_confidence":
        w, h = _int(header, "width", 1), _int(header, "height", 1)
        if len(payload) != w * h:
            raise ValueError(f"payload: depth_confidence {w}x{h} needs {w * h} bytes, got {len(payload)}")
        if payload and max(payload) > 2:
            raise ValueError(f"payload: depth_confidence values are 0 to 2, got {max(payload)}")
    elif t == "imu":
        _nums(header, "accel_mps2", 3)
        _nums(header, "gyro_rps", 3)
        _nums(header, "mag_ut", 3, nullable=True)
        _nums(header, "attitude_q", 4, nullable=True)
    elif t == "pose":
        _nums(header, "transform", 16)
        if header.get("tracking") not in TRACKING:
            raise ValueError(f"tracking: expected one of {list(TRACKING)}, got {header.get('tracking')!r}")
        if header.get("reason") is not None and not isinstance(header["reason"], str):
            raise ValueError(f"reason: expected a string or null, got {header['reason']!r}")
    elif t == "status":
        if header.get("thermal") not in THERMAL:
            raise ValueError(f"thermal: expected one of {list(THERMAL)}, got {header.get('thermal')!r}")
        battery = header.get("battery")
        if battery is not None and not 0 <= _num(battery, "battery") <= 1:
            raise ValueError(f"battery: expected a number from 0 to 1 or null, got {battery!r}")
        if header.get("charging") is not None and not isinstance(header["charging"], bool):
            raise ValueError(f"charging: expected true, false or null, got {header['charging']!r}")
        _non_negative(header.get("cpu_pct"), "cpu_pct")
        streams = header.get("streams")
        if not isinstance(streams, dict):
            raise ValueError(f"streams: expected an object, got {streams!r}")
        for name, info in streams.items():
            if name not in SAMPLES:
                raise ValueError(f"streams: unknown stream {name!r}")
            if not isinstance(info, dict):
                raise ValueError(f"streams.{name}: expected an object, got {info!r}")
            _non_negative(info.get("rate_hz"), f"streams.{name}.rate_hz")
            _int(info, "drops")
        if header.get("tracking") not in TRACKING:
            raise ValueError(f"tracking: expected one of {list(TRACKING)}, got {header.get('tracking')!r}")
        if header.get("reason") is not None and not isinstance(header["reason"], str):
            raise ValueError(f"reason: expected a string or null, got {header['reason']!r}")


def pack(header: dict, payload: bytes = b"") -> bytes:
    validate(header, payload)
    body = json.dumps(header, separators=(",", ":"), allow_nan=False).encode()
    return struct.pack(">I", len(body)) + body + payload


def unpack(message: bytes) -> tuple[dict, bytes]:
    if len(message) < 4:
        raise ValueError(f"message: {len(message)} bytes, shorter than the 4-byte header length")
    (n,) = struct.unpack(">I", message[:4])
    if 4 + n > len(message):
        raise ValueError(f"header length: {n} bytes announced, {len(message) - 4} present")
    try:
        header = json.loads(message[4 : 4 + n].decode("utf-8"), parse_constant=_reject_constant)
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"header: not UTF-8 JSON ({e})") from None
    payload = message[4 + n :]
    validate(header, payload)
    return header, payload


def _reject_constant(name: str):
    raise ValueError(f"header: {name} is not allowed")


def control(message: str) -> tuple[str, list[str]]:
    """Parse a reader-to-phone text message into ("start" | "stop", types)."""
    try:
        obj = json.loads(message)
    except json.JSONDecodeError as e:
        raise ValueError(f"control: not JSON ({e})") from None
    if not isinstance(obj, dict) or len(obj) != 1 or next(iter(obj)) not in ("start", "stop"):
        raise ValueError(f"control: expected one of start or stop, got {message!r}")
    (verb, types), = obj.items()
    if not isinstance(types, list) or not all(isinstance(x, str) for x in types):
        raise ValueError(f"{verb}: expected a list of type names, got {types!r}")
    for x in types:
        if x not in STARTABLE:
            raise ValueError(f"{verb}: unknown type {x!r}")
    return verb, types
