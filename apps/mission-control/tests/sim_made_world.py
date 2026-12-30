"""NOT in CI (a simulator): a robot driven in a world a person made (RFC-0063), as a person does it. The world is made in the Workshop, chosen in Mission Control, driven in from its start to
another room, read back in the Observatory; then it is changed, and the robot is brought up in the new version. Over the shared stack (corepath.Stack), with a Workshop beside its three programs.

Run under the simulator's lock: outpost-host lock -- uv run --frozen python tests/sim_made_world.py [--robot ev3-base] [--world family-flat] [--room Kitchen]"""

import argparse
import json
import math
from pathlib import Path

from common import check, finish
from corepath import REPO, Stack, Stop, call, check_imports, free_port, pose, wait_for
from runfile import scenefile

ap = argparse.ArgumentParser()
ap.add_argument("--robot", default="ev3-base")
ap.add_argument("--env", default="mujoco")
ap.add_argument("--world", default="family-flat", help="one of the Workshop's examples")
ap.add_argument("--room", default="Kitchen")
ap.add_argument("--keep", action="store_true")
args = ap.parse_args(None if __name__ == "__main__" else [])      # sim_find_things.py uses its Workshop
WITHIN_S = 300
RUG = {"do": "paint", "colour": "red", "rect": [1, 2, 1, 2]}


class WithWorkshop(Stack):
    """The Workshop is started first, and the Observatory is told where it is, as the deployment does (OBSERVATORY_WORKSHOP)."""

    def _start(self, name, argv, env):
        if name == "observatory":
            port = free_port()
            self.workshop = f"http://127.0.0.1:{port}"
            (self.state / "units.json").write_text("{}")
            super()._start("workshop", ["uv", "run", "--frozen", "--project", str(REPO / "apps" / "workshop"), "outpost-workshop", "serve", "--port", str(port), "--units", str(self.state / "units.json"),
                                        "--state", str(self.state / "workshop")], env)
            self.procs.append(self.procs.pop(1))        # the stack knows its own programs by their place in this list
            env = dict(env, OBSERVATORY_WORKSHOP=self.workshop)
            p = super()._start(name, argv, env)
            self.procs.insert(1, self.procs.pop())
            return p
        if name == "mission-control":
            p = super()._start(name, argv, env)
            self.procs.insert(2, self.procs.pop())
            return p
        return super()._start(name, argv, env)

    def worlds(self, method, path="", body=None):
        return call(method, f"{self.workshop}/api/v1/worlds{path}", body, 60.0)

    def up_in(self, world: str) -> bool:
        st, b = self.api("POST", f"/robots/{self.robot}/environment", {"environment": self.environment, "world": world})
        check("Mission Control takes the world", st == 202 or st == 200, (st, b))
        return bool(wait_for(lambda: (r := self.env_row()).get("up") and r.get("world") == world, 180, 2.0)) and bool(wait_for(lambda: self.robot_view().get("online"), 90, 1.0))


def spot_in(scene: dict, room: str, clear_m: float = 0.45) -> tuple:
    """The point of the room nearest its middle that is at least clear_m from everything in it."""
    r = next(r for r in scene["rooms"] if r["name"] == room)
    things = [(b["cx"], b["cy"], b["hx"], b["hy"], b["yaw"]) for b in scene["boxes"]]
    things += [(o["pose"]["x"], o["pose"]["y"], o["size_m"][0] / 2, o["size_m"][1] / 2, o["pose"]["yaw"]) for o in scene.get("objects") or []]

    def off(x, y, b):
        cx, cy, hx, hy, yaw = b
        dx, dy = x - cx, y - cy
        u, v = dx * math.cos(yaw) + dy * math.sin(yaw), dy * math.cos(yaw) - dx * math.sin(yaw)
        return math.hypot(max(abs(u) - hx, 0), max(abs(v) - hy, 0))

    mid = ((r["x0"] + r["x1"]) / 2, (r["y0"] + r["y1"]) / 2)
    points = [(r["x0"] + i * 0.05, r["y0"] + j * 0.05) for i in range(int((r["x1"] - r["x0"]) / 0.05)) for j in range(int((r["y1"] - r["y0"]) / 0.05))]
    free = [p for p in points if all(off(*p, b) >= clear_m for b in things) and min(p[0] - r["x0"], r["x1"] - p[0], p[1] - r["y0"], r["y1"] - p[1]) >= clear_m]
    if not free:
        raise Stop(f"no free spot in {room}")
    return tuple(round(v, 2) for v in min(free, key=lambda p: math.dist(p, mid)))


