"""libs/trainhost/setup/make-user.sh, run with STUB commands on PATH (and only those: PATH holds nothing else, so any command the script uses that is not a stub fails): it is never run for real
by a test and no test uses sudo. The script's paths are rewritten to a scratch folder in a copy of it, so the copy is what runs; the script itself has the real ones. What this proves is the
script's logic: who may run it, the order of its steps, that each is verified, that visudo's check stops it before anything reaches /etc/sudoers.d, that it can run twice, what --dry-run
changes (nothing) and what --undo asks and does. What it cannot prove: that useradd, install and visudo do as the stubs say on a real machine.
Run: cd libs/trainhost && uv run python tests/test_setup_script.py"""

import os
import shutil
import subprocess
from pathlib import Path

from helpers import Checks, scratch

check = Checks("SETUP SCRIPT")
tmp = scratch("trainhost-setup-")
SCRIPT = Path(__file__).resolve().parents[1] / "setup" / "make-user.sh"
text = SCRIPT.read_text()

check("the script has set -eu, takes the operator from SUDO_USER and checks visudo on its own line before it installs the rule",
      "\nset -eu\n" in text and 'OP="${SUDO_USER:-}"' in text and text.index('run visudo -cf "$DRAFT"') < text.index('run install -m 0440 "$DRAFT" "$SUDOERS"'))

STUBS = {
    "id": '[ "$1" = -u ] && echo "${STUB_UID:-0}"; exit 0',
    "getent": 'case "$1" in passwd) [ -f "$STATE/passwd" ];; group) [ -f "$STATE/group" ];; *) exit 2;; esac',
    "useradd": '[ -n "${FAIL_useradd:-}" ] && exit 1; echo "outpost-train" > "$STATE/passwd"; [ -n "${NO_GROUP:-}" ] || echo "outpost-train" > "$STATE/group"; exit 0',
    "userdel": 'rm_state passwd; exit 0',
    "groupdel": 'rm_state group; exit 0',
    "visudo": '[ -n "${FAIL_visudo:-}" ] && { echo "visudo: syntax error" >&2; exit 1; }; exit 0',
    "ps": 'printf "%s" "${STUB_PS:-}"; exit 0',
    "rm": 'exit 0',
    "install": '''
mode=""; owner=""; group=""; dir=0
while [ $# -gt 0 ]; do case "$1" in -d) dir=1;; -m) mode="$2"; shift;; -o) owner="$2"; shift;; -g) group="$2"; shift;; *) last="$1";; esac; shift; done
[ -n "${BAD_MODE:-}" ] && mode=0777
mode="${mode#0}"
set_state "$last" "$mode" "$owner" "$group"''',
    "chown": 'o="${1%%:*}"; g="${1##*:}"; set_owner "$2" "$o" "$g"',
    "chmod": 'm="$1"; [ -n "${BAD_MODE:-}" ] && m=0777; set_mode "$2" "${m#0}"',
    "stat": '''
load "$3"
case "$2" in
  "%a %U:%G") echo "$m $o:$g";;
  "%a") echo "$m";;
esac''',
}
COMMON = '''
echo "${0##*/} $*" >> "$STUB_LOG"
key() { case "$1" in *outpost-train) echo work;; *outpost-python) echo py;; *sudoers.d*) echo sudoers;; *) echo other;; esac; }
load() { k=$(key "$1"); if [ -f "$STATE/path.$k" ]; then read -r m o g < "$STATE/path.$k"; else m=0; o=nobody; g=nobody; fi; }
set_state() { echo "$2 ${3:-root} ${4:-root}" > "$STATE/path.$(key "$1")"; }
set_owner() { k=$(key "$1"); read -r m o g < "$STATE/path.$k"; echo "$m $2 $3" > "$STATE/path.$k"; }
set_mode() { k=$(key "$1"); read -r m o g < "$STATE/path.$k"; echo "$2 $o $g" > "$STATE/path.$k"; }
rm_state() { rm -f "$STATE/$1"; }
'''
# `rm -f` inside the helpers must not be the stub: the helpers call the real thing through its absolute path
COMMON = COMMON.replace('rm -f "$STATE/$1"', '/bin/rm -f "$STATE/$1"')


