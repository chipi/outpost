"""Self-test of scripts/pre-commit: in a temporary git repo with the hook installed, a staged Markdown file that fails the lint, a staged file with an old
name, and a bad file that is staged while its working copy is fixed all stop the commit; a clean file, and a bad file that is not staged, do not.
Run by `make check-boundaries`.

    python3 scripts/test_pre_commit.py"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


with tempfile.TemporaryDirectory() as tmp:
    repo = Path(tmp)

    def git(*args) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args], capture_output=True, text=True)

    def commit(name: str, text: str, stage: bool = True) -> subprocess.CompletedProcess:
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)
        if stage:
            git("add", name)
        return git("commit", "-m", "t")

    git("init", "-q")
    (repo / "scripts").mkdir()
    for f in ("scripts/check_names.py", "scripts/pre-commit", ".markdownlint.json"):
        shutil.copy(ROOT / f, repo / f)
    git("add", ".")
    check("the hook script itself is not a commit it can stop (hook not installed yet)", git("commit", "-m", "base").returncode == 0)
    hook = repo / ".git" / "hooks" / "pre-commit"
    shutil.copy(ROOT / "scripts" / "pre-commit", hook)
    hook.chmod(0o755)

    r = commit("docs/bad.md", "# T\n\n" + "word " * 40 + "\n")
    check("must fail: a staged Markdown file with a line over 100 columns stops the commit", r.returncode != 0 and "MD013" in r.stdout + r.stderr, (r.stdout + r.stderr)[-300:])
    git("reset", "-q", "--hard")
    r = commit("apps/x/a.py", 'import os\nos.environ.get("ROBOTICS_LAB_FOO")\n')
    check("must fail: a staged file with an old environment variable stops the commit", r.returncode != 0 and "ROBOTICS_LAB_FOO" in r.stdout + r.stderr, (r.stdout + r.stderr)[-300:])
    git("reset", "-q", "--hard")
    git("clean", "-fdq")
    (repo / "docs").mkdir(exist_ok=True)
    (repo / "docs/fixed.md").write_text("# T\n\n" + "word " * 40 + "\n")
    git("add", "docs/fixed.md")
    (repo / "docs/fixed.md").write_text("# T\n\nshort\n")
    r = git("commit", "-m", "t")
    check("must fail: what is staged is read, not the working copy fixed after staging", r.returncode != 0 and "MD013" in r.stdout + r.stderr, (r.stdout + r.stderr)[-300:])
    git("reset", "-q", "--hard")
    git("clean", "-fdq")
    r = commit("docs/ok.md", "# T\n\nshort\n")
    check("a clean Markdown file commits", r.returncode == 0, (r.stdout + r.stderr)[-300:])
    (repo / "docs/untracked-bad.md").write_text("# T\n\n" + "word " * 40 + "\n")
    r = commit("apps/x/b.py", "x = 1\n")
    check("a bad file that is not staged does not stop the commit", r.returncode == 0, (r.stdout + r.stderr)[-300:])

if failures:
    print(f"FAIL test_pre_commit: {len(failures)} failed: {failures}")
    sys.exit(1)
print("PASS test_pre_commit")
