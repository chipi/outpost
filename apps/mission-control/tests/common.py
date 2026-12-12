"""Shared by the tests: the check helper, a fake clock, the fake robot's file, and a Mission Control built
on them. Nothing here touches a real robot or the simulator."""

import copy
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from mission_control.core import MissionControl, TICK_S
from mission_control.robots import RobotConfig

failures: list = []
# the duck's registration (phase 5 step 1): Mission Control has no robot's package installed, so a test names the duck by its file
DUCK_REGISTRATION = Path(__file__).resolve().parents[3] / "robots" / "duck" / "registration.json"


def installation_file(path: Path, robots: dict | None = None, **top) -> Path:
    """A test's own installation file at `path`: the duck registered by its file, each robot's other settings merged in, and the
    top-level keys given (state, observatory, ...). This machine's installation is never read by a test."""
    rs = {"duck": {"registration": str(DUCK_REGISTRATION)}}
    for name, extra in (robots or {}).items():
        rs.setdefault(name, {}).update(extra)
    path.write_text(json.dumps({"installation": 1, **top, "robots": rs}))
    return path


class GateProcess:
    """The duck's gate as the program an operator starts (`lab-gate`, libs/runner), in front of a stand-in robotd's socket, for the adapter tests (ADR-0040 decision 7: Mission
    Control's tests import nothing of the runner). The arguments are the old in-process `Proxy`'s so a test changes one line: the gate reads the duck's own open methods from its
    profile (`open_methods` is ignored here), `takeover_names` is written to a file for `--takeover-names`, `log` and `lease_s` are flags."""

    PROGRAM = Path(__file__).resolve().parents[3] / "libs" / "runner" / ".venv" / "bin" / "lab-gate"

    def __init__(self, listen: Path, upstream: Path, open_methods=None, takeover_names=(), log: Path | None = None, lease_s: float = 10.0):
        self.listen, self.upstream, self.log, self.lease_s, self.names = Path(listen), Path(upstream), log, lease_s, sorted(takeover_names)
        self.proc = None

    def start(self) -> None:
        if not self.PROGRAM.is_file():
            raise SystemExit(f"FAIL {self.PROGRAM} is not there: make libs-sync builds it")
        folder = self.listen.parent
        installed = installation_file(folder / f"{self.listen.stem}-installation.json")
        argv = [str(self.PROGRAM), "--robot", "duck", "--listen", str(self.listen), "--upstream", str(self.upstream), "--lease-s", str(self.lease_s)]
        if self.log is not None:
            argv += ["--log", str(self.log)]
        if self.names:
            names = folder / f"{self.listen.stem}-takeover.txt"
            names.write_text("\n".join(self.names) + "\n")
            argv += ["--takeover-names", str(names)]
        self.listen.unlink(missing_ok=True)
        out = open(folder / f"{self.listen.stem}-gate.log", "w")
        self.proc = subprocess.Popen(argv, stdout=out, stderr=subprocess.STDOUT, start_new_session=True, env=dict(os.environ, OUTPOST_INSTALLATION=str(installed)))
        end = time.monotonic() + 30
        while not self.listen.exists():
            if self.proc.poll() is not None or time.monotonic() > end:
                raise RuntimeError(f"lab-gate did not listen on {self.listen}: {(folder / f'{self.listen.stem}-gate.log').read_text()[-400:]}")
            time.sleep(0.05)

    def stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            os.killpg(self.proc.pid, signal.SIGTERM)
            try:
                self.proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                os.killpg(self.proc.pid, signal.SIGKILL)
        self.proc = None


def pointer(robot: str, rid: str, label: str, **adapter) -> dict:
    """A robot file that points at a registered robot, in code: the LEGO adapter's block, `adapter` its own keys (a gate, a navigator). The tests that
    assemble a stack by hand (C6 replaces them with the core path) name where it is in their own installation (`robots.<robot>.connections`, `.navigator`),
    or here; no robot file is kept on disk for a robot that has installation entries (ADR-0040 decision 4)."""
    return {"id": rid, "label": label, "robot": robot, "adapter": {"type": "lego", "call_timeout_s": 5.0, **adapter}}


NXT_POINTER = pointer("nxt-shooterbot", "nxt-1", "NXT Shooterbot")


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:200]}]" if detail else ""))
    if not cond:
        failures.append(name)


def finish(label: str) -> None:
    if failures:
        print(f"FAIL {label}: {len(failures)} failed: {failures}")
        sys.exit(1)
    print(f"PASS {label}")


class Clock:
    def __init__(self, t: float = 1000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, dt: float) -> None:
        self.t += dt


FAKE_FILE = {
    "id": "fake-1",
    "label": "Fake robot",
    "kind": "fake",
    "adapter": {"type": "fake"},
    "factsheet": {"typeSpecification": {"seriesName": "Fake robot", "mobileRobotKinematics": "DIFFERENTIAL"},
                  "physicalParameters": {"maximumSpeed": 0.5, "maximumAngularSpeed": 1.5}},
    "control": {"deadman_s": 0.5, "lease_s": 20.0, "takeover": ["operator-laptop"]},
    "capabilities": {
        "sensors": [],
        "recognisers": [{"name": "fake-camera", "kinds": ["fridge", "sofa", "desk", "plant"], "frame": "site"}],
        "localisation": {"frame": "site", "how": "dock"},
        "map": {"kind": "occupancy_grid", "resolution_m": 0.5},
        "navigator": {"goal_kinds": ["point", "go_to_object", "go_to_area", "explore", "inventory"],
                      "conditions": ["within_m", "within_s", "facing_deg"]},
        "guardrails": ["contact", "fall", "drop_clearance", "stuck", "time_limit", "no_go_area", "max_speed"],
        "skills": [],
        "description": "fake",
    },
    "rates": {"state_hz": 2.0, "map_hz": 1.0, "max_state_hz": 10.0},
}


def robot_file(rid: str = "fake-1", **over) -> dict:
    raw = copy.deepcopy(FAKE_FILE)
    raw["id"] = rid
    raw.update(over)
    return raw


def make_mc(clock: Clock, *files, state_dir=None) -> MissionControl:
    configs = [RobotConfig(f) for f in (files or (robot_file(),))]
    return MissionControl(configs, state_dir=state_dir, clock=clock, wall=clock)


def run_for(mc: MissionControl, clock: Clock, seconds: float, until=None, dt: float = TICK_S) -> float:
    """Tick Mission Control `dt` at a time for up to `seconds` of fake time, or until `until()` is true.
    Returns the time spent."""
    spent = 0.0
    while spent < seconds - 1e-9:
        clock.advance(dt)
        spent += dt
        mc.tick()
        if until is not None and until():
            break
    return spent


def run_state(mc: MissionControl, run_id: int) -> str:
    return mc.get_run(run_id)["state"]


def finish_run(mc, clock, run_id, seconds: float = 120.0) -> dict:
    from mission_control.goals import TERMINAL
    run_for(mc, clock, seconds, until=lambda: run_state(mc, run_id) in TERMINAL)
    return mc.get_run(run_id)
