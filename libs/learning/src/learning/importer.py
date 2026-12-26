"""Import a result bundle into the installation (RFC-0057 section 5, step 1): the one route the CLI binds, and the Mission Control action and the agent's route will,
on the same key.

    import_result(bundle_dir, inst, *, confirm, key, caller, write_model, ...) -> Receipt

Without `confirm` it is a check and writes nothing (`written` false). With it, the key must equal the content of the installation's `import_key_file` (read with
outpost_modelgate's key-file reader, compared in constant time); there is no unauthenticated mode. Every check runs before the first write. The write order is the
rule: the bundle verbatim and `receipt.json` into training/<job id>/ first, then the model into models/ (`<sha>.onnx`, its record, `<sha>.onnx.train.json`), so a
failure leaves a record of what arrived and nothing the navigator can load. The receipt first says `models_written: false`; it is rewritten (atomically) with `true`
once the three files are in models/, so a receipt that says false is an import that stopped. A receipt from before the field has none: it is not read as unwritten
(Observatory and Mission Control treat it as not stated), and a rerun that finds the models in place gives it the field. The same bundle again is a no-op with the
stored receipt (or finishes models/ if an earlier import stopped there); another bundle for the same job, or other bytes under a model's name, is refused.

Staging (the copy of the bundle, the tar proof, the writer's scratch, the backup) is in a `.import-XXXX` folder under `<data>/training`, on the data folder's filesystem
(a bundle may be 8 GiB; the system temp folder here is memory). The Observatory's list skips any name that is not a job id. It is removed on success and on failure,
and a check removes it and any folder it had to make, so a check leaves nothing; a crash (kill, power) leaves that one folder, which nothing reads and which is safe to delete.

`write_model(model, folder)` is `outpost_runner.model.import_model`: the record is written by the runner's code, not copied here (this library may not import the
runner). `trained_on` stays empty (RFC-0057 section 2's rule-1 gap) and modelrecord.py is unchanged."""

import contextlib
import errno
import hashlib
import hmac
import json
import os
import shutil
import stat
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path

from outpost_modelgate.keyfile import KeyFileError, read_key_file
from runfile import installation, layout

from . import bundle
from .errors import BundleError, ImportRefused
from .ids import file_sha256
from .result import check_result

RECEIPT_VERSION = 1
_after_verify = None        # a test seam: called with the bundle folder between the verify and the copy, where a hostile writer would swap a file
_write_lock = threading.Lock()      # one import writes at a time in this process; across processes the rename of training/<job id>/ decides


class Receipt(dict):
    """{"receipt", "bundle_sha256", "job_id", "model_sha256", "robot", "layer", "late", "written", "models_written", "imported_at", "caller", "training_dir", "models"}"""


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


@contextlib.contextmanager
def _staging(parent: Path):
    """A private `.import-XXXX` folder in `parent` (made if absent), removed on the way out with whatever folders had to be made for it that stayed empty."""
    made, p = [], parent
    while not p.exists() and p != p.parent:
        made.append(p)
        p = p.parent
    try:
        parent.mkdir(parents=True, exist_ok=True)
        scratch = Path(tempfile.mkdtemp(prefix=".import-", dir=parent))
    except OSError as e:
        for d in made:
            with contextlib.suppress(OSError):
                d.rmdir()
        raise ImportRefused("training_write_failed", f"cannot stage the import under {parent}: {e.strerror or e}") from None
    try:
        yield scratch
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
        for d in made:
            with contextlib.suppress(OSError):
                d.rmdir()


def _write_json(path: Path, doc: dict):
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(json.dumps(doc, indent=2) + "\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _open_nofollow(root: Path, rel: str) -> int:
    """A read-only descriptor for root/rel, no component of which may be a symlink (each opened relative to its parent with O_NOFOLLOW)."""
    parts = Path(rel).parts
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in parts[:-1]:
            nxt = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = nxt
        last = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd)
    except OSError as e:
        if e.errno in (errno.ELOOP, errno.ENOTDIR):
            raise BundleError("symlink", f"{rel} is a symbolic link (or sits under one) by the time it is copied") from None
        if e.errno == errno.ENOENT:
            raise BundleError("missing_file", f"{rel} is gone by the time it is copied") from None
        raise BundleError("bad_member", f"{rel} cannot be opened: {e.strerror}") from None
    finally:
        os.close(fd)
    return last


