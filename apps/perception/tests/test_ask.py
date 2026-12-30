"""One ask and the loop (RFC-0053 3.2's reason table, 3.8.5, 3.9, Q27): the asker is driven through every row of the table against the gateway's fake provider on 127.0.0.1 and a stand-in image
socket; each result conforms to the contract as recorded, `final` is as the table says, the cap is the goal's time over the period under the profile's ceiling, one ask is in flight at a time, and a call
in flight at the goal's end is written `goal_ended` and abandoned. No real model, no render.
Run: cd apps/perception && uv run python tests/test_ask.py"""

import argparse
import copy
import dataclasses
import hashlib
import json
import shutil
import struct
import threading
import time
import types
import zlib
from pathlib import Path

from outpost_modelgate import Gateway
from outpost_perception import ask, cli, colour, config, control, gatewayconf, record, runclock
from rig import HEIGHT, PROFILE, REPO, T0, WIDTH, Checks, Face, fakes, points, scratch
from runfile import mcapio, modelcallmsg, perceptioncontract as pc, perceptionmsg, profile, steppedclock

check = Checks("PERCEPTION ASK")
tmp = scratch("pa-")
cfg = config.load(PROFILE)
KEY = fakes.KEY
SCENE_NAMES = ("stair_1", "kitchen_table", "red_box_7")       # a scene file's own names: they may never reach a request


def read(path):
    """The recording's messages: ([call records], [answers])."""
    got = mcapio.PartFollower(Path(path)).poll()
    return ([modelcallmsg.decode_record(g[4]) for g in got if g[0].endswith("/calls")], [perceptionmsg.decode_record(g[4]) for g in got if g[0].endswith("/answers")])


class Rig:
    """A provider (what it replies is `respond`), a face, a recording and an asker; `with` closes them."""

    def __init__(self, name, respond, face_kw=None, config=cfg, timeout_s=None, gateway=None, keep_frames=None, keep_depth=False, run_clock=None):
        self.dir = tmp / name
        self.dir.mkdir()
        self.provider = fakes.FakeProvider(respond)
        self.face = Face(self.dir / "f.sock", **(face_kw or {}))
        reg = fakes.registry(self.provider.url, **({"timeout_s": {"vision": timeout_s}} if timeout_s else {}))
        self.registry = reg
        self.recording = record.Recording(self.dir / "rec", config.segment, **({"clock_ns": run_clock.time_ns, "stepped": True} if run_clock else {}))
        self.recording.start()
        self.gateway = gatewayconf.gateway_for(reg, run_clock) if gateway is None else gateway(reg)
        self.asker = ask.Asker(config, self.dir / "f.sock", self.gateway, KEY, self.recording, keep_frames=keep_frames, keep_depth=keep_depth, run_clock=run_clock)

    def close(self):
        self.recording.stop()
        self.face.close()
        self.provider.close()

    def messages(self):
        self.recording.stop()
        return read(self.recording.path)


def good(*items):
    return lambda *a: fakes.reply(payload=fakes.chat(points(*items)))


# ---- an answer ----------------------------------------------------------------------------------------------------------------------------------
r = Rig("answer", good(("red cube", 320, 240), ("lamp", 10, 10)))
res = r.asker.ask_once()
check("an answer: status answer, seq 1, not final, one detection of the vocabulary and the lamp dropped", res["status"] == "answer" and res["seq"] == 1 and res["final"] is False
      and [d["kind"] for d in res["detections"]] == ["red_cube"] and res["dropped"] == [{"label": "lamp", "n": 1}] and "reason" not in res, res)
check("the capture is the face's, and the answer is later", res["captured_at_ns"] == T0 + 3_000_000_000 and res["answered_at_ns"] >= res["captured_at_ns"])
calls, answers = r.messages()
check("the result conforms to the contract as the socket would serve it and as the recording holds it", pc.check_result(res) == [] and pc.check_result(answers[0], recorded=True) == [], pc.check_result(answers[0], recorded=True))
check("the call record and the answer are in the recording, tied by the request's hash and the frame", len(calls) == 1 and len(answers) == 1 and answers[0]["request_sha256"] == calls[0]["request_sha256"]
      and answers[0]["frame_id"] == "oak-000001" and answers[0]["detections"][0]["evidence"]["request_sha256"] == calls[0]["request_sha256"], answers)
