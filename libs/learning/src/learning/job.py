"""A job (RFC-0057 section 2): the one request a trainer is sent, whatever its kind. `job.json` is canonical JSON and its sha256 is the job's id, so the same
content on two trainers is two jobs (the trainer's name is in it) and a retry is a new one (so is `attempt`).

    {"job": 1, "kind": "policy", "trainer": "<entry>",
     "recipe": {"repo", "commit": "<40 hex>", "entry", "smoke_entry"?, "environment": {"image_digest": "sha256:<hex>"} | {"lock_sha256": "<hex>"},
                "args": {"template": {field: flag}, "extra": [argument]}},
     "checkpoint_interval": int, "seed": int, "max_runtime": "210m", "smoke_runtime"?: "6m", "out_dir": "logs/out", "attempt": 1, "resume_from"?: "<sha256>",
     "requirements": {"accelerator": "cuda"|"none", "memory_gb", "ends_before"?: "2026-12-27T23:20:00Z", "usd_cap"?, "gpu_hours_cap"?},
     "inputs": {"<name>": "<sha256>"}, "profile"?: {"sha256", "values"}, "gates": ["smoke"]}

A key the shape marks optional may be left out; `kind` (policy), `inputs` ({}), `gates` ([]) and `recipe.args` ({"template": {}, "extra": []}) are filled in, so the
id is of the job as `to_doc()` writes it. Durations are one number and one unit (`^[1-9][0-9]*[smhd]$`: GNU `timeout` refuses 3h30m); a commit is 40 lower-case hex
digits, never a branch. A string that looks like a credential anywhere in it is refused, and so is an argument that is a credential flag (`--password`, `--token`, `--api-key`, `--secret`, namespaced or not) or a bare token of 32 or more characters: a heuristic, not a proof. A key is a file named by its path. A detector job is `not_built`.

`validate` holds a job to a trainer's entry; `window_ok` (window.py) to the entry's hours; `write_bundle` writes the job bundle (kind `job`): `job.json` and the
input files that travel with it. Standard library only."""

import copy
import os
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from runfile.installation import DURATION, SECRET_RX

from . import bundle
from .errors import JobRefused
from .ids import canonical_json, doc_sha256, file_sha256, is_sha256

VERSION = 1
KINDS = ("policy",)
GATES = ("smoke",)
ACCELERATORS = ("none", "cuda")
TOP_REQUIRED = ("job", "trainer", "recipe", "checkpoint_interval", "seed", "max_runtime", "out_dir", "attempt", "requirements")
TOP_OPTIONAL = ("kind", "smoke_runtime", "resume_from", "inputs", "profile", "gates")
RECIPE_REQUIRED = ("repo", "commit", "entry", "environment")
RECIPE_OPTIONAL = ("smoke_entry", "args")
REQUIREMENTS_REQUIRED = ("accelerator", "memory_gb")
REQUIREMENTS_OPTIONAL = ("ends_before", "usd_cap", "gpu_hours_cap")
_COMMIT = re.compile(r"^[0-9a-f]{40}$")
_IMAGE = re.compile(r"^sha256:[0-9a-f]{64}$")
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_TIME = "%Y-%m-%dT%H:%M:%SZ"


def duration_s(text: str) -> int:
    n, unit = int(text[:-1]), text[-1]
    return n * {"s": 1, "m": 60, "h": 3600, "d": 86400}[unit]


def _num(v, positive: bool) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf") and (v > 0 if positive else v >= 0)


def _int(v, minimum: int) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= minimum


def _need(doc: dict, keys, where: str):
    gone = [k for k in keys if k not in doc]
    if gone:
        raise JobRefused("missing_key", f"{where} has no {', '.join(gone)}")


def _only(doc: dict, keys, where: str):
    extra = sorted(set(doc) - set(keys))
    if extra:
        raise JobRefused("unknown_key", f"{where} has keys it does not know: {', '.join(extra)}")


def _duration(v, where: str):
    if not (isinstance(v, str) and DURATION.match(v)):
        raise JobRefused("bad_duration", f"{where} must be one number and one unit (s, m, h or d), like 210m: GNU `timeout` refuses 3h30m; not {v!r}")


def parse_time(text: str) -> datetime:
    """A UTC instant, `2026-12-27T23:20:00Z`."""
    try:
        return datetime.strptime(text, _TIME).replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        raise JobRefused("bad_value", f"{text!r} is not a UTC time like 2026-12-27T23:20:00Z") from None