def _stage(bundle_dir: Path, files: dict, dest: Path, max_bytes: int, max_total: int):
    """Copy manifest.json and every listed file into `dest`, each opened without following a link and hashed as it is copied: what lands is what was hashed.
    Everything after this reads the copy, never the folder a writer may still be changing."""
    total = 0
    for rel in [bundle.MANIFEST] + sorted(files):
        fd = _open_nofollow(bundle_dir, rel)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise BundleError("bad_member", f"{rel} is not a regular file")
            out = dest / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            h, size = hashlib.sha256(), 0
            with os.fdopen(fd, "rb", closefd=False) as src, open(out, "wb") as dst:
                for chunk in iter(lambda: src.read(1 << 20), b""):
                    size += len(chunk)
                    if size > max_bytes or total + size > max_total:
                        raise BundleError("too_large", f"{rel} grew past the caps while it was copied")
                    h.update(chunk)
                    dst.write(chunk)
        finally:
            os.close(fd)
        total += size
        if rel != bundle.MANIFEST and h.hexdigest() != files[rel]:
            raise BundleError("hash_mismatch", f"{rel} changed between the check and the copy (its sha256 is not the manifest's)")


def _check_tars(folder: Path, files: dict, max_bytes: int, max_total: int, root: Path):
    for rel in files:
        if rel.endswith(".tar"):
            with tempfile.TemporaryDirectory(dir=root) as scratch:
                bundle.safe_extract(folder / rel, scratch, max_bytes=max_bytes, max_total=max_total)


def _would_write(staged: Path, info: dict, write_model, root: Path) -> bytes:
    """The record the model writer would write for this result, made in a scratch folder (the real models/ is not touched)."""
    with tempfile.TemporaryDirectory(dir=root) as scratch:
        model = Path(scratch) / info["onnx"]
        shutil.copyfile(staged / info["onnx"], model)
        Path(str(model) + ".json").write_text(json.dumps({**info["sidecar"], "sha256": info["model_sha256"]}))
        try:
            write_model(model, Path(scratch) / "would-be")
            return (Path(scratch) / "would-be" / f"{info['onnx']}.json").read_bytes()
        except SystemExit as e:
            raise ImportRefused("model_refused", str(e.code)) from None
        except OSError as e:
            raise ImportRefused("model_refused", f"the model writer failed on a scratch folder: {e.strerror or e}") from None


def import_result(bundle_dir, inst, *, confirm: bool = False, key: str | None = None, caller: str = "cli", job_id: str | None = None,
                  robot: str | None = None, layer: str | None = None, write_model=None, now=None,
                  max_bytes: int = bundle.MAX_BYTES, max_total: int = bundle.MAX_TOTAL) -> Receipt:
    if confirm and write_model is None:
        raise ValueError("a confirmed import needs write_model (outpost_runner.model.import_model)")
    if confirm:
        authorize(inst, key)
    bundle_dir = Path(bundle_dir)
    first = bundle.verify(bundle_dir, "result", max_bytes=max_bytes, max_total=max_total)
    if _after_verify is not None:
        _after_verify(bundle_dir)
    try:
        models = layout.models(inst)
        training = layout.training(inst)
    except installation.NotNamed as e:
        named = ImportRefused("not_named", str(e))      # raised where it always was: after the bundle's own checks
        models = training = None
    else:
        named = None
    with _staging(training if training is not None else Path(tempfile.gettempdir())) as scratch:
        staged = Path(scratch) / "bundle"
        _stage(bundle_dir, first.manifest["files"], staged, max_bytes, max_total)
        verified = bundle.verify(staged, "result", max_bytes=max_bytes, max_total=max_total)
        files = verified.manifest["files"]
        info = check_result(staged, files, job_id=job_id, robot=robot, layer=layer)
        _check_tars(staged, files, max_bytes, max_total, Path(scratch))
        if named:
            raise named
        names = [info["onnx"], f"{info['onnx']}.json", f"{info['onnx']}.train.json"]
        final = training / info["job_id"]
        receipt = Receipt(receipt=RECEIPT_VERSION, bundle_sha256=verified.sha256, job_id=info["job_id"], model_sha256=info["model_sha256"], robot=info["robot"],
                          layer=info["layer"], late=info["late"], written=False, models_written=False, imported_at=None, caller=caller, training_dir=str(final), models=names)
        if not confirm:
            return receipt
        with _write_lock:
            return _confirm(staged, files, info, receipt, models, training, final, names, write_model, now, Path(scratch))


