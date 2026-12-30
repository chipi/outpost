"""The perception seam (RFC-0053 3.2, RFC-0058 step a2): the Unix socket a navigator asks for the latest finished ask. One result, two carriers: what the socket serves is what the recording
holds, and `check_perception` passes on every row the stand-in can be driven to. It gives no picture (an unknown-method error), nothing of a goal that has ended, and only its owner may open it.
The model is the gateway's fake provider and the face a stand-in socket.
Run: cd apps/perception && uv run python tests/test_seam.py"""

import dataclasses
import stat
import time

from outpost_modelgate import Gateway
from rig import PROFILE, Checks, Face, fakes, points, scratch
from runfile import jsonrpc, mcapio, perceptioncontract as pc, perceptionmsg

from outpost_perception import ask, config, record, seam

check = Checks("PERCEPTION SEAM")
tmp = scratch("sm-")
cfg = dataclasses.replace(config.load(PROFILE), moving_period_s=9.0)
KEY = fakes.KEY


def answers(path):
    got = mcapio.PartFollower(path).poll()
    return [perceptionmsg.decode_record(g[4]) for g in got if g[0].endswith("/answers")]


class Rig:
    def __init__(self, name, respond, **face_kw):
        self.dir = tmp / name
        self.dir.mkdir()
        self.provider, self.face = fakes.FakeProvider(respond), Face(self.dir / "f.sock", **face_kw)
        self.recording = record.Recording(self.dir / "rec", cfg.segment)
        self.recording.start()
        self.asker = ask.Asker(cfg, self.dir / "f.sock", Gateway(fakes.registry(self.provider.url)), KEY, self.recording)
        self.path = self.dir / "p.sock"
        self.server = seam.Server(self.path, cfg, self.asker).start()
        self.client = jsonrpc.Client(self.path)

    def close(self):
        self.client.close()
        self.server.stop()
        self.face.close()
        self.provider.close()


def good(*items):
    return lambda *a: fakes.reply(payload=fakes.chat(points(*items)))


r = Rig("a", good(("red cube", 320, 240)))
check("before any ask: conforms, seq 0, unavailable, starting", pc.check_perception(r.client.call) == [] and r.client.call("perception.detect")["reason"] == "starting", pc.check_perception(r.client.call))
hello, info = r.client.call("hello"), r.client.call("perception.info")
check("hello names the program, the contract and the vocabulary's kinds (what a detection's `kind` says)", hello["contract"] == pc.PERCEPTION_CONTRACT and hello["labels"] == list(cfg.vocabulary), hello)
check("perception.info is the profile's four values, and no budget before a call has returned one", info == {"period_s": cfg.period_s, "range_m": cfg.range_m, "max_answer_age_s": cfg.max_answer_age_s,
      "segment": cfg.segment, "budget": None}, info)
check("the socket is its owner's only", stat.S_IMODE(r.path.stat().st_mode) == 0o600, oct(r.path.stat().st_mode))
r.client.call("perception.pace", {"moving": True})
check("told that the robot drives, the process asks at the longer period", r.asker.moving is True and r.asker.delay_s() == cfg.moving_period_s > cfg.period_s, r.asker.delay_s())
for bad in ({}, {"moving": 1}, {"moving": True, "period_s": 0.1}):
    try:
        got = r.client.call("perception.pace", bad)
    except jsonrpc.RpcError as exc:
        got = exc
    check(f"perception.pace {bad} is refused, and changes nothing", isinstance(got, jsonrpc.RpcError) and r.asker.moving is True, got)
other = jsonrpc.Client(r.path)
other.call("hello")
other.close()
time.sleep(0.2)
check("a connection that said nothing of the pace leaves it as it is", r.asker.moving is True)
other = jsonrpc.Client(r.path)
other.call("perception.pace", {"moving": True})
other.close()
del other           # the client's file object holds the connection open until it goes, as it does when a navigator's process ends
end = time.monotonic() + 5
while r.asker.moving and time.monotonic() < end:
    time.sleep(0.02)
check("a navigator that leaves while driving leaves the standing pace behind it", r.asker.moving is False)
kept = jsonrpc.Client(r.path)
kept.call("perception.pace", {"moving": True})
kept.close()        # and its object is still held, as a goal that has ended holds its link: closing is what ends the connection
end = time.monotonic() + 5
while r.asker.moving and time.monotonic() < end:
    time.sleep(0.02)
