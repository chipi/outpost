"""Training folders as `outpost-runner model import --bundle` leaves them (libs/learning/CONTRACT.md), written file by file: the Observatory may not import
`learning`, so a test builds the files it reads (receipt.json, result.json, curves.json) and the ones it must never open (a .pt)."""

import hashlib
import json
from pathlib import Path

CURVES = {"Train/mean_reward": [[0, -37.3], [100, -5.2], [199, 12.5]], "Train/mean_episode_length": [[0, 20], [100, 180], [199, 410]],
          "Episode_Termination/fell": [[0, 0.9], [100, 0.3], [199, 0.05]]}
RECIPE = {"repo": "https://example.test/microduck-nav", "commit": "0" * 40, "entry": "train", "environment": {"lock_sha256": "1" * 64},
          "args": {"template": {}, "extra": []}}


def job_id(seed) -> str:
    return hashlib.sha256(f"job-{seed}".encode()).hexdigest()


def make_run(data: Path, seed=1, *, state="done", late=False, imported_at="2026-12-26T12:00:00Z", trainer=None, curves=None, result_over=None, receipt_over=None,
             robot="duck", layer="local_controller", pt: bytes | None = None, drop=(), jid=None) -> str:
    """data/training/<job id>/ with a receipt, a result and curves; returns the job id."""
    jid = jid or job_id(seed)
    folder = Path(data) / "training" / jid
    folder.mkdir(parents=True)
    model = hashlib.sha256(f"model-{seed}".encode()).hexdigest()
    result = {"result": 1, "job_id": jid, "state": state, "late": late, "trainer": trainer or {"name": "this-laptop", "kind": "local", "owner": "the-operator"},
              "recipe": RECIPE, "lock_sha256": "1" * 64, "reported_hardware": "a test machine", "trainer_metrics": {"mean_reward": 12.5}}
    result.update(result_over or {})
    receipt = {"receipt": 1, "bundle_sha256": hashlib.sha256(f"bundle-{seed}".encode()).hexdigest(), "job_id": jid, "model_sha256": model, "robot": robot,
               "layer": layer, "late": late, "written": True, "models_written": True, "imported_at": imported_at, "caller": "the-operator", "training_dir": str(folder),
               "models": [f"{model}.onnx", f"{model}.onnx.json", f"{model}.onnx.train.json"]}
    receipt.update(receipt_over or {})
    files = {"receipt.json": json.dumps(receipt), "result.json": json.dumps(result), "curves.json": json.dumps(CURVES if curves is None else curves),
             "manifest.json": "{}", "train.log": "iteration 199\n"}
    for name in drop:
        files.pop(name)
    for name, text in files.items():
        (folder / name).write_text(text)
    if pt is not None:
        (folder / "model_200.pt").write_bytes(pt)
    return jid


def pickle_that_writes(marker) -> bytes:
    """A pickle that, if anything loaded it, would write `marker`: the proof that a .pt was never opened is that the file is absent."""
    import pickle

    class Bomb:
        def __reduce__(self):
            return (exec, (f"open({str(marker)!r}, 'w').write('the pickle ran')",))
    return pickle.dumps(Bomb())