check("the call is live, of the vision segment, and its request holds the labels the vocabulary names", calls[0]["mode"] == "live" and calls[0]["segment"] == "vision.point"
      and calls[0]["request"]["query"]["labels"] == ["red cube", "blue ball"], calls[0]["request"])
body = json.dumps(r.provider.requests[0][2])
check("the prompt carries the labels and nothing of the scene (3.8.5 rule 3): no scene name is in what was sent or recorded", not any(n in body or n in json.dumps(calls[0]) for n in SCENE_NAMES)
      and "red cube" in body)
check("the key is in no record of the file", KEY.encode() not in Path(r.recording.path).read_bytes() and KEY not in json.dumps(calls[0]))
check("the counters", r.asker.counts["asks"] == 1 and r.asker.counts["answers"] == 1 and r.asker.counts["live_calls"] == 1 and r.asker.counts["calls"] == 1, r.asker.counts)
r.face.close(); r.provider.close()

# ---- the reason table: every row ---------------------------------------------------------------------------------------------------------------
BUDGET = lambda *a: fakes.reply(status=429, payload=fakes.BUDGET_429)
ROWS = [
    ("timeout", lambda *a: fakes.reply(payload=fakes.chat(points()), delay=1.5), {}, 0.3, "timeout", False),
    ("parse_failure", lambda *a: fakes.reply(payload=fakes.chat("I see a cube on the left.")), {}, None, "parse_failure", False),
    ("unavailable", lambda *a: fakes.reply(status=503, payload={}), {}, None, "unavailable", False),
    ("over_budget", BUDGET, {}, None, "over_budget", True),
    ("no_frame (the face has a render failure)", good(), {"unavailable": "render_failed"}, None, "no_frame", False),
    ("no_camera", good(), {"unavailable": "no_camera"}, None, "no_camera", True),
    ("refused (a frame that is not the simulator's)", good(), {"origin": "real"}, None, "refused", False),
]
for name, respond, face_kw, timeout_s, reason, final in ROWS:
    r = Rig(f"row-{reason}-{final}", respond, face_kw, timeout_s=timeout_s)
    res = r.asker.ask_once()
    calls, answers = r.messages()
    check(f"{name}: unavailable, reason {reason}, final {final}, no detections, seq 1", res["status"] == "unavailable" and res["reason"] == reason and res["final"] is final and res["detections"] == []
          and res["seq"] == 1, res)
    check(f"{name}: the result conforms and is the one message of the answers", pc.check_result(res) == [] and pc.check_result(answers[0], recorded=True) == [] and len(answers) == 1
          and answers[0]["reason"] == reason, answers)
    gateway_called = reason not in ("no_frame", "no_camera", "refused")
    check(f"{name}: {'a' if gateway_called else 'no'} call record, and the model {'was' if gateway_called else 'was not'} reached", len(calls) == int(gateway_called) and len(r.provider.requests) == int(gateway_called),
          (len(calls), len(r.provider.requests)))
    if reason == "over_budget":
        check("over_budget is final: the loop makes no further ask", r.asker.ask_once() is None)
    r.face.close(); r.provider.close()

# a diagnostic: the frames sent are kept under their image_sha256, byte for byte; with no folder named, nothing is written
r = Rig("keep", good(("red cube", 320, 240)), keep_frames=tmp / "frames")
r.asker.ask_once()
r.asker.ask_once()
calls, _ = r.messages()
kept = sorted(p.name for p in (tmp / "frames").iterdir())
check("keep_frames: one file per distinct image, named by the call record's image_sha256, holding the bytes the face gave (hash equal)",
      kept == sorted({f"{c['image_sha256']}.png" for c in calls}) and all(hashlib.sha256((tmp / "frames" / n).read_bytes()).hexdigest() == n.split(".")[0] for n in kept), (kept, [c["image_sha256"] for c in calls]))
r.face.close(); r.provider.close()
# ... and, when asked, each frame's depth beside it as `<image_sha256>.depth.png`, a 16-bit greyscale PNG of the millimetres (the Face's depth is 500 everywhere)
r = Rig("keepdepth", good(("red cube", 320, 240)), keep_frames=tmp / "frames-d", keep_depth=True)
r.asker.ask_once()
calls, _ = r.messages()
depth_png = (tmp / "frames-d" / f"{calls[0]['image_sha256']}.depth.png").read_bytes() if calls and (tmp / "frames-d" / f"{calls[0]['image_sha256']}.depth.png").exists() else b""
ihdr = struct.unpack(">IIBBBBB", depth_png[16:29]) if depth_png else None
parts, pos = [], 8
while depth_png and pos < len(depth_png):
    n, kind = struct.unpack(">I4s", depth_png[pos:pos + 8])
    parts += [depth_png[pos + 8:pos + 8 + n]] if kind == b"IDAT" else []
    pos += 12 + n
