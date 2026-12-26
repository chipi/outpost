"""The result import (RFC-0057 steps 1): a check that writes nothing without confirm; a confirm gated by the installation's import key; every refusal before any
write (wrong key, job, robot, layer, an ONNX not named by its hash, missing keys, a detector, external data, an unlisted checkpoint); training/<job>/ written
before models/, so a failure at models leaves nothing the navigator can load; the same bundle again a no-op with the same receipt; a late result labelled late.
The model writer is a stand-in (learning may not import the runner); libs/runner/tests/test_result_import.py runs the real one.
Run: cd libs/learning && uv run python tests/test_import.py"""

import json
import os
from pathlib import Path

from helpers import KEY, Checks, make_installation, scratch, write_model
from learning import bundle, importer, synthetic
from learning.errors import Refused
from runfile import layout, modelrecord

check = Checks("IMPORT")
tmp = scratch("learning-import-")
NOW = lambda: "2026-12-26T12:00:00Z"            # noqa: E731


def lab(name: str, **kw):
    root = tmp / name
    root.mkdir()
    return root, make_installation(root, **kw)


def run(bundle_dir, inst, **kw):
    kw.setdefault("write_model", write_model)
    kw.setdefault("now", NOW)
    return importer.import_result(bundle_dir, inst, **kw)


def refused(fn, code, *words):
    try:
        fn()
    except Refused as e:
        return e.code == code and all(w in str(e) for w in words), f"{e.code}: {e}"
    return False, "not refused"


def untouched(inst) -> bool:
    return not layout.training(inst).exists() and not layout.models(inst).exists()


# a check: no confirm, nothing written
root, inst = lab("check")
b = synthetic.make_result(root / "b")
r = run(b.folder, inst, job_id=b.job_id)
check("without confirm it is a check: written false, and nothing is created", r["written"] is False and untouched(inst), r)
check("... the receipt says what would be written", r["job_id"] == b.job_id and r["model_sha256"] == b.sha and r["bundle_sha256"] == b.bundle_sha256
      and r["models"] == [f"{b.sha}.onnx", f"{b.sha}.onnx.json", f"{b.sha}.onnx.train.json"] and r["training_dir"] == str(layout.training(inst) / b.job_id), r)
check("a check needs no key", run(b.folder, inst, key=None)["written"] is False)

# a confirmed import
root, inst = lab("ok")
b = synthetic.make_result(root / "b", robot="duck", layer="local_controller")
r = run(b.folder, inst, confirm=True, key=KEY, caller="the-operator", job_id=b.job_id, robot="duck", layer="local_controller")
tr, mo = layout.training(inst) / b.job_id, layout.models(inst)
check("a confirmed import writes the receipt: written, when, by whom", r["written"] is True and r["imported_at"] == NOW() and r["caller"] == "the-operator" and r["receipt"] == 1, r)
check("training/<job id>/ holds the bundle verbatim, its manifest too, and receipt.json",
      all((tr / rel).read_bytes() == (b.folder / rel).read_bytes() for rel in list(bundle.manifest(b.folder)["files"]) + ["manifest.json"]) and (tr / "receipt.json").is_file(), sorted(p.name for p in tr.iterdir()))
check("receipt.json is the receipt", json.loads((tr / "receipt.json").read_text()) == r)
check("models/ holds <sha>.onnx, its record and its provenance, and nothing else", sorted(p.name for p in mo.iterdir()) == sorted(r["models"]), sorted(p.name for p in mo.iterdir()))
check("the ONNX is the trainer's bytes", (mo / f"{b.sha}.onnx").read_bytes() == b.onnx)
rec = modelrecord.check(json.loads((mo / f"{b.sha}.onnx.json").read_text()), "record")
check("the record is valid by the reader's own check, with its robot, layer and rates from the trainer's sidecar; trained_on empty (a known rule-1 gap)",
      rec["robot"] == "duck" and rec["layer"] == "local_controller" and rec["policy_step_s"] == b.sidecar["policy_step_s"] and rec["lateral_limit"] == b.sidecar["lateral_limit"]
      and rec["trained_on"] == {"profile_checksum": None, "values": {}}, rec)
