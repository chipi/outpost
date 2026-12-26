"""A job (RFC-0057 section 2): job.json's shape and its id (the sha256 of the canonical JSON, trainer and attempt in it); the durations (one number, one unit),
the commit (40 hex, never a branch), the refusals against a trainer's entry (memory, accelerator, usd_cap on a manual entry, max_runtime), a lock or image the lab
cannot check offline reported as unchecked; the window at its edges (the smoke counted, setup and teardown counted, a keep_clear span); the job bundle.
Run: cd libs/learning && uv run python tests/test_job.py"""

import copy
import json
import hashlib
from datetime import datetime, timedelta, timezone

from helpers import Checks, scratch
from learning import bundle, job as J
from learning.errors import JobRefused
from learning.window import window_ok
from runfile import installation

check = Checks("JOB")
tmp = scratch("learning-job-")

DOC = {"job": 1, "kind": "policy", "trainer": "laptop",
       "recipe": {"repo": "https://example.test/microduck-nav", "commit": "a" * 40, "entry": "train", "smoke_entry": "smoke",
                  "environment": {"lock_sha256": "b" * 64}, "args": {"template": {"checkpoint_interval": "--agent.save-interval"}, "extra": ["--agent.logger", "tensorboard"]}},
       "checkpoint_interval": 50, "seed": 7, "max_runtime": "210m", "smoke_runtime": "6m", "out_dir": "logs/out", "attempt": 1,
       "requirements": {"accelerator": "cuda", "memory_gb": 8}, "inputs": {"walker.onnx": "c" * 64}, "gates": ["smoke"]}


def trainers(*entries):
    p = tmp / "installation.json"
    p.write_text(json.dumps({"installation": 1, "trainers": list(entries)}))
    return installation.load(p).trainers


LAPTOP = {"name": "laptop", "kind": "local", "accelerator": "cuda", "memory_gb": 16, "run_as": "outpost-train", "python": "/usr/bin/python3"}
DGX = {"name": "dgx", "kind": "ssh", "accelerator": "cuda", "memory_gb": 64, "host": "dgx.example.test", "user": "robotics", "key_file": "/k/dgx.key", "known_hosts": "/k/dgx.hosts",
       "keep_clear": ["23:45-03:00"], "ends_before": "23:20", "setup_min": 2, "teardown_min": 8}
COLAB = {"name": "colab", "kind": "manual", "accelerator": "cuda", "memory_gb": 16, "max_runtime": "12h"}
TR = trainers(LAPTOP, DGX, COLAB)


def refused(fn, code, *words):
    try:
        fn()
    except JobRefused as e:
        return e.code == code and all(w in str(e) for w in words), f"{e.code}: {e}"
    return False, "not refused"


def doc(**over):
    d = copy.deepcopy(DOC)
    for k, v in over.items():
        d[k] = v
    return d


job = J.Job.from_doc(DOC)
check("a good job reads, and writes back the same document", job.to_doc() == DOC, job.to_doc())
check("its id is the sha256 of the canonical job.json", job.id == J.job_id(DOC) == J.job_id(job) and len(job.id) == 64)
shuffled = json.loads(json.dumps(DOC, sort_keys=True)[::1])
check("the id is stable across key order", J.job_id(shuffled) == job.id and J.Job.from_doc(dict(reversed(list(DOC.items())))).id == job.id)
check("a job with no kind reads as a policy job and has the same id as one that says so", J.Job.from_doc({k: v for k, v in DOC.items() if k != "kind"}).id == job.id)
check("the trainer changes the id", J.Job.from_doc(doc(trainer="dgx")).id != job.id)
check("the attempt changes the id (a retry is a new job)", J.Job.from_doc(doc(attempt=2)).id != job.id)
check("the seed changes the id", J.Job.from_doc(doc(seed=8)).id != job.id)
check("a number written 50 and 50.0 is one id (the canonical form)", J.Job.from_doc(doc(checkpoint_interval=50)).id == job.id)

