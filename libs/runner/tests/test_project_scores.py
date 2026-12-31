"""`outpost-runner project scores` and the ending codes: what a training project is given is what the drives' own results say, and what it must not hold is refused."""
import contextlib
import io
import json
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from runfile import ending

from outpost_runner import drive_path
from outpost_runner import project_scores as ps

REPO = Path(__file__).resolve().parents[3]
bad = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    if not ok:
        bad.append(name)


def result(ch=26, seed=1, n=1, status="reached", why=None, failed=(), ok=True, **over):
    scene = f"ch{ch}-s{seed}"
    return {"challenge": str(ch), "seed": seed, "scene": scene, "run": f"duck/{scene}/run-{n}", "pass": ok, "failed": list(failed), "status": status, "why": why,
            "clock": {"rtf": 1.0}, "build": {"brain": "31abec1e5b36", "ctrl": "rules@1", "dirty": False}, **over}


LOST = dict(status="stalled", why="15 s without getting closer, by its own map", failed=["stalled: 15 s without getting closer, by its own map"], ok=False)

# ---- the codes
for want, r in (("reached", result()), ("right_refusal", result(status="refused", why="no path on the map")), ("no_closer", result(**LOST)),
                ("marching", result(status="stalled", why="stuck: walking without moving", ok=False)),
                ("no_room_to_turn", result(status="refused", why="no room to turn (0.14 m to an obstacle, inf m to a drop)", ok=False)),
                ("no_path", result(status="refused", why="no path on the map", ok=False)), ("timeout", result(status="timeout", ok=False)),
                ("wrong_place", result(failed=["said reached 0.90 m from the goal (over 0.3 m)"], ok=False)), ("error", result(status="failed", why="TimeoutError: timed out", ok=False)),
                ("touch", result(failed=["contact at 59.197 s: ankle_left into dense7, 1.5 mm deep"], ok=False)), ("fall", result(status="stopped_by_guardrail", failed=["fall at 3.1 s: trunk 0.01 m"], ok=False)),
                ("drop", result(failed=["drop_margin at 9.0 s: 0.010 m from a drop's edge"], ok=False)), ("left_the_room", result(failed=["bounds at 9.0 s: at (9, 9), outside the scene"], ok=False)),
                ("stopped", result(status="stopped_by_guardrail", ok=False)), ("other", result(status="refused", why="something new", ok=False)), (None, result(ok=None))):
    check(f"an ending is {want}", ending.code(r) == want, ending.code(r))
check("every code a rule can give is in CODES", {*ending.RULES.values(), *(c for _, _, c in ending.SAID)} <= set(ending.CODES))
nav = "".join((REPO / "libs/navcore/src/navcore" / f).read_text() for f in ("navigator.py", "goals.py"))
check("the navigator still says each of the words a code is read from", all(w in nav for _, w, _ in ending.SAID), [w for _, w, _ in ending.SAID if w not in nav])
judge = (REPO / "libs/runner/src/outpost_runner/evaluator.py").read_text()
check("... and the referee each of its rules", all(f'("{r}"' in judge for r in ending.RULES), [r for r in ending.RULES if f'("{r}"' not in judge])

# ---- the score
two = [result(n=1), result(n=2, **LOST), result(seed=2, n=3), result(seed=2, n=4, failed=["contact at 1 s: a into b"], ok=False)]
s = ps.score(two, "a1", "main", "round-1", {"26": "chair_cluster"})
check("the totals, the rooms and each drive's ending", (s["passes"], s["scenes"], s["runs_per_scene"], s["contacts"], s["commit"]) == (2, 2, 2, 1, "31abec1e5b36")
      and [b["scene"] for b in s["by_scene"]] == ["chair_cluster-s1", "chair_cluster-s2"] and [d["ended"] for b in s["by_scene"] for d in b["drives"]] == ["reached", "no_closer", "reached", "touch"], s)
check("a room keeps its own id without --family", ps.score(two, "a1", "main", "r")["by_scene"][0]["scene"] == "ch26-s1")


def refusal(results, **k):
    try:
        ps.score(results, "a1", "main", "r", **k)
    except ps.Refused as e:
        return str(e)
    return ""