train = json.loads((mo / f"{b.sha}.onnx.train.json").read_text())
check("<sha>.onnx.train.json: trainer name, kind, owner; recipe; lock hash; state; late; imported_at; caller",
      train["trainer"] == b.result["trainer"] and train["recipe"] == b.result["recipe"] and train["lock_sha256"] == b.result["lock_sha256"] and train["state"] == "done"
      and train["late"] is False and train["imported_at"] == NOW() and train["caller"] == "the-operator" and train["job_id"] == b.job_id, train)
check("the key is in no file written", all(KEY not in p.read_text(errors="ignore") for d in (tr, mo) for p in d.rglob("*") if p.is_file() and p.suffix != ".onnx"))
check("the trainer's metrics are kept as the trainer's words", train["trainer_words"]["trainer_metrics"] == b.result["trainer_metrics"], train)

# the second import is a no-op with the same receipt
before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for d in (tr, mo) for p in d.rglob("*") if p.is_file()}
r2 = run(b.folder, inst, confirm=True, key=KEY, caller="someone-else", job_id=b.job_id, now=lambda: "2027-01-01T00:00:00Z")
after = {p: (p.read_bytes(), p.stat().st_mtime_ns) for d in (tr, mo) for p in d.rglob("*") if p.is_file()}
check("the same bundle again: the same receipt, nothing rewritten", r2 == r and before == after, r2)

# refusals, each before any write
def case(name, build, code, *words, key=KEY, **kw):
    root, inst = lab(name)
    b = build(root)
    got = refused(lambda: run(b.folder, inst, confirm=True, key=key, job_id=kw.pop("job_id", b.job_id), **kw), code, *words)
    check(f"must fail: {name}", *got)
    check(f"   and nothing was written: {name}", untouched(inst), os.listdir(root))


case("a wrong key", lambda r: synthetic.make_result(r / "b"), "unauthorized", key="not-the-key")
case("no key at all", lambda r: synthetic.make_result(r / "b"), "unauthorized", key=None)
case("a wrong job id", lambda r: synthetic.make_result(r / "b"), "wrong_job", job_id="f" * 64)
case("a result.json that names another job than the bundle's job.json", lambda r: synthetic.make_result(r / "b", result_over={"job_id": "e" * 64}), "wrong_job", job_id="e" * 64)
case("a wrong robot", lambda r: synthetic.make_result(r / "b", robot="nxt-shooterbot"), "wrong_robot", "nxt-shooterbot", robot="duck")
case("a wrong layer", lambda r: synthetic.make_result(r / "b", layer="planner"), "wrong_layer", "planner", layer="local_controller")
case("an ONNX not named by its hash", lambda r: synthetic.make_result(r / "b", name_onnx_by_hash=False), "onnx_not_named_by_hash")
case("a sidecar missing obs_layout", lambda r: synthetic.make_result(r / "b", drop_sidecar=("obs_layout",)), "missing_key", "obs_layout")
case("a sidecar missing lateral_limit", lambda r: synthetic.make_result(r / "b", drop_sidecar=("lateral_limit",)), "missing_key", "lateral_limit")
case("a result.json missing lock_sha256", lambda r: synthetic.make_result(r / "b", drop_result=("lock_sha256",)), "missing_key", "lock_sha256")
case("no curves.json", lambda r: synthetic.make_result(r / "b", drop=("curves.json",)), "missing_file", "curves.json")
case("no result.json", lambda r: synthetic.make_result(r / "b", drop=("result.json",)), "missing_file", "result.json")
case("no ONNX", lambda r: synthetic.make_result(r / "b", drop_onnx=True), "missing_file", ".onnx")
case("a NaN in curves.json (JSON cannot say it; it never lands)", lambda r: synthetic.make_result(r / "b", curves={"Train/mean_reward": [[0, float("nan")]]}), "bad_json", "curves.json")
case("an Infinity in curves.json", lambda r: synthetic.make_result(r / "b", curves={"Train/mean_reward": [[0, float("inf")]]}), "bad_json", "curves.json")
case("a NaN in result.json's trainer_metrics", lambda r: synthetic.make_result(r / "b", result_over={"trainer_metrics": {"mean_reward": float("nan")}}), "bad_json", "result.json")
case("a state outside the vocabulary", lambda r: synthetic.make_result(r / "b", state="running"), "bad_state", "running")
case("a detector result (not built)", lambda r: synthetic.make_result(r / "b", result_over={"kind": "detector"}), "not_built", "detector")
case("an ONNX with external data beside it", lambda r: synthetic.make_result(r / "b", extra_files={"w.onnx.data": b"weights"}), "external_data")
case("a checkpoint the result does not list", lambda r: synthetic.make_result(r / "b", checkpoint=b"ckpt", list_checkpoint=False), "unlisted_checkpoint")
case("a checkpoint whose hash is not the one listed", lambda r: synthetic.make_result(r / "b", checkpoint=b"ckpt", result_over={"checkpoint_sha256": "0" * 64}), "unlisted_checkpoint")
case("a tampered bundle", lambda r: synthetic.tampered(synthetic.make_result(r / "b")), "hash_mismatch")
case("a job.json whose hash is not the job id", lambda r: synthetic.make_result(r / "b", job_over={"seed": 99}, result_over={"job_id": "d" * 64}), "wrong_job", job_id="d" * 64)

