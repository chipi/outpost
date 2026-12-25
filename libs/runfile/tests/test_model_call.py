"""`outpost.ModelCall` in the run format (RFC-0052 section 2, 2.1 and 2.2): `calls` is in `sensors.STREAMS`, `schema_for` returns the
descriptor set, and the descriptor set, the `.proto` text and the RFC's call record table (the call summary's rows, then the record's) are held
equal, field by field: name, type, and whether it may be null. A record round-trips through `encode` and `decode_record`; a writer's plain
file is read by `PartFollower` before it has a footer; `part_entry` reads `program` from `reader.program` and keeps `outpost-sensor` as the
default.
Run: cd libs/runfile && uv run python tests/test_model_call.py"""

import atexit
import re
import shutil
import tempfile
from pathlib import Path

from google.protobuf import descriptor_pb2
from mcap.writer import Writer

from helpers import Checks
from runfile import mcapio, modelcallmsg, schemas, sensors, sensorstats, wire

check = Checks("MODEL CALL")
tmp = Path(tempfile.mkdtemp(prefix="model-call-"))
atexit.register(shutil.rmtree, tmp, True)
HERE = Path(__file__).resolve().parent
PROTO = HERE.parent / "src" / "runfile" / "schemas" / "outpost.ModelCall.proto"
RFC = HERE.parents[2] / "docs" / "rfc" / "RFC-0052-the-model-gateway.md"

# RFC-0052 section 2, "Call summary" then "Call record":
# (field, the RFC's type text, may it be null). `settings`, `request` and `answer` are objects there and JSON text in the message.
RFC_TABLE = [
    ("contract_version", "integer", False), ("mode", '`"live"` or `"replay"`', False), ("status", '`"answer"` or `"no_answer"`', False),
    ("reason", "`null` for an answer, else one of the seven reasons of section 1.1", True), ("request_sha256", "hex string", False),
    ("image_sha256", "hex string or `null` (a text-only call)", True), ("latency_ms", "integer", False),
    ("tokens_in", "integer or `null`", True), ("tokens_out", "integer or `null`", True), ("started_at_ns", "integer", False),
    ("segment", "string", False), ("model", "string (the registry alias)", False), ("provider_model_id", "string", False),
    ("settings", "object (temperature, thinking level, token limit)", False), ("prompt_template_version", "string", False),
    ("parser_version", "string", False), ("request", "the request's `query`, or `task` and `constraints`, and `frame: {width, height}`", False),
    ("response_raw", "string: the provider's whole response", False), ("cost_usd", "number or `null`", True),
    ("served_model", "string or `null`", True), ("answer", "the answer without `call`, or `null`", True), ("response_truncated", "boolean", False),
]
F = descriptor_pb2.FieldDescriptorProto


def proto_type(rfc_type: str, name: str) -> int:
    if name in modelcallmsg.JSON_FIELDS:
        return F.TYPE_STRING
    head = rfc_type.replace("`", "")
    if head.startswith("integer"):
        return F.TYPE_INT64
    if head.startswith("number"):
        return F.TYPE_DOUBLE
    if head.startswith("boolean"):
        return F.TYPE_BOOL
    return F.TYPE_STRING


check("calls is a stream of outpost.ModelCall", sensors.STREAMS.get("calls") == "outpost.ModelCall")
ch = sensors.channel("/modelgate/calls")
check("/modelgate/calls and /perception/calls are sensor channels", ch == sensors.SensorChannel("modelgate", "calls", "outpost.ModelCall")
      and sensors.channel("/perception/calls") is not None)
check("schema_for names it, protobuf", schemas.schema_for("outpost.ModelCall") == ("protobuf", modelcallmsg.descriptor_set()))

# ---- the descriptor, the .proto text and the table ------------------------------------------------------------------
fds = descriptor_pb2.FileDescriptorSet.FromString(modelcallmsg.descriptor_set())
check("the set is one file named for it, with its own Header and Timestamp", [f.name for f in fds.file] == [modelcallmsg.FILE]
      and [m.name for m in fds.file[0].message_type] == ["ModelCall", "Header", "Timestamp"])
check("the .proto text is the checked-in file's (schemas/outpost.ModelCall.proto)", modelcallmsg.proto_text() == PROTO.read_text())
fields = {f.name: f for f in fds.file[0].message_type[0].field}
check("the descriptor holds header and exactly the RFC's fields", list(fields) == ["header"] + [r[0] for r in RFC_TABLE], list(fields))
for name, rfc_type, nullable in RFC_TABLE:
    f = fields.get(name)
    ok = f is not None and f.type == proto_type(rfc_type, name) and f.proto3_optional == nullable
    check(f"{name}: type {F.Type.Name(proto_type(rfc_type, name))}, {'optional' if nullable else 'always present'}", ok,
          None if f is None else (F.Type.Name(f.type), f.proto3_optional))
for want in ("cost_usd", "served_model", "response_truncated"):
    check(f"{want} is in the message", want in fields)
check("the table's numbers are 1 to N with no gap", [f.number for f in fds.file[0].message_type[0].field] == list(range(1, len(RFC_TABLE) + 2)))
check("the stored text holds every field once", all(len(re.findall(rf"\b{n} = ", PROTO.read_text())) == 1 for n in fields if n not in ("stamp", "frame_id")))

