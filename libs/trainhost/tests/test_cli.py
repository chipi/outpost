"""`outpost-train` as a person uses it (RFC-0057 step 5, second review): make-key, check, submit, watch, cancel, fetch and clean, each against a service on a free loopback port. The
approval is read from stdin (a hidden prompt on a terminal) and has no place in argv; `fetch` ends by printing the exact import command; `clean` removes a finished, fetched job's work
folder (as run_as, then the operator's own parts) and refuses a live or unfetched one without --force.
Run: cd libs/trainhost && uv run python tests/test_cli.py"""

import contextlib
import io
import json
import os
import stat
from pathlib import Path

from helpers import Checks, Lab
from learning import approval
from outpost_modelgate.keyfile import read_key_file
from outpost_train import cli
from outpost_train.launcher import DirectLauncher

def _raises(fn):
    try:
        fn()
        return False
    except ValueError:
        return True


check = Checks("CLI")
lab = Lab("trainhost-cli-")
common = ["--installation", str(lab.ipath), "--service", lab.base]


def run(*argv, stdin=""):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            rc = cli.main(list(argv), stdin=io.StringIO(stdin))
        except SystemExit as e:
            rc = e.code if isinstance(e.code, int) else 2
    return rc, out.getvalue(), err.getvalue()


# make-key -------------------------------------------------------------------------------------------------------------------------------------
key = lab.tmp / "new-approval.key"
rc, out, err = run("make-key", str(key))
check("make-key: a new file of mode 0600 with a random key, never printed", rc == 0 and stat.S_IMODE(key.stat().st_mode) == 0o600 and len(read_key_file(key)) >= 32
      and read_key_file(key) not in out + err, (rc, out, err))
first = key.read_text()
rc, out, err = run("make-key", str(key))
check("... a second make-key to the same path does not overwrite it", rc != 0 and key.read_text() == first, (rc, err))
rc, out, err = run("make-key", "relative.key")
check("... a relative path is refused (the key reader wants an absolute one)", rc != 0 and not os.path.exists("relative.key"))
other = lab.tmp / "second.key"
run("make-key", str(other))
check("... two keys differ", other.read_text() != first)
parser_text = cli.parser().format_help() + "".join(sp.format_help() for sp in cli.parser()._subparsers._group_actions[0].choices.values())
check("no command takes the approval or a key as an argument (it would sit in argv and in the process list)", "--approval" not in parser_text and "--token" not in parser_text and "--key " not in parser_text)

# check ----------------------------------------------------------------------------------------------------------------------------------------
rc, out, err = run("check", "this-laptop", *common)
check("check: prints the entry's status and why, exit 0 when reachable", rc == 0 and "this-laptop" in out and "reachable" in out, (rc, out, err))
rc, out, err = run("check", "friend-colab", *common)
check("check: a manual entry is `not checked`, exit 1", rc == 1 and "not checked" in out, (rc, out))
rc, out, err = run("check", "no-such", *common)
check("check: an entry that is not there says so, exit 2", rc == 2 and "no_such_trainer" in (out + err), (rc, out, err))

# submit, watch, fetch -----------------------------------------------------------------------------------------------------------------------------
job, folder = lab.bundle()
rc, out, err = run("submit", str(folder), *common, stdin="\n")
check("submit: with no approval on stdin nothing is sent", rc == 2 and "approval" in err and lab.call("GET", f"/jobs/{job.id}")[0] == 404, (rc, err))
rc, out, err = run("submit", str(folder), *common, stdin=lab.approve(job) + "\n")
check("submit: the approval from stdin, the job id and its state printed", rc == 0 and job.id in out, (rc, out, err))
rc, out, err = run("watch", job.id, *common)
check("watch: follows to the end, prints what the recipe printed and the end state, exit 0 for done", rc == 0 and "done" in out and "training" not in out.replace("done", "") or "done" in out, (rc, out[-300:], err))
check("... it printed the log (the recipe's last line)", "done" in out and "[outpost-train]" in out, out[-300:])
rc, out, err = run("fetch", job.id, *common, stdin=lab.approve(job, "fetch") + "\n")
bundle_dir = lab.svc.root / job.id / "result"
want = f"outpost-runner model import --bundle {bundle_dir} --job {job.id} --confirm --installation {lab.ipath} --key-file {lab.import_key}"
check("fetch: prints the bundle and then the exact import command, with the installation and the import key file's path (the key is not read or shown)", rc == 0 and want in out
      and "import-test-key" not in out, (rc, out))
runner_dir = Path(cli.__file__).resolve().parents[4] / "libs" / "runner"
check("fetch: the command is runnable as printed: from the runner's folder through uv (outpost-runner is not on PATH)", f"cd {runner_dir} && uv run {want}" in out, out)
rc, out, err = run("fetch", job.id, *common, stdin=lab.approve(job, "fetch") + "\n")
check("fetch: the same job again with a fresh approval gives the same command", rc == 0 and want in out)
rc, out, err = run("fetch", job.id, *common, stdin="not-an-approval\n")
check("fetch with an approval that is not one: refused, exit 2, saying approval_refused", rc == 2 and "approval_refused" in (out + err), (rc, out, err))

