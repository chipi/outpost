"""outpost-runner model: a learned model's declaration and its name in a profile (ADR-0028 decisions 2 and 3).

    outpost-runner model declare MODEL.onnx --robot R [--layer local_controller]
        writes (or updates) the sidecar MODEL.onnx.json with the robot, the layer and the file's sha256; the rate keys a sidecar
        already holds stay. A model the trainer exported with its robot and layer in its metadata needs none.
    outpost-runner model name MODEL.onnx
        prints the profile's two entries that make a run load this file and no other: plugins.local_controller and models.
    outpost-runner model import <SHA256>.onnx [--installation FILE]
        copies the model, named by its checksum, into the installation's `models` folder with its record <SHA256>.onnx.json (RFC-0044 section 4.3). The record's
        task, policy_step_s and lateral_limit come from the sidecar `outpost-runner model declare` wrote (add the two rates to it); the numbers the models trained
        so far were trained with are filled in, `trained_on` is empty. A file whose checksum is not its name is refused. The runner hands the folder to the
        navigator as `--models DIR`; the profile names the model by its sha256."""

import argparse
import hashlib
import json
import shutil
import sys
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
    shutil.copyfile(model, modelrecord.model_path(folder, digest))
    out = modelrecord.record_path(folder, digest)
    out.write_text(json.dumps(record, indent=2) + "\n")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="outpost-runner model", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("declare", help="write the model's sidecar: robot, layer, sha256")
    d.add_argument("model", type=Path)
    d.add_argument("--robot", required=True, help="the registered robot the model is for")
    d.add_argument("--layer", default=LAYER)
    n = sub.add_parser("name", help="print the profile entries that name this model")
    n.add_argument("model", type=Path)
    i = sub.add_parser("import", help="copy a model, named by its checksum, into the installation's models folder with its record")
    i.add_argument("model", type=Path)
    i.add_argument("--installation", type=Path, help="the installation file (default $OUTPOST_INSTALLATION, else ~/.config/outpost/installation.json)")
    a = ap.parse_args(argv)
    if not a.model.is_file():
        ap.error(f"{a.model}: no such file")
    if a.cmd == "import":
        try:
            inst = installation.load(a.installation)
        except installation.InstallationError as exc:
            raise SystemExit(f"outpost-runner model import: {exc}") from None
        try:
            folder = layout.models(inst)
        except installation.NotNamed:
            raise SystemExit(f"outpost-runner model import: {inst.source} names no models folder: add \"models\": \"<a folder>\" to it, or name `data`, whose models/ folder is the default") from None
        print(import_model(a.model, folder))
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
