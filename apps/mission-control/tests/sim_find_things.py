"""NOT in CI (a simulator, and a vision model): "find the mug" (RFC-0066 T2). The camera robot is asked for five everyday things by name in five furnished homes, from two places each, 50 goals; the
simulator's truth says whether it stands at the thing it was asked for. Over the shared stack (corepath.Stack) with a Workshop beside it, so the homes come up as any made world does.

The registered robot does not look for a name nobody listed. This drives a copy of its profile, in this run's own folder, that does (`any_name`), read by the model named with --model.
A goal passes when the robot says `reached`, the thing nearest to it at the end is of the kind asked for, and that thing's edge is within NEAR_M of the robot's middle. Everything else is a miss, and each is
listed with its reason. A run that did not keep the simulator's time is no result.

    python tests/sim_find_things.py --plan                                       the homes and where everything stands; no simulator, no model
    outpost-host lock -- uv run --frozen python tests/sim_find_things.py --gateway FILE --model ALIAS --out FOLDER [--homes 1,2] [--things mug,ball]"""

import argparse
import json
import math
import random
import subprocess
import tempfile
from pathlib import Path

from common import check, finish
from corepath import REPO, Stop, call, check_imports, pose, wait_for
from runfile import scenefile
from runfile.profile import load_profile
from sim_made_world import WithWorkshop

ROBOT, ENV = "ev3-base-oak", "mujoco"
THINGS = ("mug", "ball", "book", "bottle", "teddy")
OTHERS = ("shoe", "toy car", "rubber duck")     # not asked for: something else to mistake for one
HOMES, WITHIN_S, NEAR_M, CLEAR_M, APART_M = 5, 480, 0.6, 0.45, 1.0
ROOMS = ("Living room", "Kitchen", "Bedroom", "Bathroom", "Child's room")


class Kept(WithWorkshop):
    """The stack with every picture the model was sent kept, in the entry's perception/frames: a miss is read from what the model saw."""

    def _start(self, name, argv, env):
        return super()._start(name, [*argv, "--keep-frames"] if name == "host" else argv, env)


def built(description: dict) -> dict:
    """The world file of a description, by the world builder's own command."""
    with tempfile.TemporaryDirectory() as tmp:
        steps = Path(tmp) / "steps.json"
        steps.write_text(json.dumps(description))
        done = subprocess.run(["uv", "run", "--frozen", "--quiet", "--project", str(REPO / "libs" / "worlds"), "outpost-world", "build", str(steps), "--out", tmp], capture_output=True, text=True)
        if done.returncode:
            raise Stop(f"the home was not built: {done.stderr[-400:]}")
        return json.loads((Path(tmp) / "scene.json").read_text())


def off(x: float, y: float, b: tuple) -> float:
    """How far a point is from a turned rectangle."""
    cx, cy, hx, hy, yaw = b
    dx, dy = x - cx, y - cy
    u, v = dx * math.cos(yaw) + dy * math.sin(yaw), dy * math.cos(yaw) - dx * math.sin(yaw)
    return math.hypot(max(abs(u) - hx, 0), max(abs(v) - hy, 0))


def boxes(scene: dict) -> list:
    return [(b["cx"], b["cy"], b["hx"], b["hy"], b["yaw"]) for b in scene["boxes"]]


def home(k: int) -> tuple:
    """(the description of home k, its goals): the example flat with its scattered toys taken out, the eight things each on a free spot of a room, and for each thing two places to start from, in two other rooms."""
    d = json.loads((REPO / "libs" / "worlds" / "src" / "worlds" / "examples" / "family-flat.json").read_text())
    d["steps"], d["name"] = [s for s in d["steps"] if s["do"] != "scatter"], f"Home {k}"
    scene, rng = built(d), random.Random(f"find-things-{k}")
    solid = boxes(scene)
    at0 = next(s for s in d["steps"] if s["do"] == "site")["start"]        # a description is in its own frame; a world file is written round its start
    rooms = {r["name"]: r for r in scene["rooms"]}

    def spot(room: str, taken: list) -> tuple:
        r = rooms[room]
        for _ in range(5000):
            x, y = rng.uniform(r["x0"] + CLEAR_M, r["x1"] - CLEAR_M), rng.uniform(r["y0"] + CLEAR_M, r["y1"] - CLEAR_M)
            if all(off(x, y, b) >= CLEAR_M for b in solid) and all(math.dist((x, y), t) >= APART_M for t in taken):
                return round(x, 2), round(y, 2)
        raise Stop(f"home {k}: no free spot in the {room}")

    order, where, taken = list(ROOMS), {}, []
    rng.shuffle(order)
    for i, thing in enumerate(THINGS + OTHERS):
        for room in order[i % len(order):] + order[:i % len(order)]:       # one thing asked for a room; a room with no space left passes its thing on
            try:
                p = spot(room, taken)
            except Stop:
                continue
            break
        else:
            raise Stop(f"home {k}: no room has space for the {thing}")
        where[thing] = (room, p)
        taken.append(p)
    c, s = math.cos(math.radians(at0[2])), math.sin(math.radians(at0[2]))
    for thing, (_, (x, y)) in where.items():
        d["steps"].append({"do": "put", "thing": thing, "name": f"the {thing}", "at": [round(at0[0] + c * x - s * y, 3), round(at0[1] + s * x + c * y, 3)], "turn": rng.randrange(0, 360, 15)})
    goals = []
    for thing in THINGS:
        others = [r for r in (*ROOMS, "Hall") if r != where[thing][0]]
        rng.shuffle(others)
        starts = []
        for room in others:
            try:
                starts.append((*spot(room, taken), round(rng.uniform(-math.pi, math.pi), 2)))
            except Stop:
                continue
            if len(starts) == 2:
                break
        goals += [{"home": k, "thing": thing, "room": where[thing][0], "start": list(p), "try": i} for i, p in enumerate(starts, 1)]
    return d, goals