def _stored(final: Path):
    try:
        doc = json.loads((final / "receipt.json").read_text())
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def _confirm(staged: Path, files: dict, info: dict, receipt: Receipt, models: Path, training: Path, final: Path, names: list, write_model, now, root: Path) -> Receipt:
    sha = info["model_sha256"]
    existing = models / names[0]
    if existing.exists() and file_sha256(existing) != sha:
        raise ImportRefused("model_exists", f"{existing} exists with other bytes than the result's model: nothing was written")
    stored = _stored(final) if final.exists() else None
    if final.exists() and not (stored and stored.get("bundle_sha256") == receipt["bundle_sha256"]):
        raise ImportRefused("job_exists", f"{final} already holds a result for job {info['job_id'][:12]}... that is not this bundle: nothing was written")
    would = _would_write(staged, info, write_model, root)
    record = models / names[1]
    if record.exists() and record.read_bytes() != would:
        raise ImportRefused("record_exists", f"{record} exists and differs from the record this result would write: a model's record is never replaced by an import; nothing was written")
    train = models / names[2]
    if train.exists():
        prior = None
        try:
            prior = json.loads(train.read_text())
        except (OSError, ValueError):
            pass
        if not (isinstance(prior, dict) and prior.get("bundle_sha256") == receipt["bundle_sha256"] and prior.get("job_id") == info["job_id"]):
            raise ImportRefused("record_exists", f"{train} exists and is another result's provenance: nothing was written")
    if stored is None:
        receipt.update(written=True, imported_at=(now or _now)())
        try:
            training.mkdir(parents=True, exist_ok=True)
            stage = Path(tempfile.mkdtemp(prefix=f".{info['job_id']}.", dir=training))
        except OSError as e:
            raise ImportRefused("training_write_failed", f"cannot write {final}: {e.strerror or e}") from None
        try:
            for rel in list(files) + [bundle.MANIFEST]:
                (stage / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(staged / rel, stage / rel)
            _write_json(stage / "receipt.json", receipt)
            try:
                os.rename(stage, final)
            except OSError:
                other = _stored(final)
                if not (other and other.get("bundle_sha256") == receipt["bundle_sha256"]):
                    raise
                receipt = Receipt(other)
        except OSError as e:
            raise ImportRefused("training_write_failed", f"cannot write {final}: {e.strerror or e}") from None
        finally:
            shutil.rmtree(stage, ignore_errors=True)
        stored = receipt
    stored = Receipt(stored)
    _write_models(staged, info, stored, models, names, write_model, root)
    if stored.get("models_written") is not True:        # false: this import stopped before; absent: made before the field. Either way the three files are in place now.
        stored["models_written"] = True
        try:
            _write_json(final / "receipt.json", stored)
        except OSError as e:
            raise ImportRefused("training_write_failed", f"the model is stored but {final / 'receipt.json'} cannot be rewritten: {e.strerror or e}; run the import again") from None
    return stored


def _restore(src: Path, dst: Path):
    """Put the backup `src` back as `dst`: nothing is done when `dst` already holds its bytes, else it is written to a hidden partial in the same folder, synced and
    renamed, so a full disk or a crash never leaves a half file under the model's name."""
    if dst.is_file() and file_sha256(dst) == file_sha256(src):
        return
    fd, part = tempfile.mkstemp(prefix=f".{dst.name}.", suffix=".partial", dir=dst.parent)
    try:
        with os.fdopen(fd, "wb") as out, open(src, "rb") as f:
            shutil.copyfileobj(f, out, 1 << 20)
            out.flush()
            os.fsync(out.fileno())
        os.chmod(part, stat.S_IMODE(src.stat().st_mode))
        os.replace(part, dst)
    except BaseException:
        Path(part).unlink(missing_ok=True)
        raise


def _write_models(staged: Path, info: dict, receipt: dict, models: Path, names: list, write_model, root: Path):
    if all((models / n).is_file() for n in names) and file_sha256(models / names[0]) == info["model_sha256"] and (models / names[1]).read_bytes() == _would_write(staged, info, write_model, root):
        return      # all three present and identical: the only no-op
    result = info["result"]
    with tempfile.TemporaryDirectory(prefix="backup-", dir=root) as keep:
        had = {n for n in names if (models / n).exists()}
        try:
            for n in had:
                shutil.copy2(models / n, Path(keep) / n)
            with tempfile.TemporaryDirectory(dir=root) as scratch:
                model = Path(scratch) / info["onnx"]
                shutil.copyfile(staged / info["onnx"], model)
                Path(str(model) + ".json").write_text(json.dumps({**info["sidecar"], "sha256": info["model_sha256"]}))
                models.mkdir(parents=True, exist_ok=True)
                write_model(model, models)
            words = {k: result[k] for k in ("trainer_metrics", "reported_hardware") if k in result}
            _write_json(models / names[2], {"train": 1, "job_id": info["job_id"], "bundle_sha256": receipt["bundle_sha256"], "model_sha256": info["model_sha256"],
                                             "trainer": result["trainer"], "recipe": result["recipe"], "lock_sha256": result["lock_sha256"], "state": result["state"],
                                             "late": result["late"], "imported_at": receipt["imported_at"], "caller": receipt["caller"], "trainer_words": words})
        except (OSError, SystemExit) as e:
            for n in names:
                try:
                    if n in had:
                        _restore(Path(keep) / n, models / n)     # what was there before the import touched it, unless it still is
                    else:
                        (models / n).unlink(missing_ok=True)
                except OSError:
                    pass
            if isinstance(e, SystemExit):
                raise ImportRefused("model_refused", str(e.code)) from None
            raise ImportRefused("models_write_failed", f"cannot write {models}: {e.strerror or e}; training/ holds the result, models/ does not: run the import again once it can be written") from None
