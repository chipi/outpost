"""Self-test of scripts/worktree.py on a made-up checkout: what a fresh one is missing is named, what a drive needs is less, and what is there is not.

    python3 scripts/test_worktree.py"""

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import worktree  # noqa: E402

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        failures.append(name)


def put(path: Path, text: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp) / "here"
    for p in (*worktree.DRIVE, *worktree.LEGO, *worktree.DUCK, "apps/mapping", "apps/workshop"):
        put(root / p / "uv.lock")
        put(root / p / "pyproject.toml", '[project.optional-dependencies]\nmujoco = ["mujoco==3.10.0"]\n' if p == "robots/nxt-shooterbot" else "[project]\n")
    put(root / "robots/a/robot.xml", '<mesh name="m" file="meshes/m.stl"/>')
    put(root / "robots/a/profile.json", '{"localisation": "own_map@1"}')
    (root / "robots/b").mkdir()
    (root / "robots/b/robot.xml").symlink_to("../a/robot.xml")
    put(root / "robots/b/profile.json", "{}")
    put(root / "libs/slam/mapper/Cargo.toml", '[package]\nname = "mapper"\n')
    source = put(root / "libs/slam/mapper/src/main.rs")
    stale = []
    worktree.uv = lambda r, p, *more: type("Done", (), {"returncode": int(p in stale)})()

    gone = dict(worktree.missing(root))
    check("a fresh checkout is missing every environment, the meshes and the mapper", len(gone) == 13 and "robots/a" in gone and "libs/slam/mapper" in gone, gone)
    check("the simulator's extra is asked for where there is one, and nowhere else", worktree.extras(root, "robots/nxt-shooterbot") == ["--extra", "mujoco"] and worktree.extras(root, "libs/runner") == [])
    a, b, duck = (dict(worktree.missing(root, r)) for r in ("a", "b", "duck"))
    check("a drive of a robot that draws its own map needs the mapper", "libs/slam/mapper" in a and "apps/mapping" in a and "apps/workshop" not in a, a)
    check("one of another does not, and needs its model's meshes", "libs/slam/mapper" not in b and "robots/b" in b and "robots/a" not in b, b)
    check("the duck drives without meshes, from its own environment", "robots/duck" in duck and "robots/nxt-shooterbot" not in duck and len(duck) == len(worktree.DRIVE) + 1, duck)

    for p in worktree.projects(root):
        put(root / p / ".venv/bin/python")
    put(root / "robots/a/meshes/m.stl")
    program = put(root / "libs/slam/mapper/target/release/mapper")
    os.utime(source, (1, 1))
    os.utime(root / "libs/slam/mapper/Cargo.toml", (1, 1))
    check("one with all of it is missing nothing", worktree.missing(root) == [], worktree.missing(root))
    stale.append("libs/runner")
    os.utime(program, (0, 0))
    check("an environment behind its lock and a program older than its source are named", [w for w, _ in worktree.missing(root)] == ["libs/runner", "libs/slam/mapper"], worktree.missing(root))

    os.environ["OUTPOST_INSTALLATION"] = str(put(Path(tmp) / "i.json", json.dumps({"robots": {"a": {"registration": str(root / "robots/a/registration.json")},
                                                                                               "duck": {"registration": "/elsewhere/robots/duck/registration.json"}}})))
    check("a robot the installation takes from another checkout is named", worktree.elsewhere(root) == [("duck", "/elsewhere")], worktree.elsewhere(root))
    os.environ["OUTPOST_INSTALLATION"] = "/nonexistent/i.json"
    check("no installation says nothing", worktree.elsewhere(root) == [])

print("FAIL" if failures else "PASS", len(failures))
sys.exit(bool(failures))