def is_a(kind: str, thing: str) -> bool:
    """Whether a world's kind is the thing asked for: a coloured one is named by its colour too (`red_mug`)."""
    k, t = kind.replace(" ", "_"), thing.replace(" ", "_")
    return k == t or k.endswith("_" + t)


def judged(thing: str, state: str | None, end: tuple, objects: list) -> dict:
    """What the truth says of a goal that is over."""
    near = sorted(((off(*end[:2], (o["pose"]["x"], o["pose"]["y"], o["size_m"][0] / 2, o["size_m"][1] / 2, o["pose"]["yaw"])), o["kind"]) for o in objects), key=lambda q: q[0])
    away = min(a for a, k in near if is_a(k, thing))
    right = is_a(near[0][1], thing) and near[0][0] <= NEAR_M
    return {"passed": state == "reached" and right, "false_reached": state == "reached" and not right, "nearest": near[0][1], "nearest_m": round(near[0][0], 2), "asked_m": round(away, 2)}


def drive(s, goal: dict, scene: dict) -> dict:
    st, b = s.api("POST", "/goal-runs", {"goal": {"kind": "go_to_object", "params": {"kind": goal["thing"], "via": "perception", "search": True}, "budget": {"minutes": WITHIN_S / 60}, "done_when": {"within_s": WITHIN_S}},
                                         "robots": [ROBOT], "map_mode": "scene", "start_pose": pose(goal["start"])})
    if st != 201:
        return {**goal, "state": "refused", "reason": str(b)[:300], "passed": False}
    run = s.finished(b["run"]["id"], 3 * WITHIN_S) or {}
    out = {**goal, "state": run.get("state"), "reason": run.get("reason"), "run": run.get("run_key"), **judged(goal["thing"], run.get("state"), s.truth(), scene["objects"])}
    files = sorted((s.data / "runs" / (out["run"] or "none")).glob("*.json"))
    records = [json.loads(f.read_text()) or {} for f in files]
    out["rtf"] = next((c["rtf"] for c in (r.get("clock") for r in records) if isinstance(c, dict) and c.get("rtf") is not None), None)
    out["truth_error"] = next((r["truth_error"] for r in records if r.get("truth_error")), None)       # the truth's record broke off: the clock was read over a part of the run only
    out["sound"] = out["rtf"] is not None and out["rtf"] >= 0.95 and out["truth_error"] is None
    return out


def summary(rows: list) -> str:
    lines = [f"{sum(r['passed'] for r in rows if r.get('sound'))} of {sum(bool(r.get('sound')) for r in rows)} sound goals passed; said reached at something else: {sum(bool(r.get('false_reached')) for r in rows)}"]
    for t in THINGS:
        of = [r for r in rows if r["thing"] == t and r.get("sound")]
        if of:
            lines.append(f"  {t:8} {sum(r['passed'] for r in of)} of {len(of)}")
    lines += [f"  miss: home {r['home']} {r['thing']} try {r['try']}: {r['state']}, {r.get('reason') or 'no reason'}; it ended {r.get('nearest_m')} m from a {r.get('nearest')}, {r.get('asked_m')} m from the {r['thing']}"
              for r in rows if r.get("sound") and not r["passed"]]
    lines += [f"  no result: home {r['home']} {r['thing']} try {r['try']}: {r['state']}, rtf {r.get('rtf')}, {r.get('truth_error') or r.get('reason') or ''}" for r in rows if not r.get("sound")]
    return "\n".join(lines)


