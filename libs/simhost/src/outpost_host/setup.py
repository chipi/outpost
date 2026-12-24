"""Make this machine a host that runs our navigator on Pollen's simulator (RFC-0021 section 4). Run once on a new machine,
safe to run again: each step skips what is already done, prints what it did, and the script stops at the first failure.

    outpost-host setup --dry-run                     # what each step would do; changes nothing
    outpost-host setup                               # Pollen's checkouts under ~/pollen
    outpost-host setup --pollen-dir /work/pollen     # or where they are (or go)
    outpost-host setup --installation FILE           # the installation whose `simulators.pollen` is checked (default: the operator's)

The steps:
  1. tools: git, python3, a C toolchain, cargo, uv. A missing one is printed with the command that installs it on this
     platform and the script stops: system packages are the person's to install (never a system upgrade).
  2. Pollen's microduck and microduck_rl, cloned at the commits in robots/duck/sim/pollen-pins.json (an existing checkout
     at another commit is not moved: that is the person's decision, said and stopped).
  3. mapd built (cargo build -p mapd; duck-sim builds its other daemons itself); the simulator's environment (uv sync).
  4. our patches to duck-sim (robots/duck/sim/patches/duck-sim-sudo-free-down.patch and -ether.patch), our patch to robotd's odometry (its scale by
     speed, robots/duck/sim/patches/robotd-odometry-scale.patch, RFC-0035), our patch to the body server (the simulator's
     touches, robots/duck/sim/patches/body-server-touches.patch: the evaluator's contact, ADR-0029) and our apartment scene in Pollen's tree.
  5. our environments (make sync-robots sync-observatory sync-mission-control).
  6. the installation's `simulators.pollen` (Pollen's two checkouts and cargo_bin): checked, and when it is missing printed as the JSON to add. The installation is
     the operator's file (never written by this script), `--installation FILE` or $OUTPOST_INSTALLATION or ~/.config/outpost/installation.json; there is no host file.
  7. outpost-host check.
The network is used by steps 2, 3 and 5 (clones, crates, wheels) and by the first `duck-sim up` (the walking policy).
Standard library only."""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
from outpost_host.simulator import SUDO_ASK, SUDO_ETHER

PINS = json.loads((ROOT / "robots" / "duck" / "sim" / "pollen-pins.json").read_text())
PATCH = ROOT / "robots" / "duck" / "sim" / "patches" / "duck-sim-sudo-free-down.patch"
ETHER_PATCH = ROOT / "robots" / "duck" / "sim" / "patches" / "duck-sim-sudo-free-ether.patch"
# macOS only: Pollen's configd reads CLOCK_BOOTTIME, which macOS has not (since Pollen's 2026-11-13 wifi-ssh change), so
# duck-sim up cannot build it on a Mac; ours uses CLOCK_MONOTONIC there and leaves Linux as it is
MAC_PATCH = ROOT / "robots" / "duck" / "sim" / "patches" / "configd-macos-clock.patch"
MAC_PATCHED = "robotics-lab's patch, so duck-sim builds on a Mac"
ODOMETRY_PATCH = ROOT / "robots" / "duck" / "sim" / "patches" / "robotd-odometry-scale.patch"
ODOMETRY_PATCHED = "robotics-lab's patch (its RFC-0035, v2)"  # in odometry/src/lib.rs: robotd scales its odometry by speed and adds the sideways step
ODOMETRY_ANY = "robotics-lab's patch (its RFC-0035"            # any version: an older one is taken off (reverse apply) before this one is applied
TOUCH_PATCH = ROOT / "robots" / "duck" / "sim" / "patches" / "body-server-touches.patch"
TOUCH_PATCHED = "robotics-lab's patch, the touches op, v4"     # this repo's version (v2: the contact points, ADR-0033; v3: the probe op; v4: its targets, forces)
TOUCH_ANY = "robotics-lab's patch, the touches op"             # any version: an older one is reverted before this one is applied
SERVER = "src/mjlab_microduck/sim/body_server.py"
DRY = False


INSTALLATION = Path("~/.config/outpost/installation.json")


