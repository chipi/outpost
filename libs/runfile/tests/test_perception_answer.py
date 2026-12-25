"""`outpost.PerceptionAnswer` in the run format (RFC-0053 3.8.6): `answers` is in `sensors.STREAMS`, `schema_for` returns the descriptor set, and the descriptor set, the `.proto`
text and the contract's recorded result (runfile.perceptioncontract) are held equal. A result round-trips through `encode` and `decode_record`; the log time of the file's
message is the completion time and the merge takes the file (PartFollower, half-written, then `part_entry`) with `/perception/answers` beside `/perception/calls`.
Run: cd libs/runfile && uv run python tests/test_perception_answer.py"""

import atexit
import shutil
import tempfile
from pathlib import Path

from google.protobuf import descriptor_pb2
from mcap.writer import Writer

from helpers import Checks
from runfile import mcapio, modelcallmsg, perceptioncontract as pc, perceptionmsg, schemas, sensors, wire
from runfile.scratch import scratch_root

check = Checks("PERCEPTION ANSWER")
tmp = Path(tempfile.mkdtemp(prefix="perception-answer-", dir=scratch_root()))
atexit.register(shutil.rmtree, tmp, True)
PROTO = Path(__file__).resolve().parent.parent / "src" / "runfile" / "schemas" / "outpost.PerceptionAnswer.proto"
T0 = 1_798_200_000 * 10**9
F = descriptor_pb2.FieldDescriptorProto

check("answers is a stream of outpost.PerceptionAnswer", sensors.STREAMS.get("answers") == "outpost.PerceptionAnswer")
check("/perception/answers and /perception/calls are sensor channels of one sensor", sensors.channel("/perception/answers") == sensors.SensorChannel("perception", "answers", "outpost.PerceptionAnswer")
      and sensors.channel("/perception/calls").sensor == "perception")
check("schema_for names it, protobuf", schemas.schema_for("outpost.PerceptionAnswer") == ("protobuf", perceptionmsg.descriptor_set()))

fds = descriptor_pb2.FileDescriptorSet.FromString(perceptionmsg.descriptor_set())
check("the set is one file named for it, with its own Detection, Dropped, Header and Timestamp", [f.name for f in fds.file] == [perceptionmsg.FILE]
      and [m.name for m in fds.file[0].message_type] == ["PerceptionAnswer", "Detection", "Dropped", "Header", "Timestamp"])
check("the .proto text is the checked-in file's (schemas/outpost.PerceptionAnswer.proto)", perceptionmsg.proto_text() == PROTO.read_text())
msg = {m.name: m for m in fds.file[0].message_type}
fields = [f.name for f in msg["PerceptionAnswer"].field]
want = ["header", "contract_version"] + [k for k in pc.RESULT_KEYS if k != "wall_ns"] + ["reason"] + list(pc.RECORDED_KEYS)
check("the message holds the contract's recorded result, field for field (the socket's wall_ns is the log time)", sorted(fields) == sorted(want), (sorted(fields), sorted(want)))
check("the detection holds the nine keys and an optional evidence", [f.name for f in msg["Detection"].field] == list(pc.DETECTION_KEYS) + ["evidence"])
opt = {f.name for f in msg["PerceptionAnswer"].field if f.proto3_optional}
check("what the contract lets be null is optional on the wire", opt == {"reason", "captured_at_ns", "answered_at_ns", "frame_id", "request_sha256"}, opt)
check("the numbers are 1 to N with no gap", [f.number for f in msg["PerceptionAnswer"].field] == list(range(1, len(fields) + 1)))
check("the detections and dropped are repeated", all(f.label == F.LABEL_REPEATED for f in msg["PerceptionAnswer"].field if f.name in ("detections", "dropped")))

DET = {"kind": "red_cube", "x": 0.4, "y": -0.05, "radius": 0.025, "z0": 0.0, "z1": 0.05, "range_m": 0.4031, "confidence": 0.5, "source": "perception:robot-er2",
       "evidence": {"frame_id": "oak-000001", "answer_seq": 1, "captured_at_ns": T0, "request_sha256": "a" * 64, "px": [320.0, 300.0], "scored": False, "ranged_by": "depth"}}
ANSWER = {"seq": 1, "status": "answer", "final": False, "captured_at_ns": T0, "answered_at_ns": T0 + 2_000_000_000, "frame_id": "oak-000001", "request_sha256": "a" * 64,
          "detections": [DET, {**DET, "x": 1.0}], "dropped": [{"label": "lamp", "n": 2}]}
