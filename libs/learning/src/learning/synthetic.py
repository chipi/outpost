"""A small synthetic result bundle, shaped like the first duck run's folder (docs/training/running-and-results.md: a model, its sidecar, curves, a log), for the
tests and for trying the import by hand. Nothing in it is a trained model: the ONNX is a few bytes."""

import io
import json
import pickle
import tarfile
from pathlib import Path
from types import SimpleNamespace

from . import bundle
from .ids import file_sha256
from .job import Job

BASE_JOB = {"job": 1, "kind": "policy", "trainer": "this-laptop", "seed": 1, "attempt": 1, "max_runtime": "10m", "checkpoint_interval": 50, "out_dir": "out",
            "requirements": {"accelerator": "none", "memory_gb": 4}, "inputs": {}, "gates": [],
            "recipe": {"repo": "https://example.test/microduck-nav", "commit": "0" * 40, "entry": "train",
                       "environment": {"lock_sha256": "1" * 64}, "args": {"template": {}, "extra": []}}}


def make_result(dest, *, job_id=None, robot="duck", layer="local_controller", state="done", late=False, onnx=b"not a model, a few bytes for a test",
                extra_files=None, with_job=True, checkpoint=None, list_checkpoint=True, drop=(), drop_onnx=False, drop_sidecar=(), drop_result=(),
                sidecar_over=None, result_over=None, job_over=None, curves=None, name_onnx_by_hash=True, write_manifest=True, job_file_doc=None):
    import hashlib
    dest = Path(dest)
    dest.mkdir(parents=True)
    sha = hashlib.sha256(onnx).hexdigest()
    stem = f"{sha}.onnx" if name_onnx_by_hash else "model.onnx"
    job = {**BASE_JOB, **(job_over or {})}
    jid = job_id or Job.from_doc(job).id
    sidecar = {"task": "Mjlab-Nav-OneWall-MicroDuck", "obs_layout": "nav-1343-v1", "policy_step_s": 0.02, "lateral_limit": 0.12, "robot": robot, "layer": layer}
    sidecar.update(sidecar_over or {})
    for k in drop_sidecar:
        sidecar.pop(k, None)
    result = {"result": 1, "job_id": jid, "state": state, "late": late, "trainer": {"name": "this-laptop", "kind": "local", "owner": "the-operator"},
              "recipe": job["recipe"], "lock_sha256": "1" * 64, "reported_hardware": "a test machine", "trainer_metrics": {"mean_reward": 12.5}}
    checkpoint_name = checkpoint_sha = None
    if checkpoint is not None:
        import hashlib as _h
        checkpoint_sha = _h.sha256(checkpoint).hexdigest()
        checkpoint_name = "model_200.pt"
        (dest / checkpoint_name).write_bytes(checkpoint)
        if list_checkpoint:
            result["checkpoint_sha256"] = checkpoint_sha
    result.update(result_over or {})
    for k in drop_result:
        result.pop(k, None)
    if not drop_onnx:
        (dest / stem).write_bytes(onnx)
        (dest / f"{stem}.json").write_text(json.dumps(sidecar))
    (dest / "result.json").write_text(json.dumps(result))
    (dest / "curves.json").write_text(json.dumps(curves or {"Train/mean_reward": [[0, -37.3], [100, -5.2], [199, 12.5]]}))
    (dest / "train.log").write_text("iteration 199\n")
    if with_job:
        (dest / "job.json").write_text(json.dumps(job_file_doc if job_file_doc is not None else Job.from_doc(job).to_doc()))
    for name, data in (extra_files or {}).items():
        (dest / name).write_bytes(data)
    for name in drop:
        (dest / name).unlink()
    bundle_sha = None
    if write_manifest:     # not bundle.write_manifest: a test makes bundles the lab refuses (a suffix off the list), whose manifest the lab will not write
        files = {p.relative_to(dest).as_posix(): file_sha256(p) for p in sorted(dest.rglob("*")) if p.is_file()}
        bundle_sha = bundle.write_manifest_doc(dest, {"bundle": 1, "kind": "result", "files": files})
    return SimpleNamespace(folder=dest, sha=sha, onnx=onnx, job_id=jid, bundle_sha256=bundle_sha, sidecar=sidecar, result=result, job=job,
                           checkpoint_name=checkpoint_name, checkpoint_sha256=checkpoint_sha)


def tampered(b):
    """`b`, with its curves changed after the manifest was written."""
    (b.folder / "curves.json").write_text('{"tampered": true}')
    return b


def pickle_that_writes(marker) -> bytes:
    """A pickle that, if anything loaded it, would write `marker`: the proof that a `.pt` was never opened is that the file is absent."""
    class Bomb:
        def __reduce__(self):
            return (exec, (f"open({str(marker)!r}, 'w').write('the pickle ran')",))
    return pickle.dumps(Bomb())


def tar_bytes(members) -> bytes:
    """A tar of (name, bytes) members, names taken as given (a `..` stays a `..`)."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for name, data in members:
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
    return buf.getvalue()
