"""What is noted of the things of a site (RFC-0066 T1): what a person says a thing is, forgetting and taking back, two records that are one thing, and what a search is told of all that.
Run: cd apps/mission-control && uv run python tests/test_things.py"""

import hashlib
import sqlite3
import tempfile
from pathlib import Path
from types import SimpleNamespace

from common import Clock, check, finish, make_mc

from mission_control.errors import ApiError
from mission_control.sites import Sites
from mission_control.store import MIGRATIONS, SCHEMA_VERSION, Store

BUDGET = {"assoc_m": 0.15, "unique_m": 0.15}
clock = Clock()
sites = Sites(Store(None), clock, budget_of={"cam": BUDGET}.get)
sites.create("Home", "home")


def refusal(fn, *args, **kw):
    try:
        fn(*args, **kw)
    except ApiError as exc:
        return exc.code
    return None


def saw(*things, assoc=None):
    """One report of a drive: (its id in the run, kind, x, y, sightings)."""
    return sites.merge_run_objects("home", [{"id": i, "kind": k, "x": x, "y": y, "n": n, "confirmed": n >= 3, "confidence": 0.9, "evidence": [{"captured_at_ns": round(x * 1e6) + e} for e in range(n)]}
                                            for i, k, x, y, n in things], "cam", {} if assoc is None else assoc, BUDGET)


def ids():
    return [o["id"] for o in sites.objects("home")]


def thing(oid):
    return sites.object("home", oid)


# the first drive of 2026-12-30: one yellow cube, noted twice 0.16 m apart
drive = {}
FIRST = (("y1", "yellow_cube", 2.829, 2.654, 4), ("y2", "yellow_cube", 2.954, 2.557, 5), ("b1", "blue_cube", 3.948, -3.422, 7), ("w1", "bowl", 0.0, 0.0, 3))
saw(*FIRST, assoc=drive)
check("a thing says what it is, its colour and whether it moves, each with who says so", thing("obj-1")["note"] == {"is": {"value": "yellow cube", "by": "camera"}, "colour": {"value": "yellow", "by": "camera"},
      "moves": {"value": True, "by": "assumed"}} and thing("obj-4")["note"]["colour"] is None, thing("obj-1")["note"])
check("the two yellow ones may be one, and nothing else may", [o["maybe_same"] for o in sites.objects("home")] == ["obj-2", "obj-1", None, None])

# --- two records, one thing -------------------------------------------------------------------------
one = sites.same("home", "obj-1", "obj-2", True)
check("said to be one, they are one thing where the one seen more often is, with the sightings of both", [t["id"] for t in one] == ["obj-2"] and ids() == ["obj-2", "obj-3", "obj-4"] and one[0]["n"] == 9
      and (one[0]["x"], one[0]["y"]) == (2.954, 2.557) and one[0]["records"] == ["obj-2", "obj-1"]
      and sites.objects("home")[0]["maybe_same"] is None, one)
check("asked for by either record it is the one thing", thing("obj-1")["id"] == thing("obj-2")["id"] == "obj-2")
check("a search is told of one place", [(o["id"], o["x"]) for o in sites.seed("home")["objects"] if o["kind"] == "yellow_cube"] == [("obj-2", 2.954)])
saw(("n1", "yellow_cube", 2.80, 2.66, 3), ("n2", "yellow_cube", 2.95, 2.55, 3))
check("a later drive that notes it twice again makes no second thing", ids() == ["obj-2", "obj-3", "obj-4"] and thing("obj-2")["n"] == 15, (ids(), thing("obj-2")["n"]))
check("to say it again is refused", refusal(sites.same, "home", "obj-1", "obj-2", True) == "one_thing")
two = sites.same("home", "obj-1", "obj-2", None)
check("taken back they are two again, each with its own sightings, and the question is asked again", sorted(t["n"] for t in two) == [7, 8] and thing("obj-1")["id"] == "obj-1" and sites.objects("home")[0]["maybe_same"] == "obj-2", two)
sites.same("home", "obj-1", "obj-2", False)
check("said to be two, they are not asked about again", [o["maybe_same"] for o in sites.objects("home")][:2] == [None, None])
sites.same("home", "obj-1", "obj-2", True)
check("... and can still be said to be one", ids() == ["obj-2", "obj-3", "obj-4"])

