"""The model check (ADR-0028 decisions 2, 3 and 6; RFC-0033 gap 2): a learned model declares its robot and layer, a sidecar vouches for one
file, the profile names the one model a run may load, and a real profile cannot name one. Hand-written ONNX, no simulator.
Run: cd robots/duck && uv run python tests/test_model_check.py"""

import atexit
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from handonnx import write_onnx  # noqa: E402

from duck import plugins  # noqa: E402
from duck.plugins.learned import Learned  # noqa: E402
from duck.profile import load  # noqa: E402
from runfile.profile import FormatError, Profile, merge_variant, validate_profile  # noqa: E402

failures = []


def check(name, cond, detail=""):
    shown = str(detail)[:300]
    print(("PASS " if cond else "FAIL ") + name + (f"  [{shown}]" if shown else ""))
    if not cond:
        failures.append(name)


def refused(fn, *words):
    try:
        fn()
    except (ValueError, LookupError) as e:
        return all(w in str(e) for w in words), str(e)
    return False, "not refused"


tmp = Path(tempfile.mkdtemp(prefix="model-check-"))
atexit.register(shutil.rmtree, tmp, True)
SIM = load("sim")
RAW = json.loads(Path(SIM.meta["path"]).read_text())
ZEROS = [0.0] * (1343 * 3)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def naming(digest, where="sim"):
    """The duck's profile with the sim variant (or the base, where="base") naming learned@<digest[:8]> and its full sha256."""
    raw = json.loads(json.dumps(RAW))
    plugs = {**raw["plugins"], "local_controller": f"learned@{digest[:8]}"}
    if where == "base":
        raw["plugins"], raw["models"] = plugs, {"local_controller": {"sha256": digest}}
    else:
        raw["variants"]["sim"].update({"plugins": plugs, "models": {"local_controller": {"sha256": digest}}})
    return raw


def sim_profile(raw):
    return Profile(merge_variant(validate_profile(raw), "sim"), "sim")


# ---- the profile -----------------------------------------------------------------------------------------------------------------
good = write_onnx(tmp / "good.onnx", ZEROS, [0.0, 0.0, 0.0])
other = write_onnx(tmp / "other.onnx", ZEROS, [0.1, 0.0, 0.0])
G, O = sha(good), sha(other)
ok = True
try:
    validate_profile(naming(G))
except FormatError as e:
    ok = str(e)
check("a sim variant may name learned@<sha8> with its full sha256 in models", ok is True, ok)
bare = naming(G)
del bare["variants"]["sim"]["models"]
check("must fail: learned@<sha8> without models.local_controller.sha256 is refused",
      *refused(lambda: validate_profile(bare), "models.local_controller.sha256"))
wrong = naming(G)
wrong["variants"]["sim"]["models"]["local_controller"]["sha256"] = O
check("must fail: a sha256 whose first 8 are not the plugin's name is refused", *refused(lambda: validate_profile(wrong), "learned@"))
short = naming(G)
short["variants"]["sim"]["models"]["local_controller"]["sha256"] = G[:32]
check("must fail: a sha256 that is not 64 hex is refused", *refused(lambda: validate_profile(short), "64"))
check("must fail: a learned controller in the base profile reaches the real variant and is refused (ADR-0028 decision 6)",
      *refused(lambda: validate_profile(naming(G, "base")), "variants.real", "decision 6"))

# ---- the loader ------------------------------------------------------------------------------------------------------------------
undeclared = write_onnx(tmp / "undeclared.onnx", ZEROS, [0.0, 0.0, 0.0], declare=False)
check("must fail: a model that declares no robot and layer is refused, saying how to declare it (decision 3)",
      *refused(lambda: Learned(SIM, undeclared, model_rate=10), "robot and layer", "outpost-runner model declare"))
nxt = write_onnx(tmp / "nxt.onnx", ZEROS, [0.0, 0.0, 0.0], declare=False)
Path(str(nxt) + ".json").write_text(json.dumps({"robot": "nxt", "layer": "local_controller"}))
check("must fail: a model declared for another robot is refused", *refused(lambda: Learned(SIM, nxt, model_rate=10), "'nxt'", "'duck'"))
layer = write_onnx(tmp / "layer.onnx", ZEROS, [0.0, 0.0, 0.0], declare=False)
Path(str(layer) + ".json").write_text(json.dumps({"robot": "duck", "layer": "locomotion"}))
check("must fail: a model declared for another layer is refused", *refused(lambda: Learned(SIM, layer, model_rate=10), "'locomotion'"))
meta = write_onnx(tmp / "meta.onnx", ZEROS, [0.0, 0.0, 0.0], meta={"task": "t", "policy_step_s": "0.1", "lateral_limit": "0.0",
                                                                 "obs_layout": "nav-1343-v1"})
m = Learned(SIM, meta)
check("a declaration in the ONNX metadata is enough, and the run's record carries it",
      m.describe()["model"]["robot"] == "duck" and m.describe()["model"]["layer"] == "local_controller"
      and m.describe()["model"]["declared_by"] == "metadata", m.describe()["model"])
