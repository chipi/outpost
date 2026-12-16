"""`outpost.SensorStats` as a protobuf message (ADR-0042 decision 4: the browser face is protobuf, as the record is, ADR-0007). The schema is the table below;
`SensorStats.proto` beside this file is generated from it (`proto_text()`, held equal by a test) and the descriptor a viewer decodes with is built from it
(`descriptor_set()`), advertised like the Foxglove schemas'. Standard library only: no protobuf package is a dependency of the reader, so the wire format
(varint, fixed64, length-delimited) is written here, which is small because the message has four kinds of field.

`encode` takes the dict `Reader.stats_message()` makes: `streams` is a dict by stream name there and a repeated message here (a map field would need
a generated entry type), and a value that is `None` or a key that is missing is a field left off the wire (an optional one)."""

import struct

PACKAGE = "outpost"
NAME = "SensorStats"
FILE = "outpost/SensorStats.proto"

# type numbers, as in descriptor.proto's FieldDescriptorProto.Type
DOUBLE, INT64, STRING, MESSAGE = 1, 3, 9, 11
_PROTO = {DOUBLE: "double", INT64: "int64", STRING: "string"}

# message -> [(field name, number, type, message type or None, repeated, optional)]
MESSAGES = {
    "SensorStats": [
        ("sensor", 1, STRING, None, False, False),
        ("time_ns", 2, INT64, None, False, False),
        ("streams", 3, MESSAGE, "StreamStats", True, False),
        ("fault", 4, MESSAGE, "Fault", False, False),
        ("regions", 5, MESSAGE, "Region", True, False),
    ],
    "StreamStats": [
        ("name", 1, STRING, None, False, False),
        ("frames", 2, INT64, None, False, False),
        ("drops", 3, INT64, None, False, False),
        ("rate_hz", 4, DOUBLE, None, False, False),
        ("fill", 5, DOUBLE, None, False, True),
    ],
    "Fault": [
        ("reason", 1, STRING, None, False, False),
        ("time_ns", 2, INT64, None, False, False),
    ],
    "Region": [
        ("id", 1, INT64, None, False, False),
        ("stream", 2, STRING, None, False, False),
        ("x0", 3, INT64, None, False, False), ("y0", 4, INT64, None, False, False),
        ("x1", 5, INT64, None, False, False), ("y1", 6, INT64, None, False, False),
        ("pixels", 7, INT64, None, False, False),
        ("valid", 8, INT64, None, False, False),
        ("fill", 9, DOUBLE, None, False, True),
        ("mean_mm", 10, DOUBLE, None, False, True),
        ("std_mm", 11, DOUBLE, None, False, True),
    ],
}


def proto_text() -> str:
    """The `.proto` source of the table."""
    out = ["// Generated from outpost_sensor/statsproto.py (`proto_text()`); a test holds the two equal.", 'syntax = "proto3";', f"package {PACKAGE};", ""]
    for message, fields in MESSAGES.items():
        out.append(f"message {message} {{")
        for name, number, kind, sub, repeated, optional in fields:
            label = "repeated " if repeated else "optional " if optional else ""
            out.append(f"  {label}{sub if kind == MESSAGE else _PROTO[kind]} {name} = {number};")
        out.append("}")
        out.append("")
    return "\n".join(out)


def _varint(n: int) -> bytes:
    n &= (1 << 64) - 1  # a negative int64 is its 64-bit two's complement
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _field(number: int, wire: int, payload: bytes) -> bytes:
    return _varint(number << 3 | wire) + payload


def _bytes_field(number: int, data: bytes) -> bytes:
    return _field(number, 2, _varint(len(data)) + data)


def _string_field(number: int, text: str) -> bytes:
    return _bytes_field(number, text.encode())


def _json_name(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(w.capitalize() for w in rest)


def descriptor_set() -> bytes:
    """The FileDescriptorSet of the table, which is what a channel's schema carries for protobuf (as the Foxglove ones do)."""
    messages = b""
    for message, fields in MESSAGES.items():
        body = _string_field(1, message)
        optional = [f[0] for f in fields if f[5]]
        for name, number, kind, sub, repeated, opt in fields:
            f = _string_field(1, name) + _field(3, 0, _varint(number)) + _field(4, 0, _varint(3 if repeated else 1)) + _field(5, 0, _varint(kind))
            if kind == MESSAGE:
                f += _string_field(6, f".{PACKAGE}.{sub}")
            if opt:  # proto3 `optional` is a field alone in a synthetic oneof, named for it, with proto3_optional set
                f += _field(9, 0, _varint(optional.index(name)))
            f += _string_field(10, _json_name(name))
            if opt:
                f += _field(17, 0, _varint(1))
            body += _bytes_field(2, f)
        for name in optional:
            body += _bytes_field(8, _string_field(1, "_" + name))
        messages += _bytes_field(4, body)
    file = _string_field(1, FILE) + _string_field(2, PACKAGE) + messages + _string_field(12, "proto3")
    return _bytes_field(1, file)


def _encode_message(message: str, values: dict) -> bytes:
    out = b""
    for name, number, kind, sub, repeated, _ in MESSAGES[message]:
        value = values.get(name)
        if value is None:
            continue
        for item in value if repeated else [value]:
            if kind == STRING:
                out += _string_field(number, item)
            elif kind == INT64:
                out += _field(number, 0, _varint(int(item)))
            elif kind == DOUBLE:
                out += _field(number, 1, struct.pack("<d", float(item)))
            else:
                out += _bytes_field(number, _encode_message(sub, item))
    return out


def encode(stats: dict) -> bytes:
    """The wire bytes of a `Reader.stats_message()` dict."""
    values = dict(stats)
    values["streams"] = [{"name": n, **v} for n, v in stats.get("streams", {}).items()]
    return _encode_message(NAME, values)
