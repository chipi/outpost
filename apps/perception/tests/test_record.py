"""The process's recording (RFC-0053 Q21, Q22, 3.5 step c3): a plain MCAP file written with the `mcap` writer and runfile's schemas, read by `PartFollower` while half written (no footer), taken by
`part_entry`, whose keys are the sensor recorder's own; both streams at their completion time.
Run: cd apps/perception && uv run python tests/test_record.py"""

import json
import re
import shutil
from pathlib import Path

from outpost_perception import record
from rig import REPO, T0, Checks, scratch
from runfile import mcapio, modelcallmsg, perceptioncontract as pc, perceptionmsg, sensors

check = Checks("PERCEPTION RECORD")
tmp = scratch("pr-")
CALL = {"contract_version": 1, "mode": "live", "status": "answer", "reason": None, "request_sha256": "a" * 64, "image_sha256": "c" * 64, "latency_ms": 3000, "tokens_in": 1500, "tokens_out": 30,
        "started_at_ns": T0, "segment": "vision.point", "model": "lite", "provider_model_id": "x", "settings": {}, "prompt_template_version": "v1", "parser_version": "p1",
        "request": {"query": {"labels": ["red cube"]}}, "response_raw": "{}", "cost_usd": 0.0036, "served_model": None, "answer": None, "response_truncated": False}
ANSWER = {"seq": 1, "status": "answer", "final": False, "captured_at_ns": T0, "answered_at_ns": T0 + 3_000_000_000, "frame_id": "oak-000001", "request_sha256": "a" * 64, "detections": [], "dropped": []}

ticks = iter(range(T0, T0 + 10**12, 10**9 // 2))
rec = record.Recording(tmp / "recordings", "vision.point", clock_ns=lambda: next(ticks))
check("a recording that is not started is not open", not rec.open and rec.path is None)
path = rec.start(max_s=60)
check("it starts: a file in the folder, named for the sensor", path.parent == tmp / "recordings" and path.name.endswith("-perception.mcap") and rec.open, path)
for bad in (0, -1):
    other = record.Recording(tmp / "other", "vision.point")
    try:
        other.start(bad)
        refused = False
    except ValueError:
        refused = True
    check(f"a max_s of {bad} is refused: a time is above 0", refused)
long = record.Recording(tmp / "long", "vision.point")
check("a search of 15 minutes is recorded: the 300 s of a sensor reader's recording are not this one's", long.start(900.0).exists())
long.stop()
try:
    rec.start()
    twice = False
except record.Refused:
    twice = True
check("a second start while it runs is refused", twice)
check("a call and an answer are written", rec.write_call(CALL) and rec.write_answer(ANSWER))
pf = mcapio.PartFollower(path)
got = pf.poll()
check("PartFollower reads the half-written file (no footer): the call and the answer, on /perception/calls and /perception/answers, with their schemas", sorted(g[0] for g in got) == ["/perception/answers", "/perception/calls"]
      and {g[2]["name"] for g in got} == {"outpost.ModelCall", "outpost.PerceptionAnswer"}, [g[0] for g in got])
check("each is logged at its completion time: the call's start and its latency, the answer's answered_at_ns", {g[0]: g[1] for g in got} == {"/perception/calls": modelcallmsg.completed_ns(CALL), "/perception/answers": ANSWER["answered_at_ns"]})
check("each is the message the writer was given, the answer conforms as recorded", modelcallmsg.decode_record(next(g[4] for g in got if g[0].endswith("calls"))) == CALL
      and perceptionmsg.decode_record(next(g[4] for g in got if g[0].endswith("answers"))) == ANSWER and pc.check_result(ANSWER, recorded=True) == [])
check("it reports no error", pf.take_errors() == [])
entry = sensors.part_entry(path, pf.meta, set())
check("part_entry takes it: sensor perception, its own program and version, both streams, at the recording's rate (none: full)", entry["sensor"] == "perception" and entry["program"] == "outpost-perception"
      and entry["version"] and entry["streams"] == ["answers", "calls"] and "rate_hz" not in entry, entry)

# the keys are the recorder's own (RFC-0052 section 2.1, change 4): every key of the metadata `part_entry` reads is one libs/sensor's recorder writes, and the others are named here
head = pf.meta["outpost.recording"]
recorder = (REPO / "libs" / "sensor" / "src" / "outpost_sensor" / "recorder.py").read_text()
literals = set(re.findall(r'"([A-Za-z_.]+)"', recorder[recorder.index("def _header"):recorder.index("def _header") + 2500]))
read_by_part_entry = {"kind", "sensor", "reader.version", "decimate_hz", "streams", "host.os"}
check("the keys part_entry reads are the sensor recorder's header's keys", read_by_part_entry <= set(head) and read_by_part_entry <= literals, (read_by_part_entry - set(head), read_by_part_entry - literals))
extra = set(head) - literals
made = record.Recording(tmp / "stand-in", "vision.point", stand_in=True)
first = made.start()
made.stop()
fake = mcapio.PartFollower(first)
fake.poll()
check("a recording made with a stand-in gateway says so in its header, and no other names the key", fake.meta["outpost.recording"].get("perception.stand_in") == "true" and "perception.stand_in" not in head,
      fake.meta["outpost.recording"])
check("the keys the recorder does not write are this program's own, and named", extra == {"reader.program", "started_at_ns", "perception.segment"}, extra)
check("kind is record, the streams a list of text", head["kind"] == "record" and json.loads(head["streams"]) == ["answers", "calls"])

out = rec.stop()
check("stop gives the counts", out["messages"] == {"calls": 1, "answers": 1} and out["path"] == str(path), out)
final = mcapio.PartFollower(path)
msgs = final.poll()
check("the finished file reads the same, with its end record", len(msgs) == 2 and "outpost.recording.end" in final.meta and final.meta["outpost.recording.end"]["reason"] == "stopped", final.meta)
check("a write after the stop is not written and says so (a call that finished after the goal)", rec.write_call(CALL) is False and rec.write_answer(ANSWER) is False)
check("stop twice is the same answer", rec.stop()["path"] == str(path))
second = rec.start()
check("a recording may start again (the next goal): another file", second != path and second.exists())
rec.stop()

shutil.rmtree(tmp, True)
check.done()
