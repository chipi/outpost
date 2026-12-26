"""outpost-runner model: a learned model's declaration and its name in a profile (ADR-0028 decisions 2 and 3).

    outpost-runner model declare MODEL.onnx --robot R [--layer local_controller]
        writes (or updates) the sidecar MODEL.onnx.json with the robot, the layer and the file's sha256; the rate keys a sidecar
        already holds stay. A model the trainer exported with its robot and layer in its metadata needs none.
    outpost-runner model name MODEL.onnx
        prints the profile's two entries that make a run load this file and no other: plugins.local_controller and models.
    outpost-runner model import <SHA256>.onnx [--key-file F] [--installation FILE]
        key-gated like the bundle form (RFC-0057 section 5: one guarded way into models/): the installation's import_key_file must be named and its key presented
        (--key-file names the file holding it; by default that same file); with none the command exits non-zero. Copies the model, named by its checksum, into the installation's `models` folder with its record <SHA256>.onnx.json (RFC-0044 section 4.3). The record's
        task, policy_step_s and lateral_limit come from the sidecar `outpost-runner model declare` wrote (add the two rates to it); the numbers the models trained
        so far were trained with are filled in, `trained_on` is empty. A file whose checksum is not its name is refused. The runner hands the folder to the
        navigator as `--models DIR`; the profile names the model by its sha256. A record that exists and differs is never replaced. It writes
        <SHA256>.onnx.receipt.json beside the record (what was imported, when, with which key file's authority) and prints the record's path.
    outpost-runner model import --bundle DIR [--check-only] [--job ID] [--robot R] [--layer L] [--confirm] [--key-file F] [--installation FILE]
        a trainer's result bundle (RFC-0057 section 5; DIR holds manifest.json, <sha256>.onnx, its sidecar, result.json, curves.json). Without --confirm it is a check:
        everything is verified and nothing is written. With it, the installation's import_key_file gates the write (--key-file names the file holding the key presented:
        by default that same file; there is no import without the key file named in the installation). training/<job id>/ is written first, then models/ (the model, its
        record, <sha256>.onnx.train.json). It prints the receipt as JSON; the same bundle again prints the same receipt."""

import argparse
import hashlib
import json
import os
import secrets
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from runfile import installation, layout, modelrecord

LAYER = "local_controller"      # the learned layer a model is declared for (the robots' learned plugin checks the same string)


def declare(model: Path, robot: str, layer: str) -> dict:
    sidecar = Path(str(model) + ".json")
    side = json.loads(sidecar.read_text()) if sidecar.is_file() else {}
    if not isinstance(side, dict):
        raise SystemExit(f"outpost-runner model: {sidecar} is not a JSON object")
    side.update(robot=robot, layer=layer, sha256=hashlib.sha256(model.read_bytes()).hexdigest())
    sidecar.write_text(json.dumps(side, indent=2) + "\n")
    return side


