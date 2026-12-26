"""The installation's `trainers` and `train_service` (RFC-0057 section 3): one entry per place that can train, parsed as `environments` are: unknown keys
refused, one entry per name, an ssh entry names its host, user, key file and known_hosts by absolute path, a secret-looking string anywhere refused, the
window keys (keep_clear, ends_before, setup_min, teardown_min) in a fixed form. The key itself never goes in the file. Nothing here reaches a machine.
Run: cd libs/runfile && uv run python tests/test_trainers.py"""

import atexit
import json
import os
import shutil
import tempfile
from pathlib import Path

from helpers import Checks
from runfile import installation as I

check = Checks("TRAINERS")
tmp = Path(tempfile.mkdtemp(prefix="trainers-"))
atexit.register(shutil.rmtree, tmp, True)
home = Path(os.path.expanduser("~"))


def load(d, name="installation.json"):
    p = tmp / name
    p.write_text(json.dumps({"installation": 1, **d}))
    return I.load(p)


LAPTOP = {"name": "this-laptop", "kind": "local", "accelerator": "none", "memory_gb": 16, "run_as": "outpost-train", "python": "/opt/outpost-train/venv/bin/python"}
RENTED = {"name": "rented-a100", "kind": "ssh", "rate_usd_per_h": 1.8, "accelerator": "cuda", "memory_gb": 80, "host": "gpu.example.net", "user": "ubuntu",
          "key_file": "/home/you/.config/outpost/rented-a100.key", "known_hosts": "/home/you/.config/outpost/rented-a100.hosts"}
FRIEND = {"name": "friend-colab", "kind": "manual", "owner": "a-friend", "accelerator": "cuda", "memory_gb": 16, "max_runtime": "12h"}
DGX = {"name": "dgx", "kind": "ssh", "accelerator": "cuda", "memory_gb": 64, "host": "dgx.example.test", "user": "robotics", "key_file": "~/keys/dgx.key",
       "known_hosts": "~/keys/dgx.hosts", "keep_clear": ["23:45-03:00"], "ends_before": "23:20", "setup_min": 2, "teardown_min": 8, "owner": "the homelab"}

inst = load({"trainers": [LAPTOP, RENTED, FRIEND, DGX], "train_service": "http://127.0.0.1:8090"})
check("trainers: a tuple of frozen entries, in the file's order", [t.name for t in inst.trainers] == ["this-laptop", "rented-a100", "friend-colab", "dgx"]
      and isinstance(inst.trainers, tuple))
laptop, rented, friend, dgx = inst.trainers
check("a local entry: kind, accelerator, memory; no ssh fields, no window", (laptop.kind, laptop.accelerator, laptop.memory_gb) == ("local", "none", 16)
      and laptop.host is None and laptop.keep_clear == () and laptop.ends_before is None and laptop.setup_min == 0 and laptop.teardown_min == 0, laptop)
check("an ssh entry: host, user, key_file and known_hosts, the rate", (rented.host, rented.user, rented.key_file, rented.known_hosts, rented.rate_usd_per_h)
      == ("gpu.example.net", "ubuntu", Path("/home/you/.config/outpost/rented-a100.key"), Path("/home/you/.config/outpost/rented-a100.hosts"), 1.8), rented)
check("a manual entry: owner and max_runtime as written", friend.owner == "a-friend" and friend.max_runtime == "12h" and friend.kind == "manual", friend)
check("the window keys: keep_clear, ends_before, setup_min, teardown_min; ~ expanded in paths", dgx.keep_clear == ("23:45-03:00",) and dgx.ends_before == "23:20"
      and (dgx.setup_min, dgx.teardown_min) == (2, 8) and dgx.key_file == home / "keys/dgx.key", dgx)
check("inst.trainer(name) finds an entry, None for another", inst.trainer("dgx") is dgx and inst.trainer("nope") is None)
check("train_service is the URL as written", inst.train_service == "http://127.0.0.1:8090")
check("a local entry's run-as keys: the user, the python, and the work folder (default /var/lib/outpost-train)", (laptop.run_as, laptop.python, laptop.work)
      == ("outpost-train", Path("/opt/outpost-train/venv/bin/python"), Path("/var/lib/outpost-train")), laptop)