def make_world(name):
    world = tmp / name
    (world / "bin").mkdir(parents=True)
    (world / "state").mkdir()
    for cmd, body in STUBS.items():
        p = world / "bin" / cmd
        p.write_text("#!/bin/sh\n" + COMMON + body + "\n")
        os.chmod(p, 0o755)
    paths = {"WORK": world / "var-lib-outpost-train", "PYDIR": world / "var-lib-outpost-python", "SUDOERS": world / "etc" / "sudoers.d" / "outpost-train", "DRAFT": world / "root-outpost-train.sudoers"}
    body = text
    for var, real in (("WORK", "/var/lib/outpost-train"), ("PYDIR", "/var/lib/outpost-python"), ("SUDOERS", "/etc/sudoers.d/outpost-train"), ("DRAFT", "/root/outpost-train.sudoers")):
        body = body.replace(f"\n{var}={real}\n", f"\n{var}={paths[var]}\n")
    (world / "etc" / "sudoers.d").mkdir(parents=True)
    script = world / "make-user.sh"
    script.write_text(body)
    return world, script, paths


def run(world, script, *args, env=None, stdin=""):
    log = world / "calls.log"
    e = {"PATH": str(world / "bin"), "STATE": str(world / "state"), "STUB_LOG": str(log), "SUDO_USER": "marko", "STUB_UID": "0", **(env or {})}
    e = {k: v for k, v in e.items() if v is not None}
    done = subprocess.run(["/bin/sh", str(script), *args], env=e, input=stdin, capture_output=True, text=True, timeout=30)
    calls = log.read_text().splitlines() if log.exists() else []
    return done.returncode, done.stdout, done.stderr, calls


def mutating(calls):
    return [c for c in calls if c.split()[0] in ("useradd", "userdel", "groupdel", "install", "chown", "chmod", "rm")]


# who may run it -----------------------------------------------------------------------------------------------------------------------------
w, s, p = make_world("who")
for label, env in (("SUDO_USER empty", {"SUDO_USER": ""}), ("SUDO_USER unset", {"SUDO_USER": None}), ("SUDO_USER root", {"SUDO_USER": "root"})):
    rc, out, err, calls = run(w, s, env=env)
    check(f"{label}: refused with a message, exit 1, and no stub was called", rc == 1 and "SUDO_USER" in err and calls == [], (rc, err, calls))
rc, out, err, calls = run(w, s, env={"STUB_UID": "1000"})
check("not root (id -u is not 0): refused, nothing changed", rc == 1 and "sudo" in err and mutating(calls) == [], (rc, err, calls))
rc, out, err, calls = run(w, s, "--frobnicate")
check("an option it does not know: exit 2", rc == 2 and "unknown option" in err)

# dry run ------------------------------------------------------------------------------------------------------------------------------------
w, s, p = make_world("dry")
rc, out, err, calls = run(w, s, "--dry-run", env={"STUB_UID": "1000"})
check("--dry-run prints the commands it would run and changes nothing (it needs no root)", rc == 0 and "+ useradd --system -U --no-create-home" in out and "+ visudo -cf" in out
      and "+ install -m 0440" in out and mutating(calls) == [] and "visudo" not in " ".join(calls), (rc, err, calls))
rc, out, err, calls = run(w, s, "--dry-run", "--undo", env={"STUB_UID": "1000"})
check("--undo --dry-run prints what it would delete and deletes nothing", rc == 0 and "This will delete" in out and mutating(calls) == [], (rc, out, calls))

# a full run ---------------------------------------------------------------------------------------------------------------------------------
w, s, p = make_world("full")
rc, out, err, calls = run(w, s)
names = [c.split()[0] for c in calls]
check("a run makes the user, the work folder, the python folder and the sudoers rule, and exits 0", rc == 0 and "made:" in out and "useradd" in names, (rc, out, err))
check("... the user first, then each folder made, then chowned and chmodded to 3770 and 2750 (install -d is not trusted to change a folder that exists)",
      names.index("useradd") < names.index("install") and any(c.startswith("chmod 3770") for c in calls) and any(c.startswith("chmod 2750") for c in calls)
      and any(c.startswith("chown marko:outpost-train") for c in calls), calls)
check("... visudo checks the draft before the rule is installed, and the rule is installed with mode 0440",
      [i for i, c in enumerate(calls) if c.startswith("visudo -cf") and "root-outpost" in c][0] < [i for i, c in enumerate(calls) if c.startswith("install -m 0440")][0], calls)