B = {"brain": "31abec1e5b36", "ctrl": "rules@1", "dirty": False}
for name, r, words in (("no verdict", [result(ok=None, no_verdict="rtf_low")], "no verdict"), ("a slow simulator", [result(clock={"rtf": 0.8})], "0.80 of real time"),
                       ("uneven rooms", [*two, result(seed=3, n=9)], "not ch26-s3"), ("two commits", [result(), result(seed=2, build={**B, "brain": "aaaaaaa"})], "more than one commit"),
                       ("two drivers", [result(), result(seed=2, build={**B, "ctrl": "learned@d56"})], "one side at a time"), ("uncommitted code", [result(build={**B, "dirty": True})], "not committed"),
                       ("no commit", [result(build={})], "which commit")):
    check(f"refused: {name}", words in refusal(r), refusal(r))


# ---- the command, against a Workshop that answers as the real one does
class Shop(BaseHTTPRequestHandler):
    keeps, merge, project, got = False, False, None, []

    def _say(self, code, doc):
        body = json.dumps(doc).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._say(200, {"projects": [], **({"score_drives": True} if Shop.keeps else {})} if self.path.endswith("/projects") else Shop.project)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Shop.got.append((self.path, self.headers.get("X-Client"), body))
        if Shop.merge:
            Shop.project["attempts"][0]["scores"].clear()
        if self.path.endswith("/scores"):
            Shop.project["attempts"][0]["scores"].append(body)
        self._say(200, Shop.project)

    def log_message(self, *a):
        pass


