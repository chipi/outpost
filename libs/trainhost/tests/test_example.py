"""The example recipe (libs/trainhost/example, RFC-0057 step 5): it trains in a couple of seconds on a CPU with the standard library only, writes a model, sidecar, curves and checkpoint,
saves and exits 0 on SIGTERM, its smoke passes, make_spec.py writes a spec from git, and the whole thing goes through the trainer service (a scratch git repository holding a copy of the
folder, the smoke gate, a result libs/learning accepts). Whether the model loads in an ONNX runtime was checked by hand with onnxruntime (not a dependency of this project).
Run: cd libs/trainhost && uv run python tests/test_example.py"""

import importlib.util
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from helpers import Checks, Lab, git
from learning import bundle, result as R

check = Checks("EXAMPLE")
EXAMPLE = Path(__file__).resolve().parents[1] / "example"
lab = Lab("trainhost-example-", tree={"libs/trainhost/example": EXAMPLE})
out = lab.tmp / "direct"
t0 = time.time()
done = subprocess.run([sys.executable, str(EXAMPLE / "train.py"), "--out", str(out), "--seed", "3"], capture_output=True, text=True, timeout=60)
files = sorted(p.name for p in out.iterdir())
check("train.py: standard library only, a few seconds, exit 0, and the files a result needs (models, sidecars, curves, checkpoints)", done.returncode == 0 and time.time() - t0 < 30
      and {"model_300.onnx", "model_300.onnx.json", "curves.json", "ckpt_300.pt"} <= set(files), (done.stderr[-200:], files))
raw = (out / "model_300.onnx").read_bytes()
check("the model is protobuf that starts with ir_version 8, names its graph and its nodes, and is small", raw[:2] == b"\x08\x08" and b"line" in raw and b"Mul" in raw and b"Add" in raw and len(raw) < 400, len(raw))
curves = json.loads((out / "curves.json").read_text())
drawable = all(isinstance(c, list) and c and all(isinstance(p, list) and len(p) == 2 for p in c) for c in curves.values())
check("every curve is a list of [step, value] pairs, the shape the Observatory draws (the first real job's curves were not drawn, 2026-12-27)", drawable, {k: v[:2] for k, v in curves.items()})
check("the curves fall (the line is learned)", drawable and curves["loss"][-1][1] < curves["loss"][0][1] / 10 and [p[0] for p in curves["loss"]] == list(range(1, 301)), curves["loss"][::100])
side = json.loads((out / "model_300.onnx.json").read_text())
check("the sidecar has the six keys a result needs", set(side) == {"task", "obs_layout", "policy_step_s", "lateral_limit", "robot", "layer"}, side)
a, b = out, lab.tmp / "direct2"
subprocess.run([sys.executable, str(EXAMPLE / "train.py"), "--out", str(b), "--seed", "3"], capture_output=True, timeout=60)
check("the same seed gives the same model bytes", (a / "model_300.onnx").read_bytes() == (b / "model_300.onnx").read_bytes())

slow = lab.tmp / "slow"
p = subprocess.Popen([sys.executable, str(EXAMPLE / "train.py"), "--out", str(slow), "--seed", "1", "--slow", "--steps", "1000"], stdout=subprocess.PIPE, text=True)
for _ in range(100):
    if (slow / "curves.json").exists() or p.stdout.readline().startswith("training"):
        break
time.sleep(1.0)
p.send_signal(signal.SIGTERM)
rest = p.communicate(timeout=20)[0]
saved = sorted(f.name for f in slow.iterdir())
check("SIGTERM: it saves the model and a checkpoint at once and exits 0 (a recipe that is stopped keeps what it learned)", p.returncode == 0 and "SIGTERM at step" in rest
      and any(n.endswith(".pt") for n in saved) and any(n.endswith(".onnx") for n in saved) and "curves.json" in saved, (p.returncode, rest[-200:], saved))

smoke = lab.tmp / "smoke"
done = subprocess.run([sys.executable, str(EXAMPLE / "smoke.py"), "--out", str(smoke), "--steps", "999"], capture_output=True, text=True, timeout=30)
check("smoke.py: exit 0, SMOKE PASS on its last line, and a smoke.json that is a JSON object", done.returncode == 0 and done.stdout.strip().splitlines()[-1] == "SMOKE PASS"
      and isinstance(json.loads((smoke / "smoke.json").read_text()), dict), done.stdout)

# make_spec.py: from git, never typed
spec_py = importlib.util.spec_from_file_location("make_spec", EXAMPLE / "make_spec.py")
make_spec = importlib.util.module_from_spec(spec_py)
spec_py.loader.exec_module(make_spec)
spec_file = lab.tmp / "spec.json"
args = ["--root", str(lab.repo), "--out", str(spec_file)]
check("make_spec: a commit that is on no remote branch is refused, saying so", make_spec.main(args + ["--repo", str(lab.repo)]) == 2 and not spec_file.exists())
check("... with --allow-unpushed and a repo on this machine it writes the spec", make_spec.main(args + ["--repo", str(lab.repo), "--allow-unpushed"]) == 0 and spec_file.exists())
spec = json.loads(spec_file.read_text())
check("... the commit and the lock are read from git (the lock is the example's own uv.lock), the entry is the folder's, and the gates ask for the smoke", spec["recipe"]["commit"] == lab.commit
      and spec["recipe"]["environment"]["lock_sha256"] == lab.lock and spec["recipe"]["entry"] == "libs/trainhost/example/train.py" and spec["gates"] == ["smoke"], spec["recipe"])
check("... and it does not write over a file that is there", make_spec.main(args + ["--repo", str(lab.repo), "--allow-unpushed"]) == 2)
(lab.repo / "libs/trainhost/example/train.py").write_text("# changed\n")
check("... nor from a folder with changes that are not committed", make_spec.main(["--root", str(lab.repo), "--out", str(lab.tmp / "spec2.json"), "--repo", str(lab.repo), "--allow-unpushed"]) == 2)
git(lab.repo, "checkout", "--", "libs/trainhost/example/train.py")

# through the service, the whole way
job, folder = lab.bundle(spec)
st, b = lab.submit(job, folder)
end = lab.wait(job.id, timeout=60)
check("the example through the service: the smoke gate passes, the training runs, the job is done", st == 202 and end["state"] == "done" and end["smoke"]["passed"] is True, (st, end))
st, f = lab.call("POST", f"/jobs/{job.id}/fetch", {"approval": lab.approve(job, "fetch")})
res = lab.svc.root / job.id / "result"
v = bundle.verify(res, "result")
info = R.check_result(res, v.manifest["files"], job_id=job.id)
check("... fetch makes a result bundle that libs/learning accepts, with the last model, its checkpoint and its curves", st == 200 and info["state"] == "done"
      and f"{info['model_sha256']}.onnx" in v.manifest["files"] and any(n.endswith(".pt") for n in v.manifest["files"]) and "curves.json" in v.manifest["files"], (st, f))
lab.stop()
check.done()
