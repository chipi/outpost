"""Put the simulated duck back at its dock with an empty map: duck-sim down and up, mapd fresh (moved from the navigator's
nav/simreset.py, RFC-0021 §5 step 1: the reset is the host's, not the payload's).

The body server places the duck at (0, 0) facing +x on every start (it takes no position), so a restart is how a test
gets the same start for every goal. Takes ~40 s. `scene` is a scene name duck-sim knows (apartment_backlash) or the path
of a scene file (a challenge's, under the host's scenarios folder)."""

import os
import signal
import socket
import subprocess
import time
from pathlib import Path

from outpost_host import lock, memlog
from outpost_host.host import Host

DEFAULT_SCENE = "apartment_backlash"
# duck-sim is written for a person at a terminal. Unpatched, every `down` asks sudo sixteen times whether a container
# unit runs; from a script there is no terminal to ask on, each ask is a failed login, and ten lock the user's sudo
# (2026-11-16: locked all day by the challenge runs). docs/wip/DUCK-SIM-FOR-AGENTS.md has the patch and the check.
SUDO_ASK = 'if sudo systemctl is-active --quiet "$name"'
PATCH = "robots/duck/sim/patches/duck-sim-sudo-free-down.patch"
# The plain `down` also stopped the container mode's radio unit with `sudo -n`: never a lockout, but a refused sudo in the
# journal on every reset (24 on 2026-12-10). Our second patch asks without sudo first.
SUDO_ETHER = "\n    sudo -n systemctl stop duck-ether 2>/dev/null || true"
ETHER_PATCH = "robots/duck/sim/patches/duck-sim-sudo-free-ether.patch"
PROC = Path("/proc")      # where a process's command line is read, when the host has it (a test points it elsewhere)
# RFC-0035: robotd's settings the lab adds to every simulated duck (its measured odometry scale), appended by duck-sim (our patch,
# patches/robotd-odometry-scale.patch). robotd scales the odometry before mapd builds from it, so the navigator no longer does.
ROBOTD_EXTRA = Path(__file__).resolve().parents[4] / "robots" / "duck" / "sim" / "robotd-sim.toml"
ODOMETRY_PATCH = "robots/duck/sim/patches/robotd-odometry-scale.patch"


def duck_sim(host: Host) -> str:
    script = host.microduck / "scripts" / "duck-sim"
    text = script.read_text()
    if SUDO_ASK in text:
        raise RuntimeError(f"{script} still asks sudo on every down, which locks the user's sudo when run from a script: "
                           f"apply {PATCH} (docs/wip/DUCK-SIM-FOR-AGENTS.md)")
    if SUDO_ETHER in text:
        raise RuntimeError(f"{script} still runs sudo on every down for a radio unit this host has not: "
                           f"apply {ETHER_PATCH} (docs/wip/DUCK-SIM-FOR-AGENTS.md)")
    return str(script)


DEFAULT_STATE = Path("~/.cache/duck-sim")      # duck-sim's own default state folder: the operator's simulator lives there
DEFAULT_PORT = 7801                            # duck-sim's own default body-server port: the operator's simulator listens there


def refuse_operators_default(host: Host, operators_own: bool = False) -> None:
    """A reset or a down on duck-sim's default state folder or default body port stops what its pid files name: the operator's own simulator,
    under a test or a baseline that only meant its own. The host service never gets here (it gives every entry a state folder of its own
    and a free port); a direct caller names a folder and a port of its own, or says `operators_own` when the operator's simulator is the target."""
    if operators_own:
        return
    default = DEFAULT_STATE.expanduser().resolve()
    if host.state.expanduser().resolve() == default:
        raise RuntimeError(f"refusing to start or stop duck-sim in its default state folder {DEFAULT_STATE}: it would stop the operator's own simulator "
                           f"(duck-sim down stops what that folder's pid files name). Name a state folder of your own (the installation entry's `state`), "
                           f"or pass operators_own=True when the operator's simulator is the target")
    if host.truth_port in (None, DEFAULT_PORT):
        raise RuntimeError(f"refusing to start or stop duck-sim on its default body port {DEFAULT_PORT}"
                           f"{' (the host names no truth port, so duck-sim would use it)' if host.truth_port is None else ''}: it would stop the operator's own "
                           f"simulator. Name a port of your own (the installation entry's, or a free one), or pass operators_own=True when the operator's "
                           f"simulator is the target")


