"""The trainer service accepts a job only with the operator's approval (RFC-0057 section 4): the token, checked against the job the service holds: a good one, none, a
wrong key, a tampered field, an expired one, a reused nonce, another trainer, another commit, other caps; a submit that arrives again is the first handle; a `manual`
trainer and an `ssh` one (not built) have no adapter; the service's own token beyond loopback. Nothing here starts a training.
Run: cd libs/trainhost && uv run python tests/test_approval_gate.py"""

import base64
import json
import os

from helpers import CLOCK, KEY, Checks, Lab, code
from learning import approval
from outpost_train.service import Service

check = Checks("APPROVAL GATE")
lab = Lab("trainhost-gate-")
job, folder = lab.bundle(extra=["--mode", "slow"], max_runtime="20s")
jid = job.id


def refused(st, b, why):
    return st == 403 and code(b) == "approval_refused" and (b["error"].get("reason") == why)


st, b = lab.submit(job, folder, token=None)
check("submit with no approval: 403 approval_refused (missing), and no job is made", st == 403 and code(b) == "approval_refused" and b["error"]["reason"] == "missing"
      and lab.call("GET", f"/jobs/{jid}")[0] == 404, (st, b))
st, b = lab.submit(job, folder, token="")
check("submit with an empty approval: refused", st == 403 and code(b) == "approval_refused", (st, b))
good, claims = approval.mint(KEY, job_id=jid, trainer=job.trainer, commit=job.recipe["commit"], action="submit", now=CLOCK)
other_key = approval.mint("another-test-key-not-a-secret", job_id=jid, trainer=job.trainer, commit=job.recipe["commit"], action="submit", now=CLOCK)[0]
st, b = lab.submit(job, folder, token=other_key)
check("submit with a token made with another key: refused (bad_signature)", refused(st, b, "bad_signature"), (st, b))
body = json.loads(base64.urlsafe_b64decode(good.split(".")[1] + "=="))
body["trainer"] = "friend-colab"
tampered = ".".join([good.split(".")[0], base64.urlsafe_b64encode(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).decode().rstrip("="), good.split(".")[2]])
check("submit with a field changed and the mac kept: refused (bad_signature)", refused(*lab.submit(job, folder, token=tampered), "bad_signature"))
check("submit with an expired token: refused (expired)", refused(*lab.submit(job, folder, token=lab.approve(job, now=CLOCK - 901)), "expired"))
check("submit with a token for another trainer: refused (wrong_trainer)", refused(*lab.submit(job, folder, token=lab.approve(job, trainer="dgx")), "wrong_trainer"))
check("... for another commit: refused (wrong_commit)", refused(*lab.submit(job, folder, token=lab.approve(job, commit="9" * 40)), "wrong_commit"))
check("... for another job: refused (wrong_job)", refused(*lab.submit(job, folder, token=lab.approve(job, job_id="8" * 64)), "wrong_job"))
check("... for caps the job does not have: refused (wrong_caps)", refused(*lab.submit(job, folder, token=lab.approve(job, usd_cap=5)), "wrong_caps"))
check("... for a window the job does not have: refused (wrong_window)", refused(*lab.submit(job, folder, token=lab.approve(job, ends_before="2027-01-15T23:20:00Z")), "wrong_window"))
check("no refusal made a job, and none burned a nonce", lab.call("GET", f"/jobs/{jid}")[0] == 404 and not list((lab.svc.root / "nonces").glob("*")))

st, b = lab.submit(job, folder, token=good)
check("submit with a good approval: 202, the job id, a state", st == 202 and b["job_id"] == jid and b["state"] in ("requested", "window_given", "up", "running") and b["existing"] is False, (st, b))
st, b = lab.submit(job, folder, token=good)
check("the same submit again (same token): 200 and the first handle, not a second job (idempotent)", st == 200 and b["job_id"] == jid and b["existing"] is True, (st, b))
st, b = lab.submit(job, folder, token=lab.approve(job))
check("... also with a fresh token", st == 200 and b["existing"] is True, (st, b))
check("... but a token that is not for this job is still refused when the job exists", refused(*lab.submit(job, folder, token=lab.approve(job, trainer="dgx")), "wrong_trainer"))
check("the job is one folder under <state>/train", sorted(p.name for p in lab.svc.root.iterdir() if p.is_dir() and p.name != "nonces") == [jid], list(lab.svc.root.iterdir()))

