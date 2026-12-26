"""outpost-runner model import (RFC-0044 section 4.3, decision 7): a model file named by its sha256 is copied into the installation's `models` folder with its
record `<sha256>.onnx.json`; a file whose checksum is not its name is refused; the record written for a model trained so far holds the numbers it was trained
with (the constants of the duck's learned.py, which robots/duck/tests/test_model_check.py holds equal to this record). No simulator, no onnxruntime: the
file's bytes are hashed, not run.
Run: cd libs/runner && uv run python tests/test_model_import.py"""

import atexit
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path

from outpost_runner import model
from runfile import modelrecord

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="model-import-"))
atexit.register(shutil.rmtree, tmp, True)
folder = tmp / "models"
inst = tmp / "installation.json"
(tmp / "import.key").write_text("single-file-import-key-0123456789\n")
os.chmod(tmp / "import.key", 0o600)
(tmp / "wrong.key").write_text("not-the-installations-key-0123456789\n")
os.chmod(tmp / "wrong.key", 0o600)
inst.write_text(json.dumps({"installation": 1, "models": str(folder), "import_key_file": str(tmp / "import.key")}))
keyless = tmp / "keyless-installation.json"
keyless.write_text(json.dumps({"installation": 1, "models": str(folder)}))
bare = tmp / "bare-installation.json"
bare.write_text(json.dumps({"installation": 1, "import_key_file": str(tmp / "import.key")}))
SIDE = {"robot": "duck", "layer": "local_controller", "task": "Mjlab-Nav-MicroDuck", "policy_step_s": 0.02, "lateral_limit": 0.12}


def made(name: str, body: bytes = b"a model", side=SIDE, named_as=None) -> Path:
    """A model file in a scratch folder named by its checksum (or `named_as`), with the sidecar `outpost-runner model declare` writes."""
    src = tmp / name
    src.mkdir(exist_ok=True)
    digest = hashlib.sha256(body).hexdigest()
    path = src / f"{named_as or digest}.onnx"
    path.write_bytes(body)
    if side is not None:
        Path(str(path) + ".json").write_text(json.dumps({**side, "sha256": digest}))
    return path


def refused(argv, *words):
    try:
        model.main(argv)
    except SystemExit as e:
        text = str(e.code)
        return bool(e.code) and all(w in text for w in words), text
    return False, "not refused"


src = made("good")
digest = src.stem
check("must fail: no import_key_file in the installation: refused, naming it, nothing written", *refused(["import", str(src), "--installation", str(keyless)], "import_key_file"))
check("... nothing was written (not even the folder)", not folder.exists(), list(folder.glob("*")) if folder.exists() else "")
check("must fail: a wrong key is refused, nothing written", *refused(["import", str(src), "--installation", str(inst), "--key-file", str(tmp / "wrong.key")], "import key"))
check("... nothing was written", not folder.exists())
check("import copies the model and writes its record, both under the checksum", model.main(["import", str(src), "--installation", str(inst)]) == 0
      and (folder / f"{digest}.onnx").read_bytes() == src.read_bytes() and (folder / f"{digest}.onnx.json").is_file(), sorted(p.name for p in folder.glob("*")))
receipt = json.loads((folder / f"{digest}.onnx.receipt.json").read_text())
check("a good key writes a receipt beside the record, naming the model", receipt["model_sha256"] == digest and receipt["kind"] == "single_file" and receipt["imported_at"], receipt)
check("the explicit --key-file with the right key is the same as the default", model.main(["import", str(src), "--installation", str(inst), "--key-file", str(tmp / "import.key")]) == 0)
rec = json.loads((folder / f"{digest}.onnx.json").read_text())
check("the record is valid by the reader's own check (RFC 4.3's fields, all of them)", modelrecord.check(rec, "the record") == rec and rec["sha256"] == digest, rec)
check("the record holds what the model was trained with: limits (0.35, 0.12, 0.75), slew (1, 1, 3), 0.25 s, 0.35, floor depth 0.556 m",
      rec["residual"] == {"limits": [0.35, 0.12, 0.75], "slew": [1.0, 1.0, 3.0], "max_age_s": 0.25, "lateral_ratio": 0.35}
      and rec["floor_validity_m"] == 0.556 and rec["policy_step_s"] == 0.02 and rec["lateral_limit"] == 0.12, rec)
check("... the pose of the 14 joints the controller subtracts, and an empty trained_on (it was not recorded)",
      len(rec["default_pose"]) == 14 and rec["default_pose"]["left_knee"] == -0.0049 and rec["default_pose"]["neck_pitch"] == 0.3491
      and rec["trained_on"] == {"profile_checksum": None, "values": {}}, rec["default_pose"])
