"""The verify run of a simulated environment (RFC-0046, "CAT-5, decided by the operator", points 3 and 4): `make test-core-path ROBOT= ENV= VERIFY=1`.

When the core path's five stages pass in a simulator, `write` puts a machine-neutral summary beside the robot's registration (`verified-<environment>.json`: the five
stages with PASS, the commit, the merged profile's checksum, the date, the Observatory run keys) and sets the environment's `verified` block in `registration.json`
to point at it. The full log stays in the data folder: it holds this machine's paths, ports and pids, and the summary may not (`check_summary` refuses a field, a stage
detail or a run key that could carry one).

`real` is never written here: it is verified by the operator after a goal driven on the real robot (AGENTS.md rule 6), never by an agent or a script. A run in which a
stage did not pass writes nothing. Standard library and runfile only."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from runfile import catalogstatus, registry

SUMMARY = 1
STAGES = ("inputs", "bring-up", "placement", "run", "down")
BY = "make test-core-path VERIFY=1"
FIELDS = ("summary", "robot", "environment", "stages", "commit", "profile_sha256", "date", "run_keys")
# an Observatory run key is a relative name (`duck/apartment/mc-0007`): never a path from the root, a drive, an address or a port
RUN_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+/-]*$")


def file_name(environment: str) -> str:
    return f"verified-{environment}.json"


def check_summary(s: dict) -> None:
    """The summary's exact shape, nothing else: ValueError naming what is wrong. No field outside FIELDS, every stage PASS and in order, a commit, a checksum, a date,
    and run keys that are relative names."""
    if not isinstance(s, dict):
        raise ValueError("the summary must be an object")
    if set(s) != set(FIELDS):
        raise ValueError(f"the summary: unknown fields {sorted(set(s) - set(FIELDS))}, missing {sorted(set(FIELDS) - set(s))} (the fields are {list(FIELDS)})")
    if s["summary"] != SUMMARY:
        raise ValueError(f"the summary's version is {s['summary']!r}, this reader knows {SUMMARY}")
    for k in ("robot", "environment"):
        if not (isinstance(s[k], str) and registry.ENVIRONMENT_NAME.fullmatch(s[k])):
            raise ValueError(f"the summary's {k} must be a name, not {s[k]!r}")
    stages = s["stages"]
    if not (isinstance(stages, list) and [x.get("stage") if isinstance(x, dict) else None for x in stages] == list(STAGES)):
        raise ValueError(f"the summary's stages must be the five {list(STAGES)} in order")
    for x in stages:
        if set(x) != {"stage", "result"}:
            raise ValueError(f"the summary's stage {x.get('stage')!r}: unknown fields {sorted(set(x) - {'stage', 'result'})} (a stage is its name and its result, nothing of the machine)")
        if x["result"] != "PASS":
            raise ValueError(f"the summary's stage {x['stage']!r} is {x['result']!r}: only a core path whose five stages are all PASS is summarised")
    if not (isinstance(s["commit"], str) and catalogstatus.COMMIT.match(s["commit"])):
        raise ValueError(f"the summary's commit must be a commit id, not {s['commit']!r}")
    if not (isinstance(s["profile_sha256"], str) and catalogstatus.SHA256.match(s["profile_sha256"])):
        raise ValueError(f"the summary's profile_sha256 must be 64 lower-case hex digits, not {s['profile_sha256']!r}")
    catalogstatus._date(s["date"], "the summary's date")
    if not (isinstance(s["run_keys"], list) and s["run_keys"]):
        raise ValueError("the summary's run_keys must list at least one Observatory run key")
    for k in s["run_keys"]:
        if not (isinstance(k, str) and RUN_KEY.match(k) and ".." not in k and "//" not in k):
            raise ValueError(f"the summary's run key {k!r} must be an Observatory run key, a relative name: no path from the root, address or port")


def write(registration, environment: str, stages: dict, run_keys: list, *, commit: str, date: str, out=None) -> dict:
    """Write `verified-<environment>.json` beside `registration` and its environment's `verified` block; the block. With `out` (a folder), the checkout is not touched:
    the summary and a copy of the registration (its profile made an absolute path, the copy accumulating each environment verified into the same folder) go to
    `out/<robot>/`, which is where the nightly keeps what it would have written. ValueError, and nothing written, for `real`, for an
    environment the registration does not have, for a stage not PASS (or missing), or for a summary `check_summary` refuses."""
    registration = Path(registration)
    if environment == "real":
        raise ValueError("real is verified only by the operator, after a goal driven on the real robot from Mission Control (AGENTS.md rule 6): never by a script or an agent")
    reg = registry.load_registration(registration, json.loads(registration.read_text()).get("name"))
    if environment not in reg.ENVIRONMENTS:
        raise ValueError(f"{reg.NAME} has no environment {environment!r} (it has: {', '.join(reg.ENVIRONMENTS)})")
    results = {}
    for name in STAGES:
        if stages.get(name) != "PASS":
            raise ValueError(f"stage {name!r} is {stages.get(name, 'missing')!r}: a failed core path writes nothing")
        results[name] = "PASS"
    from runfile import profile
    sha = catalogstatus.profile_sha256(profile.load_profile(reg.PROFILE, registry.variant_of(environment)).data)
    summary = {"summary": SUMMARY, "robot": reg.NAME, "environment": environment, "stages": [{"stage": n, "result": "PASS"} for n in STAGES], "commit": commit,
               "profile_sha256": sha, "date": date, "run_keys": list(run_keys)}
    check_summary(summary)
    block = {"at": date, "by": BY, "commit": commit, "profile_sha256": sha, "check": file_name(environment)}
    catalogstatus.check_environment_status({"status": "verified", "verified": block}, f"environments.{environment}")
    entry = {"status": "verified", "verified": block}
    if out is None:
        text = _with_environment(registration.read_text(), environment, entry)
        (registration.parent / block["check"]).write_text(json.dumps(summary, indent=2) + "\n")
        registration.write_text(text)
        return block
    folder = Path(out) / reg.NAME
    copy = folder / "registration.json"
    if copy.is_file():
        base = copy.read_text()
    else:
        base = re.sub(r'^(\s*"profile": )"[^"]*"', lambda m: f'{m.group(1)}{json.dumps(str(reg.PROFILE))}', registration.read_text(), count=1, flags=re.M)
    text = _with_environment(base, environment, entry)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / block["check"]).write_text(json.dumps(summary, indent=2) + "\n")
    copy.write_text(text)
    return block


def _with_environment(text: str, environment: str, entry: dict) -> str:
    """`registration.json`'s text with the environment's entry replaced, the rest of the file byte for byte (the layout is the file's own: one line per environment)."""
    m = re.search(rf'^(\s*)"{re.escape(environment)}": \{{.*\}}(,?)$', text, re.M)
    if m is None:
        raise ValueError(f"the registration has no one-line entry for environment {environment!r} to replace (keep each environment on one line)")
    new = text[:m.start()] + f'{m.group(1)}"{environment}": {json.dumps(entry)}{m.group(2)}' + text[m.end():]
    json.loads(new)
    return new


def head_commit(repo) -> str:
    """The checkout's HEAD commit, refused when a tracked file other than a verify run's own outputs (or a payload check's) has changed: a verified commit is the one that ran."""
    repo = str(repo)
    dirty = subprocess.run(["git", "-C", repo, "status", "--porcelain", "--untracked-files=no"], capture_output=True, text=True, check=True).stdout.splitlines()
    own = [line for line in dirty if not re.search(r"robots/[^/]+/(registration\.json|verified-[a-z0-9_-]+\.json|payload-check(-[a-z0-9-]+)?\.json)$", line)]
    if own:
        raise ValueError("the checkout has uncommitted changes, so the commit would not be what ran: " + "; ".join(line.strip() for line in own[:5]))
    return subprocess.run(["git", "-C", repo, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