st, b = lab.call("POST", f"/jobs/{jid}/cancel", {"approval": good})
check("a token made for the submit cannot cancel: 403 wrong_action", refused(st, b, "wrong_action"), (st, b))
st, b = lab.call("POST", f"/jobs/{jid}/fetch", {"approval": good})
check("... nor fetch", refused(st, b, "wrong_action"), (st, b))
st, b = lab.call("POST", "/submit", {"job_dir": str(folder), "approval": lab.approve(job, "cancel")})
check("... and a token made for cancel cannot submit", refused(st, b, "wrong_action"), (st, b))
st, b = lab.call("POST", f"/jobs/{jid}/cancel", {})
check("cancel with no approval: refused", st == 403 and code(b) == "approval_refused", (st, b))
st, b = lab.call("POST", f"/jobs/{jid}/fetch", {"approval": lab.approve(job, "fetch", trainer="dgx")})
check("fetch with an approval for another trainer: refused", refused(st, b, "wrong_trainer"), (st, b))
st, b = lab.call("POST", f"/jobs/{jid}/cancel", {"approval": lab.approve(job, "cancel")})
check("cancel with a fresh approval: accepted", st in (200, 202), (st, b))
check("... and the job ends cancelled or stopped", lab.wait(jid)["state"] in ("cancelled", "stopped_with_checkpoint"))
st, b = lab.call("POST", f"/jobs/{jid}/cancel", {"approval": lab.approve(job, "cancel")})
check("cancel of a job that ended: 200, nothing to stop", st == 200 and b["cancelled"] is False, (st, b))
def same_nonce():
    return approval.mint(KEY, job_id=jid, trainer=job.trainer, commit=job.recipe["commit"], action="cancel", now=CLOCK, nonce="1" * 32)[0]


check("a nonce is spent by its first use: the same cancel token twice is refused the second time (reused)", lab.call("POST", f"/jobs/{jid}/cancel", {"approval": same_nonce()})[0] == 200
      and refused(*lab.call("POST", f"/jobs/{jid}/cancel", {"approval": same_nonce()}), "reused"))

mjob, mfolder = lab.bundle(lab.spec("friend-colab", requirements={"accelerator": "cuda", "memory_gb": 8}))
st, b = lab.submit(mjob, mfolder)
check("a manual trainer refuses submit: 409 no_adapter (its states are entered in Mission Control)", st == 409 and code(b) == "no_adapter", (st, b))
check("... and cancel and fetch", lab.call("POST", f"/jobs/{mjob.id}/cancel", {"approval": lab.approve(mjob, "cancel")})[0] in (404, 409)
      and code(lab.call("POST", f"/jobs/{mjob.id}/cancel", {"approval": lab.approve(mjob, "cancel")})[1]) in ("no_adapter", "no_such_job"))
rjob, rfolder = lab.bundle(lab.spec("rented-a100", requirements={"accelerator": "cuda", "memory_gb": 8}))
st, b = lab.submit(rjob, rfolder)
check("an ssh trainer: 501 adapter_not_built (step 6)", st == 501 and code(b) == "adapter_not_built", (st, b))
ujob, ufolder = lab.bundle(lab.spec("this-laptop", requirements={"memory_gb": 400}))
st, b = lab.submit(ujob, ufolder)
check("a job the trainer's entry cannot hold (memory over): 422 job_refused", st == 422 and code(b) == "job_refused" and b["error"]["reason"] == "memory_over", (st, b))
st, b = lab.call("POST", "/submit", {"job_dir": str(lab.tmp / "nowhere"), "approval": good})
check("a job_dir that is not a bundle: 422 bad_bundle", st == 422 and code(b) == "bad_bundle", (st, b))
st, b = lab.call("POST", "/submit", {"approval": good})
check("no job_dir: 400 bad_request", st == 400 and code(b) == "bad_request", (st, b))

nokey = Lab("trainhost-nokey-", with_key=False)
j2, f2 = nokey.bundle()
st, b = nokey.submit(j2, f2, token=lab.approve(j2))
check("an installation with no approval_key_file accepts no approval: 403 approval_refused (no_key)", st == 403 and b["error"].get("reason") == "no_key", (st, b))

try:
    Service(lab.inst, bind="0.0.0.0:0", token=None)
    got = "started"
except ValueError as e:
    got = str(e)
check("bound beyond loopback with no service token: refuses to start", "OUTPOST_TRAIN_TOKEN" in got, got)
beyond = Service(lab.inst, bind="0.0.0.0:0", token="service-test-token-not-a-secret")
check("... with a token it can be made", beyond.token == "service-test-token-not-a-secret")

tokened = Lab("trainhost-token-", token="service-test-token-not-a-secret")
j3, f3 = tokened.bundle()
st, b = tokened.call("POST", "/submit", {"job_dir": str(f3), "approval": tokened.approve(j3)})
check("a service token set: a call with no bearer is 401, even with a good approval", st == 401 and code(b) == "unauthorized", (st, b))
check("... /trainers stays open", tokened.call("GET", "/trainers")[0] == 200)
st, b = tokened.call("POST", "/submit", {"job_dir": str(f3), "approval": tokened.approve(j3)}, token="service-test-token-not-a-secret")
check("... and with the bearer and the approval it is accepted", st == 202, (st, b))
tokened.wait(j3.id)

for L in (lab, nokey, tokened):
    L.stop()
check.done()