# --- a guess the robot ruled out itself --------------------------------------------------------------
guess = {}
told = lambda n, gone: [{"id": "g", "kind": "ball", "x": -3.0, "y": -3.0, "n": n, "confirmed": n >= 3 and not gone, "gone": gone}]
report = lambda n, gone, run: sites.merge_run_objects("home", told(n, gone), "cam", run, BUDGET)
report(1, False, guess)
ball = next(o["id"] for o in sites.objects("home") if o["kind"] == "ball")
sites._say("home", ball, "picture", {"sha256": "0" * 64, "px": 9}, by="camera")        # the camera's own picture is nobody's word
said = report(1, True, guess)
check("a guess the robot went to and ruled out is hidden, and it says that the robot did it", ball not in ids() and thing(ball)["forgotten"] and thing(ball)["forgotten_by"] == "robot" and said == [("forgotten", ball)], said)
sites.remember("home", ball)
report(1, True, guess)
check("a person who takes it back is not overruled by the same report coming again", ball in ids())
report(1, True, {})
check("... another drive that rules it out hides it again", ball not in ids())
report(2, False, guess)
check("seen again, it is back", ball in ids() and thing(ball)["forgotten_by"] is None)
sites.note("home", ball, {"is": "Red ball"})
report(2, True, {})
check("one a person said something of stays", ball in ids())
report(4, False, guess)
report(4, True, guess)
check("a thing that was sure once stays: that is another question", ball in ids() and thing(ball)["confirmed"])
before = len(sites.objects("home")) + len(sites.forgotten("home"))
sites.merge_run_objects("home", [{"id": "z", "kind": "cone", "x": 4.0, "y": 4.0, "n": 1, "confirmed": False, "gone": True}], "cam", {}, BUDGET)
check("one that was ruled out before it was ever told is not written down", len(sites.objects("home")) + len(sites.forgotten("home")) == before)
sites.forget("home", ball, forever=True)

# --- a person's word ----------------------------------------------------------------------------------
sites.note("home", "obj-4", {"is": "Mug", "colour": "red", "moves": False})
n = thing("obj-4")
check("a person's word wins and says it is a person's; the camera's kind is still there", n["note"] == {"is": {"value": "Mug", "by": "person"}, "colour": {"value": "red", "by": "person"},
      "moves": {"value": False, "by": "person"}} and n["kind"] == "bowl", n["note"])
check("a search for a mug is told where it is", [o["kind"] for o in sites.seed("home")["objects"] if o["id"] == "obj-4"] == ["mug"])
saw(("k", "bowl", 0.02, 0.01, 3))
check("the camera calls it a bowl again: no second thing, and the person's word stays", len(ids()) == 3 and thing("obj-4")["n"] == 6 and thing("obj-4")["note"]["is"]["value"] == "Mug", ids())
sites.note("home", "obj-4", {"is": None})
check("taken back, the camera's word shows again and the rest stays", thing("obj-4")["note"]["is"] == {"value": "bowl", "by": "camera"} and thing("obj-4")["note"]["colour"]["by"] == "person")
check("nonsense is refused", [refusal(sites.note, "home", "obj-4", v) for v in ({}, {"size": 3}, {"moves": "no"}, {"is": " "}, None)] == ["invalid"] * 5)
check("a thing that is not there is not found", refusal(sites.note, "home", "obj-99", {"is": "x"}) == refusal(sites.object, "home", "obj-99") is not None, refusal(sites.note, "home", "obj-99", {"is": "x"}))
sites.note("home", "obj-1", {"colour": "gold"})
check("what is said of one record is said of the thing", thing("obj-2")["note"]["colour"] == {"value": "gold", "by": "person"})

# --- forgetting ---------------------------------------------------------------------------------------
sites.forget("home", "obj-3")
check("forgotten, a thing is not listed, not in the inventory and not looked for; it is among the forgotten", "obj-3" not in ids() and [o["id"] for o in sites.forgotten("home")] == ["obj-3"]
      and "obj-3" not in str(sites.inventory("home")) and "obj-3" not in [o["id"] for o in sites.seed("home")["objects"]])
saw(*FIRST, assoc=drive)
check("the drive that saw it before says the same again: that is no new sighting", "obj-3" not in ids())
sites.remember("home", "obj-3")
check("taken back, it is as it was", thing("obj-3")["n"] == 7 and "obj-3" in ids())
sites.forget("home", "obj-3")
saw(("z", "blue_cube", 3.95, -3.42, 1))
check("forgotten and seen again, it is back", "obj-3" in ids() and thing("obj-3")["n"] == 8)
sites.forget("home", "obj-1")
check("a thing of two records is forgotten as one", ids() == ["obj-3", "obj-4"])
sites.forget("home", "obj-1", forever=True)
check("for good: both records and what was said of them are gone", refusal(sites.object, "home", "obj-1") and refusal(sites.object, "home", "obj-2") and not sites.forgotten("home")
      and not sites.store.all("SELECT * FROM object_notes WHERE object_id IN ('obj-1', 'obj-2')"))