idat = zlib.decompress(b"".join(parts)) if parts else b""
check("keep_depth: `<image_sha256>.depth.png` is beside the frame, a 16-bit greyscale PNG at the frame's size whose samples are the face's millimetres",
      ihdr is not None and ihdr[2:5] == (16, 0, 0) and ihdr[:2] == (WIDTH, HEIGHT) and len(idat) == (WIDTH * 2 + 1) * HEIGHT
      and struct.unpack(">H", idat[1:3])[0] == 500 and struct.unpack(">H", idat[-2:])[0] == 500, (ihdr, len(idat)))
r.face.close(); r.provider.close()
r = Rig("nokeep", good(("red cube", 320, 240)))
r.asker.ask_once()
check("with no keep_frames nothing is kept", r.asker.keep_frames is None and not (tmp / "nokeep" / "frames").exists())
r.face.close(); r.provider.close()

# a refusal is final only after three in a row
r = Rig("refused3", good(), {"origin": "recorded"})
seen = [r.asker.ask_once() for _ in range(3)]
check("refused is not final the first and second time, and is the third in a row", [s["final"] for s in seen] == [False, False, True] and [s["seq"] for s in seen] == [1, 2, 3], seen)
check("a recorded frame is never sent: the model was not reached", r.provider.requests == [])
r.face.close(); r.provider.close()

# cache_miss: replay mode is never used by the live loop, so a miss here is a bug, reported and not retried
class Replay:
    def __init__(self, reg):
        self.real = Gateway(reg)

    def call(self, request, **kw):
        return self.real.call({**request, "mode": "replay"}, **kw)

    def goal_ended(self, *a, **kw):
        return self.real.goal_ended(*a, **kw)


r = Rig("cache", good(), gateway=Replay)
res = r.asker.ask_once()
check("cache_miss: unavailable, final (a bug, not retried)", res["status"] == "unavailable" and res["reason"] == "cache_miss" and res["final"] is True and r.provider.requests == [], res)
r.face.close(); r.provider.close()

# the goal's end of asking: the cap
r = Rig("cap", good(("red cube", 320, 240)))
r.asker.begin(max_s=7.0)
check("the cap is the goal's time over the period: 7 s at 3 s is 2 asks", r.asker.cap == 2 and r.asker.latest["reason"] == "starting" and r.asker.latest["seq"] == 0)
first, second, third = r.asker.ask_once(), r.asker.ask_once(), r.asker.ask_once()
check("two asks, then goal_cap: unavailable, final, no frame, no call", [x["status"] for x in (first, second, third)] == ["answer", "answer", "unavailable"] and third["reason"] == "goal_cap" and third["final"]
      and third["captured_at_ns"] is None and r.asker.counts["calls"] == 2 and r.asker.ask_once() is None, third)
r.asker.begin(max_s=None)
check("a goal with no time named has no such cap", r.asker.cap is None)
r.asker.begin(max_s=10_000.0)
check("... and a long goal is asked for as long as it lasts: nothing of the robot's cuts it", r.asker.cap == 3333)
check("a new goal starts the counters at 0", r.asker.seq == 0 and r.asker.final is None and r.asker.counts["asks"] == 0)
r.face.close(); r.provider.close()

# backoff: the period doubled per `unavailable` in a row, at most 10 periods; any other result resets it
r = Rig("backoff", lambda *a: fakes.reply(status=503, payload={}))
delays = []
for _ in range(6):
    r.asker.ask_once()
    delays.append(r.asker.delay_s())
check("after unavailable the period doubles per failure in a row, capped at ten periods", delays == [6.0, 12.0, 24.0, 30.0, 30.0, 30.0], delays)
r.provider.respond = good(("red cube", 320, 240))
r.asker.ask_once()
check("an answer resets it", r.asker.delay_s() == cfg.period_s)
r.face.close(); r.provider.close()

# ---- the loop: one ask in flight, start to start -----------------------------------------------------------------------------------------------
live = {"now": 0, "max": 0}
lock = threading.Lock()


def slow(*a):
    with lock:
        live["now"] += 1
        live["max"] = max(live["max"], live["now"])
    time.sleep(0.5)
    with lock:
        live["now"] -= 1
    return fakes.reply(payload=fakes.chat(points(("red cube", 320, 240))))


