"""The stand-in gates of the adapter tests: the ONE place a Mission Control test starts a gate program on stand-in hardware (ADR-0040 decision 7).

A test of an adapter's protocol (the lease, STOP, the takeover list, a robot that does not answer) needs a gate that can be made to misbehave, which a robot
brought up through the host service cannot be: the duck's `outpost-gate` in front of a stub robotd, `nxt-web --fake` and `ev3_gate.py --fake` on fake hardware. They
live here and nowhere else; `scripts/check_test_stacks.py` fails when any other Mission Control test (corepath.py aside) starts a gate, a referee, a connector or a
simulator, and a robot that is simulated for real (MuJoCo, Pollen's duck) is reached only through corepath.Stack. The runner's own gate and referee tests are
`libs/runner/tests`; the host service's, `libs/simhost/tests`."""

import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

from common import installation_file

REPO = Path(__file__).resolve().parents[3]
GATE = Path(os.environ.get("OUTPOST_GATE", REPO / "robots" / "nxt-shooterbot" / ".venv" / "bin" / "outpost-gate"))
EV3_GATE = REPO / "apps" / "ev3-gate" / "ev3_gate.py"


class GateProcess:
    """The duck's gate as the program an operator starts (`outpost-gate`, libs/runner), in front of a stand-in robotd's socket, for the adapter tests (ADR-0040 decision 7: Mission
    Control's tests import nothing of the runner). The arguments are the old in-process `Proxy`'s so a test changes one line: the gate reads the duck's own open methods from its
    profile (`open_methods` is ignored here), `takeover_names` is written to a file for `--takeover-names`, `log` and `lease_s` are flags."""

    PROGRAM = REPO / "libs" / "runner" / ".venv" / "bin" / "outpost-gate"

    def __init__(self, listen: Path, upstream: Path, open_methods=None, takeover_names=(), log: Path | None = None, lease_s: float = 10.0):
        self.listen, self.upstream, self.log, self.lease_s, self.names = Path(listen), Path(upstream), log, lease_s, sorted(takeover_names)
        self.proc = None

    def start(self) -> None:
        if not self.PROGRAM.is_file():
            raise SystemExit(f"FAIL {self.PROGRAM} is not there: make sync-libs builds it")
        folder = self.listen.parent
        installed = installation_file(folder / f"{self.listen.stem}-installation.json")
        argv = [str(self.PROGRAM), "--robot", "duck", "--bind", str(self.listen), "--gate", str(self.upstream), "--lease-s", str(self.lease_s)]
        if self.log is not None:
            argv += ["--log", str(self.log)]
        if self.names:
            names = folder / f"{self.listen.stem}-takeover.txt"
            names.write_text("\n".join(self.names) + "\n")
            argv += ["--takeover-names", str(names)]
        self.listen.unlink(missing_ok=True)
        out = open(folder / f"{self.listen.stem}-gate.log", "w")
        self.proc = subprocess.Popen(argv, stdout=out, stderr=subprocess.STDOUT, start_new_session=True, env=dict(os.environ, OUTPOST_INSTALLATION=str(installed)))
        end = time.monotonic() + 30
        while not self.listen.exists():
            if self.proc.poll() is not None or time.monotonic() > end:
                raise RuntimeError(f"outpost-gate did not listen on {self.listen}: {(folder / f'{self.listen.stem}-gate.log').read_text()[-400:]}")
            time.sleep(0.05)

    def stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            os.killpg(self.proc.pid, signal.SIGTERM)
            try:
                self.proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                os.killpg(self.proc.pid, signal.SIGKILL)
        self.proc = None


def require_nxt_web(test: str) -> None:
    if not GATE.exists():
        print(f"FAIL {test}: {GATE} is missing (make sync-gate)")
        sys.exit(1)


def nxt_web_fake(tmp: Path, port: int, gate_port: int, takeover_names: Path | None = None, fake_env: dict | None = None) -> subprocess.Popen:
    """nxt-web on a fake brick (`--fake`), its HTTP API on `port` and its gate socket on `gate_port`, its config and recordings in `tmp`: never a real brick."""
    argv = [str(GATE), "--robot", "nxt-shooterbot", "--fake", "--page", f"127.0.0.1:{port}", "--bind", f"127.0.0.1:{gate_port}", "--config", str(tmp / "config.json")]
    if takeover_names is not None:
        argv += ["--takeover-names", str(takeover_names)]
    return subprocess.Popen(argv, env=dict(os.environ, OUTPOST_GATE_DATA=str(tmp), OBSERVATORY_DATA=str(tmp / "miniview"), **(fake_env or {})), stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)


