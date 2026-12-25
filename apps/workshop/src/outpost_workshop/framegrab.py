"""One colour frame, and the camera's own boxes, from a sensor reader's browser face (libs/sensor/CONTRACT.md, "Browser face": the Foxglove WebSocket on loopback).

The reader has no call that hands out its latest frame (its `snapshot` writes a file and needs the controller), and the unit page's viewer reads the picture from this
same face, so the Workshop's server does too: it opens the socket, subscribes to the colour channel (a foxglove.CompressedImage) and, for a camera with a detector, to the
ImageAnnotations channel, takes the first picture and the latest boxes, and closes. Standard library only: the two messages are read with a few lines of protobuf wire format
(the fields are Foxglove's published schemas, named at each use), so the Workshop declares no dependency of its own for them. Nothing here is kept: the caller holds what it wants."""
import base64
import hashlib
import json
import os
import re
import socket
import struct
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

SUBPROTOCOLS = "foxglove.sdk.v1, foxglove.websocket.v1"   # the SDK's server takes only the first (libs/web/viewer/foxglove.js)
GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
BOX_GRACE_S = 0.6   # after the picture, how long to wait for a first box message when the camera's detector has sent none yet
TEXT = re.compile(r"^(?P<label>.*) (?P<conf>[01]\.\d\d)(?: · (?P<dist>\d+\.\d\d) m)?$")   # stream.label_text: "<class> <confidence>" and " · <distance> m"


class GrabError(Exception):
    """The picture could not be had; the message says why in a sentence for the page."""


@dataclass
class Grabbed:
    jpeg: bytes
    width: int
    height: int
    captured_at_ns: int
    boxes: list = field(default_factory=list)   # [{label, confidence, distance_m, box: {x0, y0, x1, y1}}] in the picture's pixels
    detector: bool = False                      # the reader advertises a detections channel
    model: str | None = None                    # the detector's model, `name sha12`, from the channel's metadata


def jpeg_size(data: bytes) -> tuple[int, int]:
    """(width, height) from the first start-of-frame marker of a JPEG."""
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7 or marker == 0xFF:
            i += 1 if marker == 0xFF else 2
            continue
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return w, h
        i += 2 + struct.unpack(">H", data[i + 2:i + 4])[0]
    raise GrabError("the reader's colour picture is not a JPEG this page can size")