root, inst = lab("nokey", key=None)
b = synthetic.make_result(root / "b")
check("must fail: no import key in the installation: confirm is refused (there is no unauthenticated mode)", *refused(lambda: run(b.folder, inst, confirm=True, key=KEY), "no_import_key"))
check("   and nothing was written", untouched(inst))
root, inst = lab("openkey", key_mode=0o644)
b = synthetic.make_result(root / "b")
check("must fail: a key file that is group- or world-readable", *refused(lambda: run(b.folder, inst, confirm=True, key=KEY), "key_file", "0600"))
check("   and nothing was written", untouched(inst))
root, inst = lab("nowriter")
b = synthetic.make_result(root / "b")
try:
    importer.import_result(b.folder, inst, confirm=True, key=KEY)
    check("must fail: confirm with no model writer", False)
except (ValueError, TypeError):
    check("must fail: confirm with no model writer", True)

# an existing model with other bytes; an existing job with another bundle
root, inst = lab("clash")
b = synthetic.make_result(root / "b")
layout.models(inst).mkdir(parents=True)
(layout.models(inst) / f"{b.sha}.onnx").write_bytes(b"other bytes under the same name")
check("must fail: a model of that name is already in models/ with other bytes", *refused(lambda: run(b.folder, inst, confirm=True, key=KEY, job_id=b.job_id), "model_exists"))
check("   and training/ was not written", not layout.training(inst).exists())
root, inst = lab("twice")
b = synthetic.make_result(root / "b")
run(b.folder, inst, confirm=True, key=KEY, job_id=b.job_id)
c = synthetic.make_result(root / "c", curves={"other": [1, 2, 3]}, job_over=None, result_over={"job_id": b.job_id}, with_job=False)
check("must fail: the same job id with another bundle", *refused(lambda: run(c.folder, inst, confirm=True, key=KEY, job_id=b.job_id), "job_exists"))

# a failure at models leaves training written and models empty
root = tmp / "modelsfail"
root.mkdir()
(root / "afile").write_text("a file, not a folder")
inst = make_installation(root, models=root / "afile" / "models")
b = synthetic.make_result(root / "b")
check("must fail: models/ cannot be written", *refused(lambda: run(b.folder, inst, confirm=True, key=KEY, job_id=b.job_id), "models_write_failed"))
trd = layout.training(inst) / b.job_id
check("... training/<job>/ is written (the record of what arrived) and models/ holds nothing the navigator could load",
      (trd / "receipt.json").is_file() and (trd / f"{b.sha}.onnx").is_file() and not (root / "afile" / "models").exists())
fixed = make_installation(root, models=root / "models", extra={"data": str(root / "data")})
r3 = run(b.folder, fixed, confirm=True, key=KEY, job_id=b.job_id)
check("   and the same import, once models/ can be written, completes it", all((layout.models(fixed) / n).is_file() for n in r3["models"]) and r3["written"] is True, r3)

# a model writer that fails halfway leaves no file of that model
root, inst = lab("halfway")
b = synthetic.make_result(root / "b")


