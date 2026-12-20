"""`outpost-runner profile candidate` (RFC-0044 step 6b): a candidate profile version made from a named stored version (`--from N`) that changes only a model and its options, in
`variants.sim` (RFC section 4.4: the variant lists every interface, `plugins` and `models` replaced whole). It is written to the store as the next version beside a sidecar
`N.candidate.json` that says what changed and from what, each change's provenance `chosen`; the store's `current` and `robots/<robot>/profile.json` are untouched. Run through
`--profile-version N` it is the profile a run reads, and the run's record names its version and checksum.
Run: make test-libs, or cd libs/runner && uv run python tests/test_profile_candidate.py"""

import atexit
import copy
import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from outpost_runner import profile_cmd, robots
from runfile import installation, modelrecord, registry
from runfile.profile import checksum, load_profile
from runfile.profilestore import Store

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="profile-candidate-"))
atexit.register(shutil.rmtree, tmp, True)
profile = {"profile_version": 4, "id": "rover", "label": "Rover", "kind": "rover",
           "factsheet": {"typeSpecification": {"seriesName": "Rover", "mobileRobotKinematics": "DIFFERENTIAL"}, "physicalParameters": {"maximumSpeed": 0.5}},
           "control": {"deadman_s": 0.5, "lease_s": 20.0}, "footprint": {"radius_m": 0.1, "height_m": 0.2, "overhead_clear_m": 0.3, "goal_clearance_m": 0.3},
           "evaluator": {"fall_z_m": 0.05, "drop_margin_m": 0.15, "reached_m": 0.25, "bounds_margin_m": 0.05},
           "locomotion": {"cruise_mps": 0.3}, "localisation": {"source": "mapd"},
           "plugins": {"locomotion": "wheels@1", "localisation": "mapd@1"}, "variants": {"sim": {}, "real": {}}}
own = tmp / "own.json"
own.write_text(json.dumps(profile))
reg = tmp / "registration.json"
reg.write_text(json.dumps({"registration": 1, "name": "rover", "profile": "own.json", "status": "active", "environments": {"mujoco": {"status": "draft"}},
                           "payload": ["rover-payload"], "navigator_api": ["rover-nav"]}))
state, models = tmp / "state", tmp / "models"
models.mkdir()
inst_file = tmp / "installation.json"
inst_file.write_text(json.dumps({"installation": 1, "state": str(state), "models": str(models), "robots": {"rover": {"registration": str(reg)}}}))
store = Store(state / "profiles")
store.seed("rover", own)
folder = state / "profiles" / "rover"

blob = tmp / "model.bin"
blob.write_bytes(b"a model")
sha = hashlib.sha256(blob.read_bytes()).hexdigest()
shutil.copyfile(blob, modelrecord.model_path(models, sha))
modelrecord.record_path(models, sha).write_text(json.dumps(modelrecord.for_model(sha, "rover", "local_controller", "t", 0.02, 0.12)))
own_text = own.read_text()


def run(*argv):
    try:
        return profile_cmd.main(["candidate", "--installation", str(inst_file), "--robot", "rover", *argv]), None
    except SystemExit as e:
        return None, str(e)


rc, said = run("--from", "1", "--model", sha, "--option", "lateral")
check("the command ends 0 and makes version 2", rc == 0 and store.versions("rover") == [1, 2], (rc, said))
made = json.loads((folder / "2.json").read_text())
sim = made["variants"]["sim"]
check("variants.sim lists every interface, learned for the local controller, and names the model whole with its options (RFC 4.4)",
      sim["plugins"] == {"locomotion": "wheels@1", "localisation": "mapd@1", "local_controller": f"learned@{sha[:8]}"}
      and sim["models"] == {"local_controller": {"sha256": sha, "options": {"lateral": True, "floor": False, "pivot": False}}}, sim)
