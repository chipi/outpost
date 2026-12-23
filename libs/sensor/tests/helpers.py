"""Test clients: a JSON-RPC line client for the control seam, and a stdlib WebSocket client that
speaks enough of the Foxglove protocol to subscribe and read messages (the SDK ships a server only)."""

import base64
import json
import os
import socket
import struct
import time

from outpost_sensor.drivers.fake import FakeDevice
from outpost_sensor.control import ControlServer
from outpost_sensor.reader import Reader


def free_reader(reader_args: dict | None = None, **fake) -> tuple[Reader, ControlServer]:
    reader = Reader(FakeDevice(**fake), "cam", 0, **(reader_args or {}))
    return reader, ControlServer(reader, 0)


class Rpc:
    def __init__(self, port: int):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.file = self.sock.makefile("rwb")
        self._id = 0

    def raw(self, line: bytes) -> dict:
        self.file.write(line + b"\n")
        self.file.flush()
        return json.loads(self.file.readline())

    def call(self, method: str, **params) -> dict:
        self._id += 1
        msg = {"jsonrpc": "2.0", "id": self._id, "method": method}
        if params:
            msg["params"] = params
        reply = self.raw(json.dumps(msg).encode())
        assert reply["id"] == self._id, reply
        return reply

    def close(self) -> None:
        self.file.close()
        self.sock.close()