class _Socket:
    """The few frames of RFC 6455 this needs: a text frame out (masked), text and binary in (a message may be fragmented), ping answered."""

    def __init__(self, url: str, timeout: float):
        parts = urlsplit(url)
        if parts.scheme != "ws" or not parts.hostname or not parts.port:
            raise GrabError(f"the reader's browser address {url!r} is not ws://HOST:PORT")
        self.sock = socket.create_connection((parts.hostname, parts.port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET {parts.path or '/'} HTTP/1.1\r\nHost: {parts.hostname}:{parts.port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                           f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Protocol: {SUBPROTOCOLS}\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise GrabError("the reader's browser face closed before it answered")
            head += chunk
            if len(head) > 16384:
                raise GrabError("the reader's browser face answered with more than a handshake")
        head, _, self.buf = head.partition(b"\r\n\r\n")
        lines = head.decode("latin-1").split("\r\n")
        if " 101 " not in lines[0] + " ":
            raise GrabError(f"the reader's browser face refused the connection: {lines[0]}")
        want = base64.b64encode(hashlib.sha1(key.encode() + GUID).digest()).decode()
        if not any(l.lower().startswith("sec-websocket-accept:") and l.split(":", 1)[1].strip() == want for l in lines[1:]):
            raise GrabError("the reader's browser face did not answer the WebSocket handshake")

    def _need(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise GrabError("the reader's browser face closed while the picture was coming")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def send_text(self, text: str) -> None:
        data, mask = text.encode(), os.urandom(4)
        n = len(data)
        head = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n))
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def message(self):
        """(opcode 1 or 2, payload), the next whole message."""
        parts, first = [], None
        while True:
            b0, b1 = self._need(2)
            op, n = b0 & 0x0F, b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._need(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._need(8))[0]
            payload = self._need(n)
            if op == 0x8:
                raise GrabError("the reader's browser face closed the connection")
            if op == 0x9:
                self.sock.sendall(bytes([0x8A, 0x80]) + os.urandom(4))   # a pong with no body
                continue
            if op == 0xA:
                continue
            first = op if op in (1, 2) else first
            parts.append(payload)
            if b0 & 0x80:
                return first, b"".join(parts)

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


def _fields(buf: bytes):
    """(field number, wire type, value) of each field of a protobuf message: a varint or a fixed-size value as its number, a length-delimited one as its bytes."""
    i = 0
    while i < len(buf):
        key, shift = 0, 0
        while True:
            b = buf[i]
            i += 1
            key |= (b & 0x7F) << shift
            if not b & 0x80:
                break
            shift += 7
        num, wire = key >> 3, key & 7
        if wire == 0:
            val, shift = 0, 0
            while True:
                b = buf[i]
                i += 1
                val |= (b & 0x7F) << shift
                if not b & 0x80:
                    break
                shift += 7
        elif wire == 1:
            val, i = struct.unpack("<d", buf[i:i + 8])[0], i + 8
        elif wire == 5:
            val, i = struct.unpack("<f", buf[i:i + 4])[0], i + 4
        elif wire == 2:
            n, shift = 0, 0
            while True:
                b = buf[i]
                i += 1
                n |= (b & 0x7F) << shift
                if not b & 0x80:
                    break
                shift += 7
            val, i = buf[i:i + n], i + n
        else:
            raise GrabError("the reader sent a message this page cannot read")
        yield num, wire, val


def compressed_image_data(payload: bytes) -> bytes:
    """`data` (field 2) of a foxglove.CompressedImage."""
    return next((v for n, w, v in _fields(payload) if n == 2 and w == 2), b"")


def _boxes(payload: bytes) -> list:
    """The boxes of a foxglove.ImageAnnotations: `points` (field 2, PointsAnnotation: `points` field 3, each Point2 {x 1, y 2}) and `texts` (field 3, TextAnnotation: `text` field 3),
    the reader's order: the box i is points[i] and its label is texts[i]."""
    outlines, texts = [], []
    for n, w, v in _fields(payload):
        if n == 2 and w == 2:
            outlines.append([{k: x for k, _, x in _fields(pt)} for num, wire, pt in _fields(v) if num == 3 and wire == 2])
        elif n == 3 and w == 2:
            texts.append(next((t.decode("utf-8", "replace") for num, wire, t in _fields(v) if num == 3 and wire == 2), ""))
    out = []
    for i, pts in enumerate(outlines):
        xs, ys = [p.get(1, 0.0) for p in pts], [p.get(2, 0.0) for p in pts]
        if not xs:
            continue
        m = TEXT.match(texts[i]) if i < len(texts) else None
        out.append({"label": m["label"] if m else (texts[i] if i < len(texts) else ""),
                    "confidence": float(m["conf"]) if m else None, "distance_m": float(m["dist"]) if m and m["dist"] else None,
                    "box": {"x0": min(xs), "y0": min(ys), "x1": max(xs), "y1": max(ys)}})
    return out


def grab(ws_url: str, timeout: float = 6.0, want_boxes: bool = True) -> Grabbed:
    """The first colour picture the reader sends and, with `want_boxes`, the latest boxes of its detector; GrabError when none comes within `timeout` s."""
    deadline = time.monotonic() + timeout
    sock = _Socket(ws_url, timeout)
    try:
        sock.sock.settimeout(1.0)
        subs, colour, notes = {}, None, None
        detector, model = False, None
        jpeg, at, boxes, seen_boxes, grace_until = None, None, [], False, None
        while True:
            now = time.monotonic()
            if jpeg is not None and (not want_boxes or not notes or seen_boxes or (grace_until and now > grace_until)):
                w, h = jpeg_size(jpeg)
                return Grabbed(jpeg, w, h, at, boxes, detector, model)
            if now > deadline:
                if jpeg is None:
                    raise GrabError("the reader sent no colour picture: switch the Colour stream on under Streams, then hold again" if colour
                                    else "the reader offers no colour stream, so there is no picture to hold")
                w, h = jpeg_size(jpeg)
                return Grabbed(jpeg, w, h, at, boxes, detector, model)
            try:
                op, payload = sock.message()
            except socket.timeout:
                continue
            if op == 1:
                doc = json.loads(payload)
                if doc.get("op") != "advertise":
                    continue
                for ch in doc.get("channels", []):
                    topic, schema = ch.get("topic", ""), ch.get("schemaName")
                    if schema == "foxglove.CompressedImage" and topic.rsplit("/", 1)[-1] == "color" and colour is None:
                        colour = ch["id"]
                    elif schema == "foxglove.ImageAnnotations" and notes is None and not topic.endswith("/model_input"):
                        notes, detector = ch["id"], True
                        meta = ch.get("metadata") or {}
                        if meta.get("model.name"):
                            model = f"{meta['model.name']} {str(meta.get('model.sha256', ''))[:12]}".strip()
                wanted = [c for c in (colour, notes if want_boxes else None) if c is not None]
                if wanted:
                    subs = {i + 1: c for i, c in enumerate(wanted)}
                    sock.send_text(json.dumps({"op": "subscribe", "subscriptions": [{"id": i, "channelId": c} for i, c in subs.items()]}))
                continue
            if op == 2 and len(payload) > 13 and payload[0] == 1:
                sub, log_ns = struct.unpack("<IQ", payload[1:13])
                channel, body = subs.get(sub), payload[13:]
                if channel == colour and jpeg is None:
                    jpeg, at = compressed_image_data(body), log_ns or time.time_ns()
                    grace_until = time.monotonic() + BOX_GRACE_S
                elif channel == notes:
                    boxes, seen_boxes = _boxes(body), True
    finally:
        sock.close()