vouched = write_onnx(tmp / "vouched.onnx", ZEROS, [0.0, 0.0, 0.0], declare=False)
side = Path(str(vouched) + ".json")
side.write_text(json.dumps({"robot": "duck", "layer": "local_controller", "sha256": sha(vouched)}))
check("a sidecar that names this file's sha256 loads", Learned(SIM, vouched, model_rate=10).sha256 == sha(vouched))
side.write_text(json.dumps({"robot": "duck", "layer": "local_controller", "sha256": O}))
check("must fail: a sidecar that names another sha256 is refused: the model was replaced under it",
      *refused(lambda: Learned(SIM, vouched, model_rate=10), "replaced"))

named = sim_profile(naming(G))
check("the profile's model loads", Learned(named, good, model_rate=10).sha256 == G)
check("must fail: a model other than the profile's is refused (decision 2)",
      *refused(lambda: Learned(named, other, model_rate=10), O[:8], G[:8], "refuses another model"))
check("a profile that names rules@1 still takes a candidate in the simulator (it is evaluated there, its sha256 recorded)",
      Learned(SIM, other, model_rate=10).sha256 == O)
check("must fail: a profile that names a learned model and a run that gives none is refused, naming --model",
      *refused(lambda: plugins.local_controller(named), f"learned@{G[:8]}", "--model"))
via = plugins.local_controller(named, {"name": "learned", "model": str(good), "model_rate": 10})
check("... and with its file the run loads it through the plugin seam", via.sha256 == G and via.ident.startswith(f"learned@{G[:8]}"), via.ident)

# ---- the model record (RFC-0044 section 4.3, step 6a): the folder, the checksum, the limits and the pose it holds ---------------------------------------
import copy  # noqa: E402

from duck.plugins import learned as learned_module  # noqa: E402
from runfile import modelrecord  # noqa: E402

folder = tmp / "models"
folder.mkdir()


def stocked(src, record="today", where=folder):
    """The model in a models folder as `outpost-runner model import` leaves it: <sha256>.onnx and, unless `record` is None, <sha256>.onnx.json."""
    digest = sha(src)
    (where / f"{digest}.onnx").write_bytes(Path(src).read_bytes())
    if record is not None:
        rec = modelrecord.for_model(digest, "duck", "local_controller", "Mjlab-Nav-MicroDuck", 0.02, 0.12) if record == "today" else record
        (where / f"{digest}.onnx.json").write_text(json.dumps(rec))
    return digest


def from_folder(profile, where=folder):
    return plugins.local_controller(profile, {"models": str(where)})


rec_today = modelrecord.for_model(G, "duck", "local_controller", "Mjlab-Nav-MicroDuck", 0.02, 0.12)
check("the record written for a model trained so far holds learned.py's constants, number for number",
      rec_today["residual"] == {"limits": list(learned_module.LIMITS), "slew": list(learned_module.SLEW), "max_age_s": learned_module.MAX_AGE_S,
                                "lateral_ratio": learned_module.LATERAL_RATIO} and rec_today["floor_validity_m"] == learned_module.FLOOR_VALIDITY_M
      and rec_today["default_pose"] == learned_module.DEFAULT_POSE and rec_today["obs_layout"] == learned_module.OBS_LAYOUT, rec_today["residual"])
check("... and with a lateral limit of 0 (the 10 Hz task) the residual's second limit is 0, as Learned made it",
      modelrecord.for_model(G, "duck", "local_controller", None, 0.1, 0.0)["residual"]["limits"] == [learned_module.LIMITS[0], 0.0, learned_module.LIMITS[2]])

stocked(good)
named = sim_profile(naming(G))
via_folder = from_folder(named)
check("by checksum: the profile's sha256 finds <sha256>.onnx in the folder and the controller is that model, from its record",
      via_folder.sha256 == G and via_folder.spec["source"] == "record" and via_folder.ident == f"learned@{G[:8]}", via_folder.describe()["model"])
check("... and a record of today's numbers gives the controller today's numbers: limits, slew, age, ratio, floor depth, pose",
      list(via_folder.residual.limits) == [0.35, 0.12, 0.75] and list(via_folder.residual.slew) == [1.0, 1.0, 3.0] and via_folder.residual.max_age == 0.25
      and via_folder.residual.max_lateral_ratio == 0.35 and via_folder.floor_validity_m == 0.556 and (via_folder.default == learned_module.DEFAULT).all())
empty = tmp / "empty-models"
empty.mkdir()
check("must fail: a profile whose model is not in the folder is refused, naming the folder and the checksum",
      *refused(lambda: from_folder(sim_profile(naming(O)), empty), str(empty), O))
check("must fail: a model in the folder with no record is refused, naming the record's file",
      *refused(lambda: (stocked(other, record=None), from_folder(sim_profile(naming(O))))[1], f"{O}.onnx.json"))
