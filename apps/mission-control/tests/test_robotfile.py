"""The robot file's format (RFC-0014 §3.3.1, docs/wip/ROBOT-FILE-FORMAT-PROPOSAL.md): a `factsheet` with VDA 5050 3.0.0's names, our own
blocks beside it, and the load-time checks. The shipped fake robot's file is loaded as it is; the pointer to a registered robot (the duck's `duck-sim` adapter, a robot with no
environment entries) is a file of this test's own: the duck has entries now, and no robot file ships for it.
Run: cd apps/mission-control && uv run python tests/test_robotfile.py"""

import atexit
import copy
import json
import shutil
import os
import tempfile
from pathlib import Path

from common import FAKE_FILE, check, finish, installation_file, robot_file

from mission_control.robots import ConfigError, RobotConfig, load_robot_files
from runfile import installation

CONTROL = Path(__file__).resolve().parents[1]
# the duck's file points at its profile: the robot's own here (registered by its file), whatever this machine's installation names
INST_DIR = Path(tempfile.mkdtemp(prefix="robotfile-"))
atexit.register(shutil.rmtree, INST_DIR, True)
os.environ[installation.ENV] = str(installation_file(INST_DIR / "installation.json"))


def refused(**over):
    try:
        RobotConfig(robot_file(**over))
    except ConfigError as exc:
        return str(exc)
    return None


NXT_FILE = json.loads(r"""{"id": "nxt-1", "label": "NXT Shooterbot", "kind": "nxt-shooterbot", "adapter": {"type": "lego", "gate": "127.0.0.1:8001", "call_timeout_s": 5.0}, "factsheet": {"typeSpecification": {"seriesName": "LEGO NXT 2.0 (8547)", "mobileRobotKinematics": "DIFFERENTIAL"}, "protocolFeatures": {"mobileRobotActions": [{"actionType": "fire", "actionScopes": ["INSTANT"], "blockingTypes": ["HARD"], "pauseAllowed": false, "cancelAllowed": false, "irreversible": true}]}}, "control": {"deadman_s": 0.6, "lease_s": 20.0, "takeover": []}, "capabilities": {"sensors": [{"id": "ultrasonic", "kind": "range", "port": "4", "source": "nxt-web", "range_m": 2.55}, {"id": "colour", "kind": "colour", "port": "3", "source": "nxt-web"}], "recognisers": [], "guardrails": [], "skills": [], "description": "LEGO NXT 2.0 on tracks, behind nxt-web; no pose, no map, no navigator: status, drive and STOP only. Its speeds are not measured: full_speed_mps and full_turn_rps are assumed values for a full track command"}, "rates": {"state_hz": 2.0, "map_hz": 1.0, "max_state_hz": 10.0}}""")      # a LEGO robot file that holds the robot itself, as robots.nxt/nxt-1.json did before the real NXT became an installation entry

# --- the shipped files load, as they are ------------------------------------------------------------------------------------
POINTER_DIR = INST_DIR / "robots"
POINTER_DIR.mkdir()
POINTER_FILE = {"id": "duck-sim", "label": "Simulated duck", "robot": "duck", "adapter": {"type": "duck-sim"}}
(POINTER_DIR / "duck-sim.json").write_text(json.dumps(POINTER_FILE))
for folder, rid, kinematics in ((CONTROL / "robots.example", "fake-1", "DIFFERENTIAL"), (POINTER_DIR, "duck-sim", "LEGGED")):
    cfgs = load_robot_files(folder)
    cfg = cfgs[0]
    check(f"{folder.name}/{rid}.json loads", len(cfgs) == 1 and cfg.id == rid)
    check(f"{rid}: the factsheet has VDA's names for the type: {kinematics}", cfg.factsheet["typeSpecification"]["mobileRobotKinematics"] == kinematics, cfg.factsheet)
    check(f"{rid}: no field of the first format is left (drive, lease_s, takeover at the top)", "drive" not in cfg.capabilities)