ten = made("ten", b"a model of the 10 Hz task", {**SIDE, "task": "Mjlab-Nav-Deploy-MicroDuck", "policy_step_s": 0.1, "lateral_limit": 0.0})
model.main(["import", str(ten), "--installation", str(inst)])
rec10 = json.loads((folder / f"{ten.stem}.onnx.json").read_text())
check("a 10 Hz model's record has its own step and a lateral limit of 0 in the residual's limits as well (one number, said twice)",
      rec10["policy_step_s"] == 0.1 and rec10["lateral_limit"] == 0.0 and rec10["residual"]["limits"] == [0.35, 0.0, 0.75], rec10)
model.main(["import", str(src), "--installation", str(inst)])
check("importing the same model again leaves one pair", sorted(p.name for p in folder.glob("*.onnx")) == sorted([f"{digest}.onnx", f"{ten.stem}.onnx"]))

other = json.loads((folder / f"{digest}.onnx.json").read_text())
other["lateral_limit"] = 0.1
(folder / f"{digest}.onnx.json").write_text(json.dumps(other))
check("must fail: a different record for the same sha is never replaced", *refused(["import", str(src), "--installation", str(inst)], "differs", "never replaced"))
check("... and it is still the one that was there", json.loads((folder / f"{digest}.onnx.json").read_text())["lateral_limit"] == 0.1)
(folder / f"{digest}.onnx.json").write_text(json.dumps(rec))
check("must fail: a file whose checksum is not its name is refused, naming both", *refused(
    ["import", str(made("renamed", b"another model", named_as="model")), "--installation", str(inst)], "model.onnx", hashlib.sha256(b"another model").hexdigest()[:12]))
lie = made("lie", b"a third model")
Path(str(lie) + ".json").write_text(json.dumps({**SIDE, "sha256": digest}))
check("must fail: a sidecar that names another sha256 is refused: it vouches for another model", *refused(["import", str(lie), "--installation", str(inst)], "sidecar", "sha256"))
check("must fail: a model with no sidecar is refused, saying how to write one", *refused(
    ["import", str(made("naked", b"a fourth", side=None)), "--installation", str(inst)], "outpost-runner model declare"))
no_rate = {k: v for k, v in SIDE.items() if k != "policy_step_s"}
check("must fail: a sidecar with no policy_step_s is refused, naming it", *refused(["import", str(made("norate", b"a fifth", no_rate)), "--installation", str(inst)], "policy_step_s"))
check("must fail: an installation with no `models` is refused, naming the key", *refused(["import", str(src), "--installation", str(bare)], "models"))
check("nothing was written for any refused import", sorted(p.name for p in folder.glob("*.onnx")) == sorted([f"{digest}.onnx", f"{ten.stem}.onnx"]), sorted(p.name for p in folder.glob("*")))
check("the runner's command table has it: `outpost-runner model import`", "import" in (model.__doc__ or ""))

# a torn copy: the model is copied under a hidden partial name in its own folder, synced, then renamed, so the final name is never a half file
big = made("tornsrc", b"x" * (3 << 20) + b"a model that is copied in pieces")
bdigest = big.stem
tfolder = tmp / "torn-models"
tinst = tmp / "torn-installation.json"
tinst.write_text(json.dumps({"installation": 1, "models": str(tfolder), "import_key_file": str(tmp / "import.key")}))
snaps, real_fsync = [], os.fsync


def spy_fsync(fd):
    if tfolder.exists():            # the dry run in a scratch folder syncs too
        snaps.append(sorted(p.name for p in tfolder.iterdir()))
    return real_fsync(fd)


os.fsync = spy_fsync
try:
    model.main(["import", str(big), "--installation", str(tinst)])
finally:
    os.fsync = real_fsync
check("the model is synced to disk before it has its final name; while it is, only a hidden partial is in the folder",
      snaps and f"{bdigest}.onnx" not in snaps[0] and any(n.startswith(".") and n.endswith(".partial") for n in snaps[0]), snaps[:2])
check("... and the finished import has the whole model and no partial left", (tfolder / f"{bdigest}.onnx").read_bytes() == big.read_bytes()
      and not [p for p in tfolder.iterdir() if p.name.startswith(".")], sorted(p.name for p in tfolder.iterdir()))


def failing_fsync(fd):
    raise OSError(5, "Input/output error")


os.fsync = failing_fsync
other = made("tornfail", b"y" * (1 << 20) + b"another")
try:
    try:
        model.import_model(other, tfolder)
        got = "not failed"
    except OSError as exc:
        got = exc.errno
finally:
    os.fsync = real_fsync
check("a copy that cannot be synced fails, leaves no file under the model's name and no partial", got == 5 and not (tfolder / f"{other.stem}.onnx").exists()
      and not [p for p in tfolder.iterdir() if p.name.startswith(".")], (got, sorted(p.name for p in tfolder.iterdir())))

print("\nMODEL IMPORT " + ("FAIL" if failures else "PASS"))
raise SystemExit(1 if failures else 0)
