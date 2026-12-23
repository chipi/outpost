"""`outpost.SensorStats`, the message of a sensor's `/<sensor>/stats` channel (ADR-0042 decisions 4 and 6).

libs/sensor writes it (`outpost_sensor/statsproto.py`, `SensorStats.proto`) and imports nothing of the repository, as runfile imports
nothing of another unit, so this is a copy of its table; `tests/test_viewer_messages.py` loads that file by path and holds the descriptor set,
the `.proto` text and the table equal, byte for byte. Change one and the test fails until the other is changed.
"""

from google.protobuf import descriptor_pb2, descriptor_pool, message_factory

PACKAGE = "outpost"
NAME = "SensorStats"
FILE = "outpost/SensorStats.proto"

_F = descriptor_pb2.FieldDescriptorProto
DOUBLE, BOOL, INT64, STRING, MESSAGE = _F.TYPE_DOUBLE, _F.TYPE_BOOL, _F.TYPE_INT64, _F.TYPE_STRING, _F.TYPE_MESSAGE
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
    """The `.proto` source of a table: this file's own, or the one a module of ours (imumsg.py, phonestatus.py) is written with."""
    out = [f"// Generated from outpost_sensor/{source} (`proto_text()`); a test holds the two equal.", 'syntax = "proto3";', f"package {PACKAGE};", ""]
    for message, fields in messages.items():
        out.append(f"message {message} {{")
        for name, number, kind, sub, repeated, optional in fields:
            label = "repeated " if repeated else "optional " if optional else ""
            out.append(f"  {label}{sub if kind == MESSAGE else _PROTO[kind]} {name} = {number};")
        out.append("}")
        out.append("")
    return "\n".join(out)


def _json_name(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(w.capitalize() for w in rest)


def _file(messages: dict = MESSAGES, file_name: str = FILE) -> descriptor_pb2.FileDescriptorProto:
    fd = descriptor_pb2.FileDescriptorProto(name=file_name, package=PACKAGE, syntax="proto3")
    for message, fields in messages.items():
        m = fd.message_type.add(name=message)
        optional = [f[0] for f in fields if f[5]]
        for name, number, kind, sub, repeated, opt in fields:
            f = m.field.add(name=name, number=number, label=_F.LABEL_REPEATED if repeated else _F.LABEL_OPTIONAL, type=kind, json_name=_json_name(name))
            if kind == MESSAGE:
                f.type_name = f".{PACKAGE}.{sub}"
            if opt:      # proto3 `optional` is a field alone in a synthetic oneof, named for it, with proto3_optional set
                f.oneof_index, f.proto3_optional = optional.index(name), True
        for name in optional:
            m.oneof_decl.add(name="_" + name)
    return fd


def descriptor_set(messages: dict = MESSAGES, file_name: str = FILE) -> bytes:
    """The FileDescriptorSet of the table: what the channel's schema carries, as the Foxglove ones do."""
    out = descriptor_pb2.FileDescriptorSet()
    out.file.append(_file(messages, file_name))
    return out.SerializeToString()


_CLASSES = {}      # (file, name) -> the class: a table is one per file name (a dict is not hashable, so not an lru_cache's key)


def message_class(messages: dict = MESSAGES, file_name: str = FILE, name: str = NAME):
    """The message class of a table, built once per (file, name): a decoder at 100 Hz must not build a descriptor pool per message."""
    key = (file_name, name)
    if key not in _CLASSES:
        pool = descriptor_pool.DescriptorPool()
        pool.Add(_file(messages, file_name))
        _CLASSES[key] = message_factory.GetMessageClass(pool.FindMessageTypeByName(f"{PACKAGE}.{name}"))
    return _CLASSES[key]


def _dict(msg) -> dict:
    out = {}
    for f, v in msg.ListFields():      # a field that is not on the wire (an optional one left off) is not listed
        if f.type == _F.TYPE_MESSAGE:
            out[f.name] = [_dict(x) for x in v] if f.is_repeated else _dict(v)
        else:
            out[f.name] = v
    return out


def decode(data: bytes, messages: dict = MESSAGES, file_name: str = FILE, name: str = NAME) -> dict:
    """A stats message as a dict with its numbers as numbers (protobuf's own JSON turns an int64 into text): `streams` and `regions` are
    lists, and an optional field left off the wire is not in the dict."""
    msg = message_class(messages, file_name, name)()
    msg.ParseFromString(data)
    return _dict(msg)