duck = load_robot_files(POINTER_DIR)[0]
check("the duck: LEGGED, 0.3 m/s and 1.5 rad/s, from the factsheet", duck.factsheet["physicalParameters"] == {"maximumSpeed": 0.3, "maximumAngularSpeed": 1.5})
shipped = json.loads((POINTER_DIR / "duck-sim.json").read_text())
profile = json.loads((CONTROL.parents[1] / "robots" / "duck" / "profile.json").read_text())
check("a pointer file for a robot with no entries is a pointer (robot, adapter type; the variant is the installation's): its factsheet, control, capabilities and rates are the profile's",
      set(shipped) == {"id", "label", "robot", "adapter"} and shipped["adapter"] == {"type": "duck-sim"}
      and all(getattr(duck, k) == profile[k] for k in ("factsheet", "control", "capabilities", "rates")), shipped)
real = load_robot_files(CONTROL / "robots.real")[0]
check("the real duck's file is a pointer too, of the duck-real adapter; it names the key allow_real_runs, false: a real run is refused until it is flipped",
      real.id == "duck-real" and real.adapter == {"type": "duck-real", "allow_real_runs": False} and real.variant == "real"
      and real.allow_real_runs is False and real.runs_real and "allow_real_runs" in real.real_run_refusal(), real.real_run_refusal())
check("must fail: allow_real_runs is true or false: a string 'false' is not a no (it would read as yes), and is refused",
      "allow_real_runs is true or false" in (refused(adapter={"type": "fake", "allow_real_runs": "false"}) or ""))
check("the fake robot has no registered profile, so it never runs a real robot: no refusal, allowed or not",
      RobotConfig(robot_file()).real_run_refusal() is None and not RobotConfig(robot_file()).runs_real)
nxt = RobotConfig(copy.deepcopy(NXT_FILE))
check("the NXT's file holds the robot itself (no registered profile) and its adapter is not the fake: it is real, and asks for the key (1.2)",
      nxt.robot is None and nxt.runs_real and "allow_real_runs" in (nxt.real_run_refusal() or ""), nxt.real_run_refusal())
nxt_raw = copy.deepcopy(NXT_FILE)
nxt_raw["adapter"]["allow_real_runs"] = True
check("the NXT's file with the key written is let through", RobotConfig(nxt_raw).real_run_refusal() is None)
check("the NXT: speeds are not measured, so the factsheet has none; its fire action says it cannot be undone",
      "physicalParameters" not in nxt.factsheet and nxt.factsheet["protocolFeatures"]["mobileRobotActions"][0]["irreversible"] is True)
check("the control block is read: deadman, lease and takeover", nxt.control == {"deadman_s": 0.6, "lease_s": 20.0, "takeover": [], "open_methods": []} and nxt.lease_s == 20.0 and nxt.takeover == [])

# --- defaults and the control block ----------------------------------------------------------------------------------------
def bare_refusal(**control):
    control = control or None
    try:
        RobotConfig({"id": "bare", "kind": "x", "adapter": {"type": "fake"}, **({"control": control} if control is not None else {})})
    except ConfigError as exc:
        return str(exc)
    return None


err_none, err_lease, err_deadman = bare_refusal(), bare_refusal(deadman_s=0.5), bare_refusal(lease_s=20.0)
check("a file with no control block is refused: the format has no default deadman or lease (RFC-0044)",
      err_none is not None and "control.deadman_s is required" in err_none, err_none)
check("a control block with a deadman and no lease is refused, saying lease_s", err_lease is not None and "control.lease_s is required" in err_lease, err_lease)
check("a control block with a lease and no deadman is refused, saying deadman_s", err_deadman is not None and "control.deadman_s is required" in err_deadman, err_deadman)
check("a file that states both loads, with nobody allowed to take over", RobotConfig({"id": "bare", "kind": "x", "adapter": {"type": "fake"},
      "control": {"deadman_s": 0.5, "lease_s": 20.0}}).control == {"deadman_s": 0.5, "lease_s": 20.0, "takeover": [], "open_methods": []})
