"""The worlds people made, kept with every version (RFC-0063 section 14). No simulator, no model. Run: cd libs/worlds && uv run python tests/test_store.py"""

import atexit
import json
import shutil
import sys
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path

from runfile import scenefile
from worlds import build, cli
from worlds.store import WorldError, WorldStore

failures = []
tmp = Path(tempfile.mkdtemp(prefix="world-store-"))
atexit.register(shutil.rmtree, tmp, True)


def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:240]}]" if detail != "" else ""))
    if not cond:
        failures.append(name)


def refused(name, code, fn):
    try:
        ok(name, False, fn())
    except WorldError as exc:
        ok(name, exc.code == code, f"{exc.code}: {exc}")


store = WorldStore(tmp / "worlds", lambda: datetime(2026, 12, 28, 20, 0, tzinfo=timezone.utc))
ok("no folder yet is no worlds", store.list() == {"worlds": [], "problems": []})
w = store.create(cli.read("family-flat"), "a flat for a family", "browser")
ok("a new world: a name to call it by, and version 1", w["id"] == "family-flat-2026-12-28" and w["version"] == 1 and w["versions"][0]["said"] == "a flat for a family", w["id"])
one = store.scene(w["id"])
ok("its world file is named by what is in it, and stays so however often it is sent on", one["id"].startswith("world-") and scenefile.content_id(one) == one["id"] == scenefile.with_content_id(scenefile.with_content_id(one))["id"], one["id"])
scenefile.carried(one)
ok("... and today's reader takes it", scenefile.from_dict(one).start_for("duck") == (0.0, 0.0, 0.0))
two = store.change(w["id"], 1, [{"do": "paint", "colour": "red", "rect": [1, 2, 1, 2]}], "a red rug", "browser")
ok("a change is version 2, with the words and the steps that made it", two["version"] == 2 and two["versions"][1]["asked"][0]["colour"] == "red" and two["versions"][1]["said"] == "a red rug")
ok("version 1 is as it was", store.scene(w["id"], 1) == one and store.scene(w["id"])["id"] != one["id"])
ok("the places saved in it stay: another version is the same site", store.scene(w["id"])["made"]["site"] == one["made"]["site"])
refused("a change on an old version is refused, not put on top", "stale", lambda: store.change(w["id"], 1, [{"do": "paint", "colour": "red", "rect": [1, 2, 1, 2]}]))
three = store.back(w["id"], 2, 1)
ok("going back is a new version, so nothing is lost", three["version"] == 3 and three["versions"][2]["back_to"] == 1 and three["description"] == store.description(w["id"], 1) and store.description(w["id"], 2) != three["description"])
moved = store.change(w["id"], 3, [{"do": "change", "name": "site", "set": {"start": [4.2, 3.55, 180]}}])
ok("another start is another frame, so it has places of its own", store.scene(w["id"])["made"]["site"] != one["made"]["site"])
try:
    store.change(w["id"], 4, [{"do": "put", "thing": "piano", "at": [1, 1]}])
    ok("a step that cannot be makes no version", False)
except build.StepError:
    ok("a step that cannot be makes no version", store.read(w["id"])["version"] == 4 and not (tmp / "worlds" / w["id"] / "5.json").exists())
ok("a new name changes no version and no world file", (r := store.rename(w["id"], "Grandma's flat"))["name"] == "Grandma's flat" and r["version"] == 4)
c = store.copy(w["id"], 1, client="browser")
ok("a copy says where it is from, and is a world of its own", c["from"] == {"world": w["id"], "version": 1} and c["name"] == "Grandma's flat copy" and c["id"] != w["id"], c["id"])
ok("put away, not deleted", store.away(c["id"], True)["away"] and store.away(c["id"], False)["away"] is False)
twice = store.create(cli.read("family-flat"))
ok("the same name on the same day gets a number", twice["id"] == "family-flat-2026-12-28-2")
for bad in ("../family-flat", "nowhere", "", "a/b", None, "A"):
    refused(f"no world {bad!r}", "not_found", lambda b=bad: store.read(b))
for v in (0, 9, True, "1"):
    refused(f"no version {v!r}", "not_found", lambda v=v: store.scene(w["id"], v))
refused("a world has a name", "bad_request", lambda: store.create({"world": 1, "name": " ", "steps": [{"do": "site", "size": [2, 2]}]}))
refused("nothing beside its name and steps", "bad_request", lambda: store.create({"world": 1, "name": "x", "steps": [], "weather": "rain"}))
ok("what is made here is a made world, whatever it calls itself", one["kind"] == "made" == store.scene(store.create({"world": 1, "name": "x", "steps": [{"do": "site", "size": [2, 2]}], "kind": "challenge"})["id"])["kind"])

# --- two at once, a crash, a hand that changes files -------------------------------------------------------------------------
got = []
ts = [threading.Thread(target=lambda i=i: got.append(_try(i))) for i in range(8)]


def _try(i):
    try:
        return store.change(twice["id"], 1, [{"do": "paint", "colour": "red", "rect": [1, 2, 1, 2], "name": f"rug {i}"}])["version"]
    except WorldError as exc:
        return exc.code


[t.start() for t in ts], [t.join() for t in ts]
ok("eight changes on one version at once: one is made, seven are told", sorted(map(str, got)) == ["2"] + ["stale"] * 7, got)
log = tmp / "worlds" / twice["id"] / "events.jsonl"
with open(log, "ab") as f:
    f.write(b'{"n":3,"kind":"ver')
ok("a write that never finished is not there, and the next one follows", store.read(twice["id"])["version"] == 2 and store.back(twice["id"], 2, 1)["version"] == 3)
s3 = tmp / "worlds" / twice["id"] / "3.json"
s3.write_text(s3.read_text().replace("Kitchen", "Kitchem"))
refused("a world file changed by hand is not given out as the one that was saved", "broken", lambda: store.scene(twice["id"]))
ok("... and the others are still listed", len(store.list()["worlds"]) == 3 and len(store.list()["problems"]) == 1, store.list()["problems"])
lines = log.read_bytes().split(b"\n")
log.write_bytes(b"\n".join([lines[0], b"nonsense", *lines[2:]]))
refused("a broken history is said, not repaired", "broken", lambda: store.rename(twice["id"], "x"))

# --- every example can be kept -----------------------------------------------------------------------------------------------
for p in sorted(cli.EXAMPLES.glob("*.json")):
    k = store.create(json.loads(p.read_text()))
    ok(f"{p.stem} is kept and read back", store.scene(k["id"])["made"]["world"] == k["id"])
old = {"id": "annex", "name": "Annex", "boxes": []}
ok("a scene nobody made here has the id it always had", scenefile.content_id(old).startswith("scene-") and scenefile.content_id(old) == "scene-" + scenefile.checksum(old).split(":")[1][:16])

print(f"{'FAIL' if failures else 'PASS'}: {len(failures)} failed" + (f": {failures}" if failures else ""))
sys.exit(1 if failures else 0)
