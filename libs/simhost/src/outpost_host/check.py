"""Is this machine a host that runs our navigator on Pollen's simulator (RFC-0021 section 4)? One line per requirement,
PASS, FAIL (with what to do) or NOT RUN, then HOST-CHECK PASS or FAIL. Installs nothing, changes nothing.

    outpost-host check                         # the installation from $OUTPOST_INSTALLATION, else ~/.config/outpost/installation.json
    outpost-host check --installation FILE

Pollen's checkouts are the installation's `simulators.pollen` (`microduck`, `microduck_rl`, `cargo_bin`); the duck's simulator state is the host service's, in
`<installation.state>/host/duck-pollen/sim`. There is no host file.

Standard library only, so it runs with the system python3 before any of our environments exist (Linux and macOS).
Not checked: the simulator's real-time factor (it needs the simulator up: step 4's course run measures it)."""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
import outpost_host

PINS = ROOT / "robots" / "duck" / "sim" / "pollen-pins.json"
# What a host may carry on top of Pollen's commits: our duck-sim patch, our odometry patch (robotd scales its odometry by speed:
# three files, RFC-0035), on macOS our configd clock patch, our body-server touches patch, and our apartment scene written into
# Pollen's tree (robots/duck/sim/apartment_backlash.py). Anything else is a local change the pins do not describe.
ALLOWED = {"microduck": {" M scripts/duck-sim", " M odometry/src/lib.rs", " M robotd-params/src/lib.rs", " M robotd/src/main.rs"} | ({" M configd/src/wifi_ssh.rs"} if platform.system() == "Darwin" else set()),
           "microduck_rl": {"?? src/mjlab_microduck/robot/microduck/scene_apartment_backlash.xml", " M src/mjlab_microduck/sim/body_server.py"}}
TOUCH_PATCH = ROOT / "robots" / "duck" / "sim" / "patches" / "body-server-touches.patch"
TOUCH_MARK = re.compile(r"robotics-lab's patch, the touches op, (v\d+)")


ODOMETRY_PATCH = ROOT / "robots" / "duck" / "sim" / "patches" / "robotd-odometry-scale.patch"
ODOMETRY_MARK = re.compile(r"robotics-lab's patch \(its RFC-0035, v\d+\)")


def odometry_patch(microduck: Path) -> tuple:
    """(PASS or FAIL, name, what to do): robotd's odometry carries this repository's version of our patch. An older one starts, and drops the whole [odometry] table it does not
    know in full, so the duck's own distance reads 10 % long and nothing says so but its log (svc-1, 2026-12-26 to 31)."""
    want = ODOMETRY_MARK.search(ODOMETRY_PATCH.read_text())
    if not want:
        raise SystemExit(f"{ODOMETRY_PATCH} names no version of the odometry patch")
    lib = microduck / "odometry" / "src" / "lib.rs"
    text = lib.read_text() if lib.exists() else ""
    name = "robotd's odometry has our scale by speed, in this version (RFC-0035)"
    if want.group(0) in text:
        return "PASS", name, ""
    older = "robotics-lab's patch (its RFC-0035" in text
    return "FAIL", name, ("an older version, which ignores the settings we write" if older else f"{lib} is not patched") + ": outpost-host setup applies it"


def touches_version() -> str:
    """The version of the touches patch this repository carries, read from the patch itself (the one outpost-host setup applies), so the check
    cannot ask for a version the setup does not apply."""
    found = TOUCH_MARK.search(TOUCH_PATCH.read_text())
    if not found:
        raise SystemExit(f"{TOUCH_PATCH} names no version of the touches op")
    return found.group(1)


INSTALL = {   # how a missing tool is installed, per platform: printed, never run (a system package is the person's)
    "Linux-arch": {"git": "sudo pacman -S git", "cc": "sudo pacman -S base-devel", "python3": "sudo pacman -S python",
                   "cargo": "curl https://sh.rustup.rs -sSf | sh   (rustup)", "uv": "curl -LsSf https://astral.sh/uv/install.sh | sh"},
    "Linux-debian": {"git": "sudo apt install git", "cc": "sudo apt install build-essential", "python3": "sudo apt install python3",
                     "cargo": "curl https://sh.rustup.rs -sSf | sh   (rustup)", "uv": "curl -LsSf https://astral.sh/uv/install.sh | sh"},
    "Darwin": {"git": "xcode-select --install", "cc": "xcode-select --install", "python3": "xcode-select --install",
               "cargo": "brew install rustup && rustup-init", "uv": "brew install uv"},
}

results = []


