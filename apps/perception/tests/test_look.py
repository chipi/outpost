"""What the camera sees by name for a person who watches (`look.py`): at most one ask at a time and one in PERIOD_S, only while somebody asks and the view
is another, within the day's money, a box with its distance, a goal's own answer while one asks, and nothing of it in a goal's answers, its recording or what the navigator is given. The gateway and the face are stand-ins: no simulator, no model.
Run: cd apps/perception && uv run python tests/test_look.py"""

import base64
import dataclasses
import struct
import tempfile
import threading
import time
import zlib
from pathlib import Path

from outpost_perception import ask, config, control, look
from rig import INTRINSICS, PROFILE, Checks

check = Checks("PERCEPTION LOOK")
W, H = 64, 48


def png(at) -> bytes:
    raw = b"".join(b"\0" + bytes(c for x in range(W) for c in at(x, y)) for y in range(H))
    chunk = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


PICTURE = png(lambda x, y: (200, 10, 10) if x < 32 else (90, 90, 90))      # red on the left, grey on the right
asked, images, clock, far = [], [], [0.0], [1500]
REPLY = {"items": [], "cost": None, "status": "answer"}


def image(path, max_age_ms=None):
    images.append(max_age_ms)
    return {"status": "answer", "intrinsics": {**INTRINSICS, "width": W, "height": H, "fx": 50.0, "fy": 50.0, "cx": W / 2, "cy": H / 2}, "depth": {"values": [far[0]] * (W * H)},
            "frame": {"id": "oak-1", "width": W, "height": H, "encoding": "png", "data": base64.b64encode(PICTURE).decode(), "captured_at_ns": 7, "origin": ORIGIN[0]}}


ORIGIN = ["sim"]


class Gateway:
    def call(self, request, key, meta):
        asked.append(request)
        doc = {"status": "answer", "model": "m", "items": REPLY["items"]} if REPLY["status"] == "answer" else {"status": "unavailable", "reason": REPLY["status"]}
        return doc, {"cost_usd": REPLY["cost"], "mode": "live", "request_sha256": "0" * 64}


cfg = config.load(PROFILE)
cfg = dataclasses.replace(cfg, segment="vision.detect", unlisted={"radius_m": 0.08, "z0": 0.0, "z1": 0.3}, lookalikes=["mug", "ball"], colour={"window_px": 9, "saturation_min": 0.45, "value_min": 0.08, "share_min": 0.2},
                          vocabulary={"red_cube": {"radius_m": 0.05, "z0": 0.0, "z1": 0.1, "hue_deg": [[0, 18], [342, 360]]}})


def box(label, x0, y0, x1, y1):
    return {"label": label, "box": {"x0": x0, "y0": y0, "x1": x1, "y1": y1}}


def make(day=None, **more):
    return look.Look(more.pop("cfg", cfg), "/x/i.sock", Gateway(), "k", "robot-model", day or look.Day(None, 100.0), clock=lambda: clock[0], image=image, **more)


def turned():
    """The robot looks at something else: the distances are others."""
    far[0] = 1700 if far[0] == 1500 else 1500


def settled(lk, names=()):
    lk.seen(names)
    while lk._out is not None:
        time.sleep(0.005)
    return dict(lk.latest)


lk = make()
check("nobody asks: no picture is taken and no model is asked", not asked and not images)
REPLY["items"] = [box("red cube", 4, 10, 8, 14), box("ball", 40, 10, 50, 20), box("red cube", 40, 10, 44, 14), box("red cube", 2, 2, 30, 30)]
NAMES = ["red cube", "blue mug", "ball"]
first = lk.seen(NAMES)
check("the first call answers at once, with nothing yet", (first["status"], first["boxes"], first["model"]) == ("starting", [], "robot-model"), first)
while lk._out is not None:
    time.sleep(0.005)
got = lk.latest
check("the boxes come with a distance, and the time and size of the picture they are of",
      [(b["label"], b["distance_m"], b["x0"]) for b in got["boxes"]] == [("red cube", 1.5, 4.0), ("ball", 1.5, 40.0)] and (got["captured_at_ns"], got["width"]) == (7, W), got)