def main() -> None:
    check_imports(Path(__file__))
    with WithWorkshop(args.robot, args.env, keep=args.keep, prefix="mw-") as s:
        if not wait_for(lambda: s.worlds("GET")[0] == 200, 60):
            raise Stop("the Workshop did not come up: " + s.log_tail("workshop", 600))
        st, w = s.worlds("POST", "", {"example": args.world})
        check("the world is made in the Workshop", st == 201, (st, w))
        st, b = s.api("GET", f"/robots/{args.robot}/worlds", timeout=60.0)
        mine = next((x for x in b.get("worlds", []) if x.get("world") == w["id"]), None)
        check("Mission Control offers it, and nothing in it speaks against this robot", bool(mine) and mine["missions"] is True, (b.get("made_why"), mine))
        if not mine:
            raise Stop("the world is not offered")
        first = mine["id"]
        ok = s.up_in(first)
        check("the robot is up in the made world, and online", ok, s.host("GET", "/status")[1] if not ok else None)
        if not ok:
            raise Stop("the robot did not come up: " + str([(p.name, p.read_text()[-400:]) for p in s.entry_folder.glob("*.log")]))
        scene = s.worlds("GET", f"/{w['id']}")[1]["scene"]
        check("the simulator has the world the person made", scenefile.content_id(scene) == first)
        at = s.truth()
        check("it stands at the world's start", math.dist(at[:2], scene["starts"]["default"][:2]) < 0.1, at)
        x, y = spot_in(scene, args.room)
        print(f"     the goal: {args.room}, ({x}, {y})", flush=True)
        st, b = s.api("POST", "/goal-runs", {"goal": {"kind": "point", "params": {"x": x, "y": y}, "done_when": {"within_s": WITHIN_S}}, "robots": [args.robot], "map_mode": "scene",
                                             "start_pose": pose(scene["starts"]["default"])})
        check("the goal is accepted", st == 201, (st, b))
        if st != 201:
            raise Stop("the goal was refused")
        run = s.finished(b["run"]["id"], WITHIN_S + 60) or {}
        end = s.truth()
        check(f"the robot reaches the {args.room}", run.get("state") == "reached" and math.dist(end[:2], (x, y)) < 0.3, (run.get("state"), run.get("reason"), end))
        print(f"     it ended at ({end[0]:.2f}, {end[1]:.2f}), {math.dist(end[:2], (x, y)):.2f} m from the goal, {run.get('state')} {run.get('reason') or ''}", flush=True)
        key = run.get("run_key")
        got = wait_for(lambda: (r := s.observatory(f"/runs/{key}"))[0] == 200 and r[1], 60, 1.0) if key else None
        check("the run is in the Observatory", bool(got), key)
        folder = s.data / "runs" / (key or "none")
        rtf = next((v for f in sorted(folder.glob("*.json")) if (v := (json.loads(f.read_text()).get("clock") or {}).get("rtf")) is not None), None)
        check("... and the simulator kept its time (rtf at least 0.95), so it is a result", rtf is not None and rtf >= 0.95, (rtf, sorted(f.name for f in folder.glob("*"))))
        st, kept = s.observatory(f"/scenes/{first}")
        check("... with the world it was driven in, whole", st == 200 and kept.get("boxes") == scene["boxes"] and kept.get("objects") == scene.get("objects") and kept.get("markings") == scene.get("markings"), st)

        st, b = s.worlds("POST", f"/{w['id']}/steps", {"base": 1, "steps": [RUG]})
        check("the world is changed", st == 201 and b.get("version") == 2, (st, b))
        s.host("POST", "/down", {"robot": args.robot})
        wait_for(lambda: (s.host("GET", "/status")[1].get("robots", {}).get(args.robot) or {}).get("state", "down") == "down", 60, 1.0)
        second = b["versions"][-1]["scene"]
        ok = s.up_in(second)
        check("the robot is up in the new version", ok and second != first, s.host("GET", "/status")[1] if not ok else None)
        sites = [x for x in s.j("GET", "/sites").get("sites", []) if x.get("kind", "").startswith("world ")]
        check("... in the same places as before", len(sites) == 1, [(x.get("name"), x.get("kind")) for x in sites])
        s.down()


if __name__ == "__main__":
    try:
        main()
    except Stop as exc:
        check("the session stopped at the first step that cannot proceed", False, str(exc))
    finish(f"made world {args.world}: {args.robot} on {args.env}")