def pollen_settings(installation: Path) -> dict | None:
    """The installation's `simulators.pollen`, or None when the file is missing or names none."""
    try:
        cfg = (json.loads(installation.read_text()).get("simulators") or {}).get("pollen")
    except (OSError, ValueError):
        return None
    return cfg if isinstance(cfg, dict) and {"microduck", "microduck_rl"} <= set(cfg) else None


def sim_state(installation: Path) -> Path:
    """duck-sim's own state folder as the host service gives it: `<state>/host/duck-pollen/sim`, the installation's `state`, else <data>/state (runfile.layout)."""
    try:
        d = json.loads(installation.read_text())
    except (OSError, ValueError):
        d = {}
    base = d.get("state") or (str(Path(str(d["data"])) / "state") if d.get("data") else None)
    if base is None:
        stop("4 ours", f"{installation} names neither `state` nor `data` (whose state/ folder is the default): the host service keeps duck-sim's files there")
    return Path(os.path.expanduser(str(base))) / "host" / "duck-pollen" / "sim"


def say(step: str, what: str) -> None:
    print(f"[{step}] {what}", flush=True)


def stop(step: str, why: str) -> None:
    print(f"[{step}] STOP: {why}\nHOST-SETUP FAIL", flush=True)
    sys.exit(1)


def run(step: str, cmd: list, cwd: Path | None = None) -> None:
    say(step, ("would run: " if DRY else "run: ") + " ".join(map(str, cmd)) + (f"   (in {cwd})" if cwd else ""))
    if DRY:
        return
    p = subprocess.run([str(c) for c in cmd], cwd=cwd)
    if p.returncode:
        stop(step, f"{cmd[0]} exited {p.returncode}")


def ours_only(git: str, rl: Path) -> bool:
    """Whether microduck_rl's body_server.py is its HEAD's with one of our earlier touches patches applied and nothing else, so
    reverting it to HEAD loses nothing but ours. Each version of the patch is read from this repository's history."""
    import tempfile
    if subprocess.run([git, "-C", rl, "diff", "--cached", "--quiet", "--", SERVER]).returncode:
        return False              # a change staged in the index as well: the revert would lose it
    now = (rl / SERVER).read_text()
    head = subprocess.run([git, "-C", rl, "show", f"HEAD:{SERVER}"], capture_output=True, text=True).stdout
    rel = TOUCH_PATCH.relative_to(ROOT)
    for rev in subprocess.run([git, "-C", ROOT, "log", "--format=%H", "--", rel], capture_output=True, text=True).stdout.split():
        patch = subprocess.run([git, "-C", ROOT, "show", f"{rev}:{rel}"], capture_output=True, text=True)
        if patch.returncode:
            continue
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / SERVER).parent.mkdir(parents=True)
            (Path(d) / SERVER).write_text(head)
            (Path(d) / "p.patch").write_text(patch.stdout)
            if not subprocess.run([git, "apply", "--directory=", "p.patch"], cwd=d, capture_output=True).returncode \
                    and (Path(d) / SERVER).read_text() == now:
                return True
    return False


def revert_older_odometry_patch(git: str, microduck: Path) -> None:
    """Takes an older version of our odometry patch off Pollen's checkout: the version in this repository's history that reverses cleanly
    (`git apply -R --check`), so a checkout with anything else changed in those files is left alone and the step stops."""
    import tempfile
    rel = ODOMETRY_PATCH.relative_to(ROOT)
    for rev in subprocess.run([git, "-C", ROOT, "log", "--format=%H", "--", rel], capture_output=True, text=True).stdout.split():
        patch = subprocess.run([git, "-C", ROOT, "show", f"{rev}:{rel}"], capture_output=True, text=True)
        if patch.returncode or ODOMETRY_PATCHED in patch.stdout:
            continue
        with tempfile.TemporaryDirectory() as d:
            older = Path(d) / "older.patch"
            older.write_text(patch.stdout)
            if not subprocess.run([git, "-C", microduck, "apply", "-R", "--check", older], capture_output=True).returncode:
                say("4 ours", f"robotd's odometry has an older version of our patch (from {rev[:8]}): taking it off, then applying this one")
                run("4 ours", [git, "-C", microduck, "apply", "-R", older])
                return
    stop("4 ours", f"{microduck / 'odometry' / 'src' / 'lib.rs'} has an odometry patch no version of ours reverses: yours to sort out "
                   f"(git -C {microduck} diff)")


