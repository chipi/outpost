"""What a run's tile shows (observatory.card, GET /api/v1/runs/{key}/card): the route from the truth, else the belief in the world frame; the things it stood at, one thing listed
twice counted once; kept in the index and made again when the run's files change. Run: cd apps/observatory && uv run python tests/test_card.py"""

import json
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from helpers import T0_NS, Checks, catalog, run_record, serve, tick
from observatory import card, server
from runfile import keys, mcapio

check = Checks("CARD")
data = Path(tempfile.mkdtemp(prefix="card-")) / "data"
data.mkdir()


def thing(oid, kind, x, y):
    return {"id": oid, "kind": kind, "x": x, "y": y, "n": 3, "confirmed": True, "first_t": 1.0, "last_t": 2.0}


def went_to(t, oid, status="reached"):
    return (t, "event", {"kind": "found", "text": f"found {oid} {status}", "notable": True, "t_src": t, "raw": {},
                         "decision": {"rule": "found", "reason": "went", "values": {"status": status, "object": oid}}})


def write(name, truth=True, close=True, goal=None, more=()):
    key = f"ev3-base-oak/flat/{name}"
    rec = mcapio.Recorder(keys.run_dir(data, key), run_record(key, started_at_ns=T0_NS, kind="goal-run", **({"goal_run": goal} if goal else {})))
    recs = [(0.0, "epoch", {"map_to_world": [10.0, 0.0, 0.0]})]
    recs += [tick(i * 0.05, i * 0.01, truth=[10 + i * 0.01, 1.0, 0.0] if truth else None) for i in range(1, 401)]
    recs += list(more)
    if close:
        recs.append((20.5, "end", {"verdict": "not_found"}))
    for r in sorted(recs, key=lambda r: r[0]):
        rec.add(*r)
    if close:
        rec.close()
    return key


seen = [(3.0, "objects", {"objects": [thing("yellow_cube_1", "yellow_cube", 1.0, 0.0)]}),
        (9.0, "objects", {"objects": [thing("yellow_cube_1", "yellow_cube", 1.0, 0.0), thing("yellow_cube_2", "yellow_cube", 1.15, 0.1), thing("mug_1", "mug", 3.0, 0.0), thing("mug_2", "mug", 5.0, 0.0)]})]
finds = [went_to(4.0, "yellow_cube_1"), went_to(10.0, "yellow_cube_2"), went_to(11.0, "mug_1"), went_to(12.0, "mug_2"), went_to(13.0, "blue_cube_1", "not_reached")]
key = write("a", goal={"id": 1, "name": "Find all the boxes.", "kind": "go_to_object"}, more=seen + finds)
blind = write("b", truth=False)
cat = catalog(data)
cat.scan()

c = server.run_card(cat, key)
pts = c["route"]["points"]
check("the route is the truth's, thinned, its first and last point kept", c["route"]["basis"] == "truth" and len(pts) <= card.POINTS_MAX + 1 and pts[0] == [10.01, 1.0] and pts[-1] == [14.0, 1.0], (len(pts), pts[0], pts[-1]))
check("what was asked is there", c["goal"] == {"name": "Find all the boxes.", "kind": "go_to_object"}, c["goal"])
check("one box listed twice 0.18 m apart is one find, at its later place and first time", [(f["kind"], f["t"], f["at"]) for f in c["found"]][:1] == [("yellow_cube", 4.0, [11.15, 0.1])], c["found"])
check("two mugs 2 m apart stay two, and a thing it did not reach is not found", [f["id"] for f in c["found"]] == ["yellow_cube_2", "mug_1", "mug_2"], c["found"])
b = server.run_card(cat, blind)
check("with no truth the route is the belief, moved to the world frame, and it says so", b["route"]["basis"] == "belief" and b["route"]["points"][-1][0] == 14.0 and b["goal"] == {"name": None, "kind": None} and b["found"] == [], b["route"]["points"][-1])

made = []
real = card.card
card.card = lambda *a: made.append(1) or real(*a)
try:
    cat2 = catalog(data, index=cat.index.path)
    cat2.scan()
    check("after a restart the kept card answers and no run is loaded", server.run_card(cat2, key) == json.loads(json.dumps(c)) and not made and not cat2.loaded, (made, len(cat2.loaded)))
    f = keys.run_dir(data, key) / "run.mcap"
    f.touch()
    server.run_card(cat2, key)
    check("a run whose file changed is read again", made == [1], made)
finally:
    card.card = real

live = write("live", close=False, more=finds[:1])
cat.scan()
server.run_card(cat, live)
check("a live run's card is not kept", cat.index.card(live) is None)
cat.index.drop(key)
check("a run dropped from the index takes its card with it", cat.index.card(key) is None)

_, base = serve(cat)
check("the route answers over HTTP", json.loads(urllib.request.urlopen(f"{base}/api/v1/runs/{key}/card").read())["found"] == c["found"])
try:
    urllib.request.urlopen(f"{base}/api/v1/runs/ev3-base-oak/flat/none/card")
    code = 200
except urllib.error.HTTPError as e:
    code = e.code
check("no such run is 404", code == 404, code)
check.done()
