"""outpost-host: the host service and its command-line clients (ADR-0040 decision 11, RFC-0021).

    outpost-host serve [--bind 127.0.0.1:8050]              # the host service: up, down, place, status over HTTP
    outpost-host environments                               # this machine's robots and environments, which are up
    outpost-host up duck pollen --scene apartment [--no-referee]   # brings a robot up in a world (an id or a scene file) and waits (--no-wait: answers at once)
    outpost-host status                                     # per robot: down, starting, up, placing, failed; who holds the simulator lock
    outpost-host place duck --start 0,2.3,1.57 [--scene FILE]   # the simulator restarted at a start pose
    outpost-host down duck [--force]                        # the robot taken down
    outpost-host lock [--timeout S] -- COMMAND ...          # COMMAND under the machine's simulator lock (one simulator job at a time)

The client commands call the service of the installation's entry for the robot, else http://127.0.0.1:8050 (`--service URL` names another); the token
is $OUTPOST_HOST_TOKEN. There is no host file: the simulator's own settings are the installation's `environments` entry and `simulators`."""

import argparse
import json
import os
import sys

from outpost_host import client as C
from outpost_host import lock
from outpost_host.service import SCENE_ID

WAIT_S = 900.0      # an `up` of the duck's simulator takes about a minute; a restart loop that never stands up is bounded by the service's own tries


def _start(text: str) -> list:
    try:
        x, y, yaw = (float(v) for v in text.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r}: --start is x,y,yaw in metres and radians") from None
    return [x, y, yaw]


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="outpost-host", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def service(p) -> None:
        p.add_argument("--service", help="the host service's URL (default: the `host` of the installation's entry for the robot, else http://127.0.0.1:8050)")

    sv = sub.add_parser("serve", help="the host service: bring robots up in their environments, place, take down (docs: libs/simhost/README.md)")
    sv.add_argument("--bind", default="127.0.0.1:8050", help="HOST:PORT to listen on (default %(default)s; beyond loopback needs $OUTPOST_HOST_TOKEN)")
    sv.add_argument("--keep-frames", action="store_true", help="a diagnostic: the perception process keeps every frame it sends to a model, in the entry's perception/frames, named by its image_sha256")
    sv.add_argument("--installation", help="the installation file (default: $OUTPOST_INSTALLATION, else ~/.config/outpost/installation.json)")
    e = sub.add_parser("environments", help="this machine's robots and environments, whether each is up and where")
    service(e)
    e.add_argument("--json", action="store_true", help="the service's answer as it is")
    s = sub.add_parser("status", help="per robot: down, starting, up, placing, failed with its reason; who holds the simulator lock")
    service(s)
    s.add_argument("--json", action="store_true", help="the service's answer as it is")
    u = sub.add_parser("up", help="bring a robot up in an environment (waits until it is up or failed)")
    u.add_argument("robot")
    u.add_argument("environment")
    service(u)
    u.add_argument("--stepped", action="store_true", help="a stepped run (RFC-0062): one simulated clock for every program, the same goal gives the same trace; the LEGO robots in mujoco only")
    u.add_argument("--scene", help="the world: a scene's id (scenes/<id>/scene.json) or a scene file; a simulator needs one (RFC-0048), the real robot none")
    u.add_argument("--no-referee", action="store_true", help="the simulator, the gate and the connector with no navigator of its own")
    u.add_argument("--no-wait", action="store_true", help="answer at once; poll `status`")
    u.add_argument("--timeout", type=float, default=WAIT_S, help="seconds to wait (default %(default)s)")
    p = sub.add_parser("place", help="restart a robot's simulator at a start pose (the LEGO robots; the duck only at its dock)")
    p.add_argument("robot")
    service(p)
    p.add_argument("--start", type=_start, help="x,y,yaw (default: the entry's spawn)")
    p.add_argument("--scene", help="a scene file the service reads")
    p.add_argument("--force", action="store_true", help="even while the referee has a goal running")
    p.add_argument("--no-wait", action="store_true")
    p.add_argument("--timeout", type=float, default=WAIT_S)
    d = sub.add_parser("down", help="take a robot down")
    d.add_argument("robot")
    service(d)
    d.add_argument("--force", action="store_true", help="even while the referee has a goal running")
    d.add_argument("--no-wait", action="store_true")
    d.add_argument("--timeout", type=float, default=120.0)
    ck = sub.add_parser("check", help="is this machine a host that runs the duck on Pollen's simulator: one line per requirement, PASS or FAIL (installs nothing)", add_help=False)
    ck.add_argument("args", nargs=argparse.REMAINDER, help="check's own flags (outpost-host check --help)")
    su = sub.add_parser("setup", help="make this machine such a host: Pollen's checkouts, builds and our patches (idempotent; --dry-run first)", add_help=False)
    su.add_argument("args", nargs=argparse.REMAINDER, help="setup's own flags (outpost-host setup --help)")
    lk = sub.add_parser("lock", help="run a command under the machine's simulator lock: one simulator job at a time, a person's or an agent's")
    lk.add_argument("--timeout", type=float, help=f"seconds to wait for the lock (default {lock.DEFAULT_TIMEOUT_S:g}, or ${lock.TIMEOUT_ENV}); exit {lock.WAITING} when it was not free")
    lk.add_argument("--path", action="store_true", help="print the lock file's path ($%s, else $XDG_RUNTIME_DIR/robotics-lab-sim.lock) and exit" % lock.ENV)
    lk.add_argument("command", nargs=argparse.REMAINDER, help="after --: the command to run under the lock")
    return ap


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] in (["check"], ["setup"]):      # their own flags, parsed by their own parsers
        from importlib import import_module
        return import_module(f"outpost_host.{argv[0]}").main(argv[1:])
    ap = parser()
    a = ap.parse_args(argv)
    if a.cmd == "serve":
        return serve(a)
    if a.cmd == "lock":
        if a.path:
            print(lock.path())
            return 0
        cmd = a.command[1:] if a.command[:1] == ["--"] else a.command
        if not cmd:
            ap.error("no command: outpost-host lock [--timeout S] -- COMMAND [ARGS...]")
        return lock.run(cmd, a.timeout)
    robot = getattr(a, "robot", None)
    c = C.Client(C.service_url(robot, getattr(a, "environment", None), a.service))
    try:
        return call(c, a)
    except C.ServiceError as exc:
        print(f"outpost-host: {exc}", file=sys.stderr)
        return 2


