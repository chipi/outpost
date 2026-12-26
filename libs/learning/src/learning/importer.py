"""Import a result bundle into the installation (RFC-0057 section 5, step 1): the one route the CLI binds, and the Mission Control action and the agent's route will,
on the same key.

    import_result(bundle_dir, inst, *, confirm, key, caller, write_model, ...) -> Receipt

Without `confirm` it is a check and writes nothing (`written` false). With it, the key must equal the content of the installation's `import_key_file` (read with
outpost_modelgate's key-file reader, compared in constant time); there is no unauthenticated mode. Every check runs before the first write. The write order is the
rule: the bundle verbatim and `receipt.json` into training/<job id>/ first, then the model into models/ (`<sha>.onnx`, its record, `<sha>.onnx.train.json`), so a
failure leaves a record of what arrived and nothing the navigator can load. The same bundle again is a no-op with the stored receipt (or finishes models/ if an
earlier import stopped there); another bundle for the same job, or other bytes under a model's name, is refused.

`write_model(model, folder)` is `outpost_runner.model.import_model`: the record is written by the runner's code, not copied here (this library may not import the
runner). `trained_on` stays empty (RFC-0057 section 2's rule-1 gap) and modelrecord.py is unchanged."""

import hmac
import json
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from outpost_modelgate.keyfile import KeyFileError, read_key_file
from runfile import installation, layout

from . import bundle
from .errors import ImportRefused
from .ids import file_sha256
from .result import check_result

RECEIPT_VERSION = 1


class Receipt(dict):
    """{"receipt", "bundle_sha256", "job_id", "model_sha256", "robot", "layer", "late", "written", "imported_at", "caller", "training_dir", "models"}"""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def authorize(inst, key) -> None:
    """Refuse unless `key` is the content of the installation's import key file."""
    kf = getattr(inst, "import_key_file", None)
    if kf is None:
        raise ImportRefused("no_import_key", f"{inst.source} names no import_key_file: write the path of a mode-0600 key file you own there; a result is not imported without one")
    try:
        expected = read_key_file(kf)
    except KeyFileError as e:
        raise ImportRefused("key_file", f"the import key file {kf}: {e}") from None
    if not (isinstance(key, str) and hmac.compare_digest(key.encode(), expected.encode())):
        raise ImportRefused("unauthorized", "the key given is not the installation's import key")


def read_key(path) -> str:
    """The key in a key file (mode 0600, the user's own), for a caller to present."""
    try:
        return read_key_file(path)
    except KeyFileError as e:
        raise ImportRefused("key_file", f"the key file {path}: {e}") from None


def _write_json(path: Path, doc: dict):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(doc, indent=2) + "\n")
    os.replace(tmp, path)


def _check_tars(folder: Path, files: dict, max_bytes: int, max_total: int):
    for rel in files:
        if rel.endswith(".tar"):
            with tempfile.TemporaryDirectory() as scratch:
                bundle.safe_extract(folder / rel, scratch, max_bytes=max_bytes, max_total=max_total)


def import_result(bundle_dir, inst, *, confirm: bool = False, key: str | None = None, caller: str = "cli", job_id: str | None = None,
                  robot: str | None = None, layer: str | None = None, write_model=None, now=None,
                  max_bytes: int = bundle.MAX_BYTES, max_total: int = bundle.MAX_TOTAL) -> Receipt:
    if confirm and write_model is None:
        raise ValueError("a confirmed import needs write_model (outpost_runner.model.import_model)")
    if confirm:
        authorize(inst, key)
    bundle_dir = Path(bundle_dir)
    verified = bundle.verify(bundle_dir, "result", max_bytes=max_bytes, max_total=max_total)
    files = verified.manifest["files"]
    info = check_result(bundle_dir, files, job_id=job_id, robot=robot, layer=layer)
    _check_tars(bundle_dir, files, max_bytes, max_total)
    try:
        models = layout.models(inst)
        training = layout.training(inst)
    except installation.NotNamed as e:
        raise ImportRefused("not_named", str(e)) from None
    sha, onnx = info["model_sha256"], info["onnx"]
    names = [onnx, f"{onnx}.json", f"{onnx}.train.json"]
    final = training / info["job_id"]
    receipt = Receipt(receipt=RECEIPT_VERSION, bundle_sha256=verified.sha256, job_id=info["job_id"], model_sha256=sha, robot=info["robot"], layer=info["layer"],
                      late=info["late"], written=False, imported_at=None, caller=caller, training_dir=str(final), models=names)
    if not confirm:
        return receipt

    existing = models / onnx
    if existing.exists() and file_sha256(existing) != sha:
        raise ImportRefused("model_exists", f"{existing} exists with other bytes than the result's model: nothing was written")
    stored = None
    if final.exists():
        try:
            stored = json.loads((final / "receipt.json").read_text())
        except (OSError, ValueError):
            stored = None
        if not (isinstance(stored, dict) and stored.get("bundle_sha256") == verified.sha256):
            raise ImportRefused("job_exists", f"{final} already holds a result for job {info['job_id'][:12]}... that is not this bundle: nothing was written")
    else:
        receipt.update(written=True, imported_at=(now or _now)())
        stage = training / f".{info['job_id']}.tmp"
        try:
            if stage.exists():
                shutil.rmtree(stage)
            stage.mkdir(parents=True)
            for rel in list(files) + [bundle.MANIFEST]:
                (stage / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(bundle_dir / rel, stage / rel)
            _write_json(stage / "receipt.json", receipt)
            os.rename(stage, final)
        except OSError as e:
            shutil.rmtree(stage, ignore_errors=True)
            raise ImportRefused("training_write_failed", f"cannot write {final}: {e.strerror or e}") from None
        stored = receipt
    stored = Receipt(stored)
    _write_models(bundle_dir, info, stored, models, names, write_model)
    return stored


def _write_models(bundle_dir: Path, info: dict, receipt: dict, models: Path, names: list, write_model):
    if all((models / n).is_file() for n in names) and file_sha256(models / names[0]) == info["model_sha256"]:
        return
    result = info["result"]
    had = {n for n in names if (models / n).exists()}
    try:
        with tempfile.TemporaryDirectory() as scratch:
            model = Path(scratch) / info["onnx"]
            shutil.copyfile(bundle_dir / info["onnx"], model)
            Path(str(model) + ".json").write_text(json.dumps({**info["sidecar"], "sha256": info["model_sha256"]}))
            models.mkdir(parents=True, exist_ok=True)
            write_model(model, models)
        words = {k: result[k] for k in ("trainer_metrics", "reported_hardware") if k in result}
        _write_json(models / names[2], {"train": 1, "job_id": info["job_id"], "bundle_sha256": receipt["bundle_sha256"], "model_sha256": info["model_sha256"],
                                         "trainer": result["trainer"], "recipe": result["recipe"], "lock_sha256": result["lock_sha256"], "state": result["state"],
                                         "late": result["late"], "imported_at": receipt["imported_at"], "caller": receipt["caller"], "trainer_words": words})
    except (OSError, SystemExit) as e:
        for n in names:
            if n not in had:
                for p in (models / n, models / (n + ".tmp")):
                    try:
                        p.unlink(missing_ok=True)
                    except OSError:
                        pass
        if isinstance(e, SystemExit):
            raise ImportRefused("model_refused", str(e.code)) from None
        raise ImportRefused("models_write_failed", f"cannot write {models}: {e.strerror or e}; training/ holds the result, models/ does not: run the import again once it can be written") from None
