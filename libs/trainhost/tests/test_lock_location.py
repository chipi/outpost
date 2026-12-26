"""Where a recipe's lock is (RFC-0057 step 5): the nearest `uv.lock` at or above the entry's folder inside the checkout, so a recipe that lives in a folder of a larger repository (this
repository's libs/trainhost/example) names its own lock and not the repository's. The job's lock_sha256 must be that file's.
Run: cd libs/trainhost && uv run python tests/test_lock_location.py"""

from helpers import Checks, Lab

check = Checks("LOCK LOCATION")
lab = Lab("trainhost-lock-", sub="proj")
job, folder = lab.bundle()
st, b = lab.submit(job, folder)
end = lab.wait(job.id)
check("a recipe in a folder of the repository, with its own lock and a different lock at the root: the job names the folder's lock and runs", st == 202 and end["state"] == "done"
      and job.recipe["entry"] == "proj/train.py", (st, end))
bad = lab.spec()
bad["recipe"]["environment"] = {"lock_sha256": "e" * 64}
j2, f2 = lab.bundle(bad)
lab.submit(j2, f2)
end = lab.wait(j2.id)
check("a lock that is neither the folder's nor anything else: failed, saying which lock it found and which the job names, nothing ran", end["state"] == "failed" and "uv.lock" in end["reason"]
      and "proj" in end["reason"], end)
lab.stop()
check.done()
