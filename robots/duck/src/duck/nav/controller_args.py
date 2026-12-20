"""The navigator's own command-line option for the local controller: `--models DIR` (RFC-0044 section 4.3), the installation's folder of
learned models, which the runner hands on because the navigator never reads the installation: a profile that names a model finds it there by
its sha256, with its record. The controller itself, and a learned one's options, are the profile's (`plugins.local_controller`,
`models.local_controller`): no command line chooses them (RFC-0044 step 6b; a stored version made by `outpost-runner profile candidate` names
a candidate model). The runner has its own copy of this (outpost_runner.remote); the navigator never imports the runner."""

from pathlib import Path


def add_args(ap) -> None:
    ap.add_argument("--models", type=Path, metavar="DIR", default=None,
                    help="the folder of learned models (the installation's `models`, handed on by the runner): a profile that names a model finds <sha256>.onnx and its record there")


def setting(args, ap) -> dict | None:
    """{"models": DIR} when a models folder is given, else None: the profile's own controller either way."""
    return {"models": str(args.models)} if args.models is not None else None