quick = dataclasses.replace(cfg, period_s=0.1)
r = Rig("loop", slow, config=quick)
loop = ask.Loop(r.asker)
loop.start()
time.sleep(2.3)
out = loop.stop()
check("a model slower than the period is never asked twice at once: the effective period is its latency", live["max"] == 1 and 3 <= r.asker.counts["calls"] <= 5, (live, r.asker.counts))
check("the loop's stop gives the file whole and what the goal did", Path(out["path"]).exists() and out["perception"]["answers"] == r.asker.counts["answers"] and out["perception"]["final"] is None, out)
r.face.close(); r.provider.close()

# the pace (contract 2): fewer asks while the robot drives, one at once when it comes to a stand, and the next goal starts as it was left
r = Rig("paces", good(("red cube", 320, 240)), config=dataclasses.replace(cfg, period_s=0.3, moving_period_s=1.5))
check("a loop nobody has told anything asks at period_s", r.asker.delay_s() == 0.3)
r.asker.pace(True)
check("... and at moving_period_s once told the robot drives", r.asker.delay_s() == 1.5)
loop = ask.Loop(r.asker)
loop.start()
time.sleep(1.2)
driving = r.asker.counts["asks"]
r.asker.pace(False)
time.sleep(0.2)
stood = r.asker.counts["asks"]
time.sleep(1.0)
check("driving 1.2 s: one ask; the stand is looked from at once, not when the long wait is over; then the short period again", driving == 1 and stood == 2 and 4 <= r.asker.counts["asks"] <= 6,
      (driving, stood, r.asker.counts["asks"]))
r.asker.pace(True)
t = time.monotonic()
loop.stop()
loop._thread.join(2)
check("a goal that ends in the long wait ends at once", not loop._thread.is_alive() and time.monotonic() - t < 1.0)
r.face.close(); r.provider.close()

# an answer that comes back after its goal, when the next goal runs already (goals follow each other in seconds, a call may take a minute)
r = Rig("late", lambda *a: fakes.reply(payload=fakes.chat(points(("red cube", 320, 240))), delay=1.0))
first = ask.Loop(r.asker)
first.start()
time.sleep(0.3)
first.stop()
r.recording.start()
r.asker.begin()
first._thread.join(5)
_, answers = r.messages()
check("an answer that comes back when the next goal runs is not that goal's: no result, no record, no count", r.asker.served()["seq"] == 0 and answers == [] and r.asker.counts["calls"] == 0,
      (r.asker.served(), len(answers), r.asker.counts))
r.face.close(); r.provider.close()

# a stepped run (RFC-0062): the clock stands while the model works, and its answer arrives the profile's delay later, however long the model really took
def stepped(name, really_s, drive=None):
    """Seven seconds of a goal on a served clock: the simulated second of each request, and of each answer as a navigator that looks every 0.1 s sees it."""
    served = steppedclock.SteppedClock()
    server = steppedclock.serve(tmp / f"{name}.sock", served)
    clock, asked, seen = runclock.RunClock(tmp / f"{name}.sock"), [], []

    def respond(*a):
        asked.append(round(served.monotonic() - 1000.0, 3))
        return fakes.reply(payload=fakes.chat(points(("red cube", 320, 240))), delay=really_s)

    r = Rig(name, respond, config=dataclasses.replace(cfg, period_s=3.0, moving_period_s=9.0, answer_delay_s=1.84), run_clock=clock)
    served.expect("navigator")
    served.join("navigator")
    loop = ask.Loop(r.asker)
    loop.start()
    for n in range(70):
        served.sleep(0.1)
        if (seq := r.asker.served()["seq"]) > len(seen):
            seen.append(round(served.monotonic() - 1000.0, 3))
        if drive and n in drive:
            r.asker.pace(drive[n])
    began = time.monotonic()
    out = loop.stop()
    took = time.monotonic() - began
    served.sleep(2.0)
    loop._thread.join(5)
    served.leave()
    calls, answers = r.messages()
    ended = not loop._thread.is_alive()
    r.face.close(); r.provider.close(); server.shutdown(); server.server_close()
    return {"asked": asked, "seen": seen, "answers": [(a["seq"], a["answered_at_ns"]) for a in answers], "calls": [(c["started_at_ns"], c["latency_ms"], c.get("reason")) for c in calls]}, ended, took, out