NO = {"seq": 2, "status": "unavailable", "reason": "over_budget", "final": True, "captured_at_ns": T0, "answered_at_ns": T0 + 3_000_000_000, "frame_id": "oak-000002", "request_sha256": "b" * 64,
      "detections": [], "dropped": []}
CAP = {"seq": 3, "status": "unavailable", "reason": "goal_cap", "final": True, "captured_at_ns": None, "answered_at_ns": T0 + 4_000_000_000, "frame_id": None, "request_sha256": None,
       "detections": [], "dropped": []}
for name, rec in (("an answer with two detections and a dropped label", ANSWER), ("a no-answer", NO), ("a result with no frame (the cap)", CAP)):
    check(f"{name} conforms to the contract as recorded", pc.check_result(rec, recorded=True) == [], pc.check_result(rec, recorded=True))
    check(f"{name} decodes to itself, nulls and evidence included", perceptionmsg.decode_record(perceptionmsg.encode(rec)) == rec, perceptionmsg.decode_record(perceptionmsg.encode(rec)))
head = perceptionmsg.decode(perceptionmsg.encode(ANSWER))["header"]
check("the header's stamp is the completion time", head["stamp"]["sec"] * 10**9 + head["stamp"].get("nsec", 0) == ANSWER["answered_at_ns"] and head["frame_id"] == "perception", head)
check("the contract's version is on the wire", perceptionmsg.decode(perceptionmsg.encode(ANSWER))["contract_version"] == pc.PERCEPTION_CONTRACT)
try:
    perceptionmsg.encode({**ANSWER, "extra": 1})
    refused = False
except ValueError:
    refused = True
check("a key the table lacks is refused", refused)
check("the socket's wall_ns is left off the wire (the log time is the clock)", perceptionmsg.decode_record(perceptionmsg.encode({**ANSWER, "wall_ns": 5})) == ANSWER)

# ---- one recording of both streams, PartFollower on a file with no footer, and part_entry ---------------------------------------------------------------------------------
path = tmp / "perception.mcap"
META = {"sensor": "perception", "kind": "record", "reader.program": "outpost-perception", "reader.version": "0.1.0", "started_at_ns": str(T0)}
fh = open(path, "wb")
w = Writer(fh, use_chunking=False)
w.start()
w.add_metadata("outpost.recording", META)
call = {"contract_version": 1, "mode": "live", "status": "answer", "reason": None, "request_sha256": "a" * 64, "image_sha256": "c" * 64, "latency_ms": 2000, "tokens_in": 1500, "tokens_out": 30,
        "started_at_ns": T0, "segment": "vision.point", "model": "robot-er2", "provider_model_id": "x", "settings": {}, "prompt_template_version": "v1", "parser_version": "p1",
        "request": {"query": {"labels": ["red_cube"]}}, "response_raw": "{}", "cost_usd": 0.0036, "served_model": None, "answer": None, "response_truncated": False}
chans = {}
for topic, schema, data in (("/perception/calls", "outpost.ModelCall", modelcallmsg.encode(call)), ("/perception/answers", "outpost.PerceptionAnswer", perceptionmsg.encode(ANSWER))):
    name, enc, sdata, cmeta = wire.sensor_schema({"topic": topic, "schema": schema, "data": data})
    chans[topic] = w.register_channel(topic, "protobuf", w.register_schema(name, enc, sdata), cmeta)
done = ANSWER["answered_at_ns"]
w.add_message(chans["/perception/calls"], done, modelcallmsg.encode(call), done)
w.add_message(chans["/perception/answers"], done, perceptionmsg.encode(ANSWER), done)
fh.flush()
pf = mcapio.PartFollower(path)
got = pf.poll()
check("PartFollower reads the half-written file: a call and an answer, each with its schema", sorted(g[0] for g in got) == ["/perception/answers", "/perception/calls"]
      and {g[2]["name"] for g in got} == {"outpost.ModelCall", "outpost.PerceptionAnswer"}, [g[0] for g in got])
check("the answer is the message the writer gave it, at its completion time", perceptionmsg.decode_record(next(g[4] for g in got if g[0].endswith("answers"))) == ANSWER
      and all(g[1] == done for g in got))
check("it reports no error", pf.take_errors() == [])
entry = sensors.part_entry(path, pf.meta, set())
check("part_entry names the program and the sensor, and takes the file", entry["program"] == "outpost-perception" and entry["sensor"] == "perception" and entry["version"] == "0.1.0", entry)
w.finish()
fh.close()
check("the finished file reads the same", len(mcapio.PartFollower(path).poll()) == 2)
check.done()
