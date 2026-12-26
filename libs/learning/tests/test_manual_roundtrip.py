"""The manual path end to end (RFC-0057 step 2): `outpost-learn job make` writes a job bundle from a spec, the bundle is carried by hand, a result is made by hand
beside the job, `outpost-learn result make` hashes it, and the import returns a receipt whose job_id is the one `job make` printed. Also the CLI's refusals.
Run: cd libs/learning && uv run python tests/test_manual_roundtrip.py"""

import contextlib
import hashlib
import io
import json
import os
import shutil

from helpers import KEY, Checks, make_installation, scratch, write_model
from learning import bundle, cli, importer, job as J
from learning.errors import Refused
from runfile import layout

check = Checks("MANUAL ROUNDTRIP")
tmp = scratch("learning-manual-")
root = tmp / "lab"
root.mkdir()
inst = make_installation(root, extra={"trainers": [{"name": "friend-colab", "kind": "manual", "owner": "a-friend", "accelerator": "cuda", "memory_gb": 16, "max_runtime": "12h"}]})
ipath = root / "installation.json"
(root / "walker.onnx").write_bytes(b"the walker")
spec = {"job": 1, "trainer": "friend-colab",
        "recipe": {"repo": "https://example.test/microduck-nav", "commit": "a" * 40, "entry": "train", "environment": {"lock_sha256": "b" * 64},
                   "args": {"template": {"checkpoint_interval": "--agent.save-interval"}, "extra": ["--agent.logger", "tensorboard"]}},
       "checkpoint_interval": 50, "seed": 3, "max_runtime": "210m", "out_dir": "out", "attempt": 1, "requirements": {"accelerator": "cuda", "memory_gb": 8},
       "input_files": {"walker.onnx": str(root / "walker.onnx")}}
(root / "spec.json").write_text(json.dumps(spec))


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(list(argv))
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
            err.write(str(e.code))
    return code, out.getvalue(), err.getvalue()


code, out, err = run("job", "make", "--spec", str(root / "spec.json"), "--out", str(root / "jobdir"), "--installation", str(ipath))
made = json.loads(out)
check("job make writes the bundle and prints the job id, the bundle's sha256 and what it could not check", code == 0 and len(made["job_id"]) == 64
      and made["bundle_sha256"] == bundle.verify(root / "jobdir", "job").sha256 and any("lock" in u for u in made["unchecked"]), (code, out, err))
jd = json.loads((root / "jobdir/job.json").read_text())
check("job.json: the spec's job with the input named by its hash, and no input_files key", jd["inputs"] == {"walker.onnx": hashlib.sha256(b"the walker").hexdigest()} and "input_files" not in jd
      and J.job_id(jd) == made["job_id"], jd)
check("the input travels in the bundle", (root / "jobdir/inputs/walker.onnx").read_bytes() == b"the walker")
code, out, err = run("job", "show", str(root / "jobdir"))
shown = json.loads(out)
check("job show: the id, the trainer, the commit, the runtime, the bundle verified", code == 0 and shown["job_id"] == made["job_id"] and shown["trainer"] == "friend-colab"
      and shown["commit"] == "a" * 40 and shown["max_runtime"] == "210m" and shown["bundle_sha256"] == made["bundle_sha256"], (code, out, err))

# carried by hand: the carrier trains, and builds a result beside job.json
carried = root / "carried"
shutil.copytree(root / "jobdir", carried)
res = root / "result"
res.mkdir()
shutil.copyfile(carried / "job.json", res / "job.json")
onnx = b"a model the colab trained"
sha = hashlib.sha256(onnx).hexdigest()
(res / f"{sha}.onnx").write_bytes(onnx)
(res / f"{sha}.onnx.json").write_text(json.dumps({"task": "Mjlab-Nav-OneWall-MicroDuck", "obs_layout": "nav-1343-v1", "policy_step_s": 0.02, "lateral_limit": 0.12, "robot": "duck", "layer": "local_controller"}))
(res / "curves.json").write_text(json.dumps({"Train/mean_reward": [[0, -30], [199, 5]]}))
(res / "result.json").write_text(json.dumps({"result": 1, "job_id": made["job_id"], "state": "stopped_with_checkpoint", "late": True, "trainer": {"name": "friend-colab", "kind": "manual", "owner": "a-friend"},
                                              "recipe": jd["recipe"], "lock_sha256": "b" * 64, "reported_hardware": "a Colab T4"}))