quickly, ended, took, out = stepped("st-quick", 0.0)
slowly, ended2, _, out2 = stepped("st-slow", 0.7)
check("stepped: asks at 0, 3 and 6 s of the clock, each answer 1.84 s after its ask, and the one still out at the goal's end is goal_ended", quickly["asked"] == [0.0, 3.0, 6.0] and quickly["seen"] == [1.9, 4.9]
      and [c[1:] for c in quickly["calls"]] == [(1840, None), (1840, None), (1000, "goal_ended")], quickly)
check("... and a model that really takes 0.7 s longer changes nothing of it", slowly == quickly and out2["perception"]["real_call_s"] > 1.2, (slowly, out2))
check("... and the goal's end is not waited for, and its thread ends", ended and ended2 and took < 0.25, (ended, ended2, took))
paced, _, _, _ = stepped("st-pace", 0.0, drive={5: True, 49: False})
check("... driving, the next ask waits for the longer period; at a stand it is due at once", len(paced["asked"]) == 2 and paced["asked"][0] == 0.0 and 5.0 <= paced["asked"][1] <= 5.05, paced["asked"])
try:
    cli.build(argparse.Namespace(profile=PROFILE, clock=tmp / "none.sock", state=tmp, image_socket=tmp / "none", stand_in=True), Rig("st-none", good()).registry, KEY)
    said = ""
except config.ConfigError as exc:
    said = str(exc)
check("a stepped run of a profile that does not say how long an answer takes is refused", "answer_delay_s" in said, said)

# a final result ends the loop by itself
r = Rig("loopfinal", BUDGET, config=quick)
loop = ask.Loop(r.asker)
loop.start()
loop._thread.join(5)
check("a final result ends the loop's asking", not loop._thread.is_alive() and r.asker.final == "over_budget" and len(r.provider.requests) == 1, r.asker.final)
loop.stop()
r.face.close(); r.provider.close()

# an ask that raises (the process's own bug) ends the loop, and the recording says so: a goal must not read as one whose model went quiet
r = Rig("loopraises", good(("red cube", 320, 240)), config=quick)


def broken(*a, **k):
    raise RuntimeError("a bug of ours")


r.asker.gateway.call = broken
loop = ask.Loop(r.asker)
loop.start()
loop._thread.join(5)
latest = dict(r.asker.latest)
out = loop.stop()
_, answers = read(out["path"])
check("an ask that raises ends the loop with a final no-answer, in the recording and in what the goal did", not loop._thread.is_alive() and latest["status"] == "unavailable" and latest["final"] is True
      and [(a["status"], a["reason"], a["final"]) for a in answers] == [("unavailable", "unavailable", True)] and out["perception"]["final"] == "unavailable", (latest, answers, out["perception"]))
r.face.close(); r.provider.close()

# ---- Q27: a call in flight at record.stop ------------------------------------------------------------------------------------------------------
sent = threading.Event()


def hang(*a):
    sent.set()
    time.sleep(2.0)
    return fakes.reply(payload=fakes.chat(points(("red cube", 320, 240))))


r = Rig("goalended", hang, config=quick)
loop = ask.Loop(r.asker)
loop.start()
check("the model was asked", sent.wait(5))
t = time.monotonic()
out = loop.stop()
took = time.monotonic() - t
check("record.stop does not wait for the call's timeout", took < 1.0, took)
calls, answers = read(out["path"])
check("the call in flight is written, no-answer, reason goal_ended, and there is no answer for it", [c["reason"] for c in calls] == ["goal_ended"] and calls[0]["status"] == "no_answer" and answers == [], (calls, answers))
spent = out["perception"]
check("... and what it may cost is counted: the provider can still bill it", (spent["calls"], spent["live_calls"], spent["unpriced"], spent["cost_usd"]) == (1, 1, 1, ask.PRICE_ASSUMED_USD), spent)
check("the abandoned call is billed to no goal: its record's time is the stop's, after its start", modelcallmsg.completed_ns(calls[0]) >= calls[0]["started_at_ns"])
size = Path(out["path"]).stat().st_size
time.sleep(2.2)
check("the late reply is not written: the closed file does not grow", Path(out["path"]).stat().st_size == size and r.asker.counts["answers"] == 0 and r.asker.latest["seq"] == 0)
r.face.close(); r.provider.close()

