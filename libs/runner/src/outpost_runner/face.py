"""outpost-runner face: the simulated camera as a program of the host service's (VIEWER-PLATFORM-PLAN step 4, ADR-0042 decision 4).

    outpost-runner face --robot duck --host-service http://127.0.0.1:8050

Serves seam 7 (hello, camera.info, camera.detect) on the host's camera socket, from the truth, with the same `outpost_runner.camera.CameraServer` the referee serves it
with from a thread when no reader is switched on: the same sensor model, the profile's `sensors.camera`, the same socket, the same answers. The host service starts it for
a robot whose registration has the (temporary) `reader` switch, before the referee, and the referee and a batch course then serve no camera of their own (the row's `face`,
runner.hostsession.face_of). It is the runner's, not the navigator's: it reads the truth, and `outpost_sensor` may not (check_boundaries). It reads its host from the
service's /environments row, as the referee does (ADR-0040 amendment 1); it holds no truth token (the duck's body server takes none, and the LEGO kinds have no camera
socket); it stops on SIGTERM and removes its socket."""

from __future__ import annotations

import argparse
import signal
import sys
import threading

import outpost_host
from outpost_runner import robots
from outpost_runner.camera import CameraServer
from outpost_runner.navapi import referee_host


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--robot", help="the robot, by its registered name (default: the only one registered)")
    ap.add_argument("--host-service", help="the host service's URL, which describes the robot's simulator host (default: the installation's entry for the robot)")
    args = ap.parse_args()
    robots.select(args.robot)
    host = referee_host(args.host_service)
    path = outpost_host.socket(host, "camera")
    if path is None or not outpost_host.has_truth(host):
        sys.exit(f"outpost-runner face: {host.source} has no simulated camera: {'no truth' if path is not None else 'its kind has no camera socket'}")
    try:
        server = CameraServer(host, path).start()
    except (RuntimeError, ValueError, OSError) as exc:
        sys.exit(f"outpost-runner face: cannot serve the camera: {exc}")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    print(f"outpost-runner face: the camera of {robots.get().NAME} served on {path}", flush=True)
    try:
        stop.wait()
    finally:
        server.stop()


if __name__ == "__main__":
    main()