# a heuristic, not a proof: flags that name a credential (`--password`, `--wandb.api_key=x`, `-secret`), and a long bare token in the arguments
_CRED_FLAG = re.compile(r"^-{1,2}(?:[\w.-]*[.-])?(?:password|passwd|token|api[-_]?key|secret)(?:=.*)?$", re.IGNORECASE)
_BARE_TOKEN = re.compile(r"^[A-Za-z0-9+/_-]{32,}={0,2}$")


def _scan_args(args: dict):
    items = list(args.get("extra", [])) + list(args.get("template", {}).values())
    for a in items:
        if _CRED_FLAG.match(a):
            raise JobRefused("secret_in_job", f"the argument {a.split('=')[0]!r} names a credential: a key is a file named by its path, never an argument (a heuristic check)")
        for part in (a, a.split("=", 1)[-1]):
            if re.fullmatch(r"[0-9a-fA-F]{32,}", part) or (_BARE_TOKEN.match(part) and re.search(r"[0-9]", part) and re.search(r"[A-Za-z]", part)):
                raise JobRefused("secret_in_job", "an argument looks like a bare token (32 or more base64 or hex characters): a credential is a key file named by its path (a heuristic check)")


def _scan_secrets(v, where="job"):
    if isinstance(v, str):
        if SECRET_RX.search(v):
            raise JobRefused("secret_in_job", f"{where} looks like a secret: a credential is a key file named by its path, never in a job, its arguments or a bundle")
    elif isinstance(v, dict):
        for k, x in v.items():
            _scan_secrets(k, f"{where} key")
            _scan_secrets(x, f"{where}.{k}")
    elif isinstance(v, list):
        for i, x in enumerate(v):
            _scan_secrets(x, f"{where}[{i}]")


