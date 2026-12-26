"""Write the example job's spec.json (RFC-0057 step 5) for a commit of a repository that holds this folder: the commit, the repository's URL and the lock's sha256 are read from git, never
typed. `outpost-learn job make --spec spec.json --out DIR` turns it into the job bundle.

    python libs/trainhost/example/make_spec.py [--out spec.json] [--repo URL] [--commit SHA] [--allow-unpushed]

The trainer service clones the repository, so the commit must be where it can fetch it: a commit that is on a remote branch (checked), or, with --allow-unpushed and a --repo that is a path
or a file:// URL on this machine, one that is not. Nothing is written over an existing file.
"""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENTRY_DIR = "libs/trainhost/example"


def git(root: Path, *args) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout.strip()


def build_spec(repo: str, commit: str, lock_sha256: str, steps: int = 300) -> dict:
    return {"job": 1, "trainer": "this-laptop",
            "recipe": {"repo": repo, "commit": commit, "entry": f"{ENTRY_DIR}/train.py", "smoke_entry": f"{ENTRY_DIR}/smoke.py", "environment": {"lock_sha256": lock_sha256},
                       "args": {"template": {"seed": "--seed", "checkpoint_interval": "--ckpt-every", "out_dir": "--out"}, "extra": ["--steps", str(steps)]}},
            "checkpoint_interval": 100, "seed": 1, "max_runtime": "5m", "smoke_runtime": "1m", "out_dir": "out", "attempt": 1,
            "requirements": {"accelerator": "none", "memory_gb": 1}, "gates": ["smoke"]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=Path("spec.json"))
    ap.add_argument("--repo", help="the repository the trainer clones (default: this checkout's `origin`)")
    ap.add_argument("--commit", help="the commit (default: HEAD)")
    ap.add_argument("--allow-unpushed", action="store_true", help="the commit need not be on a remote branch (for a --repo on this machine)")
    ap.add_argument("--root", type=Path, default=HERE.parents[2], help="the checkout holding libs/trainhost/example (default: this one)")
    a = ap.parse_args(argv)
    try:
        commit = git(a.root, "rev-parse", a.commit or "HEAD")
        repo = a.repo or git(a.root, "remote", "get-url", "origin")
        if git(a.root, "status", "--porcelain", "--", ENTRY_DIR):
            print(f"make_spec: {ENTRY_DIR} has changes that are not committed: the trainer clones the commit, not your folder", file=sys.stderr)
            return 2
        if not a.allow_unpushed and not git(a.root, "branch", "-r", "--contains", commit):
            print(f"make_spec: commit {commit[:12]} is on no remote branch, so the trainer cannot clone it from {repo}: push it, or use --allow-unpushed with a --repo on this machine", file=sys.stderr)
            return 2
        lock = hashlib.sha256(subprocess.run(["git", "-C", str(a.root), "show", f"{commit}:{ENTRY_DIR}/uv.lock"], check=True, capture_output=True).stdout).hexdigest()
    except subprocess.CalledProcessError as e:
        print(f"make_spec: git said: {(e.stderr or b'').decode().strip() if isinstance(e.stderr, bytes) else (e.stderr or '').strip()}", file=sys.stderr)
        return 2
    if a.out.exists():
        print(f"make_spec: {a.out} exists: not written over", file=sys.stderr)
        return 2
    a.out.write_text(json.dumps(build_spec(repo, commit, lock), indent=2) + "\n")
    print(f"wrote {a.out}: repo {repo}, commit {commit}, lock {lock[:12]}...")
    return 0


if __name__ == "__main__":
    sys.exit(main())
