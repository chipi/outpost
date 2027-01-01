"""What a fresh git worktree needs before anything runs in it, in one place: each project's environment from its lock, the LEGO robots' meshes, and the built
mapper. Git holds none of them, and a drive without one failed minutes later, in the host service (2027-01-01: five drives in a row).

    python3 scripts/worktree.py check                 read only, seconds: what is missing or out of date; exit 1 when something is
    python3 scripts/worktree.py check --drive ROBOT   only what a simulated drive of ROBOT starts
    python3 scripts/worktree.py setup                 makes what the check finds missing, then checks again

It finds the projects by their uv.lock and the built programs by their Cargo.toml, so a new one needs no line here. The check also says when the
installation this shell would use takes a robot from another checkout: a command run here would then drive that one's. Not covered: the duck's simulator,
which every worktree shares (`outpost-host check`), and Playwright's browser."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DRIVE = ("apps/mission-control", "apps/observatory", "libs/simhost", "libs/runner", "libs/navcore")      # every simulated robot's
LEGO, DUCK = ("libs/legoconnect", "robots/nxt-shooterbot"), ("robots/duck",)
OWN_MAP = "own_map@"                # a profile that names this localisation starts the mapper too


def projects(root: Path) -> list:
    return sorted(str(p.parent.relative_to(root)) for g in ("apps", "libs", "robots") for p in (root / g).glob("*/uv.lock"))


def extras(root: Path, project: str) -> list:
    """The simulator is an extra of its project: without it the environment looks whole and no robot comes up."""
    return ["--extra", "mujoco"] if re.search(r"^mujoco *=", (root / project / "pyproject.toml").read_text(), re.M) else []


def crates(root: Path) -> list:
    return sorted(str(p.parent.relative_to(root)) for p in (root / "libs").glob("*/*/Cargo.toml"))


def cargo() -> str:
    return shutil.which("cargo") or str(Path.home() / ".cargo" / "bin" / "cargo")


def uv(root: Path, project: str, *more) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    return subprocess.run(["uv", "sync", "--frozen", "--quiet", *extras(root, project), *more], cwd=root / project, capture_output=True, text=True, env=env)


def environment(root: Path, project: str) -> str | None:
    if not (root / project / ".venv" / "bin" / "python").exists():
        return "no environment"
    return None if uv(root, project, "--check").returncode == 0 else "its environment is not what its lock says"


def meshes(root: Path, robot: str) -> str | None:
    model = (root / "robots" / robot / "robot.xml").resolve()       # a robot may use another's model
    if not model.is_file():
        return None
    gone = [f for f in re.findall(r'<mesh [^>]*file="([^"]+)"', model.read_text()) if not any((model.parent / d / f).is_file() for d in ("", "meshes"))]
    return f"{len(gone)} meshes of its model are missing, {gone[0]} first" if gone else None


def built(root: Path, crate: str) -> str | None:
    folder = root / crate
    name = re.search(r'^name *= *"([^"]+)"', (folder / "Cargo.toml").read_text(), re.M)[1]
    program = folder / "target" / "release" / name
    if not program.is_file():
        return "not built"
    newest = max(p.stat().st_mtime for p in [folder / "Cargo.toml", *(folder / "src").rglob("*.rs")])
    return "older than its source" if program.stat().st_mtime < newest else None


def wanted(root: Path, robot: str | None) -> tuple:
    """(projects, robots whose meshes are needed, crates): all of them, or what a simulated drive of `robot` starts. The duck drives without meshes: its are for the pages."""
    have = projects(root)
    lego = sorted(p.parent.name for p in (root / "robots").glob("*/robot.xml") if p.parent.name != "duck")
    if robot is None:
        return have, lego, crates(root)
    profile = root / "robots" / robot / "profile.json"
    own = profile.is_file() and OWN_MAP in profile.read_text()
    need = [*DRIVE, *(DUCK if robot == "duck" else LEGO), *(("apps/mapping",) if own else ())]
    return [p for p in need if p in have], [] if robot == "duck" else [robot], crates(root) if own else []


def missing(root: Path, robot: str | None = None) -> list:
    """[(what, what is wrong with it)]"""
    envs, bodies, programs = wanted(root, robot)
    return [(what, why) for what, why in [*((p, environment(root, p)) for p in envs), *((f"robots/{r}", meshes(root, r)) for r in bodies),
                                          *((c, built(root, c)) for c in programs)] if why]


def elsewhere(root: Path) -> list:
    """[(robot, its checkout)]: the robots the installation takes from another checkout than this one."""
    path = Path(os.environ.get("OUTPOST_INSTALLATION") or "~/.config/outpost/installation.json").expanduser()
    try:
        robots = json.loads(path.read_text()).get("robots") or {}
    except (OSError, ValueError):
        return []
    at = [(r, Path(v["registration"]).expanduser().resolve()) for r, v in robots.items() if isinstance(v, dict) and v.get("registration")]
    return [(r, str(p.parents[2])) for r, p in at if len(p.parents) > 2 and not p.is_relative_to(root.resolve())]


def setup(root: Path) -> bool:
    envs, bodies, programs = wanted(root, None)
    ok = True

    def step(what: str, done: subprocess.CompletedProcess) -> None:
        nonlocal ok
        ok = ok and done.returncode == 0
        print(("ok   " if done.returncode == 0 else "FAIL ") + what + ("" if done.returncode == 0 else "\n" + (done.stderr or done.stdout or "").strip()), flush=True)
    for p in envs:
        if environment(root, p):
            step(p, uv(root, p))
    if any(meshes(root, r) for r in bodies):
        step("the LEGO robots' meshes", subprocess.run(["make", "--no-print-directory", "ldraw-fetch", "build-robot", "ROBOT=lego"], cwd=root, capture_output=True, text=True))
    for c in programs:
        if built(root, c):
            step(c, subprocess.run([cargo(), "build", "--release", "--locked"], cwd=root / c, capture_output=True, text=True))
    return ok


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("verb", choices=("check", "setup"))
    ap.add_argument("--drive", metavar="ROBOT")
    ap.add_argument("--root", type=Path, default=ROOT)
    a = ap.parse_args(argv)
    done = setup(a.root) if a.verb == "setup" else True
    gone = missing(a.root, a.drive)
    for robot, checkout in elsewhere(a.root) if a.drive is None else []:
        print(f"NOTE the installation takes {robot} from {checkout}, not from here: name another with OUTPOST_INSTALLATION before a drive by hand")
    for what, why in gone:
        print(f"MISSING {what}: {why}")
    if gone or not done:
        print("worktree FAIL" + ("" if a.verb == "setup" else ": `make worktree-setup` makes them"))
        return 1
    print("worktree PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