@dataclass(frozen=True)
class Job:
    trainer: str
    recipe: dict
    checkpoint_interval: int
    seed: int
    max_runtime: str
    out_dir: str
    attempt: int
    requirements: dict
    kind: str = "policy"
    smoke_runtime: str | None = None
    resume_from: str | None = None
    inputs: dict = field(default_factory=dict)
    profile: dict | None = None
    gates: tuple = ()

    @classmethod
    def from_doc(cls, doc) -> "Job":
        if not isinstance(doc, dict):
            raise JobRefused("bad_value", "a job is a JSON object")
        if doc.get("kind", "policy") == "detector":
            raise JobRefused("not_built", "a detector job is not built: RFC-0056 and RFC-0054 have not fixed what it carries")
        _need(doc, ("job",), "job.json")
        if doc["job"] != VERSION or isinstance(doc["job"], bool):
            raise JobRefused("bad_version", f"job.json's job is {doc['job']!r}, this reader knows {VERSION}")
        _only(doc, TOP_REQUIRED + TOP_OPTIONAL, "job.json")
        _need(doc, TOP_REQUIRED, "job.json")
        _scan_secrets(doc)
        if isinstance(doc.get("recipe"), dict) and isinstance(doc["recipe"].get("args"), dict):
            _scan_args(doc["recipe"]["args"])
        if doc.get("kind", "policy") not in KINDS:
            raise JobRefused("bad_value", f"kind {doc.get('kind')!r} is not one of {', '.join(KINDS)}")
        if not (isinstance(doc["trainer"], str) and doc["trainer"]):
            raise JobRefused("bad_value", "trainer must name an entry of the installation's `trainers`")
        recipe = cls._recipe(doc["recipe"])
        for k, minimum in (("checkpoint_interval", 1), ("attempt", 1)):
            if not _int(doc[k], minimum):
                raise JobRefused("bad_value", f"{k} must be a whole number of {minimum} or more, not {doc[k]!r}")
        if not (isinstance(doc["seed"], int) and not isinstance(doc["seed"], bool)):
            raise JobRefused("bad_value", f"seed must be a whole number, not {doc['seed']!r}")
        _duration(doc["max_runtime"], "max_runtime")
        if "smoke_runtime" in doc:
            _duration(doc["smoke_runtime"], "smoke_runtime")
        out = doc["out_dir"]
        if not (isinstance(out, str) and out and "\x00" not in out and "\\" not in out and not out.startswith("/")
                and ".." not in PurePosixPath(out).parts):
            raise JobRefused("bad_value", f"out_dir must be a relative folder with no `..`, not {out!r}: it is the only folder `fetch` reads")
        if "resume_from" in doc and not is_sha256(doc["resume_from"]):
            raise JobRefused("bad_value", "resume_from must be a checkpoint's sha256")
        req = cls._requirements(doc["requirements"])
        inputs = doc.get("inputs", {})
        if not (isinstance(inputs, dict) and all(isinstance(n, str) and _NAME.match(n) and is_sha256(h) for n, h in inputs.items())):
            raise JobRefused("bad_value", "inputs must be {name: sha256}, each name a plain file name")
        profile = doc.get("profile")
        if profile is not None and not (isinstance(profile, dict) and set(profile) == {"sha256", "values"} and is_sha256(profile["sha256"]) and isinstance(profile["values"], dict)):
            raise JobRefused("bad_value", "profile must be {sha256, values}: the profile's hash and the values the recipe reads")
        gates = doc.get("gates", [])
        if not (isinstance(gates, list) and all(g in GATES for g in gates) and len(set(gates)) == len(gates)):
            raise JobRefused("bad_value", f"gates must be a list of {', '.join(GATES)}, not {gates!r}")
        if "smoke" in gates:
            _need(doc, ("smoke_runtime",), "a job with a smoke gate")
            _need(recipe, ("smoke_entry",), "the recipe of a job with a smoke gate")
        return cls(doc["trainer"], recipe, doc["checkpoint_interval"], doc["seed"], doc["max_runtime"], out, doc["attempt"], req, doc.get("kind", "policy"),
                   doc.get("smoke_runtime"), doc.get("resume_from"), dict(inputs), copy.deepcopy(profile), tuple(gates))

    @staticmethod
    def _recipe(r) -> dict:
        if not isinstance(r, dict):
            raise JobRefused("bad_value", "recipe must be an object")
        _only(r, RECIPE_REQUIRED + RECIPE_OPTIONAL, "the recipe")
        _need(r, RECIPE_REQUIRED, "the recipe")
        if not (isinstance(r["commit"], str) and _COMMIT.match(r["commit"])):
            raise JobRefused("bad_commit", f"the recipe's commit must be the full 40-digit lower-case sha, never a short one or a branch; not {r['commit']!r}")
        for k in ("repo", "entry", "smoke_entry"):
            if k in r and not (isinstance(r[k], str) and r[k]):
                raise JobRefused("bad_value", f"the recipe's {k} must be text")
        env = r["environment"]
        if not (isinstance(env, dict) and len(env) == 1 and set(env) <= {"image_digest", "lock_sha256"}):
            raise JobRefused("bad_value", "the recipe's environment is one of {image_digest} or {lock_sha256}: an upper-case sha, a tag or both are refused")
        if "image_digest" in env and not (isinstance(env["image_digest"], str) and _IMAGE.match(env["image_digest"])):
            raise JobRefused("bad_value", f"environment.image_digest must be sha256:<64 hex digits>, a digest and not a tag; not {env['image_digest']!r}")
        if "lock_sha256" in env and not is_sha256(env["lock_sha256"]):
            raise JobRefused("bad_value", "environment.lock_sha256 must be a sha256")
        args = r.get("args", {"template": {}, "extra": []})
        if not (isinstance(args, dict) and set(args) <= {"template", "extra"} and isinstance(args.get("template", {}), dict) and isinstance(args.get("extra", []), list)
                and all(isinstance(k, str) and isinstance(v, str) for k, v in args.get("template", {}).items()) and all(isinstance(a, str) for a in args.get("extra", []))):
            raise JobRefused("bad_value", "recipe.args must be {template: {field: flag}, extra: [argument]}")
        out = copy.deepcopy(r)
        out["args"] = {"template": dict(args.get("template", {})), "extra": list(args.get("extra", []))}
        return out

    @staticmethod
    def _requirements(q) -> dict:
        if not isinstance(q, dict):
            raise JobRefused("bad_value", "requirements must be an object")
        _only(q, REQUIREMENTS_REQUIRED + REQUIREMENTS_OPTIONAL, "requirements")
        _need(q, REQUIREMENTS_REQUIRED, "requirements")
        if q["accelerator"] not in ACCELERATORS:
            raise JobRefused("bad_value", f"requirements.accelerator must be one of {', '.join(ACCELERATORS)}, not {q['accelerator']!r}")
        if not _num(q["memory_gb"], True):
            raise JobRefused("bad_value", f"requirements.memory_gb must be a positive number, not {q['memory_gb']!r}")
        if "usd_cap" in q and not _num(q["usd_cap"], False):
            raise JobRefused("bad_value", "requirements.usd_cap must be a number of 0 or more")
        if "gpu_hours_cap" in q and not _num(q["gpu_hours_cap"], True):
            raise JobRefused("bad_value", "requirements.gpu_hours_cap must be a positive number")
        if "ends_before" in q:
            parse_time(q["ends_before"])
        return dict(q)

    def to_doc(self) -> dict:
        doc = {"job": VERSION, "kind": self.kind, "trainer": self.trainer, "recipe": copy.deepcopy(self.recipe), "checkpoint_interval": self.checkpoint_interval,
               "seed": self.seed, "max_runtime": self.max_runtime, "out_dir": self.out_dir, "attempt": self.attempt, "requirements": dict(self.requirements),
               "inputs": dict(self.inputs), "gates": list(self.gates)}
        for k in ("smoke_runtime", "resume_from"):
            if getattr(self, k) is not None:
                doc[k] = getattr(self, k)
        if self.profile is not None:
            doc["profile"] = copy.deepcopy(self.profile)
        return doc

    @property
    def id(self) -> str:
        return doc_sha256(self.to_doc())