def half(model, folder):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / model.name).write_bytes(model.read_bytes())
    raise SystemExit("record refused")


check("must fail: the model writer refuses after copying the ONNX", *refused(lambda: run(b.folder, inst, confirm=True, key=KEY, job_id=b.job_id, write_model=half), "model_refused", "record refused"))
check("   and no model file stays in models/", not any(layout.models(inst).glob("*")) if layout.models(inst).exists() else True)

# the receipt says what is stored: models_written is false until models/ holds the model, and the receipt on disk is rewritten once it does
root = tmp / "receiptflag"
root.mkdir()
(root / "afile").write_text("a file, not a folder")
inst = make_installation(root, models=root / "afile" / "models")
b = synthetic.make_result(root / "b")
refused(lambda: run(b.folder, inst, confirm=True, key=KEY, job_id=b.job_id), "models_write_failed")
on_disk = json.loads((layout.training(inst) / b.job_id / "receipt.json").read_text())
check("a models/ failure leaves a receipt that says models_written false", on_disk.get("models_written") is False, on_disk)
check("a check says models_written false too", run(b.folder, inst, job_id=b.job_id)["models_written"] is False)
fixed = make_installation(root, models=root / "models", extra={"data": str(root / "data")})
r = run(b.folder, fixed, confirm=True, key=KEY, job_id=b.job_id)
on_disk = json.loads((layout.training(fixed) / b.job_id / "receipt.json").read_text())
check("the rerun that stores the model rewrites the receipt: models_written true, and the same receipt is returned",
      r["models_written"] is True and on_disk == r and on_disk["imported_at"] == NOW(), (r, on_disk))
check("   and a third run is a no-op with that receipt", run(b.folder, fixed, confirm=True, key=KEY, job_id=b.job_id) == r)
root, inst = lab("receiptfirst")
b = synthetic.make_result(root / "b")
seen = []


def peek(model, folder):
    if Path(folder) == layout.models(inst):
        seen.append(json.loads((layout.training(inst) / b.job_id / "receipt.json").read_text()).get("models_written"))
    return write_model(model, folder)


r = run(b.folder, inst, confirm=True, key=KEY, job_id=b.job_id, write_model=peek)
check("while the model is being written the receipt on disk says models_written false; after, true", seen == [False] and r["models_written"] is True
      and json.loads((layout.training(inst) / b.job_id / "receipt.json").read_text())["models_written"] is True, seen)
# a receipt from before the field: not called unwritten; a rerun that verifies the models states it
rp = layout.training(inst) / b.job_id / "receipt.json"
old = json.loads(rp.read_text())
del old["models_written"]
rp.write_text(json.dumps(old))
r = run(b.folder, inst, confirm=True, key=KEY, job_id=b.job_id)
check("a receipt with no models_written (made before the field) is finished by a rerun that finds the models in place: it gets models_written true",
      r["models_written"] is True and json.loads(rp.read_text()) == r, r)

# staging is on the data folder's filesystem, in a hidden folder the Observatory's list skips, and a check leaves nothing
root, inst = lab("staging")
b = synthetic.make_result(root / "b")
poison = root / "no-such-system-temp"
import tempfile as _tf
_tf.tempdir = str(poison)            # any stage in the system temp folder now fails
where = []


def watch(model, folder):
    where.append(str(model.parent))
    return write_model(model, folder)


try:
    r = run(b.folder, inst, job_id=b.job_id)
    check("a check stages nothing in the system temp folder and leaves nothing (no training/, no models/)", untouched(inst) and not poison.exists(), r)
    r = run(b.folder, inst, confirm=True, key=KEY, job_id=b.job_id, write_model=watch)
    check("a confirmed import stages under the data folder, not the system temp folder", where and all(w.startswith(str(root / "data")) for w in where) and not poison.exists(), where)
    check("   and leaves no staging folder behind", sorted(p.name for p in layout.training(inst).iterdir()) == [b.job_id], [p.name for p in layout.training(inst).iterdir()])
    root, inst = lab("staging-fail")
    b = synthetic.make_result(root / "b")

    def boom(model, folder):
        raise SystemExit("refused late")
    refused(lambda: run(b.folder, inst, confirm=True, key=KEY, job_id=b.job_id, write_model=boom), "model_refused")
    left = [p.name for p in layout.training(inst).iterdir() if p.name != b.job_id] if layout.training(inst).exists() else []
    check("a failed import leaves no staging folder behind", left == [], left)
