"""`outpost-sensor`: drivers, list, serve, view."""

import argparse
import signal
import sys
import threading
from pathlib import Path

from outpost_sensor import registry
from outpost_sensor.control import ControlServer
from outpost_sensor.net import LOOPBACK
from outpost_sensor.reader import Reader
from outpost_sensor.recorder import DEFAULT_MIN_FREE_BYTES
from outpost_sensor.view import ViewServer


def _describe(device) -> list[str]:
    ident, link = device.identity(), device.link()
    _, sha = device.calibration()
    return [
        f"  {ident.maker} {ident.model}, serial {ident.serial}, firmware {ident.firmware}, hardware {ident.hardware_revision}, sdk {ident.sdk}",
        f"  link: usb {link.usb_speed}, port {link.port_path}, through a hub: {link.through_hub}",
        f"  calibration sha256: {sha}",
    ]


def cmd_drivers(args) -> int:
    for entry in registry.discover().values():
        print(entry.line())
    return 0


def cmd_list(args) -> int:
    names = [args.device] if args.device else [
        n for n, e in registry.discover().items() if e.usable and (e.driver.hardware != args.fake)
    ]
    found = 0
    for name in names:
        try:
            devices = registry.load(name).detect()
        except registry.DriverUnavailable as exc:
            print(f"{name}: {exc}", file=sys.stderr)
            continue
        for device in devices:
            device.open()
            try:
                print(f"{name}: {device.serial}")
                print("\n".join(_describe(device)))
            finally:
                device.close()
            found += 1
    if not found:
        print("no device found", file=sys.stderr)
    return 0 if found else 1


def cmd_serve(args) -> int:
    try:
        device = registry.find(args.device, args.serial)
        if args.min_free_gb < 0:
            raise ValueError("--min-free-gb must not be negative")
        reader = Reader(device, args.name, args.ws_port, LOOPBACK, recordings=args.recordings, state=args.state,
                        min_free_bytes=int(args.min_free_gb * 1_000_000_000))
    except (registry.DriverUnavailable, ValueError) as exc:
        print(f"outpost-sensor: {exc}", file=sys.stderr)
        return 2
    try:
        control = ControlServer(reader, args.control_port, LOOPBACK)
    except (ValueError, OSError) as exc:
        reader.close()
        print(f"outpost-sensor: {exc}", file=sys.stderr)
        return 2
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    try:
        if args.start:
            reader.start_streams(args.start.split(","))
        ident = reader.identity
        print(f"{ident.maker} {ident.model} {ident.serial} as {args.name!r}")
        print(f"browser face: ws://{LOOPBACK}:{reader.ws_port}")
        print(f"control seam: {LOOPBACK}:{control.port}")
        rec = reader.recorder
        print(f"recordings: {rec.folder}" + ("" if args.recordings is None else " (set)") + ("" if rec.folder.is_dir() or args.recordings is None else " (does not exist: recording will be refused)"), flush=True)
        stop.wait()
    finally:
        control.close()
        reader.revert_settings()  # a closed connection's handler does this too, but on a daemon thread that nothing joins: the process can exit before it is done
        reader.close()
    return 0


def cmd_view(args) -> int:
    try:
        server = ViewServer(args.ws, args.control, args.port)
    except (ValueError, OSError) as exc:
        print(f"outpost-sensor: {exc}", file=sys.stderr)
        return 2
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    print(f"viewer: http://{LOOPBACK}:{server.port}/", flush=True)
    try:
        stop.wait()
    finally:
        server.shutdown()
        server.server_close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="outpost-sensor", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("drivers", help="the registered drivers, their api and kinds, and whether their SDK imports").set_defaults(run=cmd_drivers)

    ls = sub.add_parser("list", help="the devices plugged in, with identity, link and calibration hash")
    ls.add_argument("--fake", action="store_true", help="list the fake drivers' devices instead of the hardware's")
    ls.add_argument("--device", help="only this driver")
    ls.set_defaults(run=cmd_list)

    serve = sub.add_parser("serve", help="own a device: the browser face and the control seam, on loopback")
    serve.add_argument("--device", required=True, help="a registered driver (see `drivers`)")
    serve.add_argument("--serial", help="the device's serial, when more than one is plugged in")
    serve.add_argument("--name", required=True, help="the sensor's name: its channels are /<name>/...; lower case letters, digits and hyphens (the Workshop's rule), and not belief, truth, depth, map, tf or miniview")
    serve.add_argument("--ws-port", required=True, type=int, help="the browser face's port; 0 for a free one")
    serve.add_argument("--control-port", required=True, type=int, help="the control seam's port; 0 for a free one")
    serve.add_argument("--start", help="streams to start at once, comma separated (else a controller starts them)")
    serve.add_argument("--recordings", type=Path, help="the folder recordings and snapshots are written to, on any disk (an external one too); it must exist, and one that is set and missing is reported, never created. Unset: <state>/recordings")
    serve.add_argument("--state", type=Path, help="the reader's state folder (default: the platform's per-user one, outpost/ under XDG_STATE_HOME or ~/.local/state, ~/Library/Application Support on macOS); recordings go to its recordings/ folder when --recordings is unset, and that folder is created")
    serve.add_argument("--min-free-gb", type=float, default=DEFAULT_MIN_FREE_BYTES / 1_000_000_000, help="a recording is refused, or stops cleanly, when the recordings disk has less than this many GB (10^9 bytes) free (default %(default)g)")
    serve.set_defaults(run=cmd_serve)

    view = sub.add_parser("view", help="the standalone viewer page on loopback: it reads a reader's browser face, and its control seam when given; it records nothing")
    view.add_argument("--port", required=True, type=int, help="the page's port; 0 for a free one (printed)")
    view.add_argument("--ws", required=True, help="the reader's browser face, ws://127.0.0.1:PORT (loopback only)")
    view.add_argument("--control", help="the reader's control seam, 127.0.0.1:PORT: the page then shows the device and may set a stats region; without it the page is view only")
    view.set_defaults(run=cmd_view)

    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
