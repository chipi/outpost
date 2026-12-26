"""`fetch` (RFC-0057 section 5): a result bundle assembled from a job's `out_dir`, in libs/learning's shape, and left in `<job>/result/` for the operator's key-gated import
(`outpost-runner model import --bundle DIR --confirm`). This module writes no model folder and imports nothing.

What it reads in `out_dir` (the only folder it reads, with no link followed): the highest `model_<N>.onnx` and its `model_<N>.onnx.json` sidecar, `curves.json`, and the newest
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

MODEL = re.compile(r"model_(\d+)\.onnx")


class NoResult(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def hardware() -> str:
    return f"{platform.system()} {platform.release()} {platform.machine()}, {os.cpu_count()} cpus, python {platform.python_version()}"


def _regular(p: Path) -> bool:
    return p.is_file() and not p.is_symlink()


def _copy(src: Path, dst: Path) -> None:
    fd = os.open(src, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as f, open(dst, "wb") as g:
        shutil.copyfileobj(f, g)


def assemble(jobdir: Path, jid: str, job, entry, status: dict) -> dict:
    src = jobdir / "work" / "src"
    out = src / job.out_dir
    if not (out.is_dir() and not out.is_symlink() and src.resolve() in out.resolve().parents):
        raise NoResult("no_model", f"the job's out_dir {job.out_dir!r} is not a folder of its checkout: nothing to fetch")
    models = {int(m.group(1)): p for p in out.iterdir() if (m := MODEL.fullmatch(p.name)) and _regular(p)}
    if not models:
        raise NoResult("no_model", f"{job.out_dir} holds no model_<N>.onnx: a result needs a model, and this run wrote none")
    n = max(models)
    parts = {"sidecar": out / f"model_{n}.onnx.json", "curves": out / "curves.json"}
    for what, p in parts.items():
        if not _regular(p):
            raise NoResult("no_sidecar" if what == "sidecar" else "no_curves", f"{p.name} is missing from {job.out_dir}: a result needs it")
    checkpoints = sorted((p for p in out.iterdir() if p.suffix == ".pt" and _regular(p)), key=lambda p: (p.stat().st_mtime_ns, p.name))
    stage = jobdir / "result.tmp"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir()
    try:
        _copy(models[n], stage / "model.tmp")
        sha = file_sha256(stage / "model.tmp")
        os.replace(stage / "model.tmp", stage / f"{sha}.onnx")
        _copy(parts["sidecar"], stage / f"{sha}.onnx.json")
        _copy(parts["curves"], stage / "curves.json")
        env = job.recipe["environment"]
        result = {"result": 1, "job_id": jid, "state": status["state"], "late": bool(status.get("late")),
                  "trainer": {"name": entry.name, "kind": entry.kind, **({"owner": entry.owner} if entry.owner else {})}, "recipe": job.recipe,
                  "lock_sha256": env.get("lock_sha256") or env["image_digest"].split(":", 1)[1], "kind": "policy", "reported_hardware": hardware()}
        if checkpoints:
            _copy(checkpoints[-1], stage / "ckpt.tmp")
            result["checkpoint_sha256"] = file_sha256(stage / "ckpt.tmp")
            os.replace(stage / "ckpt.tmp", stage / f"{result['checkpoint_sha256']}.pt")
        (stage / "result.json").write_text(json.dumps(result, indent=2) + "\n")
        shutil.copyfile(jobdir / "job.json", stage / "job.json")
        verified = bundle.write_manifest(stage, "result")
        info = R.check_result(stage, verified.manifest["files"], job_id=jid)
    except Refused as e:
        shutil.rmtree(stage, ignore_errors=True)
        raise NoResult("result_refused", f"what the recipe wrote is not a result the lab's import would take: {e}") from None
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    final = jobdir / "result"
    shutil.rmtree(final, ignore_errors=True)
    os.replace(stage, final)
    return {"job_id": jid, "state": status["state"], "late": result["late"], "bundle": str(final), "bundle_sha256": verified.sha256, "model_sha256": info["model_sha256"]}