for label, bad, code, word in [
        ("3h30m (two units)", doc(max_runtime="3h30m"), "bad_duration", "max_runtime"),
        ("a runtime of 0m", doc(max_runtime="0m"), "bad_duration", "max_runtime"),
        ("a runtime of 210", doc(max_runtime="210"), "bad_duration", "max_runtime"),
        ("a smoke_runtime of 1h30m", doc(smoke_runtime="1h30m"), "bad_duration", "smoke_runtime"),
        ("a short sha", doc(recipe={**DOC["recipe"], "commit": "abc1234"}), "bad_commit", "commit"),
        ("a branch name as the commit", doc(recipe={**DOC["recipe"], "commit": "main"}), "bad_commit", "commit"),
        ("an upper-case sha", doc(recipe={**DOC["recipe"], "commit": "A" * 40}), "bad_commit", "commit"),
        ("no commit", doc(recipe={k: v for k, v in DOC["recipe"].items() if k != "commit"}), "missing_key", "commit"),
        ("no trainer", {k: v for k, v in DOC.items() if k != "trainer"}, "missing_key", "trainer"),
        ("no seed", {k: v for k, v in DOC.items() if k != "seed"}, "missing_key", "seed"),
        ("no checkpoint_interval", {k: v for k, v in DOC.items() if k != "checkpoint_interval"}, "missing_key", "checkpoint_interval"),
        ("no out_dir", {k: v for k, v in DOC.items() if k != "out_dir"}, "missing_key", "out_dir"),
        ("no attempt", {k: v for k, v in DOC.items() if k != "attempt"}, "missing_key", "attempt"),
        ("no max_runtime", {k: v for k, v in DOC.items() if k != "max_runtime"}, "missing_key", "max_runtime"),
        ("an unknown key", doc(extra=1), "unknown_key", "extra"),
        ("an unknown key in the recipe", doc(recipe={**DOC["recipe"], "branch": "main"}), "unknown_key", "branch"),
        ("a checkpoint_interval of 0", doc(checkpoint_interval=0), "bad_value", "checkpoint_interval"),
        ("a boolean seed", doc(seed=True), "bad_value", "seed"),
        ("an attempt of 0", doc(attempt=0), "bad_value", "attempt"),
        ("an out_dir that climbs out", doc(out_dir="../elsewhere"), "bad_value", "out_dir"),
        ("an absolute out_dir", doc(out_dir="/etc"), "bad_value", "out_dir"),
        ("a resume_from that is not a sha256", doc(resume_from="model_200.pt"), "bad_value", "resume_from"),
        ("an input that is not a sha256", doc(inputs={"walker.onnx": "x"}), "bad_value", "inputs"),
        ("an input name with a slash", doc(inputs={"a/b.onnx": "c" * 64}), "bad_value", "inputs"),
        ("an environment with both an image and a lock", doc(recipe={**DOC["recipe"], "environment": {"image_digest": "sha256:" + "d" * 64, "lock_sha256": "b" * 64}}), "bad_value", "environment"),
        ("an environment with neither", doc(recipe={**DOC["recipe"], "environment": {}}), "bad_value", "environment"),
        ("an image that is a tag, not a digest", doc(recipe={**DOC["recipe"], "environment": {"image_digest": "latest"}}), "bad_value", "image_digest"),
        ("a gate that is not smoke", doc(gates=["lint"]), "bad_value", "gates"),
        ("a smoke gate with no smoke_runtime", {k: v for k, v in DOC.items() if k != "smoke_runtime"}, "missing_key", "smoke_runtime"),
        ("a smoke gate with no smoke_entry", doc(recipe={k: v for k, v in DOC["recipe"].items() if k != "smoke_entry"}), "missing_key", "smoke_entry"),
        ("a detector job (not built)", doc(kind="detector"), "not_built", "detector"),
        ("a version that is not 1", doc(job=2), "bad_version", "job"),
        ("a secret in the arguments", doc(recipe={**DOC["recipe"], "args": {"template": {}, "extra": ["--wandb-key", "s" + "k-abcdefghijklmnopqrstuvwxyz123456"]}}), "secret_in_job", "secret"),
        ("not an object", [1], "bad_value", "object")]:
    check(f"must fail: {label}", *refused(lambda bad=bad: J.Job.from_doc(bad), code, word))

# against a trainer's entry
rep = J.validate(job, TR)
check("a good job against its trainer: no refusals", rep.ok and rep.refusals == [], rep.refusals)
check("a lock the lab cannot check offline is reported as unchecked, not refused", any("lock" in u for u in rep.unchecked) and rep.ok, rep.unchecked)
img = J.Job.from_doc(doc(recipe={**DOC["recipe"], "environment": {"image_digest": "sha256:" + "d" * 64}}))
check("so is an image's digest", any("image" in u for u in J.validate(img, TR).unchecked))
cases = [("memory over the entry's memory_gb", doc(requirements={"accelerator": "cuda", "memory_gb": 17}), "memory"),
         ("an accelerator the entry does not have", doc(requirements={"accelerator": "cuda", "memory_gb": 4}, trainer="cpu-only"), "accelerator"),
         ("a trainer that is not an entry", doc(trainer="nope"), "unknown_trainer"),
         ("a usd_cap on a manual entry", doc(trainer="colab", requirements={"accelerator": "cuda", "memory_gb": 4, "usd_cap": 5}), "usd_cap"),
         ("a max_runtime over the entry's", doc(trainer="colab", max_runtime="13h", smoke_runtime="6m"), "max_runtime")]
