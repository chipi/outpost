"""`fetch` (RFC-0057 section 5): a result bundle assembled from a job's `out_dir`, in libs/learning's shape, and left in `<job>/result/` for the operator's key-gated import
(`outpost-runner model import --bundle DIR --confirm`). This module writes no model folder and imports nothing.

What it reads in `out_dir` (the only folder it reads, opened through descriptors with O_NOFOLLOW from the work folder: a link in `src` or `out_dir` is refused, a FIFO or a file it cannot read is a coded refusal): the highest `model_<N>.onnx` and its `model_<N>.onnx.json` sidecar, `curves.json`, and the newest
`*.pt` (a checkpoint, copied and never opened). The model is renamed to its own sha256, the sidecar and the checkpoint follow it. result.json takes its state and `late` from
the service's status, the trainer from the entry, the recipe as submitted, the lock from the job and the hardware from this host (`reported_hardware`: the trainer's word, not proof).
The bundle is held to libs/learning's `check_result` before it is put in place, so a result the import would refuse is refused here."""

import json
import os
import platform
import re
import shutil
from pathlib import Path

from learning import bundle, result as R
from learning.errors import Refused
from learning.ids import file_sha256

from . import safe

MODEL = re.compile(r"model_(\d+)\.onnx")


class NoResult(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def hardware() -> str:
    return f"{platform.system()} {platform.release()} {platform.machine()}, {os.cpu_count()} cpus"      # no python: this process's own is not the entry's, which trained


def _copy_to(fd: int, name: str, dst: Path) -> int:
    with open(dst, "wb") as g:
        return safe.read(fd, name, sink=g)


def assemble(opdir: Path, jid: str, job, entry, status: dict) -> dict:
    """Read the recipe's out_dir (opened through descriptors from the entry's work folder, `<work>/<job>/src/<out_dir>`) and put the bundle in `<opdir>/result`."""
    try:
        fd = safe.open_dir(entry.work, jid, "src", job.out_dir)
    except safe.Unsafe as e:
        raise NoResult("no_model" if e.code == "missing" else e.code, f"the job's out_dir {job.out_dir!r}: {e.message}") from None
    stage = opdir / "result.tmp"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir()
    try:
        files = safe.regular(fd)
        models = {int(m.group(1)): name for name in files if (m := MODEL.fullmatch(name))}
        if not models:
            raise NoResult("no_model", f"{job.out_dir} holds no model_<N>.onnx: a result needs a model, and this run wrote none")
        n = max(models)
        for what, name in (("no_sidecar", f"model_{n}.onnx.json"), ("no_curves", "curves.json")):
            if name not in files:
                raise NoResult(what, f"{name} is missing from {job.out_dir}: a result needs it")
        checkpoints = sorted((name for name in files if name.endswith(".pt")), key=lambda name: (files[name].st_mtime_ns, name))
        _copy_to(fd, models[n], stage / "model.tmp")
        sha = file_sha256(stage / "model.tmp")
        os.replace(stage / "model.tmp", stage / f"{sha}.onnx")
        _copy_to(fd, f"model_{n}.onnx.json", stage / f"{sha}.onnx.json")
        _copy_to(fd, "curves.json", stage / "curves.json")
        env = job.recipe["environment"]
        result = {"result": 1, "job_id": jid, "state": status["state"], "late": bool(status.get("late")),
                  "trainer": {"name": entry.name, "kind": entry.kind, **({"owner": entry.owner} if entry.owner else {})}, "recipe": job.recipe,
                  "lock_sha256": env.get("lock_sha256") or env["image_digest"].split(":", 1)[1], "kind": "policy", "reported_hardware": hardware()}
        if checkpoints:
            _copy_to(fd, checkpoints[-1], stage / "ckpt.tmp")
            result["checkpoint_sha256"] = file_sha256(stage / "ckpt.tmp")
            os.replace(stage / "ckpt.tmp", stage / f"{result['checkpoint_sha256']}.pt")
        (stage / "result.json").write_text(json.dumps(result, indent=2) + "\n")
        shutil.copyfile(opdir / "job.json", stage / "job.json")
        verified = bundle.write_manifest(stage, "result")
        info = R.check_result(stage, verified.manifest["files"], job_id=jid)
    except safe.Unsafe as e:
        shutil.rmtree(stage, ignore_errors=True)
        raise NoResult(e.code, f"what the recipe left cannot be read safely: {e.message}") from None
    except Refused as e:
        shutil.rmtree(stage, ignore_errors=True)
        raise NoResult("result_refused", f"what the recipe wrote is not a result the lab's import would take: {e}") from None
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    finally:
        os.close(fd)
    final = opdir / "result"
    shutil.rmtree(final, ignore_errors=True)
    os.replace(stage, final)
    return {"job_id": jid, "state": status["state"], "late": result["late"], "bundle": str(final), "bundle_sha256": verified.sha256, "model_sha256": info["model_sha256"]}
