"""Self-test of outpost-host setup's body-server step (ADR-0033): a body_server.py carrying an older version of our touches patch is
reverted to Pollen's file before this version is applied, only when the patch is all that changed it (`ours_only`). Run on a scratch
git repository holding Pollen's pinned body_server.py, never the host's checkout. Needs a Pollen checkout for that file (skips
without one) and this repository's history (the patch's first version). Run by `make test-touches`.

    cd libs/simhost && uv run python tests/test_setup_touches.py"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RL = Path("/work/pollen/microduck_rl")
from outpost_host import setup as hs
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def git(*args, cwd=None) -> str:
    return subprocess.run(["git", *map(str, args)], cwd=cwd, capture_output=True, text=True, check=True).stdout


if not (RL / hs.SERVER).exists():
    print("HOST-SETUP TOUCHES SKIP: no Pollen checkout at", RL)
    sys.exit(0)

rel = hs.TOUCH_PATCH.relative_to(ROOT)
first = git("-C", ROOT, "log", "--format=%H", "--reverse", "--", rel).split()
if not first:
    print("HOST-SETUP TOUCHES SKIP: no history of", rel, "(a shallow clone)")
    sys.exit(0)
v1 = git("-C", ROOT, "show", f"{first[0]}:{rel}")

tmp = Path(tempfile.mkdtemp(prefix="outpost-host setup-"))
f = tmp / hs.SERVER
f.parent.mkdir(parents=True)
f.write_text(git("-C", RL, "show", f"HEAD:{hs.SERVER}"))
git("init", "-q", cwd=tmp)
git("add", ".", cwd=tmp)
git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "the pin", cwd=tmp)

check("Pollen's own file is not ours to revert", hs.ours_only("git", tmp) is False)
(tmp / "v1.patch").write_text(v1)
git("apply", "v1.patch", cwd=tmp)
(tmp / "v1.patch").unlink()
text = f.read_text()
check("the first version carries the marker of any version, not this one's", hs.TOUCH_ANY in text and hs.TOUCH_PATCHED not in text)
check("must fail: the file with only the first version of our patch is ours to revert", hs.ours_only("git", tmp) is True)
f.write_text(text + "\n# someone's own change\n")
check("must fail: with another change as well, it is not", hs.ours_only("git", tmp) is False)
git("add", hs.SERVER, cwd=tmp)
f.write_text(text)
check("must fail: with another change staged in the index, it is not (the revert resets the index too)", hs.ours_only("git", tmp) is False)
git("reset", "-q", "--", hs.SERVER, cwd=tmp)
check("... and unstaged again, it is", hs.ours_only("git", tmp) is True)
git("checkout", "HEAD", "--", hs.SERVER, cwd=tmp)
applied = subprocess.run(["git", "apply", str(hs.TOUCH_PATCH)], cwd=tmp, capture_output=True, text=True)
check("reverted, this version applies, and its marker is there", applied.returncode == 0 and hs.TOUCH_PATCHED in f.read_text(), applied.stderr)
shutil.rmtree(tmp, ignore_errors=True)

# The odometry patch (RFC-0035): a checkout carrying an older version has it taken off before this one is applied; one whose own lines were changed
# is left alone, the step stops. On a scratch clone of Pollen's pin, from this repository's history.
MD = RL.parent / "microduck"
orel = hs.ODOMETRY_PATCH.relative_to(ROOT)
olds = [r for r in git("-C", ROOT, "log", "--format=%H", "--", orel).split() if hs.ODOMETRY_PATCHED not in git("-C", ROOT, "show", f"{r}:{orel}")]
if MD.exists() and olds:
    clone = Path(tempfile.mkdtemp(prefix="outpost-host setup-")) / "microduck"
    git("clone", "-q", MD, clone)
    git("checkout", "-q", git("-C", MD, "rev-parse", "HEAD").strip(), cwd=clone)
    old_patch = clone.parent / "old.patch"
    old_patch.write_text(git("-C", ROOT, "show", f"{olds[0]}:{orel}"))
    git("apply", old_patch, cwd=clone)
    lib = clone / "odometry" / "src" / "lib.rs"
    check("the older odometry patch carries the marker of any version, not this one's", hs.ODOMETRY_ANY in lib.read_text() and hs.ODOMETRY_PATCHED not in lib.read_text())
    hs.revert_older_odometry_patch("git", clone)
    check("taken off, Pollen's files are as pinned", git("status", "--short", cwd=clone) == "")
    applied = subprocess.run(["git", "apply", str(hs.ODOMETRY_PATCH)], cwd=clone, capture_output=True, text=True)
    check("this version then applies, and its marker is there", applied.returncode == 0 and hs.ODOMETRY_PATCHED in lib.read_text(), applied.stderr)
    git("checkout", "-q", "--", ".", cwd=clone)
    git("apply", old_patch, cwd=clone)
    lib.write_text(lib.read_text().replace("pub struct ScaleBySpeed {", "pub struct ScaleBySpeed { // someone's own change", 1))
    try:
        hs.revert_older_odometry_patch("git", clone)
        check("must fail: an older patch whose own lines were changed since is not taken off, the step stops", False)
    except SystemExit:
        check("must fail: an older patch whose own lines were changed since is not taken off, the step stops", True)
    shutil.rmtree(clone.parent, ignore_errors=True)
else:
    print("SKIP the odometry upgrade: no Pollen checkout, or no older version in the history")

print("HOST-SETUP TOUCHES", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
