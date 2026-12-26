"""The approval's nonce (RFC-0057 step 5 review): a precondition that fails (a fetch of a job still running) spends nothing, so the token still works when the job has ended; a
nonce spent is spent after a restart of the service; two requests with one token at once make one winner; two submits of one job at once make one job.
Run: cd libs/trainhost && uv run python tests/test_nonce.py"""

import threading

from helpers import Checks, Lab, code

check = Checks("NONCE")
lab = Lab("trainhost-nonce-")
nonces = lambda: sorted(p.name for p in (lab.svc.root / "nonces").iterdir())      # noqa: E731

job, folder = lab.bundle(extra=["--mode", "slow"], max_runtime="3s")
st, b = lab.submit(job, folder)
n_submit = len(nonces())
tok = lab.approve(job, "fetch")
st, b = lab.call("POST", f"/jobs/{job.id}/fetch", {"approval": tok})
check("a fetch of a job still running: 409 not_terminal, and no nonce is spent", st == 409 and code(b) == "not_terminal" and len(nonces()) == n_submit, (st, b))
end = lab.wait(job.id)
st, b = lab.call("POST", f"/jobs/{job.id}/fetch", {"approval": tok})
check("the same token, once the job has ended: it works (it was never spent)", st == 200 and len(nonces()) == n_submit + 1, (st, b, end["state"]))
st, b = lab.call("POST", f"/jobs/{job.id}/cancel", {"approval": lab.approve(job, "cancel")})
check("a cancel of a job that ended: 200 and nothing spent", st == 200 and b["cancelled"] is False and len(nonces()) == n_submit + 1, (st, b))
st, b = lab.call("POST", f"/jobs/{job.id}/fetch", {"approval": tok})
check("the spent token again: reused", st == 403 and b["error"]["reason"] == "reused", (st, b))

lab.start()
st, b = lab.call("POST", f"/jobs/{job.id}/fetch", {"approval": tok})
check("a restart of the service: the spent nonce is still spent (reused), the nonces are files", st == 403 and b["error"]["reason"] == "reused", (st, b))

t2 = lab.approve(job, "fetch")
answers = []
gate = threading.Barrier(2)


def go():
    gate.wait()
    answers.append(lab.call("POST", f"/jobs/{job.id}/fetch", {"approval": t2})[0])


threads = [threading.Thread(target=go) for _ in range(2)]
[t.start() for t in threads]
[t.join() for t in threads]
check("two fetches at once with one token: one 200 and one 403", sorted(answers) == [200, 403], answers)

j2, f2 = lab.bundle(extra=["--mode", "short"])
t3 = lab.approve(j2)
answers.clear()
gate = threading.Barrier(2)


def go2():
    gate.wait()
    answers.append(lab.submit(j2, f2, token=t3)[0])


threads = [threading.Thread(target=go2) for _ in range(2)]
[t.start() for t in threads]
[t.join() for t in threads]
check("two submits of one job at once with one token: one 202 and one 200 (the first handle), and one job folder", sorted(answers) == [200, 202]
      and len([p for p in lab.svc.root.iterdir() if p.name == j2.id]) == 1, answers)
lab.wait(j2.id)
lab.stop()
check.done()