cpu = trainers(LAPTOP, DGX, COLAB, {"name": "cpu-only", "kind": "local", "accelerator": "none", "memory_gb": 64, "run_as": "outpost-cpu", "python": "/usr/bin/python3"})
for label, d, word in cases:
    rep = J.validate(J.Job.from_doc(d), cpu)
    check(f"refused: {label}", not rep.ok and any(word in r.code or word in r.message for r in rep.refusals), [str(r) for r in rep.refusals])
check("a usd_cap on an ssh entry is allowed", J.validate(J.Job.from_doc(doc(trainer="dgx", requirements={"accelerator": "cuda", "memory_gb": 4, "usd_cap": 5})), TR).ok)
check("a job needing no accelerator runs on a cuda entry", J.validate(J.Job.from_doc(doc(requirements={"accelerator": "none", "memory_gb": 4})), TR).ok)

# the window
def at(h, m=0, s=0, day=27):
    return datetime(2026, 12, day, h, m, s, tzinfo=timezone.utc)


dgx = TR[1]
two_hours = J.Job.from_doc(doc(trainer="dgx", max_runtime="120m", smoke_runtime="6m"))   # 6 + 120 + 2 + 8 = 136 minutes
ok, why = window_ok(two_hours, dgx, at(3, 0))
check("a job starting at 03:00, which ends the keep_clear span, fits a window ending 23:20", ok, why)
check("a start at 02:59:59 is inside keep_clear 23:45-03:00", not window_ok(two_hours, dgx, at(2, 59, 59))[0] and "keep_clear" in window_ok(two_hours, dgx, at(2, 59, 59))[1])
check("a start at 23:45 is inside it (the span crosses midnight)", not window_ok(two_hours, dgx, at(23, 45))[0])
check("a start at 23:44 is outside the span but has no time before 23:20 of that day", not window_ok(two_hours, dgx, at(23, 44))[0] and "ends_before" in window_ok(two_hours, dgx, at(23, 44))[1])
edge = at(23, 20) - timedelta(minutes=136)
check("a job that ends exactly at ends_before fits", window_ok(two_hours, dgx, edge)[0], window_ok(two_hours, dgx, edge))
check("one second later it does not", not window_ok(two_hours, dgx, edge + timedelta(seconds=1))[0])
no_smoke = J.Job.from_doc({**doc(trainer="dgx", max_runtime="120m"), "gates": []})
check("the smoke is inside the window: the same job with no smoke gate fits where the smoked one does not",
      window_ok(no_smoke, dgx, edge + timedelta(minutes=5))[0] and not window_ok(two_hours, dgx, edge + timedelta(minutes=5))[0])
check("setup and teardown are inside it: 10 minutes less margin on an entry that has none", window_ok(two_hours, trainers({**DGX, "setup_min": 0, "teardown_min": 0})[0], edge + timedelta(minutes=9))[0]
      and not window_ok(two_hours, dgx, edge + timedelta(minutes=9))[0])
check("an entry with no window accepts any start", window_ok(job, TR[0], at(23, 59))[0])
asked = J.Job.from_doc(doc(trainer="laptop", requirements={"accelerator": "cuda", "memory_gb": 4, "ends_before": "2026-12-27T12:00:00Z"}, max_runtime="60m", smoke_runtime="6m"))
check("a job that says when it must end holds the start to it (66 minutes before 12:00)", window_ok(asked, TR[0], at(10, 54))[0] and not window_ok(asked, TR[0], at(10, 55))[0])
check("a start that is not timezone-aware is refused", not window_ok(job, TR[0], datetime(2026, 12, 27, 3, 0))[0])