finally:
    _tf.tempdir = None

# late
root, inst = lab("late")
b = synthetic.make_result(root / "b", late=True, state="stopped_with_checkpoint")
r = run(b.folder, inst, confirm=True, key=KEY, job_id=b.job_id)
check("a late result is importable and labelled late, in the receipt and in train.json", r["late"] is True
      and json.loads((layout.models(inst) / f"{b.sha}.onnx.train.json").read_text())["late"] is True
      and json.loads((layout.models(inst) / f"{b.sha}.onnx.train.json").read_text())["state"] == "stopped_with_checkpoint")
for st in ("done", "stopped_with_checkpoint", "interrupted", "failed"):
    root, inst = lab("state-" + st)
    b = synthetic.make_result(root / "b", state=st)
    check(f"a result in state {st} is importable", run(b.folder, inst, job_id=b.job_id)["model_sha256"] == b.sha)

# the .pt is hashed and stored, never opened
marker = tmp / "pickle-was-run.marker"
payload = synthetic.pickle_that_writes(marker)
root, inst = lab("pt")
b = synthetic.make_result(root / "b", checkpoint=payload)
r = run(b.folder, inst, confirm=True, key=KEY, job_id=b.job_id)
check("a listed checkpoint imports: stored under training/, its hash in the result, and the marker file is absent (the pickle was never opened)",
      (layout.training(inst) / b.job_id / b.checkpoint_name).read_bytes() == payload and not marker.exists(), r)
check("... and models/ holds no .pt", not list(layout.models(inst).glob("*.pt")))

# a .tar in a bundle goes through the safe extract
root, inst = lab("tar")
b = synthetic.make_result(root / "b", extra_files={"logs.tar": synthetic.tar_bytes([("../escape.txt", b"x")])})
check("must fail: a .tar in the bundle that has a `..` member", *refused(lambda: run(b.folder, inst, confirm=True, key=KEY, job_id=b.job_id), "bad_path"))
check("   and nothing was written", untouched(inst))
b = synthetic.make_result(root / "g", extra_files={"logs.tar": synthetic.tar_bytes([("logs/a.txt", b"fine")])})
check("a good .tar is stored as it came", run(b.folder, inst, confirm=True, key=KEY, job_id=b.job_id)["written"] is True
      and (layout.training(inst) / b.job_id / "logs.tar").read_bytes() == b.folder.joinpath("logs.tar").read_bytes())

# M1: a vetted model's record is never replaced; "all three present and identical" is the only no-op
root, inst = lab("handrecord")
b = synthetic.make_result(root / "b", sidecar_over={"policy_step_s": 0.1})
hand = root / "hand"
hand.mkdir()
(hand / f"{b.sha}.onnx").write_bytes(b.onnx)
Path(str(hand / f"{b.sha}.onnx") + ".json").write_text(json.dumps({**{**b.sidecar, "policy_step_s": 0.02}, "sha256": b.sha}))
write_model(hand / f"{b.sha}.onnx", layout.models(inst))
rec_path = layout.models(inst) / f"{b.sha}.onnx.json"
before = rec_path.read_bytes()
check("must fail: the same ONNX bytes with another sidecar against a hand-imported model with no .train.json", *refused(
    lambda: run(b.folder, inst, confirm=True, key=KEY, job_id=b.job_id), "record_exists"))
check("   the record is unchanged, no train.json, and training/ was not written", rec_path.read_bytes() == before
      and not (layout.models(inst) / f"{b.sha}.onnx.train.json").exists() and not layout.training(inst).exists())
