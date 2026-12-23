"""`outpost.SensorStats` as a protobuf message (ADR-0042 decision 4: the browser face is protobuf, as the record is, ADR-0007). The schema is the table below;
`SensorStats.proto` beside this file is generated from it (`proto_text()`, held equal by a test) and the descriptor a viewer decodes with is built from it
(`descriptor_set()`), advertised like the Foxglove schemas'. Standard library only: no protobuf package is a dependency of the reader, so the wire format
(varint, fixed64, length-delimited) is written here, which is small because the messages have five kinds of field (a bool is a varint).

`encode` takes the dict `Reader.stats_message()` makes: `streams` is a dict by stream name there and a repeated message here (a map field would need
a generated entry type), and a value that is `None` or a key that is missing is a field left off the wire (an optional one)."""

import struct

PACKAGE = "outpost"
NAME = "SensorStats"
FILE = "outpost/SensorStats.proto"

# type numbers, as in descriptor.proto's FieldDescriptorProto.Type
DOUBLE, BOOL, INT64, STRING, MESSAGE = 1, 8, 3, 9, 11
_PROTO = {DOUBLE: "double", BOOL: "bool", INT64: "int64", STRING: "string"}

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
        ("min_mm", 6, DOUBLE, None, False, True),
        ("min_x", 7, INT64, None, False, True),
        ("min_y", 8, INT64, None, False, True),
        ("exposure_us", 9, DOUBLE, None, False, True),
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
        ("min_mm", 12, DOUBLE, None, False, True),
        ("min_x", 13, INT64, None, False, True),
        ("min_y", 14, INT64, None, False, True),
    ],
}


def proto_text(messages: dict = MESSAGES, source: str = "statsproto.py") -> str:
    """The `.proto` source of a table: this file's own, or another module's (imuproto.py) that is written with these functions."""
    out = [f"// Generated from outpost_sensor/{source} (`proto_text()`); a test holds the two equal.", 'syntax = "proto3";', f"package {PACKAGE};", ""]
    for message, fields in messages.items():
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


def descriptor_set(table: dict = MESSAGES, file_name: str = FILE) -> bytes:
    """The FileDescriptorSet of a table, which is what a channel's schema carries for protobuf (as the Foxglove ones do)."""
    messages = b""
    for message, fields in table.items():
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
    file = _string_field(1, file_name) + _string_field(2, PACKAGE) + messages + _string_field(12, "proto3")
    return _bytes_field(1, file)


def encode_message(table: dict, message: str, values: dict) -> bytes:
    out = b""
    for name, number, kind, sub, repeated, _ in table[message]:
        value = values.get(name)
        if value is None:
            continue
        if repeated and kind == DOUBLE:  # proto3 packs a repeated number: one length-delimited run, which is what a viewer's decoder expects
            out += _bytes_field(number, b"".join(struct.pack("<d", float(x)) for x in value))
            continue
        for item in value if repeated else [value]:
            if kind == STRING:
                out += _string_field(number, item)
            elif kind in (INT64, BOOL):
                out += _field(number, 0, _varint(int(item)))
            elif kind == DOUBLE:
                out += _field(number, 1, struct.pack("<d", float(item)))
            else:
                out += _bytes_field(number, encode_message(table, sub, item))
    return out


def encode(stats: dict) -> bytes:
    """The wire bytes of a `Reader.stats_message()` dict."""
    values = dict(stats)
    values["streams"] = [{"name": n, **v} for n, v in stats.get("streams", {}).items()]
    return encode_message(MESSAGES, NAME, values)