# ---- the goal's money: `mission_budget`, before the call that would go over it ---------------------------------------------------------------------
def priced(*prices):
    left = list(prices)

    def reply(*a):
        p = left.pop(0) if len(left) > 1 else left[0]
        return fakes.reply(payload=fakes.chat(points(("red cube", 320, 240))), headers={} if p is None else {"x-litellm-response-cost": str(p)})
    return reply


for name, prices, usd, asks, spent, last in (
        ("a price a reply names is what counts", (0.004,), 0.02, 5, 0.02, "mission_budget"),
        ("the dearest call so far is what the next is taken to cost", (0.002, 0.009, 0.002), 0.02, 3, 0.013, "mission_budget"),
        ("a free model is never cut", (0.0,), 0.02, 8, 0.0, None),
        ("a reply that names no price counts at the assumed one, never as free", (None,), 0.035, 3, 0.03, "mission_budget"),
        ("nothing left: not one call", (0.004,), 0.0, 0, 0.0, "mission_budget")):
    r = Rig("usd-" + str(abs(hash(name)) % 10**6), priced(*prices))
    r.asker.begin(max_usd=usd)
    got = [r.asker.ask_once() for _ in range(8)]
    got = [g for g in got if g is not None]
    check(f"money: {name}", r.asker.counts["calls"] == asks and abs(r.asker.counts["cost_usd"] - spent) < 1e-9 and r.asker.final == last and pc.check_result(got[-1]) == [], (r.asker.counts, r.asker.final))
    r.close()

for name, prices, usd, asks, spent, last in (
        ("a model the installation says is free and whose replies name no price is never cut (LiteLLM leaves the header out at a price of 0)", (None,), 0.02, 8, 0.0, None),
        ("one said to be free whose reply names a price is counted at it, and cut", (None, 0.009), 0.02, 3, 0.018, "mission_budget")):
    r = Rig("free-" + str(abs(hash(name)) % 10**6), priced(*prices))
    r.asker.free = True
    r.asker.begin(max_usd=usd)
    for _ in range(8):
        r.asker.ask_once()
    check(f"money: {name}", r.asker.counts["calls"] == asks and abs(r.asker.counts["cost_usd"] - spent) < 1e-9 and r.asker.final == last, (r.asker.counts, r.asker.final))
    r.close()

r = Rig("free-cap", priced(None))
r.asker.free = True
r.asker.begin(max_s=3 * cfg.period_s, max_usd=0.02)
for _ in range(8):
    r.asker.ask_once()
check("a free model's goal still ends its asks: its time over the period", r.asker.counts["calls"] == 3 and r.asker.final == "goal_cap", (r.asker.counts, r.asker.final))
r.close()
for free, max_s, refused in ((True, None, True), (True, 60.0, False), (False, None, False)):
    made = []
    ctl = control.Control(types.SimpleNamespace(start=lambda s: "x"), lambda *a: made.append(a) or types.SimpleNamespace(start=lambda: None), free=free)
    try:
        ctl.start({"max_usd": 0.5, "max_s": max_s})
        said = None
    except Exception as exc:
        said = str(exc)
    check(f"a goal with {'no time' if max_s is None else 'a time'} on a {'free' if free else 'priced'} model is {'refused: nothing would end its asks' if refused else 'started'}", (said is not None) == refused and bool(made) != refused, said)

# ---- the colour at the point (colour.py): a grey object a model calls blue is no blue cube ----------------------------------------------------------
def painted(squares, half=6, filtered=False):
    """The picture as the image face writes it: grey, with a square of `rgb` round each `(x, y, rgb)`."""
    lines = [bytearray(bytes((120, 118, 116)) * WIDTH) for _ in range(HEIGHT)]
    for x, y, rgb in squares:
        for row in range(y - half, y + half + 1):
            lines[row][3 * (x - half):3 * (x + half + 1)] = bytes(rgb) * (2 * half + 1)
    raw = b"".join((b"\1" if filtered else b"\0") + bytes(line) for line in lines)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", WIDTH, HEIGHT, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


BLUE, RED = (30, 70, 200), (200, 25, 20)
hued = dataclasses.replace(cfg, vocabulary={**cfg.vocabulary, "red_cube": {**cfg.vocabulary["red_cube"], "hue_deg": [[0, 18], [342, 360]]}},
                           colour={"window_px": 9, "saturation_min": 0.45, "value_min": 0.08, "share_min": 0.2})