CONNECT = REPO / "libs" / "legoconnect" / ".venv" / "bin" / "outpost-connect"


def nxt_beside_real_brick(folder: Path, gate_port: int, page_port: int) -> dict:
    """What an operator runs beside a real NXT, on a fake brick (`nxt-web --fake`, never a real one): the brick's gate on 127.0.0.1:`gate_port`, and `outpost-connect` in front of it, which
    serves the robot and depth sockets the installation's `connections` name (`nxt-robot`, `nxt-depth`) to the navigator the host service's referee starts. Returns {gate, robot, depth, procs}:
    the addresses, and the processes to stop with `stop_process`."""
    folder.mkdir(parents=True, exist_ok=True)
    gate = nxt_web_fake(folder, page_port, gate_port, fake_env={"OUTPOST_FAKE_RANGE_CM": "100"})      # a fixed wall 1 m ahead, not the clock's 20 to 100 cm
    robot, depth = folder / "nxt.sock", folder / "nxt-tof.sock"
    connector = subprocess.Popen([str(CONNECT), "--robot", "nxt-shooterbot", "--gate", f"127.0.0.1:{gate_port}", "--bind", str(robot), "--depth-socket", str(depth),
                                  "--profile", str(REPO / "robots" / "nxt-shooterbot" / "profile.json")],
                                 stdout=open(folder / "connect.log", "w"), stderr=subprocess.STDOUT, start_new_session=True)
    end = time.monotonic() + 60
    while not (robot.exists() and depth.exists()):
        if connector.poll() is not None or gate.poll() is not None or time.monotonic() > end:
            stop_process(connector)
            stop_process(gate)
            raise RuntimeError(f"the stand-in NXT did not come up: {(folder / 'connect.log').read_text()[-400:]}")
        time.sleep(0.1)
    # the sockets answering is not the robot seen: `robot.state` has no `odom` until the connector has the brick's first state, and a navigator started before has no pose ("no pose on the map
    # yet", 1 run in 10 before this wait); the host service's own connector waits for the same (outpost_host.mujoco._connector_ready)
    seen = time.monotonic()
    while True:
        try:
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(1.0)
                s.connect(str(robot))
                s.sendall(b'{"jsonrpc": "2.0", "id": 1, "method": "robot.state"}\n')
                if "odom" in (json.loads(s.makefile().readline()).get("result") or {}):
                    print(f"stand-in NXT: the connector's sockets answered, its robot.state had odom {time.monotonic() - seen:.2f} s after they existed", flush=True)
                    break
        except (OSError, ValueError):
            pass
        if time.monotonic() > end or connector.poll() is not None:
            stop_process(connector)
            stop_process(gate)
            raise RuntimeError(f"the stand-in NXT's connector never had the brick's state: {(folder / 'connect.log').read_text()[-400:]}")
        time.sleep(0.1)
    return {"gate": f"127.0.0.1:{gate_port}", "robot": str(robot), "depth": str(depth), "procs": [connector, gate]}


def ev3_gate_fake(takeover: str = "operator-laptop") -> tuple:
    """(the process, its gate port): the EV3's gate program on fake hardware (`--fake`), on a port it chooses and prints."""
    proc = subprocess.Popen([sys.executable, str(EV3_GATE), "--fake", "--port", "0", "--takeover", takeover], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    return proc, int(proc.stdout.readline().split("listening on ")[1].split()[0].rsplit(":", 1)[1])


def stop_process(proc: subprocess.Popen, term_s: float = 10.0) -> None:
    if proc.poll() is None:
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(timeout=term_s)
        except subprocess.TimeoutExpired:
            proc.kill()
    if proc.stdout is not None:
        proc.stdout.close()


def ev3_simulated_gate() -> tuple:
    """(the gate's port, a function that stops it): the EV3's gate program in this process over a loopback socket, on a stand-in for what the MuJoCo hardware says of
    itself (`simulated`, engine `mujoco`): no physics, no brick, no simulator. For a page test that needs the Facts of a simulated EV3 and nothing of its motion."""
    import threading

    sys.path.insert(0, str(REPO / "apps" / "ev3-gate"))
    import ev3_gate

    class MujocoStandIn(ev3_gate.FakeHardware):
        fake = False
        simulated = True
        engine = "mujoco"

    gate = ev3_gate.Gate(MujocoStandIn())
    server = ev3_gate.Server("127.0.0.1", 0, gate)
    stop = threading.Event()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    threading.Thread(target=ev3_gate.watchdog, args=(gate, stop), daemon=True).start()
    return server.server_address[1], lambda: (stop.set(), server.shutdown())