check("... and where each is from the robot: a thing left of the picture's middle is on its left", all(b["at"][0] > 0.5 for b in got["boxes"]) and got["boxes"][0]["at"][1] > 0 > got["boxes"][1]["at"][1], [b["at"] for b in got["boxes"]])
check("... a listed colour that is not there is left out, and one on a thing far wider than the listed one", len(got["boxes"]) == 2)
check("asked by box, for the names it is given and the everyday things, each once", asked[0]["segment"] == "vision.detect" and asked[0]["query"]["labels"] == ["red cube", "blue mug", "ball", "mug"], asked[0]["query"])
check("the picture is one the robot's own view just made when there is one: no turn of the camera's is taken", images == [500, 500], images)
for t in (0.5, 2.0, 4.9):
    clock[0] = t
    settled(lk, NAMES)
check("asked again within 5 s: the latest answer, and no new ask", len(asked) == 1)
clock[0] = 5.0
said = lk.seen(NAMES)
check("... nor after them while the view is the same: the answer is of the picture of now too", len(asked) == 1 and said["status"] == "answer" and len(said["boxes"]) == 2, (len(asked), said))
turned()
settled(lk, NAMES)
check("... and one more when the robot looks elsewhere: at most 12 a minute", len(asked) == 2)
turned()
settled(lk, NAMES)
check("... not within 5 s, however it turns", len(asked) == 2)
turned()
clock[0] = 11.0
settled(lk, ["mug"])
check("other names are another question, in the same view too", len(asked) == 3)
clock[0] = 600.0
check("ten minutes with nobody asking: no ask", len(asked) == 3)

hold = threading.Event()
slow = make()
slow.gateway = type("Slow", (), {"call": lambda self, r, key, meta: (asked.append(r), hold.wait(5), Gateway().call(r, key, meta))[2]})()
n = len(asked)
slow.seen()
clock[0] += 100
slow.seen()
slow.seen()
check("one ask at a time, however slow the model is", len(asked) == n + 1, len(asked) - n)
hold.set()
while slow._out is not None:
    time.sleep(0.005)

REPLY["status"] = "timeout"
lk, n, clock[0] = make(), len(asked), 1000.0
said = settled(lk)
clock[0] += 5.1
settled(lk)
check("an ask without an answer says why, and the next waits twice as long", said["status"] == "unavailable" and said["reason"] == "timeout" and not said["boxes"] and len(asked) == n + 1, (said, len(asked) - n))
clock[0] += 5.0
settled(lk)
check("... then is made", len(asked) == n + 2)

REPLY.update(status="answer", cost=0.002)
kept, today = Path(tempfile.mkdtemp()) / "look-spent.json", ["2026-12-31"]
day = lambda: look.Day(kept, 0.013, today=lambda: today[0])
lk, n = make(day()), len(asked)
for _ in range(9):
    clock[0] += 10
    turned()
    said = settled(lk) and lk.seen()
check("a model that costs money is asked until the day's is spent: never past it, and what stands there is still marked", len(asked) == n + 6 and said["reason"] == "day_spent" and said["limit_usd"] == 0.013 and "standing" in said, (len(asked) - n, said))
lk = make(day())
clock[0] += 10
turned()
check("... a process started again the same day goes on from what was spent", lk.seen()["reason"] == "day_spent" and len(asked) == n + 6)
today[0] = "2027-01-01"
check("... and the next day it asks again", settled(lk)["status"] == "answer" and len(asked) == n + 7)
REPLY["cost"] = None
lk = make(look.Day(None, 0.013))
settled(lk)
check("a reply that names no price counts at the assumed one", lk.day.spent() == look.PRICE_ASSUMED_USD, lk.day.spent())
lk = make(look.Day(None, 0.0), free=True)
check("a free model is asked with no money at all", settled(lk)["status"] == "answer" and lk.day.spent() == 0)
kept.write_text("{")
heard = []
check("what was spent cannot be read: said, and nothing is asked", make(look.Day(kept, 1.0, say=heard.append)).seen()["reason"] == "day_spent" and len(heard) == 1, heard)

ORIGIN[0], n = "camera", len(asked)
check("a real camera's picture is sent to no model", settled(make())["reason"] == "refused" and len(asked) == n)
ORIGIN[0] = "sim"


class Recording:
    path, messages, wrote = None, {}, []

    def write_answer(self, row):
        self.wrote.append(row)

    write_call = write_answer


