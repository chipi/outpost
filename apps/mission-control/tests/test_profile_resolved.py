"""RFC-0044 step 1, the resolved values: the LEGO adapter Mission Control builds for a robot's installation entry (environments.py, the only way a
simulated robot reaches it) has `max_vx` and `max_vyaw` equal to the merged profile's `locomotion.cruise_mps` and `yaw_max_rad_s`, for each of the NXT
and the EV3 base, in `sim` (the `mujoco` entry) and in `real` (the `real` entry). Equality only: it catches a wrong value, not a bypass that happens to
agree; it passes on main by design (equal today), and test_nxt_registered.py holds the NXT's 0.3 and 1.85 beside it. The consumers the later steps
move join this file. No gate, no host service and no simulator runs.
Run: make test-mission-control"""

import atexit
import json
import os
import shutil
import tempfile
from pathlib import Path

from common import check, finish

from mission_control.environments import Environments, robot_configs
from mission_control.lego import LegoAdapter
from runfile import installation, registry
from runfile.profile import load_profile

REPO = Path(__file__).resolve().parents[3]
tmp = Path(tempfile.mkdtemp(prefix="mc-profile-resolved-"))
atexit.register(shutil.rmtree, tmp, True)

ROBOTS = ("nxt-shooterbot", "ev3-base")
HOST = "http://127.0.0.1:1"        # never called: the entries are only read
path = tmp / "installation.json"
path.write_text(json.dumps({
    "installation": 1, "state": str(tmp / "state"),
    "environments": [{"robot": r, "environment": e, "host": HOST, **({"spawn": [0, 0, 0]} if e == "mujoco" else {})} for r in ROBOTS for e in ("mujoco", "real")],
    "robots": {r: {"registration": str(REPO / "robots" / r / "registration.json")} for r in ROBOTS}}))
os.environ[installation.ENV] = str(path)
inst = installation.load(path)

for robot in ROBOTS:
    for environment, variant in (("mujoco", "sim"), ("real", "real")):
        envs = Environments(inst, token=None, ttl=0.0)
        envs.choose(robot, environment)
        cfg = next(c for c in robot_configs(inst, envs, set()) if c.id == robot)
        adapter = LegoAdapter(cfg)
        merged = load_profile(registry.profile_file(robot), variant).locomotion
        check(f"{robot} in {environment}: the adapter is made in the {variant} variant, from the entry", cfg.variant == variant and cfg.environments is envs, cfg.variant)
        check(f"{robot} in {environment}: max_vx and max_vyaw are the merged {variant} profile's cruise_mps and yaw_max_rad_s",
              (adapter.max_vx, adapter.max_vyaw) == (merged.cruise_mps, merged.yaw_max_rad_s), (adapter.max_vx, adapter.max_vyaw, merged.cruise_mps, merged.yaw_max_rad_s))

finish("test_profile_resolved")
