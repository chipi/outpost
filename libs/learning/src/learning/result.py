"""A policy result (RFC-0057 section 5): what the lab requires of the files a trainer brings back before it imports any of them.

    <sha256>.onnx            the model, named by its own sha256
    <sha256>.onnx.json       its sidecar: task, obs_layout, policy_step_s, lateral_limit, robot, layer
    result.json              {"result": 1, "job_id", "state", "late", "trainer": {"name", "kind", "owner"?}, "recipe", "lock_sha256",
                              "kind"?: "policy", "reported_hardware"?, "checkpoint_sha256"?, "trainer_metrics"?}
    curves.json              the training curves as JSON (the lab reads no tfevents)
    job.json (optional)      the job as sent; when present its canonical sha256 is the job id
    <checkpoint>.pt          optional, listed by `checkpoint_sha256`; hashed and stored, never opened

`trainer_metrics` and `reported_hardware` are the trainer's words: kept and shown as such, never trusted. A detector result (`kind: "detector"`) is not built. Not
built either: refusing an ONNX's external data or custom operators by reading the model (nothing that does it without loading the model has been checked); only a
file beside it named like its data (`*.data`, `*_data`) is refused, by the bundle's own check (bundle.py). Standard library only."""

import json
from pathlib import Path

from . import states
from .errors import JobRefused, ResultRefused
from .ids import canonical_json, file_sha256, is_sha256
from .job import Job

SIDECAR_KEYS = ("task", "obs_layout", "policy_step_s", "lateral_limit", "robot", "layer")
RESULT_KEYS = ("result", "job_id", "state", "late", "trainer", "recipe", "lock_sha256")
RESULT_OPTIONAL = ("kind", "reported_hardware", "checkpoint_sha256", "trainer_metrics")
TRAINER_KEYS = ("name", "kind", "owner")


def _no_constant(name: str):
    raise ValueError(f"{name} is not a JSON number")


def _json(folder: Path, rel: str, what: str) -> dict:
    """The file as a JSON object; NaN and Infinity (which Python reads and JSON does not have) are refused, so they never land where a reader would serve them."""
    try:
        doc = json.loads((folder / rel).read_text(), parse_constant=_no_constant)
    except (ValueError, UnicodeDecodeError, RecursionError):
        raise ResultRefused("bad_json", f"{rel} ({what}) is not JSON") from None
    if not isinstance(doc, dict):
        raise ResultRefused("bad_json", f"{rel} ({what}) is not a JSON object")
    return doc