check("a folder is only read when the profile names a model: a profile that names rules@1 and a folder gets rules@1",
      plugins.local_controller(SIM, {"models": str(folder)}).ident == "rules@1")

PERTURBED = {"limits": [0.30, 0.12, 0.60], "slew": [0.5, 1.0, 3.0], "max_age_s": 0.4, "lateral_ratio": 0.2}
perturbed = copy.deepcopy(rec_today)
perturbed["residual"] = PERTURBED
perturbed["floor_validity_m"] = 0.6
perturbed["default_pose"]["left_knee"] = 0.1
stocked(good, perturbed)
loaded = from_folder(named)
check("record loads: the controller built from a record has the record's limits, slew, ages, floor depth and pose",
      list(loaded.residual.limits) == PERTURBED["limits"] and list(loaded.residual.slew) == PERTURBED["slew"] and loaded.residual.max_age == 0.4
      and loaded.max_age == 0.4 and loaded.residual.max_lateral_ratio == 0.2 and loaded.floor_validity_m == 0.6
      and loaded.default[learned_module.NAV_JOINTS.index("left_knee")] == 0.1, loaded.residual.limits)
for field, value, seen in (("limits", [0.31, 0.12, 0.75], lambda c: list(c.residual.limits)), ("slew", [1.0, 1.0, 2.5], lambda c: list(c.residual.slew)),
                           ("max_age_s", 0.3, lambda c: c.residual.max_age), ("lateral_ratio", 0.3, lambda c: c.residual.max_lateral_ratio)):
    one = copy.deepcopy(rec_today)
    one["residual"][field] = value
    stocked(good, one)
    check(f"perturb one: residual.{field} in the record is the controller's", seen(from_folder(named)) == value, seen(from_folder(named)))
one = copy.deepcopy(rec_today)
one["floor_validity_m"] = 0.7
stocked(good, one)
check("perturb one: floor_validity_m in the record is the controller's, and far_floor takes it", from_folder(named).floor_validity_m == 0.7
      and bool(learned_module.far_floor([0.6], [True], 0.7)[0]) is False and bool(learned_module.far_floor([0.6], [True])[0]) is True)

for field in ("floor_validity_m", "residual", "default_pose", "trained_on"):
    short = {k: v for k, v in rec_today.items() if k != field}
    stocked(good, short)
    check(f"record refused: a record missing {field} is refused, naming it and the file", *refused(lambda: from_folder(named), field, f"{G}.onnx.json"))
stocked(good, {**rec_today, "sha256": O})
check("must fail: a record that names another model's sha256 is refused: the model was replaced under it", *refused(lambda: from_folder(named), "replaced"))
stocked(good, {**rec_today, "policy_step_s": 0.1})
check("must fail: a record whose rate disagrees with the flag is refused, not ignored", *refused(lambda: plugins.local_controller(named, {"name": "learned", "model": str(folder / f"{G}.onnx"), "model_rate": 50}), "--model-rate", "record"))
stocked(good, {**rec_today, "trained_on": {"profile_checksum": None, "values": {"locomotion.slowest_mps": 0.0123}}})
check("a record trained on a value the profile does not have is reported in the run's record, not refused",
      from_folder(named).describe()["model"]["trained_on_other_values"][0].startswith("locomotion.slowest_mps"), from_folder(named).describe()["model"])
stocked(good)
check("a record of today's numbers reports nothing: no key in the run's record", "trained_on_other_values" not in from_folder(named).describe()["model"])

# ---- outpost-runner model: the declaration and the profile's entries, from the file ------------------------------------------------------
import contextlib  # noqa: E402
import io  # noqa: E402

from outpost_runner import model as model_cli  # noqa: E402

fresh = write_onnx(tmp / "fresh.onnx", ZEROS, [0.0, 0.0, 0.0], declare=False)
Path(str(fresh) + ".json").write_text(json.dumps({"policy_step_s": 0.1, "lateral_limit": 0.0}))
model_cli.main(["declare", str(fresh), "--robot", "duck"])
side = json.loads(Path(str(fresh) + ".json").read_text())
check("outpost-runner model declare writes robot, layer and sha256, and keeps the rate keys",
      side == {"policy_step_s": 0.1, "lateral_limit": 0.0, "robot": "duck", "layer": "local_controller", "sha256": sha(fresh)}, side)
check("... and the declared model loads", Learned(SIM, fresh).declared["source"] == "sidecar")
out = io.StringIO()
with contextlib.redirect_stdout(out):
    model_cli.main(["name", str(fresh)])
entries = json.loads(out.getvalue())
raw = json.loads(json.dumps(RAW))
raw["variants"]["sim"].update({"plugins": {**raw["plugins"], **entries["plugins"]}, "models": entries["models"]})
check("outpost-runner model name prints entries a profile validates with, and that profile loads this file",
      Learned(sim_profile(raw), fresh).sha256 == sha(fresh), entries)

print()
print("MODEL CHECK " + ("PASS" if not failures else f"FAIL ({len(failures)}): " + "; ".join(failures)))
sys.exit(1 if failures else 0)
