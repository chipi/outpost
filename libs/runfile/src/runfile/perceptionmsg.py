"""`outpost.PerceptionAnswer`, the message of a `/perception/answers` channel: the result of one finished ask of the perception process (RFC-0053 3.8.6, stage (c)).

One message per finished ask, holding `runfile.perceptioncontract`'s result less `wall_ns` (the socket's clock: the recording's is the log time) with the ask's `frame_id` and
`request_sha256`, so a detection ties to its line in `/perception/calls`. Its log time is the completion time, `answered_at_ns`, as `calls` places its record
(RFC-0052 section 2.1), so the merge places both the same way. A detection is in the robot's frame at the capture, never the world's.

The process writes it and the referee reads it back (`outpost_runner.perceptioncheck`); both import runfile, so this table is the schema, `schemas/outpost.PerceptionAnswer.proto`
is its `.proto` text, and `tests/test_perception_answer.py` holds the descriptor set, that text and the contract's result equal. `evidence` is JSON text in the message (an
object in the result), `reason` and the nulls of the contract are fields left off the wire.
"""

# Never load this file's descriptor into one DescriptorPool with another channel's: each defines outpost.Header, outpost.Timestamp and the rest (duplicate symbols); every channel has its own schema.
import json

from runfile import sensorstats
from runfile.perceptioncontract import PERCEPTION_CONTRACT
from runfile.sensorstats import BOOL, DOUBLE, INT64, MESSAGE, STRING

NAME = "PerceptionAnswer"
FILE = "outpost/PerceptionAnswer.proto"
FRAME_ID = "perception"

# message -> [(field name, number, type, message type or None, repeated, optional)]
MESSAGES = {
    "PerceptionAnswer": [
        ("header", 1, MESSAGE, "Header", False, False),
        ("contract_version", 2, INT64, None, False, False),
        ("seq", 3, INT64, None, False, False),
        ("status", 4, STRING, None, False, False),
        ("reason", 5, STRING, None, False, True),
        ("final", 6, BOOL, None, False, False),
        ("captured_at_ns", 7, INT64, None, False, True),
        ("answered_at_ns", 8, INT64, None, False, True),
        ("frame_id", 9, STRING, None, False, True),
        ("request_sha256", 10, STRING, None, False, True),
        ("detections", 11, MESSAGE, "Detection", True, False),
        ("dropped", 12, MESSAGE, "Dropped", True, False),
    ],
    "Detection": [
        ("kind", 1, STRING, None, False, False),
        ("x", 2, DOUBLE, None, False, False),
        ("y", 3, DOUBLE, None, False, False),
        ("radius", 4, DOUBLE, None, False, False),
        ("z0", 5, DOUBLE, None, False, False),
        ("z1", 6, DOUBLE, None, False, False),
        ("range_m", 7, DOUBLE, None, False, False),
        ("confidence", 8, DOUBLE, None, False, False),
        ("source", 9, STRING, None, False, False),
        ("evidence", 10, STRING, None, False, True),
    ],
    "Dropped": [
        ("label", 1, STRING, None, False, False),
        ("n", 2, INT64, None, False, False),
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
OPTIONAL = ("reason", "captured_at_ns", "answered_at_ns", "frame_id", "request_sha256")
DETECTION_FIELDS = ("kind", "x", "y", "radius", "z0", "z1", "range_m", "confidence", "source")


def proto_text() -> str:
    text = sensorstats.proto_text(MESSAGES, "")
    return text.replace("// Generated from outpost_sensor/ (`proto_text()`)", "// Generated from runfile/perceptionmsg.py (`proto_text()`)", 1)


def descriptor_set() -> bytes:
    return sensorstats.descriptor_set(MESSAGES, FILE)


def encode(record: dict, frame_id: str = FRAME_ID) -> bytes:
    """The message for a recorded result (`check_result(record, recorded=True)` holds it); the header's stamp is `answered_at_ns` (0 for a result with none). A key the table does
    not hold is an error, a `None` is left off."""
    cls = sensorstats.message_class(MESSAGES, FILE, NAME)
    extra = set(record) - {f.name for f in cls.DESCRIPTOR.fields} - {"header", "wall_ns"}
    if extra:
        raise ValueError(f"not in the answer's table: {', '.join(sorted(extra))}")
    msg = cls()
    msg.contract_version = PERCEPTION_CONTRACT
    done = record.get("answered_at_ns") or 0
    msg.header.stamp.sec, msg.header.stamp.nsec = divmod(done, 1_000_000_000)
    msg.header.frame_id = frame_id
    for name in ("seq", "status", "final"):
        setattr(msg, name, record[name])
    for name in OPTIONAL:
        if record.get(name) is not None:
            setattr(msg, name, record[name])
    for d in record["detections"]:
        det = msg.detections.add()
        for name in DETECTION_FIELDS:
            setattr(det, name, d[name])
        if "evidence" in d:
            det.evidence = json.dumps(d["evidence"], sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    for d in record["dropped"]:
        row = msg.dropped.add()
        row.label, row.n = d["label"], d["n"]
    return msg.SerializeToString()


def decode(data: bytes) -> dict:
    return sensorstats.decode(data, MESSAGES, FILE, NAME)


def decode_record(data: bytes) -> dict:
    """The result `encode` was given, as `check_result(..., recorded=True)` reads it: every field, a null as None, `evidence` as an object, the lists (a list left off the wire is empty)."""
    got = decode(data)
    out = {"seq": got.get("seq", 0), "status": got.get("status", ""), "final": got.get("final", False)}
    for name in OPTIONAL:
        out[name] = got.get(name)
    if out["reason"] is None:
        del out["reason"]
    out["detections"] = [{**{k: d.get(k, "" if k in ("kind", "source") else 0.0) for k in DETECTION_FIELDS},
                          **({"evidence": json.loads(d["evidence"])} if "evidence" in d else {})} for d in got.get("detections", [])]
    out["dropped"] = [{"label": d.get("label", ""), "n": d.get("n", 0)} for d in got.get("dropped", [])]
    return out