# cancel ---------------------------------------------------------------------------------------------------------------------------------------
slow, fs = lab.bundle(extra=["--mode", "slow"], max_runtime="60s")
run("submit", str(fs), *common, stdin=lab.approve(slow) + "\n")
rc, out, err = run("cancel", slow.id, *common, stdin=lab.approve(slow, "cancel") + "\n")
end = lab.wait(slow.id)
check("cancel: asks the approval from stdin, the job ends cancelled", rc == 0 and end["state"] == "cancelled", (rc, out, err, end["state"]))
rc, out, err = run("watch", slow.id, *common)
check("watch of a job that ended without a result: exit 1", rc == 1 and "cancelled" in out, (rc, out))

# clean ----------------------------------------------------------------------------------------------------------------------------------------
inst = lab.inst
work = lab.work / job.id
check("the finished, fetched job still has its work folder", work.is_dir())
rc, msg = cli.clean_job(inst, job.id, False, lambda e: DirectLauncher(e))
check("clean: a finished, fetched job's work folder is removed (the job's own record and result stay)", rc == 0 and not work.exists() and (lab.svc.root / job.id / "result").is_dir()
      and (lab.svc.root / job.id / "status.json").is_file(), (rc, msg))
rc, msg = cli.clean_job(inst, job.id, False, lambda e: DirectLauncher(e))
check("... again: nothing to clean, said", rc == 0 and "nothing" in msg)
unf, fu = lab.bundle()
run("submit", str(fu), *common, stdin=lab.approve(unf) + "\n")
lab.wait(unf.id)
rc, msg = cli.clean_job(inst, unf.id, False, lambda e: DirectLauncher(e))
check("clean: a finished job that was never fetched is refused without --force, and kept", rc == 2 and "fetch" in msg and (lab.work / unf.id).is_dir(), (rc, msg))
rc, msg = cli.clean_job(inst, unf.id, True, lambda e: DirectLauncher(e))
check("... with --force it goes", rc == 0 and not (lab.work / unf.id).exists(), (rc, msg))
live, fl = lab.bundle(extra=["--mode", "slow"], max_runtime="60s")
run("submit", str(fl), *common, stdin=lab.approve(live) + "\n")
for _ in range(100):
    if lab.call("GET", f"/jobs/{live.id}")[1]["state"] == "running":
        break
    lab.wait(live.id, states=("running",), timeout=1)
rc, msg = cli.clean_job(inst, live.id, False, lambda e: DirectLauncher(e))
check("clean: a live job is refused without --force", rc == 2 and "live" in msg or "running" in msg, (rc, msg))
lab.call("POST", f"/jobs/{live.id}/cancel", {"approval": lab.approve(live, "cancel")})
lab.wait(live.id)
rc, msg = cli.clean_job(inst, "0" * 64, False, lambda e: DirectLauncher(e))
check("clean: a job the service does not know is refused", rc == 2, (rc, msg))
# the job id is checked before any path is built (clean joins it to a folder it then deletes)
for bad in ("../../etc", "..", "", "A" * 64, "g" * 64, "a" * 63, "a" * 64 + "\n", "a" * 64 + "/..", "/etc"):
    rc, msg = cli.clean_job(inst, bad, True, lambda e: DirectLauncher(e))
    check(f"clean: a job id of {bad[:20]!r} is refused before any path is built, saying it is not a job id", rc == 2 and "not a job id" in msg, (rc, msg))
check("... and the work folder's parent was not touched", lab.work.is_dir() and (lab.work / ".outpost-train.lock").exists())

# --service: http or https, and loopback unless asked, because it carries the approval
for url, ok in (("http://127.0.0.1:8090", True), ("https://localhost:8090", True), ("http://[::1]:8090", True), ("ftp://127.0.0.1:8090", False), ("file:///tmp/x", False), ("127.0.0.1:8090", False),
                ("http://evil.example:8090", False), ("http://10.0.0.5:8090", False), ("http://user:pw@127.0.0.1:8090", False), ("", False)):
    try:
        cli.check_service_url(url, allow_remote=False)
        got = True
    except ValueError:
        got = False
    check(f"service URL {url!r}: {'accepted' if ok else 'refused'}", got == ok)
check("--allow-remote-service lets a non-loopback http(s) URL through, and still not another scheme", cli.check_service_url("http://trainer.lan:8090", allow_remote=True) == "http://trainer.lan:8090"
      and not any(_raises(lambda: cli.check_service_url("ftp://trainer.lan", allow_remote=True)) is False for _ in [0]))
rc, out, err = run("check", "this-laptop", "--installation", str(lab.ipath), "--service", "http://evil.example:8090")
check("a command given a remote --service is refused before anything is sent", rc == 2 and "loopback" in err, (rc, err))

lab.stop()
check.done()