web = HTTPServer(("127.0.0.1", 0), Shop)
threading.Thread(target=web.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{web.server_port}"


def run(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = ps.main([*args])
    return code, out.getvalue(), err.getvalue()


with tempfile.TemporaryDirectory() as d:
    for i, r in enumerate([*two, result(ch=1, n=8)]):
        f = Path(d) / "side" / f"rep{i}" / r["scene"] / f"run-{i}" / "result.json"
        f.parent.mkdir(parents=True)
        f.write_text(json.dumps(r))
    f = Path(d) / "side" / "void" / "run-9" / "result.json"
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps(result(n=99, ok=None)))
    args = [str(Path(d) / "side"), "--project", "p-2026-12-31", "--set", "main", "--source", "round-1", "--only", "26", "--url", url]
    Shop.project = {"baseline_scores": [], "attempts": [{"id": "a1", "scores": []}]}
    code, out, err = run(*args, "--target", "a1")
    check("without --send it says what it would write and writes nothing; a drive under void/ is not read", code == 0 and "2 of 4 reached" in out and "nothing sent" in err and Shop.got == [], (code, out, err))
    code, out, err = run(*args, "--target", "a1", "--send")
    path, client, body = Shop.got[0] if Shop.got else ("", "", {"by_scene": [{}]})
    check("--send writes one score to the project, by name; a Workshop that keeps no drives gets none, and that is said",
          code == 0 and path == "/api/v1/projects/p-2026-12-31/scores" and client == "outpost-runner" and "drives" not in body["by_scene"][0] and "was not sent" in err, (code, err, Shop.got))
    code, out, err = run(*args, "--target", "a1", "--send")
    check("the same score a second time is refused", code == 2 and "already" in err and len(Shop.got) == 1, (code, err))
    Shop.keeps, Shop.project = True, {"baseline_scores": [], "attempts": [{"id": "a1", "scores": []}]}
    code, out, err = run(*args, "--target", "a1", "--send")
    check("a Workshop that keeps them gets every drive with its run and its ending", code == 0 and Shop.got[1][2]["by_scene"][0]["drives"][1] == {"run": "duck/ch26-s1/run-2", "passed": False, "ended": "no_closer", "contacts": 0}, Shop.got[-1])
    code, out, err = run(*args, "--target", "a1", "--send")
    check("... and a second time is refused there too", code == 2 and "already" in err and len(Shop.got) == 2, (code, err))
    old = {**Shop.got[1][2], "commit": "31abec1e5b36405234b93ff6d838aea5bcadbf54", "by_scene": [{k: v for k, v in b.items() if k != "drives"} for b in Shop.got[1][2]["by_scene"]]}
    Shop.project, Shop.merge = {"baseline_scores": [], "attempts": [{"id": "a1", "scores": [old]}]}, True
    code, out, err = run(*args, "--target", "a1", "--send")
    check("a score entered before without its drives may be sent again with them", code == 0 and "drives" in Shop.got[2][2]["by_scene"][0], (code, err))
    Shop.project = {"baseline_scores": [], "attempts": [{"id": "a1", "scores": [{**old, "source": {"type": "lab_run", "id": "its-own-name"}}]}]}
    code, out, err = run(*args, "--target", "a1", "--send")
    check("the same score under another source's name is refused, and the name to give is said", code == 2 and "--source its-own-name" in err and len(Shop.got) == 3, (code, err))
    Shop.project = {"baseline_scores": [], "attempts": [{"id": "a1", "scores": [{**old, "contacts": 0}]}]}
    code, out, err = run(*args, "--target", "a1", "--send")
    check("... but not one that says something else", code == 2 and "already" in err and len(Shop.got) == 3, (code, err))
    code, out, err = run(*args, "--target", "a7", "--send")
    check("an attempt the project does not have is refused", code == 2 and "no attempt a7" in err and len(Shop.got) == 3, (code, err))

# ---- the rooms and the paths, from what each drive kept
SCENE = """<mujoco><worldbody><light/><geom name="floor" type="box" size="2 2 0.02" pos="0 0 -0.02"/>
<geom name="room_s" type="box" size="2 0.02 0.25" pos="1 -1 0.25" quat="1 0 0 0"/><geom name="post" type="cylinder" size="0.05 0.2" pos="{x} 0.3 0.2"/>
<geom name="crate" type="box" size="0.1 0.2 0.1" pos="1.5 0 0.1" quat="0.7071 0 0 0.7071"/></worldbody></mujoco>"""
BEND = [[0.01 * i, 0.0] for i in range(100)] + [[1.0, 0.01 * i] for i in range(100)]


def folder(d, name, r, x=0.8, points=BEND):
    to = Path(d) / name / r["scene"] / f"run-{r['run'][-1]}"
    to.mkdir(parents=True)
    (to / "result.json").write_text(json.dumps({**r, "goal": [1.0, 0.99]}))
    (to / "scene.xml").write_text(SCENE.format(x=x))
    if points:
        (to / "truth.jsonl").write_text("\n".join(json.dumps({"pose": [*p, 0.0], "t": i}) for i, p in enumerate(points)))
    return to


with tempfile.TemporaryDirectory() as d:
    one = folder(d, "a", result(n=1))
    check("a room from its scene file: walls and things, no floor; a round thing by its radius, a turn as an angle",
          drive_path.boxes(one / "scene.xml") == [["room_s", 1.0, -1.0, 2.0, 0.02, 0.0], ["post", 0.8, 0.3, 0.05, 0.05, 0.0], ["crate", 1.5, 0.0, 0.1, 0.2, 1.5708]], drive_path.boxes(one / "scene.xml"))
    check("a path keeps its ends and its corner, and nothing it does not need", drive_path.driven(one / "truth.jsonl") == [[0.0, 0.0], [1.0, 0.0], [1.0, 0.99]], drive_path.driven(one / "truth.jsonl"))
    saw = folder(d, "saw", result(n=2), points=[[0.1 * i, 0.1 * (i % 2)] for i in range(300)])
    check("a path that never goes straight still has at most 40 points", 2 <= len(drive_path.driven(saw / "truth.jsonl")) <= 40)
    check("a robot that stood still has its two ends", drive_path.driven(folder(d, "still", result(n=3), points=[[0.0, 0.0]] * 9) / "truth.jsonl") == [[0.0, 0.0], [0.0, 0.0]])
    folder(d, "b", result(n=4), points=None)
    got = ps.drives([Path(d) / "a", Path(d) / "b"])
    two = ps.score(got, "a1", "main", "r")["by_scene"][0]["drives"]
    check("each drive has its own path; one that kept no true positions has none", [len(x.get("path", [])) for x in two] == [3, 0], two)
    room = {"id": "ch26-s1", "start": [0.0, 0.0], "goal": [1.0, 0.99], "boxes": drive_path.boxes(one / "scene.xml")}
    check("a room once, from the drives themselves", ps.rooms_of(got) == [room], ps.rooms_of(got))
    folder(d, "c", result(n=5), x=0.9)
    try:
        ps.rooms_of(ps.drives([Path(d) / "a", Path(d) / "c"]))
        check("drives of one room that disagree on where things stand are refused", False)
    except ps.Refused as e:
        check("drives of one room that disagree on where things stand are refused", "stands elsewhere" in str(e), e)

    Shop.keeps, Shop.merge, Shop.got[:] = True, False, []
    old = {"id": "ch26-s1", "family": "Chairs", "start": [0, 0], "goal": [1, 1], "boxes": [["post", 0.7, 0.3, 0.05, 0.05, 0.0]]}
    other = {**old, "id": "ch26-s9"}
    Shop.project = {"baseline_scores": [], "attempts": [{"id": "a1", "scores": []}], "rooms": {"main": [old, other]}}
    args = ["--project", "p", "--set", "main", "--source", "r1", "--target", "a1", "--url", url, "--send"]
    code, out, err = run(str(Path(d) / "a"), *args)
    check("the rooms go first, then the score: a drawing with no path on it is replaced and keeps its family's name, the set's other rooms stay",
          code == 0 and [p.rsplit("/", 1)[1] for p, _, _ in Shop.got] == ["rooms", "scores"] and Shop.got[0][2] == {"set": "main", "rooms": [{**room, "family": "Chairs"}, other]}
          and len(Shop.got[1][2]["by_scene"][0]["drives"][0]["path"]) == 3, (code, err, Shop.got))
    Shop.project["rooms"] = {"main": Shop.got[0][2]["rooms"]}
    Shop.got.clear()
    code, out, err = run(str(Path(d) / "a"), *[x if x != "r1" else "r2" for x in args])
    check("rooms that are drawn so already are not sent again", code == 0 and [p.rsplit("/", 1)[1] for p, _, _ in Shop.got] == ["scores"], (code, err, Shop.got))
    named = ["--set-title", "34 new rooms"]
    for i, (sets, words, sent) in enumerate((([{"name": "main", "title": None}], "entered", {"title": "34 new rooms"}), ([{"name": "main", "title": "34 new rooms"}], "entered", None),
                                             ([{"name": "main"}], "title was not sent", None))):
        Shop.got.clear()
        Shop.project["sets"] = sets
        code, out, err = run(str(Path(d) / "a"), *[x if x != "r1" else f"t{i}" for x in args], *named)
        first = Shop.got[0] if Shop.got else ("", "", {})
        check(f"a set's plain name goes with the drawings that are there, once, and never to a Workshop that keeps none ({i})",
              code == 0 and words in err and ("not sent" in err) == (i == 2) and (first[2] == {"set": "main", "rooms": Shop.project["rooms"]["main"], **sent} if sent else len(Shop.got) == 1), (code, err, Shop.got))
    Shop.got.clear()
    code, out, err = run(str(Path(d) / "a"), *[x if x != "r1" else "t9" for x in args], "--set-title", "x" * 65)
    check("a title that is too long is refused before anything is written", code == 2 and "64" in err and Shop.got == [], (code, err))
    code, out, err = run(str(Path(d) / "c"), *[x if x != "r1" else "r3" for x in args])
    check("a drawing that paths lie on is never moved: nothing is written", code == 2 and "other drives' paths lie on it" in err and Shop.got == [], (code, err, Shop.got))
web.shutdown()
web.server_close()
code, out, err = run(str(REPO / "scenes"), "--project", "p", "--set", "m", "--source", "r", "--target", "a1")
check("a folder with no drives is refused", code == 2 and "no drive" in err, (code, err))
print("PROJECT-SCORES " + ("FAIL " + ", ".join(bad) if bad else "PASS"))
sys.exit(bool(bad))