for name, over, want in (
    ("a lease of 5 s", {"control": {"deadman_s": 0.5, "lease_s": 5}}, "control.lease_s is 10 to 30"),
    ("a deadman of 0", {"control": {"deadman_s": 0, "lease_s": 20.0}}, "control.deadman_s must be a number above 0"),
    ("a takeover that is not names", {"control": {"deadman_s": 0.5, "lease_s": 20.0, "takeover": [1]}}, "control.takeover is a list of client names"),
    ("an unknown control field", {"control": {"deadman_s": 0.5, "lease_s": 20.0, "lease": 20}}, "control: unknown fields ['lease']"),
):
    err = refused(**over)
    check(f"{name} is refused, saying where", err is not None and want in err, err)

# --- the error budget: a profile's, or the file's own for a file that holds the robot (the fake), read by a site's merge (RFC-0044) ----------------
check("the shipped fake's file states its error_budget (its definition: it has no profile)", RobotConfig(robot_file()).error_budget == {"assoc_m": 0.5, "unique_m": 1.5})
check("a robot file without one has none: it cannot report to a site", RobotConfig({**NXT_FILE}).error_budget is None)
check("must fail: error_budget is an object", "error_budget is an object" in (refused(error_budget=[1]) or ""))
duck_ptr = RobotConfig({"id": "d", "robot": "duck", "variant": "sim", "adapter": {"type": "duck-sim"}})
check("a pointer file's error_budget is the profile's own", duck_ptr.error_budget["assoc_m"] == duck_ptr.profile.get("error_budget.assoc_m") == 0.5, duck_ptr.error_budget)
try:
    RobotConfig({"id": "d", "robot": "duck", "variant": "sim", "adapter": {"type": "duck-sim"}, "error_budget": {"assoc_m": 1.0, "unique_m": 2.0}})
    said = "accepted"
except ConfigError as exc:
    said = str(exc)
check("must fail: a pointer file that repeats the error_budget is refused: the profile's, one copy", "error_budget come from the profile" in said, said)

# --- the first format says where each field went ----------------------------------------------------------------------------
check("lease_s at the top is refused with its new place", "lease_s moved to control.lease_s" in (refused(lease_s=20.0) or ""))
check("takeover at the top is refused with its new place", "takeover moved to control.takeover" in (refused(takeover=["x"]) or ""))
err = refused(capabilities={"drive": {"max_vx": 0.3}})
check("capabilities.drive is refused with its new place", err is not None and "maximumSpeed" in err and "control.deadman_s" in err, err)

# --- the factsheet ----------------------------------------------------------------------------------------------------------
fs = lambda **blocks: copy.deepcopy({**FAKE_FILE["factsheet"], **blocks})  # noqa: E731
for name, factsheet, want in (
    ("a field VDA has not got in typeSpecification", fs(typeSpecification={"seriesNmae": "x"}), "unknown fields ['seriesNmae']"),
    ("a block that is not VDA's", fs(wheels={}), "factsheet: unknown fields ['wheels']"),
    ("a kinematics that is not in the list", fs(typeSpecification={"mobileRobotKinematics": "WINGED"}), "mobileRobotKinematics must be one of"),
    ("a speed of 0", fs(physicalParameters={"maximumSpeed": 0}), "maximumSpeed must be a number above 0"),
    ("a speed that is a string", fs(physicalParameters={"maximumSpeed": "fast"}), "maximumSpeed must be a number above 0"),
    ("a localisation that is not VDA's", fs(typeSpecification={"localizationTypes": ["GPS"]}), "localizationTypes"),
    ("an action with no name", fs(protocolFeatures={"mobileRobotActions": [{"actionScopes": ["INSTANT"]}]}), "actionType is a name"),
    ("an action scope that is not VDA's", fs(protocolFeatures={"mobileRobotActions": [{"actionType": "a", "actionScopes": ["ALL"]}]}), "actionScopes"),
    ("a blocking type that is not VDA's", fs(protocolFeatures={"mobileRobotActions": [{"actionType": "a", "blockingTypes": ["MAYBE"]}]}), "blockingTypes"),
    ("an action listed twice", fs(protocolFeatures={"mobileRobotActions": [{"actionType": "a"}, {"actionType": "a"}]}), "listed twice"),
    ("a pause flag that is not true or false", fs(protocolFeatures={"mobileRobotActions": [{"actionType": "a", "pauseAllowed": "yes"}]}), "pauseAllowed must be true or false"),
):
    err = refused(factsheet=factsheet)
    check(f"{name} is refused, naming the field", err is not None and want in err, err)