def _env(host: Host, scene: str) -> dict:
    env = lock.child_env()
    env.update(PATH=f"{host.cargo_bin}:{env.get('PATH', '')}", DUCK_SIM_RL=str(host.microduck_rl), DUCK_SIM_STATE=str(host.state),
               DUCK_SIM_VIEWER="0", DUCK_SIM_SCENE=scene, DUCK_SIM_ROBOTD_EXTRA=str(ROBOTD_EXTRA))
    if host.truth_port is not None:
        env["DUCK_SIM_PORT"] = str(host.truth_port)         # the body server's port: two simulators on one machine need two
    env.pop("DUCK_SIM_KEYFRAME", None)
    return env


def command_of(pid: int) -> str | None:
    """A running process's command line; None when there is no such process. /proc where the host has it, else `ps`
    (macOS has no /proc: there the check read nothing, and mapd was left running, 2026-11-21)."""
    if pid <= 0:
        return None
    try:
        return (PROC / str(pid) / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
    except FileNotFoundError:
        if PROC.exists():
            return None              # /proc is there and has no such process
    except OSError:
        return None
    out = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True)
    return out.stdout.strip() or None if out.returncode == 0 else None


STAND_TRIES = 12                    # restarts a duck that stands up crooked is given: 17 of 32 restarts stood within STAND_TOL's 0.05 rad (W7), so 6 tries failed an up about 1 time in 100, 12 about 1 in 10000
RESTART_S = 420.0                   # the longest one restart takes: reset's own limits, 120 s to stop and 300 s to start
GATE_S = 60.0                       # outpost-gate listening after it
PLACE_WORST_S = STAND_TRIES * RESTART_S + GATE_S      # the host service's worst case for one `up` or `place`: a caller that waits for it waits longer

GRACE_S = 10.0           # how long a program has to leave after SIGTERM before it is killed
EXEC_S = 1.0             # how long `terminate` looks again at a live process whose command line reads empty (an exec in progress) before it takes it for not its own


_OWN: dict = {}          # pid -> Popen of every program this process started and has not yet waited for


def own(proc):
    """Keep a program this process started so it can be waited for: `_gone` counts a zombie as gone (its sockets are closed), but only the parent's
    wait() removes it. Every start reaps the programs that left before it. A program an earlier service started, adopted after a restart, is not
    ours: its parent is gone and init (or the systemd subreaper) reaps it, so nothing here waits for it."""
    reap()
    _OWN[proc.pid] = proc
    return proc


def reap() -> None:
    """poll() every owned program that has exited, dropping it from the table and so removing its zombie."""
    for pid, proc in list(_OWN.items()):
        if proc.poll() is not None:
            _OWN.pop(pid, None)


def _wait_own(pid: int) -> None:
    """A program that is gone (a zombie counts) is waited for if it is ours, then every other that has left is reaped."""
    proc = _OWN.get(pid)
    if proc is not None:
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            return
        _OWN.pop(pid, None)
    reap()


def _state(stat_file: Path) -> str | None:
    try:
        return stat_file.read_text().rpartition(")")[2].split()[0]
    except (OSError, IndexError):
        return None


def _gone(pid: int) -> bool:
    """No such process, or a zombie (our own child, not yet waited for) whose every thread has exited, so its sockets are closed. An empty
    command line is not gone: an exiting process empties it when it gives up its memory, before it closes its sockets; and a zombie main
    thread is not gone while another thread still runs with the sockets open (2026-12-15: a stop returned with the port still held)."""
    cmd = command_of(pid)
    if cmd is None:
        return True
    if cmd and "<defunct>" not in cmd:
        return False
    if not (PROC / str(pid)).exists():
        return "<defunct>" in cmd
    tasks = list((PROC / str(pid) / "task").glob("*/stat")) or [PROC / str(pid) / "stat"]
    return all(_state(t) in (None, "Z", "X") for t in tasks)


