"""outpost-runner profile: the machine's stored profile versions (RFC-0044 section 4.4, step 6b).

    outpost-runner profile candidate --robot R --from N --model SHA256 [--option lateral|floor|pivot ...] [--installation FILE]
        makes a candidate version of R's profile in the installation's store, from stored version N: `variants.sim` names the learned local controller
        `learned@<8 of SHA256>` and its model with the options given (the variant lists every interface, as RFC 4.4 shows). A candidate changes only a model
        and its options. It is written as the next version beside a sidecar `N.candidate.json` that says which values changed and from what, each with
        provenance `chosen`; the store's `current` and `robots/<robot>/profile.json` are not touched. Run it with `--profile-version N`.
        The model must be imported (`outpost-runner model import`): its file and record are in the installation's models folder, the file's checksum its name.

Prints the version's number."""

import argparse
import hashlib
import sys
from datetime import datetime
from pathlib import Path

from runfile import installation, layout, modelrecord
from runfile.profile import FormatError, MODEL_OPTIONS, SHA256, checksum, merge_variant
from runfile.profilestore import Store, StoreError

LAYER = "local_controller"
PROG = "outpost-runner profile candidate"


def refuse(text: str) -> "SystemExit":
    return SystemExit(f"{PROG}: {text}")


def check_model(folder: Path, sha: str, robot: str) -> None:
    if not SHA256.match(sha):
        raise refuse(f"--model {sha!r} is not a sha256 (64 lowercase hex): a model is named by its checksum, never by a path")
    model, record = modelrecord.model_path(folder, sha), modelrecord.record_path(folder, sha)
    if not model.is_file() or not record.is_file():
        raise refuse(f"{sha[:12]}... is not in the models folder {folder} (its .onnx and .onnx.json): import it first, `outpost-runner model import {sha}.onnx`")
    if hashlib.sha256(model.read_bytes()).hexdigest() != sha:
        raise refuse(f"{model}: the file's checksum is not its name: refused")
    try:
        rec = modelrecord.read(record)
    except ValueError as exc:
        raise refuse(str(exc)) from None
    if rec is None:
        raise refuse(f"{record} is a bare sidecar, not a record: import the model")
    if rec["robot"] != robot or rec["layer"] != LAYER:
        raise refuse(f"the model is for {rec['robot']}'s {rec['layer']}, not {robot}'s {LAYER}")


def make(store: Store, robot: str, base_n: int, sha: str, options: list, now=datetime.now) -> int:
    """The candidate version made from `base_n`; its number. StoreError for a version that does not exist, or one that changes nothing."""
    base = store.read(robot, base_n)
    merged = merge_variant(base, "sim")
    plugins = dict(merged.get("plugins", {}))
    models = dict(merged.get("models", {}))
    was_plugin, was_model = plugins.get(LAYER), models.get(LAYER)
    plugins[LAYER] = f"learned@{sha[:8]}"
    models[LAYER] = {"sha256": sha, "options": {o: o in options for o in MODEL_OPTIONS}}
    made = {**base, "variants": {**(base.get("variants") or {}), "sim": {**((base.get("variants") or {}).get("sim") or {}), "plugins": plugins, "models": models}}}
    changes = [{"path": f"variants.sim.plugins.{LAYER}", "from": was_plugin, "to": plugins[LAYER], "provenance": "chosen"},
               {"path": f"variants.sim.models.{LAYER}", "from": was_model, "to": models[LAYER], "provenance": "chosen"}]
    return store.save_candidate(robot, made, {"candidate": 1, "robot": robot, "from": base_n, "from_checksum": checksum(base), "made": now().isoformat(timespec="seconds"),
                                              "changes": changes})


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="outpost-runner profile", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("candidate", help="a candidate version naming a model and its options, from a stored version")
    c.add_argument("--robot", required=True, help="the robot, by its registered name (the store's folder)")
    c.add_argument("--from", dest="base", help="the stored version to make it from")
    c.add_argument("--model", help="the model's sha256 (64 hex), imported into the models folder")
    c.add_argument("--option", action="append", default=[], help=f"an option of the learned controller turned on, one of {', '.join(MODEL_OPTIONS)} (repeatable); the others are off")
    c.add_argument("--installation", type=Path, help="the installation file (default $OUTPOST_INSTALLATION, else ~/.config/outpost/installation.json)")
    a = ap.parse_args(argv)
    if a.base is None or not str(a.base).isdigit() or int(a.base) < 1:
        raise refuse("--from N is required: the stored version it is made from (a number, 1 or more)")
    if a.model is None:
        raise refuse("--model SHA256 is required: a candidate names a model")
    bad = [o for o in a.option if o not in MODEL_OPTIONS]
    if bad:
        raise refuse(f"--option {bad[0]}: the options are {', '.join(MODEL_OPTIONS)}")
    try:
        inst = installation.load(a.installation)
        folder, profiles = layout.models(inst), layout.profiles(inst)
    except (installation.InstallationError, installation.NotNamed) as exc:
        raise refuse(str(exc)) from None
    check_model(folder, a.model, a.robot)
    try:
        n = make(Store(profiles), a.robot, int(a.base), a.model, a.option)
    except (StoreError, FormatError) as exc:
        raise refuse(str(exc)) from None
    print(n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
