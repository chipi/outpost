"""The runner's apartment commands (outpost-runner go, outpost-runner explore, outpost-runner eval) refuse a robot with no live map (the LEGO robots', dead reckoning) in one
line naming the robot and the reason, before the host service is asked for anything; the duck passes the check. And challenges 24-31 draw
their seeds from the robot's profile (footprint.radius_m, overhead_clear_m or height_m), not the duck's constants (rule 1). The profiles are
the repository's; no simulator, no host service.
Run: cd libs/runner && uv run python tests/test_lego_commands.py"""

import atexit
import json
import os
import shutil
import socket
import sys
import tempfile
from pathlib import Path

from outpost_runner import challenge, challenges, evaluate, explore_run, go, robots
from runfile import installation

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


REPO = Path(__file__).resolve().parents[3]
tmp = Path(tempfile.mkdtemp(prefix="lego-commands-"))
atexit.register(shutil.rmtree, tmp, True)
ROBOTS = ("duck", "nxt-shooterbot", "ev3-base")
inst = tmp / "installation.json"
inst.write_text(json.dumps({"installation": 1, "robots": {n: {"registration": str(REPO / "robots" / n / "registration.json")} for n in ROBOTS}}))
os.environ[installation.ENV] = str(inst)
os.environ["OBSERVATORY_DATA"] = str(tmp / "data")


_probe = socket.socket()
_probe.bind(("127.0.0.1", 0))
NO_SERVICE = f"http://127.0.0.1:{_probe.getsockname()[1]}"      # held unlistened, so nothing answers there for the whole test
# Never the default URL: on 2026-12-15 this test reached the operator's host service on 127.0.0.1:8050 and brought the duck up.


def run(main, argv):
    """The command's exit text, or None when it got past its own checks (it then fails on the host service, which does not exist here)."""
    sys.argv = [*argv, "--host-service", NO_SERVICE]
    try:
        main()
    except SystemExit as e:
        return str(e.code)
    except Exception as e:      # the host service is not there: the command was past the robot check
        return None if "did not answer" in str(e) else f"{type(e).__name__}: {e}"
    return None


for robot in ("nxt-shooterbot", "ev3-base"):
    out = run(explore_run.main, ["outpost-runner explore", "--robot", "nxt-shooterbot", "--payload", "true"])
check("outpost-runner explore on the NXT with a navigator named by --payload is not refused for the map (that navigator's own)", out is None or "no live map" not in out, out)
for cmd, main, extra in (("outpost-runner go", go.main, ["1", "1"]), ("outpost-runner explore", explore_run.main, []), ("outpost-runner eval", evaluate.main, [])):
        out = run(main, [cmd, "--robot", robot, *extra])
        check(f"{cmd} on {robot} is refused, naming the robot, the missing map and the course to use",
              out is not None and robot in out and "no live map" in out and "outpost-runner challenge" in out, out)
for cmd, main, extra in (("outpost-runner go", go.main, ["1", "1"]), ("outpost-runner explore", explore_run.main, []), ("outpost-runner eval", evaluate.main, [])):
    out = run(main, [cmd, "--robot", "duck", *extra])
    check(f"{cmd} on the duck is not refused by the robot check", out is None or "no live map" not in out, out)

for robot in ("nxt-shooterbot", "ev3-base"):
    for c in ("22", "23"):
        out = run(challenge.main, ["outpost-runner challenge", c, "--robot", robot])
        check(f"outpost-runner challenge {c} on {robot} is refused: it explores and the robot has no live map", out is not None and "no live map" in out and robot in out, out)
    out = run(challenge.main, ["outpost-runner challenge", "29", "--robot", robot])
    check(f"outpost-runner challenge 29 on {robot} is refused, naming the missing profile value", out is not None and "min_passage_width_m" in out and robot in out, out)
    out = run(challenge.main, ["outpost-runner challenge", "1", "--robot", robot, "--depth-impairment", "1"])
    check(f"outpost-runner challenge 1 --depth-impairment on {robot} is refused: a one-beam sensor has no impairment stage", out is not None and "range1d" in out, out)
out = run(challenge.main, ["outpost-runner challenge", "29", "--robot", "duck"])
check("outpost-runner challenge 29 on the duck is not refused by these checks", out is None or "min_passage_width_m" not in out, out)
out = run(challenge.main, ["outpost-runner challenge", "22", "--robot", "duck"])
check("outpost-runner challenge 22 on the duck is not refused by these checks", out is None or "no live map" not in out, out)

radii = {}
for robot in ROBOTS:
    robots.select(robot)
    p = robots.profile("sim")
    radii[robot] = challenges.path_r_m()
    check(f"{robot}: the path test's radius is its profile's lethal_m",
          radii[robot] == p.footprint.lethal_m, radii[robot])
    check(f"{robot}: the overhead limit is its profile's overhead_clear_m, else its height",
          challenges.overhead_m() == p.get("footprint.overhead_clear_m", p.footprint.height_m), challenges.overhead_m())
    scenes = [challenges.draw(c, s)[0] for c in ("24", "25", "26", "27", "28") for s in (1, 2)]
    check(f"{robot}: challenges 24-28 draw, each with a path at the robot's own radius",
          all(challenges.reachable(sc.boxes, sc.goal) for sc in scenes), [sc.id for sc in scenes][:3])
check("the duck's footprint is not the LEGO robots' (each draws with its own)", len(set(radii.values())) == 3, radii)
robots.select("duck")
duck_boxes = challenges.build("24", 1).boxes
robots.select("nxt-shooterbot")
check("a seed's scene is the same for the duck and the NXT where both paths exist (24, seed 1: same walls)",
      [b.name for b in duck_boxes] == [b.name for b in challenges.build("24", 1).boxes])
print(f"\n{'FAIL' if failures else 'PASS'}: {len(failures)} failed")
sys.exit(1 if failures else 0)