code, out, err = run("result", "make", str(res))
rmade = json.loads(out)
check("result make hashes the folder: it writes manifest.json and prints the bundle's sha256", code == 0 and rmade["bundle_sha256"] == bundle.verify(res, "result").sha256 and rmade["job_id"] == made["job_id"], (code, out, err))
r = importer.import_result(res, inst, confirm=True, key=KEY, caller="the-operator", job_id=made["job_id"], write_model=write_model)
check("the import's receipt names the job id `job make` printed", r["job_id"] == made["job_id"] and r["model_sha256"] == sha and r["late"] is True and r["written"] is True, r)
check("the result landed in training/<job id>/ with the job and its manifest", (layout.training(inst) / made["job_id"] / "job.json").is_file() and (layout.training(inst) / made["job_id"] / "receipt.json").is_file())
code, out, err = run("job", "make", "--spec", str(root / "spec.json"), "--out", str(root / "jobdir2"), "--installation", str(ipath))
check("making the job again gives the same job id (the id is of the content)", json.loads(out)["job_id"] == made["job_id"])

# result make refuses what the import would
bad = root / "badresult"
shutil.copytree(res, bad)
(bad / "manifest.json").unlink()
(bad / "result.json").write_text(json.dumps({"result": 1, "job_id": made["job_id"], "state": "running", "late": False, "trainer": {"name": "t", "kind": "manual"}, "recipe": {}, "lock_sha256": "b" * 64}))
code, out, err = run("result", "make", str(bad))
check("must fail: result make on a result the import would refuse (a state outside the vocabulary): non-zero, no manifest written", code != 0 and "bad_state" in err and not (bad / "manifest.json").exists(), (code, err))

# job make refuses
def refuse(label, spec_doc, word, *extra):
    p = root / "badspec.json"
    p.write_text(json.dumps(spec_doc))
    out_dir = root / ("bad-" + label.replace(" ", "-"))
    code, out, err = run("job", "make", "--spec", str(p), "--out", str(out_dir), "--installation", str(ipath), *extra)
    check(f"must fail: job make with {label}: non-zero, saying {word}, and nothing written", code != 0 and word in err and not out_dir.exists(), (code, err))


refuse("a trainer that is not an entry", {**spec, "trainer": "nope"}, "unknown_trainer")
refuse("memory over the entry's", {**spec, "requirements": {"accelerator": "cuda", "memory_gb": 99}}, "memory")
refuse("a usd_cap on a manual entry", {**spec, "requirements": {"accelerator": "cuda", "memory_gb": 8, "usd_cap": 5}}, "usd_cap")
refuse("a runtime of 3h30m", {**spec, "max_runtime": "3h30m"}, "bad_duration")
refuse("a branch as the commit", {**spec, "recipe": {**spec["recipe"], "commit": "main"}}, "bad_commit")
refuse("an input file that is not there", {**spec, "input_files": {"walker.onnx": str(root / "missing.onnx")}}, "walker.onnx")
refuse("a start outside the window", {**spec, "max_runtime": "13h"}, "max_runtime")
code, out, err = run("job", "make", "--spec", str(root / "spec.json"), "--out", str(root / "jobdir3"), "--installation", str(ipath), "--start", "2026-12-27T03:00:00Z")
check("job make --start checks the window: an entry with none accepts it", code == 0 and json.loads(out)["window"] == "ok", (code, out, err))
code, out, err = run("job", "make", "--spec", str(root / "spec.json"), "--out", str(root / "jobdir4"), "--installation", str(ipath), "--start", "2026-12-27T03:00:00")
check("must fail: --start with no timezone", code != 0 and not (root / "jobdir4").exists(), (code, err))
code, out, err = run("job", "make", "--spec", str(root / "spec.json"), "--out", str(root / "jobdir"), "--installation", str(ipath))
check("must fail: --out that already exists", code != 0 and "bad_value" in err, (code, err))
code, out, err = run("job", "show", str(root / "nowhere"))
check("must fail: job show on a folder that is no bundle", code != 0, (code, err))

check.done()
