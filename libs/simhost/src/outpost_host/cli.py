"""outpost-host: the host service, and this machine's host file and the simulator's reset (RFC-0021).

    outpost-host serve [--bind 127.0.0.1:8050]     # the host service (ADR-0040 decision 11): up, down, place, status over HTTP
    outpost-host show                                   # the host file read, and what it resolves to
    outpost-host init --microduck /work/pollen/microduck --microduck-rl /work/pollen/microduck_rl
    outpost-host reset [SCENE]                          # the duck at its dock, mapd fresh (~40 s)
    outpost-host down

Every command takes --host FILE (else $ROBOTICS_LAB_HOST, else ~/.config/outpost/host.json)."""

import argparse
import json
import sys

from outpost_host import host as H
from outpost_host import kinds as K
from outpost_host import simulator as R


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="outpost-host", description=__doc__.split("\n\n")[0])
    ap.add_argument("--host", help="the host file (default: $ROBOTICS_LAB_HOST, else ~/.config/outpost/host.json)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show", help="print the host file as read, with the sockets it names")
    i = sub.add_parser("init", help="write this machine's host file")
    i.add_argument("--microduck", required=True, help="Pollen's microduck checkout")
    i.add_argument("--microduck-rl", required=True, help="Pollen's microduck_rl checkout")
    i.add_argument("--robot", default="duck-a")
    i.add_argument("--state", default="~/.cache/duck-sim", help="duck-sim's own folder (its sockets and pidfiles)")
    i.add_argument("--truth-port", type=int, default=7801, help="the body server's port; 0 for a host with no truth")
    i.add_argument("--cargo-bin", default="~/.cargo/bin")
    i.add_argument("--force", action="store_true", help="replace an existing host file")
    r = sub.add_parser("reset", help="the duck at its dock with an empty map")
    r.add_argument("scene", nargs="?", help=f"the kind's own scene (the duck's default: {R.DEFAULT_SCENE}; the NXT's: a scene.json, default the host's)")
    d = sub.add_parser("down", help="the simulator and mapd stopped")
    d.add_argument("scene", nargs="?", help="as for reset")
    sv = sub.add_parser("serve", help="the host service: bring robots up in their environments, place, take down (docs: libs/simhost/README.md)")
    sv.add_argument("--bind", default="127.0.0.1:8050", help="HOST:PORT to listen on (default %(default)s; beyond loopback needs $OUTPOST_HOST_TOKEN)")
    sv.add_argument("--installation", help="the installation file (default: $OUTPOST_INSTALLATION, else ~/.config/outpost/installation.json)")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "serve":
            return serve(a)
        if a.cmd == "init":
            out = H.where(a.host)
            if out.exists() and not a.force:
                print(f"{out} exists (--force replaces it):\n{out.read_text()}", file=sys.stderr)
                return 1
            d = {"host": H.VERSION, "kind": "pollen-duck-sim", "robot": a.robot,
                 "pollen": {"microduck": a.microduck, "microduck_rl": a.microduck_rl}, "state": a.state,
                 "truth_port": a.truth_port or None, "cargo_bin": a.cargo_bin}
            H.parse(d, out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(d, indent=2) + "\n")
            print(f"wrote {out}")
            return 0
        host = H.load(a.host)
        if a.cmd == "show":
            print(f"# {host.source}")
            print(json.dumps(host.as_json(), indent=2))
        elif a.cmd == "reset":
            K.reset(host, *([a.scene] if a.scene else []))
            print("standing, mapd listening")
        elif a.cmd == "down":
            K.down(host, *([a.scene] if a.scene else []))
            print("down")
        return 0
    except H.HostError as e:
        print(f"outpost-host: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())


def serve(a) -> int:
    import os
    import signal
    import threading

    from outpost_host import drivers, service
    from runfile import installation

    try:
        inst = installation.load(a.installation)
        referee = drivers.Referee()
        svc = service.Service(inst, drivers.default_drivers(), referee, a.bind, os.environ.get(service.TOKEN_ENV))
    except (installation.InstallationError, ValueError) as e:
        print(f"outpost-host: {e}", file=sys.stderr)
        return 2
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    threading.Thread(target=svc.serve, daemon=True).start()
    while svc.server is None and not stop.is_set():
        stop.wait(0.05)
    referee.host_url = f"http://{'127.0.0.1' if svc.host in ('0.0.0.0', '::') else svc.host}:{svc.port}"      # where a referee asks for its placement
    print(f"outpost-host: serving http://{svc.host}:{svc.port} for {len(svc.entries())} environment entries of {inst.source}"
          f"{'' if svc.token else ' (no token)'}", flush=True)
    stop.wait()
    svc.shutdown()
    return 0