def plan(ks: list) -> None:
    for k in ks:
        d, goals = home(k)
        scene = built(d)
        kinds = [o["kind"] for o in scene["objects"]]
        check(f"home {k} has each thing asked for once, as a thing the robot's map does not have", all(sum(is_a(q, t) for q in kinds) == 1 for t in THINGS), kinds)
        check("... two goals for each", len(goals) == 2 * len(THINGS), goals)
        check("... the same again when made again", home(k) == (d, goals))
        clear = [min(off(*g["start"][:2], b) for b in boxes(scene)) for g in goals]
        check("... and every start is clear of the furniture", min(clear) >= CLEAR_M - 0.01, clear)
        for g in goals:
            print(f"     home {k}: {g['thing']:7} is in the {g['room']}, start {g['start']}")
    room = [{"kind": "red_mug", "pose": {"x": 1.0, "y": 0.0, "yaw": 0.0}, "size_m": [0.1, 0.1, 0.1]}, {"kind": "shoe", "pose": {"x": 3.0, "y": 0.0, "yaw": 0.0}, "size_m": [0.2, 0.1, 0.1]}]
    check("standing at the mug is a pass", judged("mug", "reached", (0.6, 0.0, 0.0), room)["passed"])
    check("saying so at the shoe is a false find", (q := judged("mug", "reached", (2.6, 0.0, 0.0), room))["false_reached"] and not q["passed"], q)
    check("... and in the middle of the floor too", judged("mug", "reached", (0.0, 0.0, 0.0), room)["false_reached"])
    check("a goal that says it did not find it is a miss, wherever it stands", not judged("mug", "not_found", (0.6, 0.0, 0.0), room)["passed"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--gateway", type=Path, help="a JSON file with the installation's `gateway` block: the model proxy, the file its key is in, and the model's alias with how it gives a box")
    ap.add_argument("--model", help="one of the gateway's aliases")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--homes", default=",".join(str(k) for k in range(1, HOMES + 1)))
    ap.add_argument("--things", default=",".join(THINGS))
    ap.add_argument("--tries", type=int, default=2)
    a = ap.parse_args()
    ks = [int(k) for k in a.homes.split(",")]
    if a.plan:
        return plan(ks)
    if not (a.gateway and a.model and a.out):
        ap.error("--gateway, --model and --out are needed to drive")
    check_imports(Path(__file__))
    a.out.mkdir(parents=True, exist_ok=True)
    own = json.loads((REPO / "robots" / ROBOT / "profile.json").read_text())
    own["variants"]["sim"]["sensors"]["perception"]["model"] = a.model
    next(r for r in own["variants"]["sim"]["capabilities"]["recognisers"] if r.get("interface") == "perception")["any_name"] = True
    profile = a.out / "profile.json"
    profile.write_text(json.dumps(own, indent=1))
    load_profile(profile, "sim")
    gateway = json.loads(a.gateway.read_text())
    rows, log = [], a.out / "goals.jsonl"
    for k in ks:
        d, goals = home(k)
        goals = [g for g in goals if g["thing"] in a.things.split(",") and g["try"] <= a.tries]
        with Kept(ROBOT, ENV, keep=True, prefix="ft-", seed_profile=profile, top={"gateway": gateway}) as s:
            if not wait_for(lambda: s.worlds("GET")[0] == 200, 60):
                raise Stop("the Workshop did not come up: " + s.log_tail("workshop", 600))
            st, w = s.worlds("POST", "", {"description": d})
            check(f"home {k} is made in the Workshop", st == 201, (st, w))
            scene = s.worlds("GET", f"/{w['id']}")[1]["scene"]
            if not s.up_in(scenefile.content_id(scene)):
                raise Stop(f"the robot did not come up in home {k}: {s.host('GET', '/status')[1]}")
            ai = wait_for(lambda: (q := (s.robot_view().get("camera_ai") or {})).get("state") in ("on", "failed", "off") and q, 120)
            check("its camera's model is on", bool(ai) and ai["state"] == "on", ai)
            if not ai or ai["state"] != "on":
                raise Stop(f"the camera's model is not on: {ai}")
            print(f"     home {k} runs in {s.tmp}", flush=True)
            for g in goals:
                r = drive(s, g, scene)
                rows.append(r)
                with open(log, "a") as f:
                    f.write(json.dumps(r) + "\n")
                print(f"     home {k} {g['thing']} try {g['try']}: {'PASS' if r['passed'] else 'miss'} {r['state']}, {r.get('reason') or ''} ({r.get('asked_m')} m from it, rtf {r.get('rtf')})", flush=True)
            check(f"home {k} is taken down", s.take_down())
    print(summary(rows))
    (a.out / "summary.txt").write_text(summary(rows) + "\n")
    check("every goal ended with an answer and kept the simulator's time", all(r.get("sound") for r in rows), [r for r in rows if not r.get("sound")][:3])


if __name__ == "__main__":
    try:
        main()
    except Stop as exc:
        check("the session stopped at the first step that cannot proceed", False, str(exc))
    finish("find things")