check("the drive that knew it goes on: it is a new thing then", saw(*FIRST, assoc=drive) and len([o for o in sites.objects("home") if o["kind"] == "yellow_cube"]) == 2)

# --- names --------------------------------------------------------------------------------------------
sites.label("home", "obj-4", "Marta's mug")
sites.forget("home", "obj-4")
check("a forgotten thing keeps its name, so that it can come back with it", refusal(sites.label, "home", "obj-3", "Marta's mug") == "label_taken")

# --- pictures -----------------------------------------------------------------------------------------
def png(body: bytes) -> tuple:
    data = b"\x89PNG\r\n\x1a\n" + body
    return hashlib.sha256(data).hexdigest(), data


with tempfile.TemporaryDirectory() as tmp:
    mc = make_mc(clock, state_dir=tmp)
    mc.sites.create("Home", "home")
    mc.assign_site("fake-1", "home")
    folder, (far, far_png), (near, near_png) = Path(tmp) / "thing-pictures", png(b"far"), png(b"near")
    held, asked = {far: far_png, near: near_png}, []
    rt = mc.robots["fake-1"]
    rt.navigator.picture = lambda sha: asked.append(sha) or held.get(sha)
    said = []
    mc._decision = lambda rt, text, data: said.append(text)
    rt.active = SimpleNamespace(site_id="home", assoc={}, pictures=set(), id=1, objects_refused=False)
    report = lambda *seen: mc._objects(rt, [{"id": "a", "kind": "mug", "x": 1.0, "y": 1.0, "n": len(seen), "confirmed": True, "evidence": [{"k": k, "picture": {"sha256": s, "px": px}} for k, (s, px) in enumerate(seen)]}])
    kept = lambda: sorted(p.name for p in folder.iterdir())
    report((far, 20))
    check("a sighting's picture is fetched and kept with the thing", mc.sites.objects("home")[0]["picture"] == far and mc.sites.picture("home", "obj-1") == far_png and kept() == [f"{far}.png"])
    report((far, 20), (near, 60))
    report((far, 20), (near, 60))
    check("the one that shows it larger takes its place, the other's file goes, and none is asked for twice", mc.sites.picture("home", "obj-1") == near_png and kept() == [f"{near}.png"] and asked == [far, near], (kept(), asked))
    report((far, 20), (near, 60), ("0" * 64, 90))
    held["1" * 64] = near_png
    report((far, 20), (near, 60), ("1" * 64, 95))
    check("one that is gone, or is not what its checksum says, changes nothing", mc.sites.picture("home", "obj-1") == near_png and kept() == [f"{near}.png"]
          and len(said) == 1 and "is not that picture" in said[0], (kept(), said))
    check("no export has it", near not in str(mc.sites.export_site("home")))
    mc.sites.forget("home", "obj-1")
    check("a forgotten thing keeps its picture, for when it is taken back", kept() == [f"{near}.png"])
    mc.sites.forget("home", "obj-1", forever=True)
    check("forgotten for good, its picture is deleted", kept() == [])
    rt.active = None
    mc.close()

# --- a store of version 15 ----------------------------------------------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "mc.sqlite"
    old = Sites(Store(path), clock)
    old.create("Home", "home")
    old.merge_run_objects("home", [{"id": "a", "kind": "mug", "x": 1.0, "y": 1.0, "n": 3, "confirmed": True}], "cam", {}, BUDGET)
    old.store.close()
    db = sqlite3.connect(path)
    db.executescript("DROP TABLE object_notes; PRAGMA user_version = 15;")
    db.close()
    new = Sites(Store(path), clock)
    new.note("home", "obj-1", {"is": "cup"})
    check("a store of version 15 is brought to 16 with its things as they were", new.store.one("PRAGMA user_version")["user_version"] == SCHEMA_VERSION == 16 and 15 in MIGRATIONS
          and new.object("home", "obj-1")["n"] == 3 and new.object("home", "obj-1")["note"]["is"] == {"value": "cup", "by": "person"})
    new.store.close()

finish("test_things")