def terminate(pid_file: Path, name: str, grace_s: float | None = None) -> bool:
    """The process in `pid_file`, stopped only if its command line names `name` (a pid can be reused): SIGTERM, a wait of `grace_s`, then
    SIGKILL and a second wait. The pid file goes only once the process is gone; True then, False when it is still there."""
    if not pid_file.exists():
        return True
    pid = int(pid_file.read_text().strip() or 0)
    cmd = command_of(pid)
    end = time.monotonic() + EXEC_S
    while cmd == "" and not _gone(pid) and time.monotonic() < end:      # a live process with no command line is one in the middle of an exec: not "somebody else's", look again
        time.sleep(0.02)
        cmd = command_of(pid)
    if cmd and name in cmd:
        grace = GRACE_S if grace_s is None else grace_s
        for sig, wait in ((signal.SIGTERM, grace), (signal.SIGKILL, 5.0)):
            try:
                os.kill(pid, sig)
            except ProcessLookupError:
                break
            end = time.monotonic() + wait
            while not _gone(pid) and time.monotonic() < end:
                time.sleep(0.05)
            if _gone(pid):
                break
        if not _gone(pid):
            return False
    pid_file.unlink(missing_ok=True)
    _wait_own(pid)
    return True


def stop_mapd(host: Host) -> None:
    """The mapd our reset started, stopped: the pid file's process, only if it is mapd (a pid can be reused)."""
    terminate(host.state / "mapd.pid", "mapd")


def down(host: Host, scene: str = DEFAULT_SCENE, operators_own: bool = False) -> None:
    """mapd and the simulator stopped (duck-sim down stops what its pidfiles name, after checking each is what it says)."""
    refuse_operators_default(host, operators_own)
    stop_mapd(host)
    subprocess.run([duck_sim(host), "down"], env=_env(host, scene), capture_output=True, timeout=120)


def reset(host: Host, scene: str = DEFAULT_SCENE, operators_own: bool = False) -> None:
    """Down, up, fresh mapd. Raises if the duck does not stand or mapd does not answer, and refuses the operator's default state folder and port."""
    refuse_operators_default(host, operators_own)
    env = _env(host, scene)
    script = duck_sim(host)
    stop_mapd(host)
    subprocess.run([script, "down"], env=env, capture_output=True, timeout=120)
    host.state.mkdir(parents=True, exist_ok=True)
    for name in ("body", "ether", *(f"{host.robot}{part}" for part in ("", "-tof", "-config", "-updater", "-media"))):
        memlog.at(host.state / f"{name}.log")        # duck-sim opens its programs' logs itself, through the links
    up = subprocess.run([script, "up"], env=env, capture_output=True, text=True, timeout=300)
    if "standing" not in up.stdout:
        raise RuntimeError(f"duck-sim up did not stand the duck:\n{up.stdout[-800:]}{up.stderr[-400:]}")
    st, robot, sockets = host.state, host.robot, host.sockets
    cfg = st / f"robotd-{robot}-map.toml"
    base = (st / f"robotd-{robot}.toml").read_text()
    if "[odometry]" not in base:
        # an unpatched duck-sim ignores DUCK_SIM_ROBOTD_EXTRA: robotd would count the stride 10 to 15 % long and nothing would
        # correct it, silently
        raise RuntimeError(f"robotd's settings have no [odometry] scale: apply {ODOMETRY_PATCH} (outpost-host setup)")
    cfg.write_text(base + "\n[map]\nenabled = true\n")
    (st / f"{robot}-map.json").unlink(missing_ok=True)
    # A stopped mapd leaves its socket file behind; an old file must not pass for a listening mapd.
    sockets["map"].unlink(missing_ok=True)
    log = open(memlog.at(st / "mapd.log"), "w")
    proc = own(subprocess.Popen([str(host.microduck / "target" / "debug" / "mapd"), "--config", str(cfg),
                             "--robot-socket", str(sockets["robot"]), "--tof-socket", str(sockets["depth"]),
                             "--socket", str(sockets["map"]), "--map", str(st / f"{robot}-map.json")],
                            stdout=log, stderr=subprocess.STDOUT, start_new_session=True))
    (st / "mapd.pid").write_text(str(proc.pid))
    for _ in range(50):
        probe = socket.socket(socket.AF_UNIX)
        try:
            probe.connect(str(sockets["map"]))
            return
        except OSError:
            time.sleep(0.2)
        finally:
            probe.close()
    raise RuntimeError("mapd did not start listening")