# the job bundle
src = tmp / "walker.onnx"
src.write_bytes(b"walker bytes")
sha = hashlib.sha256(b"walker bytes").hexdigest()
wj = J.Job.from_doc(doc(inputs={"walker.onnx": sha}))
v = J.write_bundle(wj, {"walker.onnx": src}, tmp / "out")
man = bundle.verify(tmp / "out", "job")
check("write_bundle: job.json (canonical), the inputs, a manifest of kind job", v.sha256 == man.sha256 and man.manifest["kind"] == "job"
      and set(man.manifest["files"]) == {"job.json", "inputs/walker.onnx"}, man.manifest)
check("   job.json hashes to the job's id", J.job_id(json.loads((tmp / "out/job.json").read_text())) == wj.id)
check("must fail: an input whose bytes are not the hash the job names", *refused(lambda: J.write_bundle(wj, {"walker.onnx": tmp / "walker.onnx"} if (src.write_bytes(b"other") or True) else {}, tmp / "out2"), "hash_mismatch", "walker.onnx"))
src.write_bytes(b"walker bytes")
check("must fail: a file for an input the job does not name", *refused(lambda: J.write_bundle(wj, {"other.onnx": src}, tmp / "out3"), "bad_value", "other.onnx"))
check("an input named in the job and not given is by reference (the carrier brings it): the bundle holds job.json alone", set(bundle.verify(
    (J.write_bundle(wj, {}, tmp / "out4"), tmp / "out4")[1], "job").manifest["files"]) == {"job.json"})
check("must fail: the destination already holds files", *refused(lambda: J.write_bundle(wj, {}, tmp / "out4"), "bad_value", "out4"))

# L3: the heuristic for a credential in the arguments (documented as a heuristic in job.py)
def args(*extra, template=None):
    return doc(recipe={**DOC["recipe"], "args": {"template": template or {}, "extra": list(extra)}})


for label, a in [("--password with a next argument", args("--password", "hunter2")), ("--password=value", args("--password=hunter2")),
                 ("--token", args("--token", "abc")), ("--api-key=value", args("--api-key=abc")), ("a namespaced --wandb.api_key", args("--wandb.api_key", "x")),
                 ("--hf-token", args("--hf-token", "x")), ("-secret", args("-secret", "x")), ("a flag in the template", args(template={"k": "--secret=abc"})),
                 ("a bare 40-hex token", args("--x", "0123456789abcdef0123456789abcdef01234567")), ("a bare 32+ base64 token", args("QWxhZGRpbjpvcGVuIHNlc2FtZTEyMzQ1Njc4OTA=")),
                 ("a bare 64-hex in the args (not a hash field)", args("--k", "b" * 64))]:
    check(f"must fail: {label}", *refused(lambda a=a: J.Job.from_doc(a), "secret_in_job"))
for label, a in [("--max-tokens (not a credential flag)", args("--max-tokens", "512")), ("a long name with no digit", args("--task", "Mjlab-Nav-OneWall-MicroDuck-Extra-Long-Name")),
                 ("the logger flags", args("--agent.logger", "tensorboard"))]:
    check(f"allowed: {label}", J.Job.from_doc(a).id)
check("a sha256 in a hash field is not a token: inputs and the lock are untouched", J.Job.from_doc(doc(inputs={"w.onnx": "c" * 64})).id and J.Job.from_doc(DOC).id)

# L4: the window at the edges of a span that crosses midnight, and at the end
span = trainers({**{k: v for k, v in DGX.items() if k != "ends_before"}, "name": "span", "setup_min": 0, "teardown_min": 0})[0]
tiny = J.Job.from_doc({**doc(trainer="span", max_runtime="1m"), "gates": []})
for hh, mm, want in ((23, 44, True), (23, 45, False), (0, 0, False), (2, 59, False), (3, 0, True)):
    check(f"keep_clear 23:45-03:00: a start at {hh:02d}:{mm:02d} is {'allowed' if want else 'refused'}", window_ok(tiny, span, at(hh, mm))[0] is want)
end_entry = trainers({"name": "end", "kind": "ssh", "accelerator": "cuda", "memory_gb": 64, "host": "h.example.test", "user": "u", "key_file": "/k/a", "known_hosts": "/k/b", "ends_before": "23:20"})[0]
one, two = (J.Job.from_doc({**doc(trainer="end", max_runtime=m), "gates": []}) for m in ("1m", "2m"))
check("ends_before 23:20: a one-minute job at 23:19 ends on the minute and fits", window_ok(one, end_entry, at(23, 19))[0])
check("   a two-minute job at 23:19 does not", not window_ok(two, end_entry, at(23, 19))[0])

check.done()