base_less = copy.deepcopy(made)
base_less["variants"] = profile["variants"]
check("nothing but variants.sim changed: the base is the version it was made from", base_less == profile)
check("the store's current is still 1, and the library profile is untouched", (folder / "current").read_text() == "1\n" and own.read_text() == own_text)
side = json.loads((folder / "2.candidate.json").read_text())
paths = {ch["path"]: ch for ch in side["changes"]}
check("the sidecar says from which version, and its checksum", side["from"] == 1 and side["from_checksum"] == checksum(profile) and side["checksum"] == checksum(made), side)
check("it lists what changed and from what, each `chosen`", set(paths) == {"variants.sim.plugins.local_controller", "variants.sim.models.local_controller"}
      and paths["variants.sim.plugins.local_controller"]["from"] is None and paths["variants.sim.plugins.local_controller"]["to"] == f"learned@{sha[:8]}"
      and paths["variants.sim.models.local_controller"]["to"]["sha256"] == sha and all(ch["provenance"] == "chosen" for ch in side["changes"]), side["changes"])

# a candidate made from a candidate records the values it replaced
rc, said = run("--from", "2", "--model", sha, "--option", "floor", "--option", "pivot")
side3 = json.loads((folder / "3.candidate.json").read_text()) if rc == 0 else {}
check("from a candidate: the options replaced are the `from`", rc == 0 and {ch["path"]: ch for ch in side3["changes"]}["variants.sim.models.local_controller"]["from"]["options"]["lateral"] is True, (rc, said))

for what, args, why in (
        ("no --from", ("--model", sha), "--from"),
        ("a version the store lacks", ("--from", "9", "--model", sha), "no such version"),
        ("a model not in the models folder", ("--from", "1", "--model", "0" * 64), "models folder"),
        ("a model named by something that is not a sha256", ("--from", "1", "--model", "latest"), "sha256"),
        ("an option that is not one", ("--from", "1", "--model", sha, "--option", "turbo"), "turbo"),
        ("a change that changes nothing", ("--from", "2", "--model", sha, "--option", "lateral"), "nothing")):
    before = store.versions("rover")
    rc, said = run(*args)
    check(f"must fail: {what} is refused with a reason, and writes nothing", rc != 0 and said and why in said and store.versions("rover") == before, (rc, said))
(models / f"{sha}.onnx").write_bytes(b"another file")
rc, said = run("--from", "1", "--model", sha, "--option", "pivot")
check("must fail: a model file whose checksum is not its name is refused", rc is None and "checksum" in said, said)
(models / f"{sha}.onnx").write_bytes(blob.read_bytes())

# --profile-version N on the candidate: the profile a run reads, its record names the candidate
fake = type("R", (), {"NAME": "rover", "PAYLOAD": ["/bin/false"], "NAVIGATOR_API": ["/bin/false"], "SIM": tmp, "PROFILE": own})()
real_get = robots.get
robots.get = lambda name=None: fake
os.environ[installation.ENV] = str(inst_file)
robots._resolved.clear()
try:
    robots.pin_profile_version("2")
    run_profile = robots.profile("sim")
    check("--profile-version 2 runs the candidate: the sim profile names the learned controller and its model",
          run_profile.plugins.local_controller == f"learned@{sha[:8]}" and run_profile.models.local_controller.sha256 == sha
          and run_profile.models.local_controller.options.lateral is True, run_profile.data.get("plugins"))
    check("its record names version 2 and the candidate's checksum, and `current` is still 1",
          run_profile.meta["version"] == 2 and run_profile.meta["checksum"] == side["checksum"] and Store(state / "profiles").current("rover") == 1, run_profile.meta)
    check("the same profile in the real variant is the base's (a learned controller is the simulator's)", "local_controller" not in robots.profile("real").data["plugins"])
finally:
    robots.get = real_get
    os.environ.pop(installation.ENV, None)
    registry._pinned.clear()
    robots._resolved.clear()

print("PASS" if not failures else f"FAIL: {failures}")
sys.exit(1 if failures else 0)
