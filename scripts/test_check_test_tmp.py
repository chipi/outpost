"""Self-test of scripts/check_test_tmp.py: what it flags and what it leaves alone. Run by `make lint`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_test_tmp as c  # noqa: E402

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


for bad in ('SHOTS = Path("/tmp/claude-1000/replay")', "p = '/tmp/x.json'", 'Path("/tmp")', 'run(["cat", "/tmp/out.log"])'):
    check("flags " + bad, [n for n, _ in c.scan(bad)] == [1], bad)
for good in ("tmp = Path(tempfile.mkdtemp(prefix='a-'))", 'Path(tempfile.gettempdir()) / "shots"', 'root = Path("/dev/shm")', 'u = "http://h/tmp/x"',
             'x = "/tmpl/a"', 'r.stdout == "/tmp/robotics-lab-sim.lock"  # tmp-ok: the lock file\'s default is the thing tested'):
    check("leaves " + good, c.scan(good) == [], good)
check("a hit keeps its line number", [n for n, _ in c.scan('a = 1\nb = 2\nc = "/tmp/z"\n')] == [3])
check("the test files are the tests' folders, test_*.py and the stack's own", all(c.is_test_file(Path(p)) for p in
      ("apps/x/tests/helpers.py", "libs/y/tests/sub/a.py", "scripts/test_deploy.py", "apps/mission-control/tests/corepath.py", "libs/runner/tests/sim_evaluation.py")))
check("the sources are not", not any(c.is_test_file(Path(p)) for p in ("libs/runfile/src/runfile/scratch.py", "scripts/deploy.py")))
good_makefile = "TEST_TMP       ?= $(HOME)/.cache/robotics-lab-tests\nexport TMPDIR  := $(TEST_TMP)\n"
check("a Makefile that exports TMPDIR to a disk folder is clean", c.scan_makefile(good_makefile) == [])
check("a Makefile that does not export TMPDIR is flagged", len(c.scan_makefile("TEST_TMP ?= $(HOME)/.cache/x\n")) == 1)
check("a Makefile whose TEST_TMP is under /tmp is flagged", len(c.scan_makefile("TEST_TMP ?= /tmp/x\nexport TMPDIR := $(TEST_TMP)\n")) == 1)
print("test_check_test_tmp " + ("FAIL " + ", ".join(failures) if failures else "PASS"))
sys.exit(1 if failures else 0)