def line(status: str, name: str, detail: str = "") -> None:
    results.append(status)
    print(f"{status:8} {name}" + (f"  — {detail}" if detail else ""), flush=True)


def flavour() -> str:
    if platform.system() == "Darwin":
        return "Darwin"
    try:
        os_release = Path("/etc/os-release").read_text()
    except OSError:
        os_release = ""
    return "Linux-arch" if "arch" in os_release.lower() else "Linux-debian"


def run(cmd: list, cwd: Path | None = None, strip: bool = True) -> tuple:
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)
    out = p.stdout + p.stderr
    return p.returncode, out.strip() if strip else out


def which(tool: str, host) -> str | None:
    """A tool on PATH, or (cargo) in the host's cargo_bin, or (uv) where Homebrew and the installer put it: a
    non-interactive shell's PATH often has neither."""
    extra = [host.cargo_bin] if host else []
    extra += [Path("/opt/homebrew/bin"), Path.home() / ".local" / "bin", Path.home() / ".cargo" / "bin"]
    found = shutil.which(tool)
    if found:
        return found
    for d in extra:
        if (Path(d) / tool).exists():
            return str(Path(d) / tool)
    return None


INSTALLATION = Path("~/.config/outpost/installation.json")


def pollen_host(installation: Path):
    """The duck's simulator host as the host service derives it from the installation (outpost_host.drivers.Pollen._host): `simulators.pollen` for the checkouts,
    the entry's folder under `state` for duck-sim's own state. Raises ValueError with what is missing."""
    path = Path(os.path.expanduser(str(installation)))
    try:
        inst = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise ValueError(f"{path}: {exc}") from None
    cfg = (inst.get("simulators") or {}).get("pollen")
    if not isinstance(cfg, dict) or not {"microduck", "microduck_rl"} <= set(cfg):
        raise ValueError(f"{path}: no `simulators.pollen` with `microduck` and `microduck_rl` (Pollen's checkouts); outpost-host setup adds none: write it "
                         f"(docs/wip/W3-MACHINE-STEPS.md)")
    base = inst.get("state") or (str(Path(str(inst["data"])) / "state") if inst.get("data") else None)       # runfile.layout.state: `state`, else <data>/state
    if base is None:
        raise ValueError(f"{path}: names neither `state` nor `data` (whose state/ folder is the default), where the host service keeps duck-sim's files")
    state = Path(os.path.expanduser(str(base))) / "host" / "duck-pollen" / "sim"
    return outpost_host.parse({"host": 1, "kind": "pollen-duck-sim", "robot": "duck-a", "pollen": {"microduck": str(cfg["microduck"]), "microduck_rl": str(cfg["microduck_rl"])},
                               "state": str(state), "truth_port": None, "cargo_bin": str(cfg.get("cargo_bin", "~/.cargo/bin"))}, path)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--installation", help="the installation file (default: $OUTPOST_INSTALLATION, else ~/.config/outpost/installation.json)")
    args = ap.parse_args(argv)
    fl = flavour()
    print(f"outpost-host check on {platform.system()} {platform.machine()} ({fl}), python {platform.python_version()}", flush=True)

    host = None
    try:
        host = pollen_host(args.installation or os.environ.get("OUTPOST_INSTALLATION") or INSTALLATION)
        line("PASS", "the installation's simulators.pollen", f"{host.source}: microduck {host.microduck}, microduck_rl {host.microduck_rl}")
    except (ValueError, outpost_host.HostError) as e:
        line("FAIL", "the installation's simulators.pollen", f"{e}")

    for tool in ("git", "python3", "cc", "cargo", "uv"):
        path = which(tool, host)
        if path:
            line("PASS", f"tool {tool}", path)
        else:
            line("FAIL", f"tool {tool}", f"not found; install: {INSTALL[fl][tool]}")

    pins = json.loads(PINS.read_text())
    if host is None:
        line("NOT RUN", "Pollen's checkouts, the patch, mapd, the policy, the simulator environment", "no simulators.pollen")
    else:
        for name, path in (("microduck", host.microduck), ("microduck_rl", host.microduck_rl)):
            want = pins[name]["commit"]
            if not (path / ".git").exists():
                line("FAIL", f"{name} checkout", f"none at {path}; outpost-host setup clones {pins[name]['url']} at {want[:8]}")
                continue
            code, head = run(["git", "rev-parse", "HEAD"], path)
            if code or head != want:
                line("FAIL", f"{name} at the pinned commit", f"{path} is at {head[:8] if not code else head}, the pin is {want[:8]} "
                     f"({PINS.relative_to(ROOT)})")
            else:
                line("PASS", f"{name} at the pinned commit", f"{path} {want[:8]}")
            code, status = run(["git", "status", "--porcelain"], path, strip=False)    # its first column is meaningful
            extra = sorted(set(s for s in status.splitlines() if s.strip()) - ALLOWED[name]) if not code else [status]
            if extra:
                line("FAIL", f"{name} has no local changes but ours", f"also: {extra[:5]}")
            else:
                line("PASS", f"{name} has no local changes but ours")
        try:
            outpost_host.duck_sim(host)
            line("PASS", "duck-sim is patched (no sudo on down)")
        except (RuntimeError, OSError) as e:
            line("FAIL", "duck-sim is patched (no sudo on down)", str(e))
        line(*odometry_patch(host.microduck))
        server = host.microduck_rl / "src" / "mjlab_microduck" / "sim" / "body_server.py"
        text = server.read_text() if server.exists() else ""
        version = touches_version()
        ok = f"robotics-lab's patch, the touches op, {version}" in text
        line("PASS" if ok else "FAIL", f"the body server has the touches op, {version} (the evaluator's contact, ADR-0029; where, ADR-0033)",
             "" if ok else "an older version: outpost-host setup replaces it" if "robotics-lab's patch, the touches op" in text
             else "git -C {} apply {}".format(host.microduck_rl, ROOT / "robots/duck/sim/patches/body-server-touches.patch"))
        if platform.system() == "Darwin":
            clock_file = host.microduck / "configd" / "src" / "wifi_ssh.rs"
            ok = clock_file.exists() and "robotics-lab's patch, so duck-sim builds on a Mac" in clock_file.read_text()
            line("PASS" if ok else "FAIL", "configd's clock patched for macOS (Pollen's reads CLOCK_BOOTTIME)",
                 "" if ok else "git -C {} apply {}".format(host.microduck, ROOT / "robots/duck/sim/patches/configd-macos-clock.patch"))
        mapd = host.microduck / "target" / "debug" / "mapd"
        line("PASS" if mapd.exists() else "FAIL", "mapd built", str(mapd) if mapd.exists()
             else f"no {mapd}: cd {host.microduck} && cargo build -p mapd")
        # duck-sim's own rule (its policies()): the checkout's policies/, else the fetched set under the state folder
        policy = next((p for p in (host.microduck / "policies" / "velstand.onnx", host.state / "policies" / "current" / "velstand.onnx")
                       if p.exists()), host.state / "policies" / "current" / "velstand.onnx")
        line("PASS" if policy.exists() else "FAIL", "the walking policy", str(policy) if policy.exists()
             else f"no {policy}: the first `duck-sim up` fetches it (needs the network once)")
        py = host.microduck_rl / ".venv" / "bin" / "python"
        if not py.exists():
            line("FAIL", "the simulator environment", f"no {py}: cd {host.microduck_rl} && uv sync")
        else:
            code, out = run([str(py), "-c", "import mujoco, onnxruntime, mjlab_microduck; print(mujoco.__version__)"])
            line("PASS" if code == 0 else "FAIL", "the simulator environment imports (mujoco, onnxruntime, mjlab_microduck)",
                 f"mujoco {out}" if code == 0 else out.splitlines()[-1] if out else "")
        scene = host.scene_dir / "scene_apartment_backlash.xml"
        line("PASS" if scene.exists() else "FAIL", "the apartment scene", str(scene) if scene.exists()
             else f"no {scene}: {host.microduck_rl}/.venv/bin/python robots/duck/sim/apartment_backlash.py {host.microduck_rl}")

    for project, imports in (("robots/duck", "duck, outpost_host, runfile"), ("apps/observatory", "observatory, runfile")):
        py = ROOT / project / ".venv" / "bin" / "python"
        if not py.exists():
            line("FAIL", f"our environment {project}", f"no {py}: make {'sync-robots' if 'duck' in project else 'sync-observatory'}")
            continue
        code, out = run([str(py), "-c", f"import {imports}"])
        line("PASS" if code == 0 else "FAIL", f"our environment {project} imports {imports}",
             "" if code == 0 else (out.splitlines()[-1] if out else ""))

    line("NOT RUN", "the simulator's real-time factor", "needs the simulator up; measured by a course run (RFC-0021 step 4)")
    bad = results.count("FAIL")
    print(f"HOST-CHECK {'PASS' if not bad else 'FAIL'} ({results.count('PASS')} pass, {bad} fail, "
          f"{results.count('NOT RUN')} not run)", flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