check("a goal that ended while driving leaves the standing pace to the next one, its link's object still held", r.asker.moving is False)
for method in ("picture", "camera.image", "camera.detect", "camera.info", "record.start"):
    try:
        got = r.client.call(method)
    except jsonrpc.RpcError as exc:
        got = exc.code
    check(f"{method} is no method of it: a navigator gets no picture and no control here (ADR-0022)", got == jsonrpc.METHOD_NOT_FOUND, got)

r.asker.ask_once()
first, again = r.client.call("perception.detect"), r.client.call("perception.detect")
check("after an ask: the answer, seq 1, the red cube, and the seam conforms", first["seq"] == 1 and [d["kind"] for d in first["detections"]] == ["red_cube"] and pc.check_perception(r.client.call) == [], first)
check("asked again it is the same answer, with this request's own clock", {**again, "wall_ns": 0} == {**first, "wall_ns": 0} and again["wall_ns"] > first["wall_ns"] >= first["answered_at_ns"], (first["wall_ns"], again["wall_ns"]))
r.asker.ask_once()
served = [first, r.client.call("perception.detect")]
r.asker.stop()
kept = answers(r.recording.path)
check("one result, two carriers: each answer served is the answer recorded, but for the socket's clock and the recording's frame and hash",
      [{k: v for k, v in s.items() if k != "wall_ns"} for s in served] == [{k: v for k, v in x.items() if k not in pc.RECORDED_KEYS} for x in kept], (served, kept))
after = r.client.call("perception.detect")
check("after the goal's end the seam is `starting` again: the next goal's navigator is never given the last goal's answer", after["seq"] == 0 and after["reason"] == "starting" and after["detections"] == []
      and pc.check_perception(r.client.call) == [], after)
r.close()
check("a stopped seam takes its socket with it", not r.path.exists())

rows = {"timeout or broken reply": (lambda *a: fakes.reply(payload=fakes.chat("not json")), {}), "no camera": (good(), {"unavailable": "no_camera"})}
for name, (respond, kw) in rows.items():
    r = Rig(name.split()[0], respond, **kw)
    r.asker.ask_once()
    got = r.client.call("perception.detect")
    check(f"{name}: unavailable with a reason, no detection, and the seam conforms", got["status"] == "unavailable" and got["seq"] == 1 and got["detections"] == [] and pc.check_perception(r.client.call) == [], got)
    r.asker.stop()
    r.close()

r = Rig("stale", good())
r.client.close()
r.server.stop()
r.path.write_text("")
r.server = seam.Server(r.path, cfg, r.asker).start()
r.client = jsonrpc.Client(r.path)
check("a file a killed process left at the path is replaced", r.client.call("hello")["name"] == "outpost-perception")
r.close()
# ---- a thing too near for the depth camera is told only to a navigator that asks for it ----
naming = dataclasses.replace(cfg, unlisted={"radius_m": 0.08, "z0": 0.0, "z1": 0.3}, range_min_m=0.8)       # the OAK-D Lite's of ev3-base-oak
r = Rig("near", good(("ball", 320, 258)), depth_mm=0)
r.asker.cfg = naming
r.asker.begin(names=["ball"])
r.asker.ask_once()
plain, asked = r.client.call("perception.detect"), r.client.call("perception.detect", {"too_near": True})
check("hello says that it can be asked for, and the contract's number stays: a navigator that does not know it goes on as before", r.client.call("hello").get("also") == ["too_near"] and pc.PERCEPTION_CONTRACT == 2)
check("one that does not ask gets the answer it always got", set(plain) == set(pc.RESULT_KEYS) and plain["detections"] == [] and pc.check_result(plain) == [], plain)
check("one that asks gets the direction beside it", [n["kind"] for n in asked.get("too_near", ())] == ["ball"] and pc.check_result(asked) == [], asked)
r.asker.pace(True)
r.asker.ask_once()
check("a picture taken while driving claims nothing: the camera tips when the robot brakes", r.client.call("perception.detect", {"too_near": True}).get("too_near") == [], r.client.call("perception.detect", {"too_near": True}))
r.asker.pace(False)
r.asker.stop()
r.close()

check.done()