said = good(("red cube", 200, 300), ("red cube", 400, 300), ("blue ball", 500, 300))
shown = painted([(200, 300, RED), (400, 300, BLUE)])
for name, config_, picture, want in (("hued", hued, shown, 1), ("plain", cfg, shown, 2), ("unread", hued, painted([(200, 300, RED)], filtered=True), 2)):
    r = Rig(f"colour-{name}", said, face_kw={"data": picture}, config=config_)
    res = r.asker.ask_once()
    reds = [d for d in res["detections"] if d["kind"] == "red_cube"]
    others = [d for d in res["detections"] if d["kind"] == "blue_ball"]
    if name == "hued":
        check("a red cube on red is kept and one on blue is not a detection: it is in `dropped` with why; a kind with no hue is not checked", len(reds) == want and reds[0]["evidence"]["px"] == [200, 300]
              and len(others) == 1 and res["dropped"] == [{"label": "red cube: not that colour at its point", "n": 1}] and pc.check_result(res) == [], res)
        check("... and the recording holds the drop", r.messages()[1][0]["dropped"] == res["dropped"])
    else:
        check(f"{'a profile with no hues checks none' if name == 'plain' else 'a picture the check cannot read drops nothing'}", len(reds) == want and len(others) == 1 and res["dropped"] == [], res)
    r.close()

# a thing's small picture (RFC-0066 section 11): cut from the frame that was asked about, named by its checksum in the sighting
r = Rig("pictures", good(("red cube", 200, 300), ("blue ball", 500, 300), ("red cube", 1, 300)), face_kw={"data": painted([(200, 300, RED)])}, config=cfg)
res = r.asker.ask_once()
whole, side = [[d for d in res["detections"] if bool(d["evidence"].get("cut")) == c] for c in (False, True)]
named = [d["evidence"]["picture"] for d in whole]
check("each thing seen whole names its picture and how wide it is in it; one cut by the frame's side has none", len(named) == 2 and len(side) == 1 and "picture" not in side[0]["evidence"]
      and all(set(p) == {"sha256", "px"} and p["px"] > 0 for p in named) and pc.check_result(res) == [], res["detections"])