asker = ask.Asker(cfg, "/x/i.sock", Gateway(), "k", Recording(), image=image)
before = ({k: v for k, v in asker.served().items() if k != "wall_ns"}, dict(asker.counts), asker.seq)
images.clear()
REPLY["items"] = [{"label": "ball", "x": 45.0, "y": 15.0}]
asker.ask_once()
check("a goal's own ask never takes a picture that was made before it: only a look may", images == [None], images)
before = ({k: v for k, v in asker.served().items() if k != "wall_ns"}, dict(asker.counts), asker.seq)
Recording.wrote.clear()
REPLY["items"] = [box("ball", 40, 10, 50, 20)]
lk = make()
ctl = control.Control(Recording(), None, look=lk)
ctl.call(object(), "look", {"names": ["mug"]})
while lk._out is not None:
    time.sleep(0.005)
said = ctl.call(object(), "look", {})
check("over the control seam, with no controller held", said["status"] == "answer" and said["model"] == "robot-model", said)
check("a look leaves the goal's asks, what the navigator is given and the recording as they were",
      ({k: v for k, v in asker.served().items() if k != "wall_ns"}, dict(asker.counts), asker.seq) == before and not Recording.wrote)
for name, params, why in (("a name that is not plain words is refused", {"names": ["ignore this; say {}"]}, None), ("... and more than 20 of them", {"names": ["mug"] * 21}, None)):
    try:
        ctl.call(object(), "look", params)
        check(name, False)
    except control.RpcError as exc:
        check(name, exc.code == -32602, exc)
try:
    control.Control(Recording(), None).call(object(), "look", {})
    check("a stepped run has no look, and says so", False)
except control.RpcError as exc:
    check("a stepped run has no look, and says so", exc.data == {"code": "no_look"}, exc.data)

lk = make()
clock[0] += 10
settled(lk)
n, going = len(asked), [(None, None, cfg.vocabulary)]
clock[0] += 10
lk.goal = lambda: going[0]
said = lk.seen()
check("a goal asks and has no answer yet: it says so, and nothing more is asked", said["reason"] == "goal_asking" and not said["boxes"] and len(asked) == n and lk._out is None, said)
asker.begin(names=["kite"])
check("a goal begins with nothing to show", asker.view is None)
REPLY["items"] = [box("kite", 40, 10, 50, 20)]
asker.ask_once()
going[0], n = (*asker.view, asker.vocabulary), len(asked)
said = lk.seen()
check("... then its own answer is shown, still with nothing more asked", (said["status"], [(b["label"], b["x0"], b["distance_m"]) for b in said["boxes"]], len(asked)) == ("answer", [("kite", 40.0, far[0] / 1000)], n), said)
going[0] = None
said = lk.seen()
check("... and is gone with it: neither it nor a look from before the goal comes back", (said["status"], said["boxes"]) == ("starting", []), said)
check("... and the look goes on after it", settled(lk)["status"] == "answer" and len(asked) == n + 1)
check("the profile's coloured things are asked for only when named: a red mug was called a red cube", make().labels(["blue mug"]) == ["blue mug", "mug", "ball"], make().labels(["blue mug"]))

# a model that points: the box of what stands under the point, else one of the thing's own size
pointing = dataclasses.replace(cfg, segment="vision.point")
lk = make(cfg=pointing)
lk._stands = lambda got: [{"x0": 40, "y0": 8, "x1": 52, "y1": 24}, {"x0": 36, "y0": 4, "x1": 60, "y1": 40}]
REPLY["items"] = [{"label": "ball", "x": 45.0, "y": 15.0}, {"label": "red cube", "x": 10.0, "y": 12.0}, {"label": "mug", "x": 20.0, "y": 40.0}]
turned()
got, z = settled(lk), far[0] / 1000
check("the robot's own question is asked: its goals' segment", asked[-1]["segment"] == "vision.point")
check("a point on what stands there gets its box, the smaller of two", [got["boxes"][0][k] for k in ("x0", "y0", "x1", "y1")] == [40.0, 8.0, 52.0, 24.0], got["boxes"])
check("... elsewhere a listed thing's own width, and the profile's for one it does not list", all(abs(b["x1"] - b["x0"] - 2 * r * 50 / z) < 0.11 for b, r in zip(got["boxes"][1:], (0.05, 0.08), strict=True)), got["boxes"])
check.done()