def check_result(folder, files: dict, *, job_id: str | None = None, robot: str | None = None, layer: str | None = None) -> dict:
    """Judge a verified policy result in `folder` (`files` is its manifest's files). The facts the import needs, or a ResultRefused.

    `job_id`, `robot` and `layer` are what the caller expects: the job asked for (its id), and the robot and layer it was for. Each given is held to the result; one
    not given is not checked (job.json, as frozen, names neither robot nor layer: see CONTRACT.md)."""
    folder = Path(folder)
    for rel in ("result.json", "curves.json"):
        if rel not in files:
            raise ResultRefused("missing_file", f"a result needs {rel}")
    result = _json(folder, "result.json", "the result")
    if result.get("kind", "policy") == "detector":
        raise ResultRefused("not_built", "a detector result (kind: detector) is not built: RFC-0056 and RFC-0054 have not fixed what it carries")
    if result.get("kind", "policy") != "policy":
        raise ResultRefused("bad_kind", f"result.json kind {result.get('kind')!r} is not policy")
    missing = [k for k in RESULT_KEYS if k not in result]
    if missing:
        raise ResultRefused("missing_key", f"result.json has no {', '.join(missing)}")
    unknown = sorted(set(result) - set(RESULT_KEYS) - set(RESULT_OPTIONAL))
    if unknown:
        raise ResultRefused("unknown_key", f"result.json has keys it does not know: {', '.join(unknown)}")
    if result["result"] != 1:
        raise ResultRefused("bad_version", f"result.json is version {result['result']!r}, this reader knows 1")
    if not is_sha256(result["job_id"]):
        raise ResultRefused("wrong_job", "result.json's job_id is not a sha256")
    if result["state"] not in states.RESULT_STATES:
        raise ResultRefused("bad_state", f"result.json's state {result['state']!r} is not one a result can carry ({', '.join(states.RESULT_STATES)})")
    if not isinstance(result["late"], bool):
        raise ResultRefused("bad_value", "result.json's late must be true or false")
    trainer = result["trainer"]
    if not (isinstance(trainer, dict) and isinstance(trainer.get("name"), str) and trainer["name"] and isinstance(trainer.get("kind"), str) and trainer["kind"]
            and set(trainer) <= set(TRAINER_KEYS)):
        raise ResultRefused("bad_value", f"result.json's trainer must be {{name, kind, owner?}}, not {trainer!r}")
    if not isinstance(result["recipe"], dict):
        raise ResultRefused("bad_value", "result.json's recipe must be the recipe as submitted, an object")
    if not is_sha256(result["lock_sha256"]):
        raise ResultRefused("bad_value", "result.json's lock_sha256 is not a sha256")
    json.loads(canonical_json(result).decode())     # a number JSON cannot say canonically is refused here, not at the import

    if job_id is not None and result["job_id"] != job_id:
        raise ResultRefused("wrong_job", f"the result is for job {result['job_id'][:12]}..., the job asked for is {job_id[:12]}...")
    if "job.json" in files:
        sent = _json(folder, "job.json", "the job as sent")
        try:
            sent_id = Job.from_doc(sent).id      # the one definition of a job's id: the job as the lab reads it, defaults filled in, its rules applied
        except JobRefused as e:
            raise ResultRefused("bad_job", f"job.json in the bundle is not a job the lab accepts: {e}") from None
        if sent_id != result["job_id"]:
            raise ResultRefused("wrong_job", f"job.json in the bundle has the id {sent_id[:12]}..., not the result's job_id {result['job_id'][:12]}...")

    models = sorted(r for r in files if r.endswith(".onnx") and "/" not in r)
    if len(models) != 1:
        raise ResultRefused("missing_file" if not models else "bad_model", f"a result carries exactly one <sha256>.onnx at its top level, not {len(models)}")
    onnx = models[0]
    digest = file_sha256(folder / onnx)
    if onnx != f"{digest}.onnx":
        raise ResultRefused("onnx_not_named_by_hash", f"{onnx} is not named by its checksum: the file's sha256 is {digest}, so it must be {digest}.onnx")
    if f"{onnx}.json" not in files:
        raise ResultRefused("missing_file", f"{onnx}.json (the model's sidecar) is not in the bundle")
    sidecar = _json(folder, f"{onnx}.json", "the sidecar")
    absent = [k for k in SIDECAR_KEYS if k not in sidecar]
    if absent:
        raise ResultRefused("missing_key", f"{onnx}.json has no {', '.join(absent)}")
    if "sha256" in sidecar and sidecar["sha256"] != digest:
        raise ResultRefused("wrong_model", f"{onnx}.json names sha256 {str(sidecar['sha256'])[:12]}..., the file is {digest[:12]}...: it vouches for another model")
    if robot is not None and sidecar["robot"] != robot:
        raise ResultRefused("wrong_robot", f"the model declares robot {sidecar['robot']!r}, the job was for {robot!r}")
    if layer is not None and sidecar["layer"] != layer:
        raise ResultRefused("wrong_layer", f"the model declares layer {sidecar['layer']!r}, the job was for {layer!r}")

    pts = {rel: files[rel] for rel in files if rel.endswith(".pt")}
    listed = result.get("checkpoint_sha256")
    if listed is not None and not is_sha256(listed):
        raise ResultRefused("bad_value", "result.json's checkpoint_sha256 is not a sha256")
    for rel, h in pts.items():
        if h != listed:
            raise ResultRefused("unlisted_checkpoint", f"{rel} is a checkpoint (a pickle) that result.json's checkpoint_sha256 does not name; it is never opened, and an unlisted one is not stored")
    if listed is not None and listed not in pts.values():
        raise ResultRefused("unlisted_checkpoint", "result.json's checkpoint_sha256 names a file that is not in the bundle")
    _json(folder, "curves.json", "the curves")
    return {"job_id": result["job_id"], "model_sha256": digest, "onnx": onnx, "sidecar": sidecar, "result": result, "robot": sidecar["robot"], "layer": sidecar["layer"],
            "late": result["late"], "state": result["state"]}