w = load({"trainers": [{**LAPTOP, "work": "~/outpost-work"}]}, "w.json").trainers[0]
check("work: an absolute path, ~ expanded; ssh and manual entries have none of the three", w.work == home / "outpost-work" and (rented.run_as, rented.python, rented.work) == (None, None, None)
      and (friend.run_as, friend.python, friend.work) == (None, None, None))
bare = load({}, "bare.json")
check("absent: no trainers, no service", bare.trainers == () and bare.train_service is None and bare.trainer("x") is None)
try:
    laptop.name = "x"
    check("an entry is frozen", False)
except Exception:
    check("an entry is frozen", True)


def refused(d, said, name="bad.json"):
    try:
        load(d, name)
        return False, "accepted"
    except I.InstallationError as e:
        return said in str(e) and name in str(e), str(e)


def t(**kw):
    return {"trainers": [{**LAPTOP, **kw}]}


for label, d, said in [
        ("trainers not a list", {"trainers": {}}, "'trainers' must be a list"),
        ("an entry not an object", {"trainers": ["x"]}, "trainers[0] must be an object"),
        ("an unknown key", t(gpu="a100"), "unknown keys ['gpu']"),
        ("a name with capitals", t(name="This-Laptop"), "name"),
        ("a name with a space", t(name="my laptop"), "name"),
        ("a name starting with a hyphen", t(name="-x"), "name"),
        ("no name", {"trainers": [{k: v for k, v in LAPTOP.items() if k != "name"}]}, "name"),
        ("two entries of one name", {"trainers": [LAPTOP, LAPTOP]}, "a second entry for trainer 'this-laptop'"),
        ("a kind that is none of the three", t(kind="slurm"), "kind"),
        ("no accelerator", {"trainers": [{k: v for k, v in LAPTOP.items() if k != "accelerator"}]}, "accelerator"),
        ("an accelerator that is not cuda or none", t(accelerator="tpu"), "accelerator"),
        ("memory_gb zero", t(memory_gb=0), "memory_gb"),
        ("memory_gb a boolean", t(memory_gb=True), "memory_gb"),
        ("no memory_gb", {"trainers": [{k: v for k, v in LAPTOP.items() if k != "memory_gb"}]}, "memory_gb"),
        ("a negative rate", t(rate_usd_per_h=-1), "rate_usd_per_h"),
        ("max_runtime in two units", t(max_runtime="3h30m"), "max_runtime"),
        ("max_runtime of zero", t(max_runtime="0m"), "max_runtime"),
        ("an empty owner", t(owner=""), "owner"),
        ("ssh with no host", {"trainers": [{k: v for k, v in RENTED.items() if k != "host"}]}, "host"),
        ("ssh with no key_file", {"trainers": [{k: v for k, v in RENTED.items() if k != "key_file"}]}, "key_file"),
        ("ssh with no known_hosts", {"trainers": [{k: v for k, v in RENTED.items() if k != "known_hosts"}]}, "known_hosts"),
        ("ssh with no user", {"trainers": [{k: v for k, v in RENTED.items() if k != "user"}]}, "user"),
        ("a relative key_file", {"trainers": [{**RENTED, "key_file": "rented.key"}]}, "key_file must be an absolute path"),
        ("a relative known_hosts", {"trainers": [{**RENTED, "known_hosts": "hosts"}]}, "known_hosts must be an absolute path"),
        ("a host that is an ssh option", {"trainers": [{**RENTED, "host": "-oProxyCommand=x"}]}, "host"),
        ("a host with a user in it", {"trainers": [{**RENTED, "host": "root@gpu.example.net"}]}, "host"),
        ("a user that is an ssh option", {"trainers": [{**RENTED, "user": "-l"}]}, "user"),
        ("ssh fields on a local entry", t(host="gpu.example.net"), "host belongs to an ssh entry"),
        ("a key_file on a manual entry", {"trainers": [{**FRIEND, "key_file": "/a/b"}]}, "key_file belongs to an ssh entry"),
        ("a keep_clear not a list", t(keep_clear="23:45-03:00"), "keep_clear"),
        ("a keep_clear span in the wrong form", t(keep_clear=["2345-0300"]), "keep_clear"),
        ("a keep_clear span with an hour of 24", t(keep_clear=["24:00-03:00"]), "keep_clear"),
        ("an empty keep_clear span", t(keep_clear=["03:00-03:00"]), "keep_clear"),
        ("an ends_before with a zone", t(ends_before="23:20Z"), "ends_before"),
        ("an ends_before of 25:00", t(ends_before="25:00"), "ends_before"),
        ("a negative setup_min", t(setup_min=-1), "setup_min"),
        ("a fractional teardown_min", t(teardown_min=1.5), "teardown_min"),
        ("a secret in owner (an sk- key)", t(owner="s" + "k-abcdefghijklmnopqrstuvwxyz123456"), "looks like a secret"),
        ("a private key in an entry", {"trainers": [{**RENTED, "host": "-----BEGIN " + "OPENSSH PRIVATE" + " KEY-----"}]}, "looks like a secret"),
        ("a GitHub token in an entry", t(owner="gh" + "p_abcdefghijklmnopqrstuvwxyz0123456789"), "looks like a secret"),
        ("an AWS key id in an entry", t(owner="AKI" + "AABCDEFGHIJKLMNOP"), "looks like a secret"),
        ("train_service not a URL", {"train_service": "localhost:8090"}, "train_service"),
        ("train_service with a password", {"train_service": "http://u:p@127.0.0.1:8090"}, "train_service"),
        ("train_service with a query", {"train_service": "http://127.0.0.1:8090/?token=x"}, "train_service"),
        ("train_service with no port", {"train_service": "http://127.0.0.1"}, "train_service"),
        ("a local entry with no run_as (there is no way to run a recipe as the operator)", {"trainers": [{k: v for k, v in LAPTOP.items() if k != "run_as"}]}, "run_as"),
        ("a local entry with no python", {"trainers": [{k: v for k, v in LAPTOP.items() if k != "python"}]}, "python"),
        ("a relative python", t(python="venv/bin/python"), "python must be an absolute path"),
        ("a run_as that is not a login name", t(run_as="-oProxy"), "needs run_as, the login name"),
        ("a run_as with a trailing newline (a `$` anchor lets it through)", t(run_as="outpost-train\n"), "needs run_as, the login name"),
        ("a run_as with a space", t(run_as="out post"), "needs run_as, the login name"),
        ("a run_as of root", t(run_as="root"), "run_as"),
        ("two local entries with one run_as user", {"trainers": [LAPTOP, {**LAPTOP, "name": "second"}]}, "run_as 'outpost-train' is another entry's"),
        ("a relative work folder", t(work="work"), "work must be an absolute path"),
        ("run_as on an ssh entry", {"trainers": [{**RENTED, "run_as": "x"}]}, "belongs to a local entry"),
        ("python on a manual entry", {"trainers": [{**FRIEND, "python": "/usr/bin/python3"}]}, "belongs to a local entry"),
        ("a launcher key (the test launcher is not configurable)", t(launcher="direct"), "unknown keys"),
        ("a sudo key", t(sudo="/usr/bin/sudo"), "unknown keys"),
        ("a relative approval_key_file", {"approval_key_file": "approval.key"}, "approval_key_file must be an absolute path"),
        ("an empty approval_key_file", {"approval_key_file": ""}, "approval_key_file"),
        ("an approval_key_file that is the import_key_file", {"import_key_file": "/k/one.key", "approval_key_file": "/k/one.key"}, "the same file"),
        ("... spelled another way (~ and a dot segment)", {"import_key_file": "~/k/one.key", "approval_key_file": str(home / "k" / "x" / ".." / "one.key")}, "the same file")]:
    got = refused(d, said)
    check(f"refused, saying why: {label}", *got)

ak = load({"approval_key_file": "~/.config/outpost/approval.key"}, "ak.json")
check("approval_key_file: a path, ~ expanded; absent: None", ak.approval_key_file == home / ".config/outpost/approval.key" and bare.approval_key_file is None, ak.approval_key_file)

check.done()