def call(c: C.Client, a) -> int:
    if a.cmd == "environments":
        rows = c.environments()
        if a.json:
            print(json.dumps({"environments": rows}, indent=2))
            return 0
        for r in rows:
            where = "  ".join(f"{k} {r[k]}" for k in ("gate", "truth", "referee") if r.get(k))
            print(f"{r['robot']:16} {r['environment']:8} {'up' if r['up'] else 'down':5} {where}".rstrip())
        if not rows:
            print("this machine has no environments: the installation's `environments` names none")
        return 0
    if a.cmd == "status":
        st = c.status()
        if a.json:
            print(json.dumps(st, indent=2))
            return 0
        for name, row in sorted(st["robots"].items()):
            print(f"{name:16} {row['state']:8} {row.get('environment', ''):8} {row.get('op', '')} {row.get('reason', '')}".rstrip())
        held = st.get("lock") or {}
        print("lock: " + (f"held by {held.get('holder') or 'someone'}" if held.get("held") else "free"))
        return 0
    if a.cmd == "up":
        scene = a.scene if not a.scene or SCENE_ID.fullmatch(a.scene) else os.path.abspath(a.scene)      # an id as it is, a file by its full path
        c.up(a.robot, a.environment, scene=scene, referee=not a.no_referee, stepped=a.stepped)
    elif a.cmd == "place":
        c.place(a.robot, a.start, os.path.abspath(a.scene) if a.scene else None, a.force)
    elif a.cmd == "down":
        c.down(a.robot, a.force)
    if a.no_wait:
        print(f"{a.cmd} asked: poll `outpost-host status`")
        return 0
    st = c.wait(a.robot, a.timeout)
    want = "down" if a.cmd == "down" else "up"
    print(f"{a.robot}: {st['state']}" + (f" ({st['reason']})" if st.get("reason") else ""))
    return 0 if st["state"] == want else 1


SHUTDOWN_S = 180.0       # the robots a service has up go down before it ends


def serve(a) -> int:
    import signal
    import threading

    from outpost_host import drivers, face, imageface, perception, reader, service
    from runfile import installation, parentwatch

    try:
        inst = installation.load(a.installation)
        referee = drivers.Referee()
        svc = service.Service(inst, drivers.default_drivers(), referee, a.bind, os.environ.get(service.TOKEN_ENV), reader=reader.Reader(), face=face.Face(), image_face=imageface.ImageFace(),
                              perception=perception.Perception(keep_frames=a.keep_frames))
    except (installation.InstallationError, ValueError) as e:
        print(f"outpost-host: {e}", file=sys.stderr)
        return 2
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    parentwatch.start_from_env(grace_s=SHUTDOWN_S)        # a test's service ends with the test, its robots taken down first; one started by hand or by systemd is not told
    svc.adopt()         # what an earlier service left running: adopted if it was up, stopped if not (ADR-0040 decision 11), before this one answers
    threading.Thread(target=svc.serve, daemon=True).start()
    while svc.server is None and not stop.is_set():
        stop.wait(0.05)
    svc.face.host_url = svc.image_face.host_url = f"http://{'127.0.0.1' if svc.host in ('0.0.0.0', '::') else svc.host}:{svc.port}"      # where a face reads its host
    referee.host_url = f"http://{'127.0.0.1' if svc.host in ('0.0.0.0', '::') else svc.host}:{svc.port}"      # where a referee asks for its placement
    print(f"outpost-host: serving http://{svc.host}:{svc.port} for {len(svc.entries())} environment entries of {inst.source}"
          f"{'' if svc.token else ' (no token)'}", flush=True)
    stop.wait()
    svc.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