def tool(name: str, cargo_bin: Path) -> str | None:
    for d in (None, cargo_bin, Path("/opt/homebrew/bin"), Path.home() / ".local" / "bin"):
        p = shutil.which(name) if d is None else (str(d / name) if (d / name).exists() else None)
        if p:
            return p
    return None


def main(argv=None) -> int:
    global DRY
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--pollen-dir", type=Path, default=Path.home() / "pollen", help="where Pollen's two checkouts are or go")
    ap.add_argument("--installation", type=Path, help="the installation whose `simulators.pollen` is checked (default: $OUTPOST_INSTALLATION, else the operator's)")
    ap.add_argument("--dry-run", action="store_true", help="print what each step would do; change nothing")
    a = ap.parse_args(argv)
    DRY = a.dry_run
    installation = (a.installation or Path(os.environ.get("OUTPOST_INSTALLATION") or INSTALLATION)).expanduser()
    cargo_bin = Path.home() / ".cargo" / "bin"
    print(f"outpost-host setup on {platform.system()} {platform.machine()}" + (" (dry run: nothing is changed)" if DRY else ""), flush=True)

    # 1. tools: checked, never installed
    hc = subprocess.run([sys.executable, "-m", "outpost_host.check"], capture_output=True, text=True)
    missing = [line for line in hc.stdout.splitlines() if line.startswith("FAIL") and " tool " in line]
    for name in ("git", "python3", "cc", "cargo", "uv"):
        p = tool(name, cargo_bin)
        say("1 tools", f"{name}: {p or 'MISSING'}")
    if missing:
        stop("1 tools", "install these first, then run this again:\n  " + "\n  ".join(missing))
    git, cargo, uv = tool("git", cargo_bin), tool("cargo", cargo_bin), tool("uv", cargo_bin)

    # 2. Pollen's checkouts at the pins
    paths = {"microduck": a.pollen_dir / "microduck", "microduck_rl": a.pollen_dir / "microduck_rl"}
    for name, path in paths.items():
        want = PINS[name]["commit"]
        if (path / ".git").exists():
            head = subprocess.run([git, "rev-parse", "HEAD"], cwd=path, capture_output=True, text=True).stdout.strip()
            if head != want:
                stop("2 pollen", f"{path} is at {head[:8]}, the pin is {want[:8]}: moving an existing checkout is yours to "
                                 f"decide (git -C {path} fetch && git -C {path} checkout {want})")
            say("2 pollen", f"{name}: at the pin {want[:8]}, nothing to do")
            continue
        if path.exists() and any(path.iterdir()):
            stop("2 pollen", f"{path} exists and is not a git checkout")
        run("2 pollen", [git, "clone", PINS[name]["url"], path])
        run("2 pollen", [git, "-C", path, "checkout", "--detach", want])

    # 3. mapd built, the simulator's environment
    run("3 build", [cargo, "build", "-p", "mapd"], cwd=paths["microduck"])
    run("3 build", [uv, "sync"], cwd=paths["microduck_rl"])

    # 4. our duck-sim patch and our apartment scene
    script = paths["microduck"] / "scripts" / "duck-sim"
    if script.exists() and SUDO_ASK not in script.read_text():
        say("4 ours", "duck-sim already patched, nothing to do")
    else:
        run("4 ours", [git, "-C", paths["microduck"], "apply", PATCH])
    if script.exists() and SUDO_ETHER not in script.read_text():
        say("4 ours", "duck-sim's radio stop already patched, nothing to do")
    else:
        run("4 ours", [git, "-C", paths["microduck"], "apply", ETHER_PATCH])
    odometry = paths["microduck"] / "odometry" / "src" / "lib.rs"
    if odometry.exists() and ODOMETRY_PATCHED in odometry.read_text():
        say("4 ours", "robotd's odometry scale already patched, nothing to do")
    else:
        if odometry.exists() and ODOMETRY_ANY in odometry.read_text():
            revert_older_odometry_patch(git, paths["microduck"])
        run("4 ours", [git, "-C", paths["microduck"], "apply", ODOMETRY_PATCH])
    if platform.system() == "Darwin":
        clock_file = paths["microduck"] / "configd" / "src" / "wifi_ssh.rs"
        if clock_file.exists() and MAC_PATCHED in clock_file.read_text():
            say("4 ours", "configd's macOS clock already patched, nothing to do")
        else:
            run("4 ours", [git, "-C", paths["microduck"], "apply", MAC_PATCH])
    server = paths["microduck_rl"] / SERVER
    text = server.read_text() if server.exists() else ""
    if TOUCH_PATCHED in text:
        say("4 ours", "the body server already has this version of the touches op, nothing to do")
    else:
        if TOUCH_ANY in text:
            if not ours_only(git, paths["microduck_rl"]):
                stop("4 ours", f"{server} has an older touches patch and other changes: yours to sort out "
                               f"(git -C {paths['microduck_rl']} diff -- {SERVER})")
            say("4 ours", "the body server has an older touches patch and nothing else: reverting it to the pinned file, then applying this one")
            run("4 ours", [git, "-C", paths["microduck_rl"], "checkout", "HEAD", "--", SERVER])
        run("4 ours", [git, "-C", paths["microduck_rl"], "apply", TOUCH_PATCH])
    scene = paths["microduck_rl"] / "src" / "mjlab_microduck" / "robot" / "microduck" / "scene_apartment_backlash.xml"
    if scene.exists():
        say("4 ours", "the apartment scene is there, nothing to do")
    else:
        run("4 ours", [paths["microduck_rl"] / ".venv" / "bin" / "python", ROOT / "robots" / "duck" / "sim" / "apartment_backlash.py",
                       paths["microduck_rl"]], cwd=ROOT)
    # the walking policy, fetched as duck-sim's own policies() fetches it on a first `up` (its seed script, the network): into the folder the host service gives duck-sim
    state = sim_state(installation)
    if (paths["microduck"] / "policies" / "velstand.onnx").exists() or (state / "policies" / "current" / "velstand.onnx").exists():
        say("4 ours", "the walking policy is there, nothing to do")
    else:
        run("4 ours", ["sh", paths["microduck"] / "scripts" / "seed-policies.sh", state / "policies"])

    # 5. our environments
    run("5 ours", ["make", "sync-robots", "sync-observatory", "sync-mission-control", "sync-libs"], cwd=ROOT)

    # 6. the installation's simulators.pollen: the host service reads Pollen's checkouts there. The installation is the operator's file: checked, never written.
    cfg = pollen_settings(installation)
    if cfg and Path(cfg["microduck"]).expanduser() == paths["microduck"] and Path(cfg["microduck_rl"]).expanduser() == paths["microduck_rl"]:
        say("6 installation", f"{installation} names these checkouts in simulators.pollen, nothing to do")
    else:
        add = json.dumps({"simulators": {"pollen": {"microduck": str(paths["microduck"]), "microduck_rl": str(paths["microduck_rl"]), "cargo_bin": str(cargo_bin)}}}, indent=2)
        say("6 installation", f"{installation} {'names other checkouts' if cfg else 'has no `simulators.pollen`'}: add this to it (this script never writes the installation), "
                              f"with an `environments` entry for the duck in `pollen` (docs/wip/W3-MACHINE-STEPS.md):\n{add}")

    # 7. the check
    if DRY:
        say("7 check", f"would run: outpost-host check --installation {installation}")
        print("HOST-SETUP DRY RUN (nothing was changed)", flush=True)
        return 0
    code = subprocess.run([sys.executable, "-m", "outpost_host.check", "--installation", str(installation)]).returncode
    print("HOST-SETUP " + ("PASS" if code == 0 else "FAIL (outpost-host check, above)"), flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