rows = re.findall(r"^\| `([a-z_0-9]+)`(?:, `([a-z_0-9]+)`)?(?:[^|]*)\|", RFC.read_text(), re.M)
named = {n for row in rows for n in row if n}
check("every field of the message is named in a row of the repository's RFC-0052", all(n in named for n in fields if n != "header"),
      sorted(n for n in fields if n != "header" and n not in named))

# ---- a record in, the same record out ---------------------------------------------------------------------------------
T0 = 1_798_200_000 * 10**9
RECORD = {"contract_version": 1, "mode": "live", "status": "answer", "reason": None, "request_sha256": "a" * 64, "image_sha256": None,
          "latency_ms": 3000, "tokens_in": 1500, "tokens_out": None, "started_at_ns": T0, "segment": "language.goals", "model": "goals",
          "provider_model_id": "gemini/x", "settings": {"temperature": 0}, "prompt_template_version": "sha256:" + "b" * 64,
          "parser_version": "passthrough", "request": {"messages": [{"role": "system", "content": "s"}], "settings": {"temperature": 0}},
          "response_raw": "{\"ok\": 1}", "cost_usd": 0.0012, "served_model": None, "answer": None, "response_truncated": False}
data = modelcallmsg.encode(RECORD)
check("a record decodes to itself, nulls and objects included", modelcallmsg.decode_record(data) == RECORD)
head = modelcallmsg.decode(data)["header"]
check("the header's stamp is the completion time, started + latency", head["stamp"]["sec"] * 10**9 + head["stamp"].get("nsec", 0) == T0 + 3_000_000_000
      and head["frame_id"] == "modelgate", head)


def _raises(f):
    try:
        f()
    except ValueError:
        return True
    return False


check("a field the table lacks is refused", _raises(lambda: modelcallmsg.encode({**RECORD, "headers": {}})))
LONE = "a\ud800b \u00e9 \u4e2d"
odd = {**RECORD, "settings": {"stop": LONE}, "request": {"messages": [{"role": "user", "content": LONE}], "settings": {}}, "answer": {"text": LONE, "n": [1.5, None]}}
check("a lone surrogate in settings, request and answer round-trips", modelcallmsg.decode_record(modelcallmsg.encode(odd)) == odd)
check("the JSON text is ASCII", all(ord(c) < 128 for c in modelcallmsg.decode(modelcallmsg.encode(odd))["answer"]))
for field, bad in (("tokens_in", 2**63), ("tokens_out", -(2**63) - 1), ("latency_ms", 2**64), ("tokens_in", True), ("tokens_in", 1.5)):
    check(f"{field} {bad!r} is refused with a ValueError", _raises(lambda f=field, b=bad: modelcallmsg.encode({**RECORD, f: b})))
check("the largest int64 is kept", modelcallmsg.decode_record(modelcallmsg.encode({**RECORD, "tokens_in": 2**63 - 1}))["tokens_in"] == 2**63 - 1)
check("a no-answer's reason survives", modelcallmsg.decode_record(modelcallmsg.encode({**RECORD, "status": "no_answer", "reason": "timeout"}))["reason"] == "timeout")

# ---- PartFollower reads a ledger with no footer, and part_entry takes it --------------------------------------------------
path = tmp / "ledger.mcap"
META = {"sensor": "modelgate", "kind": "record", "reader.program": "modelgate", "reader.version": "0.1.0", "started_at_ns": str(T0)}
fh = open(path, "wb")
w = Writer(fh, use_chunking=False)
w.start()
w.add_metadata("outpost.recording", META)
name, enc, sdata, cmeta = wire.sensor_schema({"topic": "/modelgate/calls", "schema": "outpost.ModelCall", "data": data})
cid = w.register_channel("/modelgate/calls", "protobuf", w.register_schema(name, enc, sdata), cmeta)
for i in range(3):
    w.add_message(cid, T0 + 3_000_000_000 + i, modelcallmsg.encode({**RECORD, "started_at_ns": T0 + i}), T0 + 3_000_000_000 + i)
fh.flush()
pf = mcapio.PartFollower(path)
got = pf.poll()
check("PartFollower reads the half-written file (no footer): three records, on the calls topic, with their schema",
      [g[0] for g in got] == ["/modelgate/calls"] * 3 and all(g[2]["name"] == "outpost.ModelCall" for g in got), [g[0] for g in got])
check("each record is the message the writer gave it", [modelcallmsg.decode_record(g[4])["started_at_ns"] for g in got] == [T0, T0 + 1, T0 + 2])
check("it reports no error", pf.take_errors() == [])
got_meta = pf.meta
w.finish()
fh.close()
pf2 = mcapio.PartFollower(path)
check("the finished file reads the same", len(pf2.poll()) == 3)

# ---- part_entry ------------------------------------------------------------------------------------------------------
check("the follower holds the file's metadata record", got_meta.get("outpost.recording") == META, got_meta)
entry = sensors.part_entry(path, got_meta, set())
check("part_entry takes the program from reader.program", entry["program"] == "modelgate" and entry["version"] == "0.1.0" and entry["sensor"] == "modelgate", entry)
plain = sensors.part_entry(path, {"outpost.recording": {k: v for k, v in META.items() if k != "reader.program"}}, set())
check("with no reader.program the program is outpost-sensor", plain["program"] == "outpost-sensor", plain)
empty = sensors.part_entry(path, {"outpost.recording": {**META, "reader.program": ""}}, set())
check("an empty reader.program is the default too", empty["program"] == "outpost-sensor")
check.done()
