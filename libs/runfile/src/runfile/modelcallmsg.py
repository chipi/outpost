"""`outpost.ModelCall`, the message of a `/<sensor>/calls` channel: one call to a model, as RFC-0052 section 2 gives the call record.

Two writers use it: the perception process (a part of an official run, section 2.1) and the proxy `modelgate serve` (its ledger, section 2.2).
Both may import runfile, so unlike `outpost.Imu` there is no copy in another unit: this table is the schema, `schemas/ModelCall.proto` is its
`.proto` text, and `tests/test_model_call.py` holds the descriptor set, that text and the RFC's record table equal, field by field.

The library `outpost_modelgate` imports nothing of the lab, so it builds the record as a dict; `encode` turns that dict into the message.
`settings`, `request` and `answer` are objects in the record and JSON text here (compact, keys sorted, ASCII escapes), `answer` absent when it is null; every
`null` of the record's table is a field left off the wire.

The header's stamp is the call's completion time, `started_at_ns + latency_ms * 1e6`, which is also the MCAP log time that places the record in a
run (RFC-0052 section 2.1); `started_at_ns` stays a field of its own.
"""

# Never load this file's descriptor into one DescriptorPool with another channel's: each defines outpost.Header, outpost.Timestamp and the rest (duplicate symbols); every channel has its own schema.
import json

from runfile import sensorstats
from runfile.sensorstats import BOOL, DOUBLE, INT64, MESSAGE, STRING

NAME = "ModelCall"
FILE = "outpost/ModelCall.proto"
FRAME_ID = "modelgate"

# message -> [(field name, number, type, message type or None, repeated, optional)]
MESSAGES = {
    "ModelCall": [
        ("header", 1, MESSAGE, "Header", False, False),
        ("contract_version", 2, INT64, None, False, False),
        ("mode", 3, STRING, None, False, False),
        ("status", 4, STRING, None, False, False),
        ("reason", 5, STRING, None, False, True),
        ("request_sha256", 6, STRING, None, False, False),
        ("image_sha256", 7, STRING, None, False, True),
        ("latency_ms", 8, INT64, None, False, False),
        ("tokens_in", 9, INT64, None, False, True),
        ("tokens_out", 10, INT64, None, False, True),
        ("started_at_ns", 11, INT64, None, False, False),
        ("segment", 12, STRING, None, False, False),
        ("model", 13, STRING, None, False, False),
        ("provider_model_id", 14, STRING, None, False, False),
        ("settings", 15, STRING, None, False, False),
        ("prompt_template_version", 16, STRING, None, False, False),
        ("parser_version", 17, STRING, None, False, False),
        ("request", 18, STRING, None, False, False),
        ("response_raw", 19, STRING, None, False, False),
        ("cost_usd", 20, DOUBLE, None, False, True),
        ("served_model", 21, STRING, None, False, True),
        ("answer", 22, STRING, None, False, True),
        ("response_truncated", 23, BOOL, None, False, False),
    ],
    "Header": [
        ("stamp", 1, MESSAGE, "Timestamp", False, False),
        ("frame_id", 2, STRING, None, False, False),
    ],
    "Timestamp": [
        ("sec", 1, INT64, None, False, False),
        ("nsec", 2, INT64, None, False, False),
    ],
}

DEFAULTS = {INT64: 0, STRING: "", BOOL: False, DOUBLE: 0.0}
JSON_FIELDS = ("settings", "request", "answer")      # objects in the record, JSON text in the message


def proto_text() -> str:
    text = sensorstats.proto_text(MESSAGES, "")
    return text.replace("// Generated from outpost_sensor/ (`proto_text()`)", "// Generated from runfile/modelcallmsg.py (`proto_text()`)", 1)


def descriptor_set() -> bytes:
    return sensorstats.descriptor_set(MESSAGES, FILE)


def completed_ns(record: dict) -> int:
    return record["started_at_ns"] + record["latency_ms"] * 1_000_000


def encode(record: dict, frame_id: str = FRAME_ID) -> bytes:
    """The message for a call record (RFC-0052 section 2's table, as a dict); a key the table does not hold is an error, a `None` is left off."""
    cls = sensorstats.message_class(MESSAGES, FILE, NAME)
    fields = {f.name for f in cls.DESCRIPTOR.fields} - {"header"}
    kinds = {name: kind for name, _, kind, *_ in MESSAGES[NAME]}
    extra = set(record) - fields
    if extra:
        raise ValueError(f"not in the call record's table: {', '.join(sorted(extra))}")
    msg = cls()
    done = completed_ns(record)
    msg.header.stamp.sec, msg.header.stamp.nsec = divmod(done, 1_000_000_000)
    msg.header.frame_id = frame_id
    for name, value in record.items():
        if value is None:
            continue
        if name in JSON_FIELDS:
            # ASCII escapes: a lone surrogate (which JSON allows and UTF-8 does not) survives the round trip, and the text is valid protobuf string
            value = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        elif kinds[name] == INT64 and (isinstance(value, bool) or not isinstance(value, int) or not -(2**63) <= value < 2**63):
            raise ValueError(f"{name} must be an integer of 64 bits (the gateway keeps every count, size and clock in 64 bits)")
        setattr(msg, name, value)
    return msg.SerializeToString()


def decode(data: bytes) -> dict:
    return sensorstats.decode(data, MESSAGES, FILE, NAME)


def decode_record(data: bytes) -> dict:
    """The call record `encode` was given: every field of the table, an optional field left off as None, a required one left off (protobuf does not
    write a default) as its default, the JSON fields as objects. The header is dropped."""
    got = decode(data)
    got.pop("header", None)
    out = {}
    for name, _, kind, _, _, optional in MESSAGES[NAME][1:]:
        value = got.get(name, None if optional else DEFAULTS[kind])
        out[name] = json.loads(value) if name in JSON_FIELDS and value is not None else value
    return out