root, inst = lab("handsame")
b = synthetic.make_result(root / "b")
hand = root / "hand"
hand.mkdir()
(hand / f"{b.sha}.onnx").write_bytes(b.onnx)
Path(str(hand / f"{b.sha}.onnx") + ".json").write_text(json.dumps({**b.sidecar, "sha256": b.sha}))
write_model(hand / f"{b.sha}.onnx", layout.models(inst))
before = (layout.models(inst) / f"{b.sha}.onnx.json").read_bytes()
r = run(b.folder, inst, confirm=True, key=KEY, job_id=b.job_id)
check("a hand-imported model with the identical record gets its train.json, and its record is untouched", r["written"] is True
      and (layout.models(inst) / f"{b.sha}.onnx.train.json").is_file() and (layout.models(inst) / f"{b.sha}.onnx.json").read_bytes() == before)
root, inst = lab("restore")
b = synthetic.make_result(root / "b")
hand = root / "hand"
hand.mkdir()
(hand / f"{b.sha}.onnx").write_bytes(b.onnx)
Path(str(hand / f"{b.sha}.onnx") + ".json").write_text(json.dumps({**b.sidecar, "sha256": b.sha}))
write_model(hand / f"{b.sha}.onnx", layout.models(inst))
orig = (layout.models(inst) / f"{b.sha}.onnx.json").read_bytes()


def corrupting(model, folder):
    if Path(folder) == layout.models(inst):
        (Path(folder) / f"{b.sha}.onnx.json").write_text("garbage")
        raise SystemExit("failed after touching an existing file")
    return write_model(model, folder)


check("must fail: the writer fails after overwriting an existing record", *refused(
    lambda: run(b.folder, inst, confirm=True, key=KEY, job_id=b.job_id, write_model=corrupting), "model_refused"))
check("   the pre-existing record is restored, and no train.json is left", (layout.models(inst) / f"{b.sha}.onnx.json").read_bytes() == orig
      and not (layout.models(inst) / f"{b.sha}.onnx.train.json").exists())

# the rollback restores through a partial file and leaves a file alone whose content already matches
root, inst = lab("rollback")
b = synthetic.make_result(root / "b")
hand = root / "hand"
hand.mkdir()
(hand / f"{b.sha}.onnx").write_bytes(b.onnx)
Path(str(hand / f"{b.sha}.onnx") + ".json").write_text(json.dumps({**b.sidecar, "sha256": b.sha}))
write_model(hand / f"{b.sha}.onnx", layout.models(inst))
good_model, good_rec = (layout.models(inst) / f"{b.sha}.onnx").read_bytes(), (layout.models(inst) / f"{b.sha}.onnx.json").read_bytes()
real_copyfile = importer.shutil.copyfile