class FoxgloveClient:
    def __init__(self, port: int, *, host: str | None = None, path: str = "/", headers: dict | None = None):
        """`host` is the Host header (default the loopback address), `path` the request target (a query carries the remote entrance's token), `headers` more request headers (an Origin, X-Forwarded-For)."""
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        key = base64.b64encode(os.urandom(16)).decode()
        extra = "".join(f"{k}: {v}\r\n" for k, v in (headers or {}).items())
        self.sock.sendall(
            (
                f"GET {path} HTTP/1.1\r\nHost: {host or f'127.0.0.1:{port}'}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
                f"Sec-WebSocket-Protocol: foxglove.sdk.v1\r\n{extra}\r\n"
            ).encode()
        )
        head = b""
        while b"\r\n\r\n" not in head:
            head += self.sock.recv(1)
        self.status = int(head.split(b" ", 2)[1])
        assert self.status == 101 or headers is not None or path != "/" or host is not None, head  # a plain client is never refused; one that sets its own request may be
        self.channels: dict[int, dict] = {}
        self._subs: dict[int, str] = {}  # subscription id -> topic

    def _read(self, n: int) -> bytes:
        out = b""
        while len(out) < n:
            chunk = self.sock.recv(n - len(out))
            if not chunk:
                raise ConnectionError("closed")
            out += chunk
        return out

    def _message(self) -> tuple[int, bytes]:
        b0, b1 = self._read(2)
        size = b1 & 0x7F
        if size == 126:
            size = struct.unpack(">H", self._read(2))[0]
        elif size == 127:
            size = struct.unpack(">Q", self._read(8))[0]
        return b0 & 0x0F, self._read(size)

    def _send_text(self, obj: dict) -> None:
        data = json.dumps(obj).encode()
        mask = os.urandom(4)
        header = bytes([0x81])
        header += bytes([0x80 | len(data)]) if len(data) < 126 else bytes([0x80 | 126]) + struct.pack(">H", len(data))
        self.sock.sendall(header + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def next(self, timeout: float = 5.0):
        """("json", dict) or ("data", topic, timestamp, payload); advertises are folded into `channels`."""
        self.sock.settimeout(timeout)
        while True:
            opcode, payload = self._message()
            if opcode == 1:
                msg = json.loads(payload)
                if msg.get("op") == "advertise":
                    for c in msg["channels"]:
                        self.channels[c["id"]] = c
                else:
                    return "json", msg
            elif opcode == 2 and payload[0] == 1:
                sub, stamp = struct.unpack("<IQ", payload[1:13])
                return "data", self._subs[sub], stamp, payload[13:]
            elif opcode == 8:
                raise ConnectionError("closed by server")

    def subscribe(self, *topics: str) -> None:
        deadline = time.monotonic() + 5
        while {c["topic"] for c in self.channels.values()} < set(topics):
            assert time.monotonic() < deadline, f"channels advertised: {[c['topic'] for c in self.channels.values()]}"
            self._drain_one()
        ids = {c["topic"]: c["id"] for c in self.channels.values()}
        subs = []
        for topic in topics:
            sub = len(self._subs) + 1
            self._subs[sub] = topic
            subs.append({"id": sub, "channelId": ids[topic]})
        self._send_text({"op": "subscribe", "subscriptions": subs})

    def _drain_one(self) -> None:
        self.sock.settimeout(0.5)
        try:
            opcode, payload = self._message()
        except socket.timeout:
            return
        if opcode == 1:
            msg = json.loads(payload)
            if msg.get("op") == "advertise":
                for c in msg["channels"]:
                    self.channels[c["id"]] = c

    def close(self) -> None:
        try:
            self.sock.sendall(bytes([0x88, 0x80]) + os.urandom(4))  # a masked, empty close frame
        except OSError:
            pass
        self.sock.close()


def _varint(buf: bytes, i: int) -> tuple[int, int]:
    shift = value = 0
    while True:
        b = buf[i]
        i += 1
        value |= (b & 0x7F) << shift
        if not b & 0x80:
            return value, i
        shift += 7


def decode_raw_image(buf: bytes) -> dict:
    """foxglove.RawImage's protobuf, the fields the tests read: timestamp 1, width 2, height 3,
    encoding 4, step 5, data 6, frame_id 7."""
    out, i = {}, 0
    while i < len(buf):
        key, i = _varint(buf, i)
        field, wire = key >> 3, key & 7
        if wire == 0:
            out[field], i = _varint(buf, i)
        elif wire == 5:  # fixed32: the schema's uint32 fields
            out[field] = struct.unpack("<I", buf[i : i + 4])[0]
            i += 4
        elif wire == 2:
            n, i = _varint(buf, i)
            out[field] = buf[i : i + n]
            i += n
        else:
            raise ValueError(f"wire type {wire}")
    sec = nsec = 0
    ts = out.get(1, b"")
    j = 0
    while j < len(ts):
        key, j = _varint(ts, j)
        v, j = _varint(ts, j)  # the timestamp's fields are varints, the image's sizes fixed32
        if key >> 3 == 1:
            sec = v
        else:
            nsec = v
    return {
        "device_ns": sec * 10**9 + nsec,
        "frame_id": out[7].decode(),
        "width": out[2],
        "height": out[3],
        "encoding": out[4].decode(),
        "step": out[5],
        "data": out[6],
    }


def _fields(buf: bytes) -> list[tuple[int, int | bytes]]:
    """(field number, value) of each field of a protobuf message: a varint as an int, any other wire type as its bytes."""
    out, i = [], 0
    while i < len(buf):
        key, i = _varint(buf, i)
        field, wire = key >> 3, key & 7
        if wire == 0:
            value, i = _varint(buf, i)
        elif wire == 1:
            value, i = buf[i : i + 8], i + 8
        elif wire == 5:
            value, i = buf[i : i + 4], i + 4
        elif wire == 2:
            n, i = _varint(buf, i)
            value, i = buf[i : i + n], i + n
        else:
            raise ValueError(f"wire type {wire}")
        out.append((field, value))
    return out


def decode_image_annotations(buf: bytes) -> dict:
    """foxglove.ImageAnnotations' protobuf, the fields the tests read: points 2 (each: points 3, of Point2 x 1 and y 2, doubles) and texts 3 (each: position 2,
    text 3). -> {"boxes": [[(x, y), ...]], "texts": [str]}"""
    boxes, texts = [], []
    for field, value in _fields(buf):
        if field == 2:
            boxes.append([_point(p) for g, p in _fields(value) if g == 3])
        elif field == 3:
            texts.extend(t.decode() for g, t in _fields(value) if g == 3)
    return {"boxes": boxes, "texts": texts}


def _point(buf: bytes) -> tuple[float, float]:
    xy = {f: struct.unpack("<d", v)[0] for f, v in _fields(buf)}  # a coordinate of 0 is not on the wire
    return xy.get(1, 0.0), xy.get(2, 0.0)


def decode_compressed_image(buf: bytes) -> dict:
    """foxglove.CompressedImage's protobuf: timestamp 1, data 2, format 3, frame_id 4."""
    f = dict(_fields(buf))
    ts = dict(_fields(f.get(1, b"")))
    return {"device_ns": ts.get(1, 0) * 10**9 + ts.get(2, 0), "frame_id": f[4].decode(), "data": f[2], "format": f[3].decode()}


def decode_laser_scan(buf: bytes) -> dict:
    """foxglove.LaserScan's protobuf: timestamp 1, frame_id 2, pose 3, start_angle 4, end_angle 5 (doubles), ranges 6 and intensities 7 (packed doubles)."""
    f = dict(_fields(buf))
    ts = dict(_fields(f.get(1, b"")))
    dbl = lambda b: struct.unpack("<d", b)[0]
    packed = lambda b: list(struct.unpack(f"<{len(b) // 8}d", b))
    return {"device_ns": ts.get(1, 0) * 10**9 + ts.get(2, 0), "frame_id": f[2].decode(), "start_angle": dbl(f[4]), "end_angle": dbl(f[5]) if 5 in f else 0.0,
            "ranges": packed(f.get(6, b"")), "intensities": packed(f.get(7, b"")), "has_pose": 3 in f}


def decode_sensor_stats(buf: bytes) -> dict:
    """outpost.SensorStats' protobuf (src/outpost_sensor/SensorStats.proto), read with the wire reader above and not with the encoder's table, into the dict
    `Reader.stats_message()` makes: `streams` by name, an absent optional left out."""
    def dbl(b):
        return struct.unpack("<d", b)[0]

    stream_fields = {1: "name", 2: "frames", 3: "drops", 4: "rate_hz", 5: "fill", 6: "min_mm", 7: "min_x", 8: "min_y", 9: "exposure_us"}
    region_fields = {1: "id", 2: "stream", 3: "x0", 4: "y0", 5: "x1", 6: "y1", 7: "pixels", 8: "valid", 9: "fill", 10: "mean_mm", 11: "std_mm", 12: "min_mm", 13: "min_x", 14: "min_y"}
    out = {"sensor": "", "time_ns": 0, "streams": {}, "regions": []}
    for f, v in _fields(buf):
        if f == 1:
            out["sensor"] = v.decode()
        elif f == 2:
            out["time_ns"] = v
        elif f == 3:
            s = {stream_fields[g]: (w.decode() if g == 1 else dbl(w) if g in (4, 5, 6, 9) else w) for g, w in _fields(v)}
            out["streams"][s.pop("name")] = s
        elif f == 4:
            fault = dict(_fields(v))
            out["fault"] = {"reason": fault[1].decode(), "time_ns": fault.get(2, 0)}
        elif f == 5:
            out["regions"].append({region_fields[g]: (w.decode() if g == 2 else dbl(w) if g in (9, 10, 11, 12) else w) for g, w in _fields(v)})
    return out


def decode_camera_calibration(buf: bytes) -> dict:
    """foxglove.CameraCalibration's protobuf, read by field number: width 2, height 3 (fixed32), distortion_model 4, D 5, K 6, R 7, P 8 (packed
    doubles), frame_id 9."""
    f = dict(_fields(buf))
    packed = lambda n: list(struct.unpack(f"<{len(f[n]) // 8}d", f[n])) if n in f else []
    return {"frame_id": f[9].decode(), "width": struct.unpack("<I", f[2])[0], "height": struct.unpack("<I", f[3])[0],
            "distortion_model": f.get(4, b"").decode(), "D": packed(5), "K": packed(6), "R": packed(7), "P": packed(8)}


def decode_imu(buf: bytes) -> dict:
    """outpost.Imu's protobuf (src/outpost_sensor/Imu.proto), read with the wire reader above and not with the encoder's table: header 1 (stamp 1 of sec 1 and nsec 2,
    frame_id 2), orientation 2, its covariance 3 (packed doubles), angular_velocity 4 and its covariance 5, linear_acceleration 6 and its covariance 7,
    magnetic_field_ut 8. A vector or quaternion field left off the wire is 0 (proto3), and a magnetic field absent altogether is None."""
    def doubles(b):
        return {g: struct.unpack("<d", w)[0] for g, w in _fields(b)}

    def packed(b):
        return list(struct.unpack(f"<{len(b) // 8}d", b))

    f = dict(_fields(buf))
    header = dict(_fields(f[1]))
    stamp = dict(_fields(header[1]))
    vec = lambda b: tuple(doubles(b).get(i, 0.0) for i in (1, 2, 3))
    return {
        "device_ns": stamp.get(1, 0) * 10**9 + stamp.get(2, 0), "frame_id": header[2].decode(),
        "orientation": tuple(doubles(f[2]).get(i, 0.0) for i in (1, 2, 3, 4)), "orientation_covariance": packed(f[3]),
        "angular_velocity": vec(f[4]), "angular_velocity_covariance": packed(f[5]),
        "linear_acceleration": vec(f[6]), "linear_acceleration_covariance": packed(f[7]),
        "magnetic_field_ut": vec(f[8]) if 8 in f else None,
    }


def decode_pose_in_frame(buf: bytes) -> dict:
    """foxglove.PoseInFrame's protobuf: timestamp 1, frame_id 2, pose 3 (position 1 and orientation 2, a Vector3 and a Quaternion of doubles; a 0 is not on the wire)."""
    f = dict(_fields(buf))
    ts = dict(_fields(f.get(1, b"")))
    pose = dict(_fields(f[3]))
    d = lambda b: {g: struct.unpack("<d", w)[0] for g, w in _fields(b)}
    pos, ori = d(pose.get(1, b"")), d(pose.get(2, b""))
    return {"device_ns": ts.get(1, 0) * 10**9 + ts.get(2, 0), "frame_id": f[2].decode(),
            "position": tuple(pos.get(i, 0.0) for i in (1, 2, 3)), "orientation": tuple(ori.get(i, 0.0) for i in (1, 2, 3, 4))}


def decode_phone_status(buf: bytes) -> dict:
    """outpost.PhoneStatus' protobuf (src/outpost_sensor/PhoneStatus.proto), read with the wire reader above and not with the encoder's table: header 1 (stamp 1 of sec 1
    and nsec 2, frame_id 2), thermal 2, battery 3 (double), charging 4 (varint), cpu_pct 5 (double), streams 6 (name 1, rate_hz 2 double, drops 3), tracking 7, reason 8.
    A field of the optional three (battery, charging, reason) left off the wire is None."""
    f = {}
    streams = []
    for g, v in _fields(buf):
        if g == 6:
            streams.append(v)
        else:
            f[g] = v
    header = dict(_fields(f[1]))
    stamp = dict(_fields(header[1]))
    dbl = lambda b: struct.unpack("<d", b)[0]
    out = {}
    for s in streams:
        e = dict(_fields(s))
        out[e[1].decode()] = {"rate_hz": dbl(e[2]) if 2 in e else 0.0, "drops": e.get(3, 0)}
    return {
        "device_ns": stamp.get(1, 0) * 10**9 + stamp.get(2, 0), "frame_id": header[2].decode(), "thermal": f[2].decode(),
        "battery": dbl(f[3]) if 3 in f else None, "charging": bool(f[4]) if 4 in f else None, "cpu_pct": dbl(f[5]),
        "streams": out, "tracking": f[7].decode(), "reason": f[8].decode() if 8 in f else None,
    }


def decode_reading(buf: bytes) -> dict:
    """outpost.Reading's protobuf (src/outpost_sensor/Reading.proto), read with the wire reader above and not with the encoder's table: header 1 (stamp 1 of sec 1 and nsec 2,
    frame_id 2), kind 2, mode 3, valid 4 (a varint), values 5 (repeated: name 1, value 2 a double, unit 3, text 4). A value or text left off the wire is None."""
    f = _fields(buf)
    one = dict(f)
    header = dict(_fields(one[1]))
    stamp = dict(_fields(header[1]))
    values = []
    for number, raw in f:
        if number == 5:
            v = dict(_fields(raw))
            values.append({"name": v[1].decode(), "value": struct.unpack("<d", v[2])[0] if 2 in v else None, "unit": v[3].decode() if 3 in v else None,
                           "text": v[4].decode() if 4 in v else None})
    return {"device_ns": stamp.get(1, 0) * 10**9 + stamp.get(2, 0), "frame_id": header[2].decode(), "kind": one[2].decode(), "mode": one[3].decode() if 3 in one else "",
            "valid": bool(one.get(4, 0)), "values": values}
