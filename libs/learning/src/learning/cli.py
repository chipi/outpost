"""outpost-learn: the manual path (RFC-0057 section 2 and the manual flow of section 6, step 2).

    outpost-learn job make --spec F --out DIR [--installation FILE] [--start 2026-12-27T03:00:00Z]
        a job spec (job.json's shape, with `input_files` {name: path} in place of or beside `inputs`) held to the installation's trainer entry and written as a job
        bundle in DIR. Prints the job id, the bundle's sha256 and what could not be checked offline. Refused: nothing written.
    outpost-learn job show DIR
        a job bundle, verified: its id, trainer, commit, runtime and files.
    outpost-learn result make DIR
        a result folder a recipe or a hand produced: held to what the import will require, then manifest.json written; prints the bundle's sha256.

The flow: `job make`, carry the folder, train, `result make` on what comes back, `outpost-runner model import --bundle DIR --confirm`."""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from runfile import installation

from . import bundle, job as J
from .errors import JobRefused, Refused
from .ids import file_sha256
from .result import check_result


def _refuse(prog: str, exc) -> SystemExit:
    return SystemExit(f"{prog}: {exc}")


def _start(text: str):
    try:
        t = J.parse_time(text) if text.endswith("Z") else datetime.fromisoformat(text)
    except (JobRefused, ValueError):
        raise JobRefused("bad_value", f"--start {text!r} is not a time with a timezone, like 2026-12-27T03:00:00Z") from None
    if t.tzinfo is None:
        raise JobRefused("bad_value", f"--start {text!r} has no timezone: give it in UTC, like 2026-12-27T03:00:00Z")
    return t.astimezone(timezone.utc)


def job_make(a) -> int:
    from .window import window_ok
    try:
        spec = json.loads(a.spec.read_text())
    except (OSError, ValueError) as e:
        raise _refuse("outpost-learn job make", f"{a.spec}: cannot read the spec ({e})") from None
    try:
        if not isinstance(spec, dict):
            raise JobRefused("bad_value", "a spec is a JSON object")
        spec = dict(spec)
        files = spec.pop("input_files", {})
        if not (isinstance(files, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in files.items())):
            raise JobRefused("bad_value", "input_files must be {name: path}")
        inputs = spec.get("inputs", {})
        if not isinstance(inputs, dict):
            raise JobRefused("bad_value", "inputs must be {name: sha256}")
        inputs, paths = dict(inputs), {}
        for name, p in files.items():
            if not Path(p).is_file():
                raise JobRefused("bad_value", f"input_files: {name}: {p} is not a file")
            digest = file_sha256(Path(p))
            if inputs.get(name, digest) != digest:
                raise JobRefused("hash_mismatch", f"input {name}: the spec's inputs names another sha256 than {p} has")
            inputs[name] = digest
            paths[name] = Path(p)
        spec["inputs"] = inputs
        job = J.Job.from_doc(spec)
        try:
            inst = installation.load(a.installation)
        except installation.InstallationError as e:
            raise JobRefused("bad_value", str(e)) from None
        report = J.validate(job, inst.trainers)
        window = "not checked: no --start"
        if report.ok and a.start:
            entry = inst.trainer(job.trainer)
            ok, why = window_ok(job, entry, _start(a.start))
            if not ok:
                report.refusals.append(JobRefused("window", why))
            window = "ok"
        if not report.ok:
            raise report.refusals[0] if len(report.refusals) == 1 else JobRefused("many", "; ".join(str(r) for r in report.refusals))
        verified = J.write_bundle(job, paths, a.out)
    except Refused as e:
        raise _refuse("outpost-learn job make", e) from None
    print(json.dumps({"job_id": job.id, "bundle_sha256": verified.sha256, "dir": str(a.out), "unchecked": report.unchecked, "window": window}, indent=2))
    return 0


def job_show(a) -> int:
    try:
        verified = bundle.verify(a.dir, "job")
        doc = json.loads((a.dir / "job.json").read_text())
        job = J.Job.from_doc(doc)
    except (Refused, OSError, ValueError) as e:
        raise _refuse("outpost-learn job show", e) from None
    print(json.dumps({"job_id": job.id, "bundle_sha256": verified.sha256, "kind": job.kind, "trainer": job.trainer, "commit": job.recipe["commit"], "attempt": job.attempt,
                      "max_runtime": job.max_runtime, "gates": list(job.gates), "inputs": job.inputs, "files": sorted(verified.manifest["files"])}, indent=2))
    return 0


def result_make(a) -> int:
    try:
        doc = bundle.manifest(a.dir, "result")
        info = check_result(a.dir, doc["files"])
        sha = bundle.write_manifest_doc(a.dir, doc)
    except Refused as e:
        raise _refuse("outpost-learn result make", e) from None
    print(json.dumps({"bundle_sha256": sha, "job_id": info["job_id"], "model_sha256": info["model_sha256"], "state": info["state"], "late": info["late"],
                      "files": len(doc["files"])}, indent=2))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="outpost-learn", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="group", required=True)
    jp = sub.add_parser("job", help="make or show a job bundle")
    js = jp.add_subparsers(dest="cmd", required=True)
    m = js.add_parser("make", help="a spec, held to the installation's trainer, written as a job bundle")
    m.add_argument("--spec", type=Path, required=True)
    m.add_argument("--out", type=Path, required=True)
    m.add_argument("--installation", type=Path, help="the installation file (default $OUTPOST_INSTALLATION, else ~/.config/outpost/installation.json)")
    m.add_argument("--start", help="check the entry's window for a start at this UTC time, like 2026-12-27T03:00:00Z")
    s = js.add_parser("show", help="a job bundle, verified")
    s.add_argument("dir", type=Path)
    rp = sub.add_parser("result", help="assemble a result folder")
    rs = rp.add_subparsers(dest="cmd", required=True)
    r = rs.add_parser("make", help="check a result folder and write its manifest")
    r.add_argument("dir", type=Path)
    a = ap.parse_args(argv)
    return {("job", "make"): job_make, ("job", "show"): job_show, ("result", "make"): result_make}[(a.group, a.cmd)](a)


if __name__ == "__main__":
    sys.exit(main())