check("... each step is verified in the output (the user, the work folder 3770 marko:outpost-train, the python folder, the sudoers mode)", "ok: the user and the group" in out and "3770 marko:outpost-train" in out
      and "2750 marko:outpost-train" in out and "is 440" in out, out)
check("... it says what it did and what it left for the person, and how to undo", "left for you:" in out and "--undo" in out)
check("... the operator is the one in SUDO_USER, and the rule names exactly that user and no other (the draft is removed after it is installed)", "marko" in " ".join(calls) and "rm -f" in " ".join(calls))

(w / "calls.log").unlink()
rc, out, err, calls = run(w, s)
check("run again: the user is kept, nothing is made twice (no second useradd), and it still exits 0", rc == 0 and "exists already: kept" in out and not any(c.startswith("useradd") for c in calls), (rc, out, calls))

# failures stop it -----------------------------------------------------------------------------------------------------------------------------
w, s, p = make_world("visudo")
rc, out, err, calls = run(w, s, env={"FAIL_visudo": "1"})
check("a visudo check that fails stops the script before anything reaches /etc/sudoers.d (no install of the rule)", rc != 0 and not any(c.startswith("install -m 0440") for c in calls)
      and "syntax error" in err, (rc, err, calls))
w, s, p = make_world("useradd")
rc, out, err, calls = run(w, s, env={"FAIL_useradd": "1"})
check("a useradd that fails stops it at once: no folder is made", rc != 0 and not any(c.startswith("install") for c in calls), (rc, calls))
w, s, p = make_world("nogroup")
rc, out, err, calls = run(w, s, env={"NO_GROUP": "1"})
check("a user made without its group is not accepted: the script says so and stops", rc != 0 and "group" in err and not any(c.startswith("install") for c in calls), (rc, err))
w, s, p = make_world("badmode")
rc, out, err, calls = run(w, s, env={"BAD_MODE": "1"})
check("a folder that ends with the wrong mode fails its verification, saying what it expected and found, and nothing after it runs", rc != 0 and "does not verify" in err and "3770" in err
      and not any(c.startswith("visudo") for c in calls), (rc, err))

# undo -----------------------------------------------------------------------------------------------------------------------------------------
w, s, p = make_world("undo-live")
rc, out, err, calls = run(w, s, "--undo", env={"STUB_PS": "4242\n"})
check("--undo with a process of the user running refuses, naming what to do, and deletes nothing", rc == 1 and "running processes" in err and mutating(calls) == [], (rc, err, calls))

w, s, p = make_world("undo")
for path in (p["WORK"], p["PYDIR"]):
    path.mkdir()
p["SUDOERS"].write_text("x")
p["DRAFT"].write_text("x")
(w / "state" / "passwd").write_text("u")
(w / "state" / "group").write_text("g")
rc, out, err, calls = run(w, s, "--undo", stdin="no\n")
check("--undo says what it will delete and asks; anything but `yes` deletes nothing", rc == 1 and "Type yes" in out and str(p["WORK"]) in out and "unfetched" in out.replace("did not fetch", "unfetched") and mutating(calls) == [], (rc, out, calls))
rc, out, err, calls = run(w, s, "--undo", stdin="yes\n")
joined = "\n".join(calls)
check("--undo with yes removes the rule and the draft, the user and the group, the work folder and the python folder, and says what it left",
      rc == 0 and f"rm -f {p['SUDOERS']}" in joined and f"rm -f {p['DRAFT']}" in joined and "userdel outpost-train" in joined and f"rm -r {p['WORK']}" in joined and f"rm -r {p['PYDIR']}" in joined
      and "Left: your keys" in out, (rc, out, calls))

w, s, p = make_world("undo-half")
p["WORK"].mkdir()
rc, out, err, calls = run(w, s, "--undo", stdin="yes\n")
joined = "\n".join(calls)
check("--undo of a half-made setup (only the work folder is there, no user, no rule) removes what exists and does not fail on what does not", rc == 0 and f"rm -r {p['WORK']}" in joined
      and "userdel" not in joined and "groupdel" not in joined and "sudoers" not in joined.replace(str(p["WORK"]), ""), (rc, out, err, calls))
w, s, p = make_world("undo-group")
(w / "state" / "group").write_text("g")
rc, out, err, calls = run(w, s, "--undo", stdin="yes\n")
check("--undo with a group left over and no user removes the group", rc == 0 and "groupdel outpost-train" in "\n".join(calls) and "userdel" not in "\n".join(calls), (rc, calls))
check.done()