def _put(dst: Path, data) -> None:
    """Write `dst` whole or not at all: to a hidden `.<name>.<id>.partial` in the same folder (a name nothing that lists models/ for `<sha>.onnx` matches), synced, then
    renamed, so a full disk or a crash never leaves a half file under the model's name. `data` is a path to copy or the bytes to write."""
    part = dst.with_name(f".{dst.name}.{os.getpid()}.{secrets.token_hex(4)}.partial")
    fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)      # the umask decides the mode, as the copy it replaces did
    try:
        with os.fdopen(fd, "wb") as out:
            if isinstance(data, bytes):
                out.write(data)
            else:
                with open(data, "rb") as src:
                    shutil.copyfileobj(src, out, 1 << 20)
            out.flush()
            os.fsync(out.fileno())
        os.replace(part, dst)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    dfd = os.open(dst.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def import_model(model: Path, folder: Path) -> Path:
    """Copy `model` (named `<sha256>.onnx`, its sidecar beside it) into `folder` with its record; the path of the record. Nothing is written when anything is refused."""
    digest = hashlib.sha256(model.read_bytes()).hexdigest()
    if model.name != f"{digest}.onnx":
        raise SystemExit(f"outpost-runner model import: {model.name} is not named by its checksum: the file's sha256 is {digest}, so it must be {digest}.onnx "
                         f"(the profile and the models folder name a model by its checksum, never by a path)")
    sidecar = Path(str(model) + ".json")
    if not sidecar.is_file():
        raise SystemExit(f"outpost-runner model import: no sidecar {sidecar}: write it with `outpost-runner model declare {model} --robot ROBOT` "
                         f"and add policy_step_s and lateral_limit to it (the rate the model was trained at)")
    try:
        side = json.loads(sidecar.read_text())
    except ValueError as exc:
        raise SystemExit(f"outpost-runner model import: sidecar {sidecar}: not JSON ({exc})") from None
    if not isinstance(side, dict):
        raise SystemExit(f"outpost-runner model import: sidecar {sidecar} is not a JSON object")
    if side.get("sha256") != digest:
        raise SystemExit(f"outpost-runner model import: sidecar {sidecar} names sha256 {str(side.get('sha256'))[:12]}..., the file is {digest[:12]}...: "
                         f"it vouches for another model")
    missing = [k for k in ("robot", "layer", "policy_step_s", "lateral_limit") if k not in side]
    if missing:
        raise SystemExit(f"outpost-runner model import: sidecar {sidecar} has no {', '.join(missing)} "
                         f"(`outpost-runner model declare` writes robot and layer; policy_step_s and lateral_limit are the rate the model was trained at)")
    record = modelrecord.for_model(digest, side["robot"], side["layer"], side.get("task"), side["policy_step_s"], side["lateral_limit"])
    try:
        modelrecord.check(record, str(sidecar))
    except ValueError as exc:
        raise SystemExit(f"outpost-runner model import: {exc}") from None
    folder.mkdir(parents=True, exist_ok=True)
    _put(modelrecord.model_path(folder, digest), model)
    out = modelrecord.record_path(folder, digest)
    _put(out, (json.dumps(record, indent=2) + "\n").encode())
    return out


def _learning(what: str):
    # learning is the runner's own dependency but not of every environment that imports this module (the duck's imports model for its checks):
    # it is loaded where a key is checked or a bundle imported, so `declare`, `name` and `import_model` need nothing more
    try:
        from learning import importer
        from learning.errors import Refused
    except ImportError as exc:
        raise SystemExit(f"outpost-runner model import{what}: this environment has no `learning` library ({exc}); run it from libs/runner's environment") from None
    return importer, Refused


def import_single(model: Path, inst, key_file: Path | None) -> Path:
    """The key-gated single-file import: the key is checked first, the model's own checks and the record's `record_exists` rule before any write; the record's path."""
    importer, Refused = _learning("")
    if inst.import_key_file is None:
        raise SystemExit(f"outpost-runner model import: {inst.source} names no import_key_file: a model is imported only with a key, and there is no mode without one "
                         f"(write the path of a mode-0600 key file you own as \"import_key_file\")")
    try:
        importer.authorize(inst, importer.read_key(key_file or inst.import_key_file))
    except Refused as exc:
        raise SystemExit(f"outpost-runner model import: {exc}") from None
    try:
        folder = layout.models(inst)
    except installation.NotNamed:
        raise SystemExit(f"outpost-runner model import: {inst.source} names no models folder: add \"models\": \"<a folder>\" to it, or name `data`, whose models/ folder is the default") from None
    with tempfile.TemporaryDirectory(prefix="import-") as scratch:
        would = import_model(model, Path(scratch)).read_bytes()      # every check of the model, in a scratch folder
    digest = model.name[:-len(".onnx")]
    existing = modelrecord.record_path(folder, digest)
    if existing.exists() and existing.read_bytes() != would:
        raise SystemExit(f"outpost-runner model import: {existing} exists and differs from the record this model would write: a model's record is never replaced by an import; nothing was written")
    out = import_model(model, folder)
    receipt = modelrecord.record_path(folder, digest).with_name(f"{digest}.onnx.receipt.json")
    if not receipt.exists():
        receipt.write_text(json.dumps({"receipt": 1, "kind": "single_file", "model_sha256": digest, "imported_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                       "caller": "cli"}, indent=2) + "\n")
    return out


def import_bundle(a, ap) -> int:
    importer, Refused = _learning(" --bundle")
    try:
        inst = installation.load(a.installation)
    except installation.InstallationError as exc:
        raise SystemExit(f"outpost-runner model import: {exc}") from None
    key = None
    if a.confirm:
        if inst.import_key_file is None:
            raise SystemExit(f"outpost-runner model import: {inst.source} names no import_key_file: a result is imported only with a key, and there is no mode without one "
                             f"(write the path of a mode-0600 key file you own as \"import_key_file\"; --check-only needs none)")
        try:
            key = importer.read_key(a.key_file or inst.import_key_file)
        except Refused as exc:
            raise SystemExit(f"outpost-runner model import: {exc}") from None
    try:
        receipt = importer.import_result(a.bundle, inst, confirm=a.confirm, key=key, caller="cli", job_id=a.job, robot=a.robot, layer=a.layer, write_model=import_model)
    except Refused as exc:
        raise SystemExit(f"outpost-runner model import: {exc}") from None
    print(json.dumps(receipt, indent=2))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="outpost-runner model", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("declare", help="write the model's sidecar: robot, layer, sha256")
    d.add_argument("model", type=Path)
    d.add_argument("--robot", required=True, help="the registered robot the model is for")
    d.add_argument("--layer", default=LAYER)
    n = sub.add_parser("name", help="print the profile entries that name this model")
    n.add_argument("model", type=Path)
    i = sub.add_parser("import", help="copy a model, named by its checksum, into the installation's models folder with its record; or, with --bundle, import a trainer's result")
    i.add_argument("model", type=Path, nargs="?")
    i.add_argument("--installation", type=Path, help="the installation file (default $OUTPOST_INSTALLATION, else ~/.config/outpost/installation.json)")
    i.add_argument("--bundle", type=Path, help="a result bundle's folder (RFC-0057): the result's import, a check unless --confirm")
    mode = i.add_mutually_exclusive_group()
    mode.add_argument("--check-only", action="store_true", help="verify the bundle and print the receipt it would have; write nothing (the default without --confirm)")
    mode.add_argument("--confirm", action="store_true", help="write: needs the installation's import_key_file")
    i.add_argument("--job", help="the job id asked for: the result must be for it")
    i.add_argument("--robot", help="the robot the job was for: the model must declare it")
    i.add_argument("--layer", help="the layer the job was for: the model must declare it")
    i.add_argument("--key-file", type=Path, help="the file holding the key presented (default: the installation's import_key_file); the import needs the key")
    a = ap.parse_args(argv)
    if a.cmd == "import":
        if a.bundle is not None:
            if a.model is not None:
                ap.error("--bundle takes a result folder, not a model file as well")
            return import_bundle(a, ap)
        if a.model is None:
            ap.error("import takes a model file (<SHA256>.onnx) or --bundle DIR")
        for flag in ("check_only", "confirm", "job", "robot", "layer"):
            if getattr(a, flag):
                ap.error(f"--{flag.replace('_', '-')} belongs to --bundle")
    if not a.model.is_file():
        ap.error(f"{a.model}: no such file")
    if a.cmd == "import":
        try:
            inst = installation.load(a.installation)
        except installation.InstallationError as exc:
            raise SystemExit(f"outpost-runner model import: {exc}") from None
        print(import_single(a.model, inst, a.key_file))
        return 0
    if a.cmd == "declare":
        print(json.dumps(declare(a.model, a.robot, a.layer), indent=2))
    else:
        digest = hashlib.sha256(a.model.read_bytes()).hexdigest()
        print(json.dumps({"plugins": {"local_controller": f"learned@{digest[:8]}"}, "models": {"local_controller": {"sha256": digest}}},
                         indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
