"""The bench rig's REAL profile (robots/bench-rig/profile.json, not a copy of it) names the port its range sensor is on, so the simulated brick's `robot.state` has the sensor in
`sensors` where the `lego` reader looks for it (RFC-0042's amendment of 2026-12-22, ADR-0042's of 2026-12-23). Run: make test-gate ROBOT=ev3-base"""

import json
import sys
from pathlib import Path

from ev3test import check, finish

try:
    import mujoco  # noqa: F401
except ImportError:
    print("SKIP the bench rig's profile: this interpreter has no mujoco (nxt-web's venv does: make sync-gate)")
    sys.exit(0)

import ev3_sim_mujoco  # noqa: E402
from runfile.profile import load_profile  # noqa: E402

RIG = Path(__file__).resolve().parents[3] / "robots" / "bench-rig"
raw = json.loads((RIG / "profile.json").read_text())
check("the profile's range sensor names a port (a string)", isinstance(raw["sensors"]["range"].get("port"), str) and raw["sensors"]["range"]["port"], raw["sensors"]["range"])
profile = load_profile(RIG / "profile.json", "sim")
port = ev3_sim_mujoco.range_port(profile)
check("range_port gives the port from the real profile in the simulator's variant", port == raw["sensors"]["range"].get("port"), port)

hw = ev3_sim_mujoco.MujocoHardware(RIG / "robot.xml")
state = hw.read()
check("the simulated brick's `sensors` has the ultrasonic on that port, as the gate reads it", port is not None and state["sensors"].get(port, {}).get("kind") == "ultrasonic", state["sensors"])
finish("test_bench_rig_profile")