ok = RobotConfig(robot_file(factsheet=fs(typeSpecification={"seriesName": "Walker", "mobileRobotKinematics": "LEGGED", "localizationTypes": ["NATURAL", "GRID"],
                                                             "navigationTypes": ["FREELY_NAVIGATING", "ANYTHING_VDA_ADDS"]},
                                          physicalParameters={"maximumSpeed": 1, "maximumAngularSpeed": 2, "maximumAcceleration": 1, "maximumDeceleration": 1,
                                                              "width": 0.2, "length": 0.3})))
check("a full factsheet loads: LEGGED, VDA's localisation types, an open list of navigation types, acceleration, size", ok.factsheet["physicalParameters"]["length"] == 0.3)

# --- max_speed may not be above what the robot can do ---------------------------------------------------------------------------
check("a max_speed guardrail above maximumSpeed is refused at load, with both numbers",
      all(s in (refused(guardrails=[{"name": "max_speed", "mps": 0.6}]) or "") for s in ("0.6 m/s", "maximumSpeed 0.5 m/s")))
check("at the ability is fine", refused(guardrails=[{"name": "max_speed", "mps": 0.5}]) is None)
check("below it is fine", refused(guardrails=[{"name": "max_speed", "mps": 0.1}]) is None)
no_ability = RobotConfig({"id": "x", "kind": "x", "adapter": {"type": "fake"}, "control": {"deadman_s": 0.5, "lease_s": 20.0}, "capabilities": {"guardrails": ["max_speed"]},
                          "guardrails": [{"name": "max_speed", "mps": 9.0}]})
check("with no maximumSpeed in the factsheet there is nothing to check it against", no_ability.guardrails[0]["mps"] == 9.0)

# --- the NXT adapter needs a scale ------------------------------------------------------------------------------------------------
try:
    from mission_control.robots import make_adapter
    raw = copy.deepcopy(NXT_FILE)
    make_adapter(RobotConfig(raw), None)
    check("an NXT file with no scale for a track command is refused", False)
except ConfigError as exc:
    check("an NXT file with no scale (no profile, no factsheet speed) is refused, saying what to set", "cruise_mps" in str(exc), str(exc))
raw["factsheet"]["physicalParameters"] = {"maximumSpeed": 0.2, "maximumAngularSpeed": 1.0}
try:
    make_adapter(RobotConfig(raw), None)
    check("with a factsheet speed and no profile it is still refused: the factsheet is no source of the scale (RFC-0044 step 4c)", False)
except ConfigError as exc:
    check("with a factsheet speed and no profile it is still refused: the factsheet is no source of the scale (RFC-0044 step 4c)",
          "cruise_mps" in str(exc) and "yaw_max_rad_s" in str(exc), str(exc))

# --- the validator is the run format library's (RFC-0020 step 1): this module re-exports it, one set of rules ---------------------
import runfile.profile as profile_rules  # noqa: E402
from mission_control import robotfile  # noqa: E402

check("robotfile re-exports runfile.profile's parsers and error, they are the same objects",
      robotfile.parse_factsheet is profile_rules.parse_factsheet and robotfile.parse_control is profile_rules.parse_control
      and robotfile.check_max_speed is profile_rules.check_max_speed and robotfile.FormatError is profile_rules.FormatError)

finish("test_robotfile")