def job_id(job) -> str:
    """The id of a Job or of a job.json document (normalised as `Job.to_doc` writes it)."""
    return (job if isinstance(job, Job) else Job.from_doc(job)).id


@dataclass
class Report:
    refusals: list = field(default_factory=list)       # JobRefused, each with its code and message
    unchecked: list = field(default_factory=list)      # what the lab could not check offline: said, not refused

    @property
    def ok(self) -> bool:
        return not self.refusals


def validate(job: Job, trainers) -> Report:
    """`job` held to the entry of `trainers` (the installation's) it names: memory, accelerator, the cap a manual entry cannot hold, the entry's longest run."""
    rep = Report()
    entry = next((t for t in trainers if t.name == job.trainer), None)
    if entry is None:
        rep.refusals.append(JobRefused("unknown_trainer", f"the installation has no trainer named {job.trainer!r} (known: {', '.join(t.name for t in trainers) or 'none'})"))
        return rep
    q = job.requirements
    if q["memory_gb"] > entry.memory_gb:
        rep.refusals.append(JobRefused("memory_over", f"the job needs {q['memory_gb']} GB and {entry.name} has {entry.memory_gb} GB (its memory_gb is the owner's word)"))
    if q["accelerator"] == "cuda" and entry.accelerator != "cuda":
        rep.refusals.append(JobRefused("accelerator_missing", f"the job needs a cuda accelerator and {entry.name} has accelerator {entry.accelerator!r}"))
    if "usd_cap" in q and entry.kind == "manual":
        rep.refusals.append(JobRefused("usd_cap_on_manual", f"requirements.usd_cap on {entry.name}, a manual entry: nothing observes what a hand-carried run costs, so a cap would bound nothing"))
    if entry.max_runtime and duration_s(job.max_runtime) > duration_s(entry.max_runtime):
        rep.refusals.append(JobRefused("runtime_over", f"the job's max_runtime {job.max_runtime} is over {entry.name}'s max_runtime {entry.max_runtime}"))
    env = job.recipe["environment"]
    if "lock_sha256" in env:
        rep.unchecked.append(f"lock: {env['lock_sha256'][:12]}... is not checked offline: whether it can be satisfied on {entry.name}'s architecture is for the trainer to say")
    else:
        rep.unchecked.append(f"image: {env['image_digest'][:19]}... is not checked offline: whether it exists, and for {entry.name}'s architecture, is for the trainer to say")
    return rep


def write_bundle(job: Job, inputs: dict, dest) -> bundle.Verified:
    """The job bundle in `dest` (new or empty): job.json (canonical JSON) and inputs/<name> for each file given, each held to the hash the job names; an input the job
    names and no file is given for travels by reference (the carrier brings it). Written beside `dest` first and renamed, so a refusal leaves nothing."""
    dest = Path(dest)
    if dest.exists() and (not dest.is_dir() or any(dest.iterdir())):
        raise JobRefused("bad_value", f"{dest} already exists and is not empty: a job bundle is written to a folder of its own")
    for name, path in inputs.items():
        if name not in job.inputs:
            raise JobRefused("bad_value", f"{name}: a file for an input the job does not name (it names {', '.join(sorted(job.inputs)) or 'none'})")
        if not Path(path).is_file():
            raise JobRefused("bad_value", f"input {name}: {path} is not a file")
        if file_sha256(Path(path)) != job.inputs[name]:
            raise JobRefused("hash_mismatch", f"input {name}: {path} is not the file the job names (its sha256 differs)")
    stage = dest.with_name(f".{dest.name}.tmp")
    if stage.exists():
        shutil.rmtree(stage)
    try:
        (stage / "inputs").mkdir(parents=True)
        (stage / "job.json").write_bytes(canonical_json(job.to_doc()) + b"\n")
        for name, path in inputs.items():
            shutil.copyfile(path, stage / "inputs" / name)
        if not inputs:
            (stage / "inputs").rmdir()
        verified = bundle.write_manifest(stage, "job")
        if dest.exists():
            dest.rmdir()
        os.rename(stage, dest)
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return verified
