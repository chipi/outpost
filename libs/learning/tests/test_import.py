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

check.done()