def tearing_copyfile(src, dst, **kw):
    if Path(dst).parent != layout.models(inst):
        return real_copyfile(src, dst, **kw)            # only the copy onto a file in models/ (the restore) fails
    data = Path(src).read_bytes()
    Path(dst).write_bytes(data[: len(data) // 2])        # a full disk halfway through
    raise OSError(28, "No space left on device")


def refusing(model, folder):
    if Path(folder) != layout.models(inst):
        return write_model(model, folder)       # the dry run in a scratch folder goes through
    raise SystemExit("refused before touching anything")


importer.shutil.copyfile = tearing_copyfile
try:
    try:
        run(b.folder, inst, confirm=True, key=KEY, job_id=b.job_id, write_model=refusing)
    except Refused:
        pass
finally:
    importer.shutil.copyfile = real_copyfile
check("a rollback leaves files whose content already matches alone: the good model is not torn when the restore's copy fails", (layout.models(inst) / f"{b.sha}.onnx").read_bytes() == good_model
      and (layout.models(inst) / f"{b.sha}.onnx.json").read_bytes() == good_rec)
real_fsync = os.fsync


def corrupting_then(model, folder):
    if Path(folder) == layout.models(inst):
        (Path(folder) / f"{b.sha}.onnx.json").write_text("garbage")
        raise SystemExit("failed after touching the record")
    return write_model(model, folder)


def failing_fsync(fd):
    raise OSError(5, "Input/output error")


os.fsync = failing_fsync
try:
    try:
        run(b.folder, inst, confirm=True, key=KEY, job_id=b.job_id, write_model=corrupting_then)
    except Refused:
        pass
finally:
    os.fsync = real_fsync
check("a restore that fails does not leave a partial file in models/, and the untouched model is as it was", not [p.name for p in layout.models(inst).iterdir() if p.name.startswith(".")]
      and (layout.models(inst) / f"{b.sha}.onnx").read_bytes() == good_model, sorted(p.name for p in layout.models(inst).iterdir()))
(layout.models(inst) / f"{b.sha}.onnx.json").write_bytes(good_rec)
try:
    run(b.folder, inst, confirm=True, key=KEY, job_id=b.job_id, write_model=corrupting_then)
except Refused:
    pass
check("a restore that works puts the record back through a rename, byte for byte", (layout.models(inst) / f"{b.sha}.onnx.json").read_bytes() == good_rec
      and not [p.name for p in layout.models(inst).iterdir() if p.name.startswith(".")])

# M2: verify then copy is not a window: what is copied is what is hashed, and later checks read the copy
import threading
for n, (label, swap) in enumerate((("a file swapped after the verify", lambda d: (d / "curves.json").write_text('{"swapped": 1}')),
                                   ("a file turned into a symlink after the walk", lambda d: ((d / "curves.json").unlink(), os.symlink("/etc/hostname", d / "curves.json"))))):
    root, inst = lab(f"toctou-{n}")
    b = synthetic.make_result(root / "b")
    importer._after_verify = swap
    try:
        try:
            run(b.folder, inst, confirm=True, key=KEY, job_id=b.job_id)
            got = (False, "not refused")
        except Refused as e:
            got = (True, f"{e.code}: {e}")
        gone = untouched(inst)
    finally:
        importer._after_verify = None
    check(f"must fail: {label}, between verify and copy", got[0] and ("hash_mismatch" in got[1] or "symlink" in got[1]), got)
    check("   and nothing landed in training/ or models/", gone, os.listdir(root))

# L2: two imports of one job at once
root, inst = lab("threads")
b = synthetic.make_result(root / "b")
outs, errs = [], []


def go():
    try:
        outs.append(run(b.folder, inst, confirm=True, key=KEY, job_id=b.job_id))
    except Exception as e:      # noqa: BLE001
        errs.append(repr(e))


ts = [threading.Thread(target=go) for _ in range(4)]
[t.start() for t in ts]
[t.join() for t in ts]
mo = layout.models(inst)
check("four imports of one job at once: all succeed with one receipt, nothing is corrupted", not errs and len(outs) == 4 and all(o == outs[0] for o in outs)
      and (mo / f"{b.sha}.onnx").read_bytes() == b.onnx and sorted(p.name for p in mo.iterdir()) == sorted(outs[0]["models"])
      and sorted(p.name for p in layout.training(inst).iterdir()) == [b.job_id], (errs, [p.name for p in layout.training(inst).iterdir()]))

# M4: the job.json in a bundle is read as the lab reads a job
root, inst = lab("rawjob")
raw = {k: v for k, v in synthetic.BASE_JOB.items() if k not in ("kind", "inputs", "gates")}
raw["recipe"] = {k: v for k, v in raw["recipe"].items() if k != "args"}
b = synthetic.make_result(root / "b", job_file_doc=raw)
check("a hand-written job.json missing the defaulted keys has the canonical id: the import accepts it", run(b.folder, inst, job_id=b.job_id)["job_id"] == b.job_id)
case("a job.json that breaks the job rules (a short commit)", lambda r: synthetic.make_result(r / "b", job_file_doc={**synthetic.BASE_JOB, "recipe": {**synthetic.BASE_JOB["recipe"], "commit": "abc"}}),
     "bad_job", "commit")
case("a job.json that carries a secret", lambda r: synthetic.make_result(r / "b", job_file_doc={**synthetic.BASE_JOB, "recipe": {**synthetic.BASE_JOB["recipe"],
     "args": {"template": {}, "extra": ["--token", "x"]}}}), "bad_job")

# L5: a key of the right length that differs by one byte
root, inst = lab("onebyte")
b = synthetic.make_result(root / "b")
off = KEY[:-1] + ("X" if KEY[-1] != "X" else "Y")
check("must fail: a key of equal length differing by one byte", len(off) == len(KEY) and refused(lambda: run(b.folder, inst, confirm=True, key=off), "unauthorized")[0])
check("   and nothing was written", untouched(inst))

check.done()