png = r.asker.pictures[next(d for d in whole if d["kind"] == "red_cube")["evidence"]["picture"]["sha256"]]
w, h, raw = colour.rows(png)
middle = raw[(h // 2) * (3 * w + 1) + 1 + 3 * (w // 2):][:3]
check("the picture is a square PNG of at most 96 a side with the thing in its middle, under its own checksum", w == h <= 96 and tuple(middle) == RED and hashlib.sha256(png).hexdigest() in {p["sha256"] for p in named},
      (w, h, tuple(middle)))
check("the recording has the checksum and not the picture", r.messages()[1][0]["detections"] == res["detections"] and len(json.dumps(res)) < 4000)
r.close()
r = Rig("pictures-none", good(("red cube", 200, 300)), face_kw={"data": painted([(200, 300, RED)], filtered=True)}, config=cfg)
res = r.asker.ask_once()
check("a frame this process cannot read gives the sighting and no picture", len(res["detections"]) == 1 and "picture" not in res["detections"][0]["evidence"] and not r.asker.pictures, res)
r.close()

square = colour.rows(painted([(300, 200, RED)], half=4))
part = {at: colour.share(square, at, 200, [[0, 18]], 9, 0.45, 0.08) for at in (300, 304, 308, 309)}
check("the share is the square's part: all of it, 5 of 9 columns, 1 of 9, none", [round(part[k] * 9) for k in (300, 304, 308, 309)] == [9, 5, 1, 0], part)
check("a corner pixel's square is cut at the edge, not wrapped", colour.share(colour.rows(painted([(6, 6, RED)])), 0, 0, [[0, 18]], 9, 0.45, 0.08) == 1.0)
check("a dark or a grey pixel has no colour", colour.share(colour.rows(painted([(300, 200, (15, 2, 2))])), 300, 200, [[0, 18]], 9, 0.45, 0.08) == 0.0
      and colour.share(colour.rows(painted([])), 300, 200, [[0, 360]], 9, 0.45, 0.08) == 0.0)

oak = config.load(REPO / "robots" / "ev3-base-oak" / "profile.json")
check("the camera robot's profile gives every cube its hues, apart from each other", all(oak.vocabulary[k].get("hue_deg") for k in oak.vocabulary) and oak.colour is not None
      and len({h for row in oak.vocabulary.values() for lo, hi in row["hue_deg"] for h in range(int(lo), int(hi) + 1)}) == sum(hi - lo + 1 for row in oak.vocabulary.values() for lo, hi in row["hue_deg"]))
data = profile.load_profile(REPO / "robots" / "ev3-base-oak" / "profile.json", "sim").data
for what, change in (("a hue with no rule", lambda b: [b.pop(k) for k in list(b) if k.startswith("colour_")]), ("a rule with one value missing", lambda b: b.pop("colour_share_min")),
                     ("a rule and no hue", lambda b: [row.pop("hue_deg") for row in b["vocabulary"].values()]), ("a share over 1", lambda b: b.update(colour_share_min=20))):
    bad = copy.deepcopy(data)
    change(next(e for e in bad["sensors"].values() if e.get("kind") == "perception"))
    try:
        config.from_profile(bad)
        check(f"must fail: {what}", False)
    except config.ConfigError as exc:
        check(f"must fail: {what}", "colour" in str(exc), exc)

# ---- a thing the goal names in its own words -----------------------------------------------------------------------------------------------------
naming = dataclasses.replace(cfg, unlisted={"radius_m": 0.08, "z0": 0.0, "z1": 0.3})
r = Rig("named", good(("shoe", 320, 240), ("red cube", 200, 240), ("lamp", 10, 10)), config=naming)
r.asker.begin(names=["Shoe"])
res = r.asker.ask_once()
kinds = {d["kind"]: d for d in res["detections"]}
check("a goal's own word is asked for beside the kinds, and found as a kind of that name", set(kinds) == {"shoe", "red_cube"} and res["dropped"] == [{"label": "lamp", "n": 1}] and pc.check_result(res) == [], res)
check("... placed by the depth, with the profile's size for things it does not list", kinds["shoe"]["evidence"]["ranged_by"] == "depth" and kinds["shoe"]["radius"] == 0.08 and kinds["shoe"]["z1"] == 0.3, kinds["shoe"])
r.asker.begin()
res = r.asker.ask_once()
check("the next goal does not look for it", [d["kind"] for d in res["detections"]] == ["red_cube"] and {"label": "shoe", "n": 1} in res["dropped"], res)
r.asker.begin(names=["cube", "red cube"])
check("a word the profile lists, by its name or another, is that kind and nothing new", set(r.asker.vocabulary) == set(cfg.vocabulary))
calls, _ = r.messages()
check("the record says what was asked for, goal by goal", [c["request"]["query"]["labels"] for c in calls] == [["red cube", "blue ball", "shoe"], ["red cube", "blue ball"]], [c["request"]["query"] for c in calls])
r.close()
r = Rig("named-far", good(("shoe", 320, 300), ("red cube", 200, 300)), face_kw={"depth_mm": 0}, config=naming)
r.asker.begin(names=["shoe"])
res = r.asker.ask_once()
check("with no depth there it is not placed by the floor, as a listed kind is: nobody declared its height", [d["kind"] for d in res["detections"]] == ["red_cube"] and r.asker.counts["unranged"] == 1, res)
try:
    r.asker.cfg = cfg
    r.asker.begin(names=["shoe"])
    check("must fail: a profile with no size for unlisted things looks for none", False)
except ValueError as exc:
    check("must fail: a profile with no size for unlisted things looks for none", "unlisted" in str(exc), exc)
r.close()

# ---- the things it may be taken for (find-things run 2, 2026-12-30: with "ball" alone in the question a teddy bear was a ball) ----
alike = dataclasses.replace(naming, lookalikes=["teddy", "shoes", "blue ball"])
r = Rig("lookalikes", good(("teddy", 320, 240), ("red cube", 200, 240)), config=alike)
r.asker.begin(names=["mug"])
res = r.asker.ask_once()
check("what the model gives another name is no detection of the thing looked for, and the answer keeps that it was said", [d["kind"] for d in res["detections"]] == ["red_cube"] and res["dropped"] == [{"label": "teddy", "n": 1}], res)
r.asker.begin(names=["shoe"])
r.asker.ask_once()
r.asker.begin()
r.asker.ask_once()
calls, _ = r.messages()
asked = [c["request"]["query"]["labels"] for c in calls]
check("the lookalikes are in the question of a goal that names a thing of its own, each once", asked[0] == ["red cube", "blue ball", "mug", "teddy", "shoes"], asked)
check("... never the thing itself in the plural", asked[1] == ["red cube", "blue ball", "shoe", "teddy"], asked)
check("... and a goal for the profile's own kinds asks as before", asked[2] == ["red cube", "blue ball"], asked)
r.close()

shutil.rmtree(tmp, True)
check.done()
