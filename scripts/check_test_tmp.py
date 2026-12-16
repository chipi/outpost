"""The tests' temp-folder guard (the operator's rule: temp files never under /tmp on this machine, a tmpfs with a fixed inode count that one session's test trees
filled on 2026-11-19 and 2026-12-14). Run by `make lint`.

    python3 scripts/check_test_tmp.py [ROOT]

A failure is, in a test file (tests/ folders, test_*.py, corepath.py, sim_*.py, conftest.py):
  - a string that starts at /tmp (`Path("/tmp/x")`, `"/tmp/claude-1000/shots"`): a test's state goes to `tempfile` (which honours $TMPDIR) or to the scratch root
    (libs/runfile/src/runfile/scratch.py: /dev/shm or $TMPDIR, the operator's OUTPOST_SCRATCH over both);
  - the Makefile, whose `export TMPDIR` is what makes every `tempfile.mkdtemp()` without `dir=` land on the disk, not exporting it, or pointing it under /tmp.

Not a failure: `tempfile` called without `dir=` (it reads $TMPDIR, which the Makefile exports for every target; a test run by hand outside make sets TMPDIR itself).
A line that must name /tmp (a test of the lock file's default, a check that a page does not show it) carries `# tmp-ok: why`."""

import re
import sys
from pathlib import Path

SKIP_PARTS = {".venv", "vendor", "node_modules", "__pycache__", ".git"}
TMP_PATH = re.compile(r"""(?:["'`])/tmp(?=[/"'`\s])""")
OK = re.compile(r"#\s*tmp-ok\b")


def is_test_file(path: Path) -> bool:
    return path.suffix == ".py" and ("tests" in path.parts or path.name.startswith(("test_", "sim_")) or path.name in {"corepath.py", "conftest.py"})


def scan(text: str) -> list[tuple[int, str]]:
    """(line number, line) for each test-file line that names a path under /tmp and is not marked `# tmp-ok`."""
    return [(n, line.strip()[:160]) for n, line in enumerate(text.splitlines(), 1) if TMP_PATH.search(line) and not OK.search(line)]


def scan_makefile(text: str) -> list[str]:
    """What is wrong with the Makefile's temp folder: not exported, or under /tmp."""
    out = []
    if not re.search(r"(?m)^export\s+TMPDIR\s*:?=", text):
        out.append("the Makefile does not `export TMPDIR`: a test's tempfile.mkdtemp() would land in /tmp")
    m = re.search(r"(?m)^TEST_TMP\s*\?=\s*(\S+)", text)
    if not m or m.group(1).startswith("/tmp"):
        out.append(f"TEST_TMP is {m.group(1) if m else 'not set'}: it must be a folder on the disk, never under /tmp")
    return out


def main(argv: list[str]) -> int:
    root = Path(argv[1] if len(argv) > 1 else Path(__file__).resolve().parents[1])
    bad = []
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root)
        if SKIP_PARTS & set(rel.parts) or not is_test_file(rel) or rel.name == "test_check_test_tmp.py":      # its fixtures name /tmp
            continue
        bad += [f"{rel}:{n}: {line}" for n, line in scan(path.read_text(errors="replace"))]
    makefile = root / "Makefile"
    if makefile.is_file():
        bad += [f"Makefile: {why}" for why in scan_makefile(makefile.read_text())]
    for b in bad:
        print(b)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
