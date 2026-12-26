"""outpost-train: the trainer service (RFC-0057 step 5).

    outpost-train serve [--bind 127.0.0.1:8090] [--installation FILE]    the service: trainers, check, submit, jobs, logs, cancel, fetch over HTTP

Loopback by default; bound beyond it the service refuses to start without $OUTPOST_TRAIN_TOKEN. The installation names the trainers (`trainers`), the approval key
(`approval_key_file`) and where the jobs are kept (`<state>/train`). The API: libs/trainhost/CONTRACT.md."""

import argparse
import os
import signal
import sys
import threading

from runfile import installation

from . import service


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="outpost-train", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sv = sub.add_parser("serve", help="the trainer service: submit, status, logs, cancel and fetch for the installation's trainers")
    sv.add_argument("--bind", default=service.DEFAULT_BIND, help="HOST:PORT to listen on (default %(default)s; beyond loopback needs $" + service.TOKEN_ENV + ")")
    sv.add_argument("--installation", help="the installation file (default: $OUTPOST_INSTALLATION, else ~/.config/outpost/installation.json)")
    return ap


def main(argv=None) -> int:
    a = parser().parse_args(argv)
    try:
        inst = installation.load(a.installation)
        svc = service.Service(inst, a.bind, os.environ.get(service.TOKEN_ENV))
        svc.recover()
    except (installation.InstallationError, ValueError) as e:
        print(f"outpost-train: {e}", file=sys.stderr)
        return 2
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    threading.Thread(target=svc.serve, daemon=True).start()
    while svc.server is None and not stop.is_set():
        stop.wait(0.05)
    print(f"outpost-train: serving http://{svc.host}:{svc.port} for {len(inst.trainers)} trainers of {inst.source}, jobs in {svc.root}"
          f"{'' if svc.token else ' (no service token)'}{'' if inst.approval_key_file else ' (NO approval_key_file: every submit is refused)'}", flush=True)
    stop.wait()
    svc.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
