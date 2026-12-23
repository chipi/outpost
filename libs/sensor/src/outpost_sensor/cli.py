"""`outpost-sensor`: drivers, list, check, serve, view."""

import argparse
import json
import os
import signal
import sys
import threading
from dataclasses import asdict, is_dataclass
from pathlib import Path

from runfile import installation, layout

from outpost_sensor import CONTRACT, conformance, registry, report
from outpost_sensor.control import ControlServer
from outpost_sensor.entrance import TOKEN_ENV, Entrance
from outpost_sensor.face import Face, FaceConfig
from outpost_sensor.lease import GateLease
from outpost_sensor.net import LOOPBACK
from outpost_sensor.reader import Reader
from outpost_sensor.recordings import RecordingsServer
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
            driver = registry.load(name)
            devices = driver.detect()
        except registry.DriverUnavailable as exc:
            print(f"{name}: {exc}", file=sys.stderr)
            continue
        if not devices and driver.address_help:
            print(f"{name}: lists no device: {driver.address_help}", file=sys.stderr)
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


def _show(value) -> str:
    if hasattr(value, "to_dict"):
        value = value.to_dict()
    elif is_dataclass(value) and not isinstance(value, type):
        value = asdict(value)
    elif isinstance(value, tuple) and len(value) == 2 and isinstance(value[0], str):
        return f"{value[0]}: {_show(value[1])}"
    return json.dumps(value, sort_keys=True, default=repr) if isinstance(value, (dict, list)) else repr(value)


def cmd_check(args) -> int:
    """The driver conformance kit against the real device, no reader running: every value read is printed, and each check with the value it saw."""
    try:
        device = registry.find(args.device, args.serial)
    except registry.DriverUnavailable as exc:
        print(f"outpost-sensor: {exc}", file=sys.stderr)
        return 2
    only = [s for s in args.streams.split(",") if s] if args.streams else None
    report_file = getattr(args, "report", None)
    if report_file is not None and not report_file.parent.is_dir():
        print(f"outpost-sensor: --report's folder {report_file.parent} does not exist", file=sys.stderr)
        return 2
    try:
        driver = registry.load(args.device)
    except registry.DriverUnavailable:
        driver = None

    def on_result(r) -> None:
        print(f"{'PASS' if r.ok else 'FAIL'} {r.name}  seen: {r.seen}" + ("" if r.ok else f"  because: {r.why}"), flush=True)

    heard = report.Collector()

    def on_fact(label, value) -> None:
        heard.hear(label, value)
        print(f"READ {label}: {_show(value)}", flush=True)

    run = conformance.Run(on_fact=on_fact, on_result=on_result)
    print(f"checking {args.device} {device.serial}" + (f", streams {','.join(only)}" if only else ""), flush=True)
    crashed = False
    try:
        conformance.run_device_checks(device, driver, frames=args.frames, timeout=args.timeout, streams=only, run=run)
    except Exception as exc:  # the kit records what it can; a failure outside a check is still one
        print(f"FAIL the checks ran to completion  seen: {type(exc).__name__}: {exc}", flush=True)
        run.results.append(conformance.Result("the checks ran to completion", False, f"{type(exc).__name__}: {exc}", "the kit raised outside a check"))
        crashed = True
    failed = run.failed
    if not crashed:
        print(f"CHECK {args.device}: {len(run.results) - len(failed)} passed, {len(failed)} failed", flush=True)
    if report_file is not None:
        try:
            report.write(report_file, report.build(heard, run.results, args.device, driver, device.serial))
        except (ValueError, OSError) as exc:
            print(f"outpost-sensor: the report was not written: {exc}", file=sys.stderr)
            return 1
        print(f"report: {report_file} (serial removed)", flush=True)
    return 1 if failed else 0


def _write_address_file(path: Path, doc: dict) -> None:
    """Atomic, so a host service that sees the file sees all of it."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with open(tmp, "w") as f:
            json.dump(doc, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def runs_folder(path: Path | None) -> tuple[Path | None, str]:
    """(the runs folder, why none) for a recording that comes with a run header (RFC-0042's amendment, A2): `layout.runs` of the installation named by
    --installation, or, with no flag, of the machine's own (`runfile.installation.where`). A named file that cannot be used is an error; the machine's own
    that cannot is no folder, and a recording that asks for one is refused with why: a reader that records plain files needs none."""
    try:
        return layout.runs(installation.load(path, required=path is not None)), ""
    except (installation.InstallationError, installation.NotNamed) as exc:
        if path is not None:
            raise
        return None, f"no runs folder: {' '.join(str(exc).split())}"


def cmd_serve(args) -> int:
    camera_socket, camera_config = getattr(args, "camera_socket", None), getattr(args, "camera_config", None)
    if (camera_socket is None) != (camera_config is None):
        print("outpost-sensor: --camera-socket and --camera-config go together", file=sys.stderr)
        return 2
    face_config = None
    if camera_config is not None:
        try:
            face_config = FaceConfig.load(camera_config)
        except ValueError as exc:
            print(f"outpost-sensor: {' '.join(str(exc).split())}", file=sys.stderr)
            return 2
        if not camera_socket.parent.is_dir():
            print(f"outpost-sensor: --camera-socket's folder {camera_socket.parent} does not exist", file=sys.stderr)
            return 2
    try:
        entrance = Entrance.from_env(getattr(args, "allow_host", []))
    except ValueError as exc:
        print(f"outpost-sensor: {exc}", file=sys.stderr)
        return 2
    lease = None
    if getattr(args, "gate", None) is not None:
        try:
            lease = GateLease(args.gate)
        except ValueError as exc:
            print(f"outpost-sensor: {exc}", file=sys.stderr)
            return 2
    address_file = args.address_file
    if address_file is not None and not address_file.parent.is_dir():
        print(f"outpost-sensor: --address-file's folder {address_file.parent} does not exist", file=sys.stderr)
        return 2
    try:
        device = registry.find(args.device, args.serial)
        if args.min_free_gb < 0:
            raise ValueError("--min-free-gb must not be negative")
        runs, runs_why = runs_folder(getattr(args, "installation", None))
        reader = Reader(device, args.name, args.ws_port, LOOPBACK, recordings=args.recordings, state=args.state,
                        min_free_bytes=int(args.min_free_gb * 1_000_000_000), runs=runs, runs_why=runs_why, entrance=entrance)
    except (registry.DriverUnavailable, ValueError, installation.InstallationError, installation.NotNamed) as exc:
        print(f"outpost-sensor: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # a device that will not open: one line, so a host service reading the log finds the reason at once
        print(f"outpost-sensor: cannot start the reader: {type(exc).__name__}: {' '.join(str(exc).split())}", file=sys.stderr)
        return 1
    try:
        control = ControlServer(reader, args.control_port, LOOPBACK, lease)
    except (ValueError, OSError) as exc:
        reader.close()
        print(f"outpost-sensor: {exc}", file=sys.stderr)
        return 2
    try:
        served = RecordingsServer(reader.recorder, args.recordings_port, LOOPBACK, entrance)
    except (ValueError, OSError) as exc:
        control.close()
        reader.close()
        print(f"outpost-sensor: {exc}", file=sys.stderr)
        return 2
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    written = False
    face = None
    try:
        if args.start:
            reader.start_streams(args.start.split(","))
        if face_config is not None:
            face = Face(reader, face_config, camera_socket).start()
            print(f"camera face: {camera_socket}", flush=True)
        ident = reader.identity
        print(f"{ident.maker} {ident.model} {ident.serial} as {args.name!r}")
        print(f"browser face: ws://{LOOPBACK}:{reader.ws_port}")
        print(f"control seam: {LOOPBACK}:{control.port}")
        print(f"recordings: http://{LOOPBACK}:{served.port}/")
        if entrance is not None:  # never the token: a log line is read by more people than the environment is
            print(f"remote entrance: browser face and recordings answer a request that is not local only with {TOKEN_ENV}'s token, for hosts: "
                  f"{', '.join(sorted(entrance.hosts)) or '(none named: every remote request is refused)'}; the control seam stays on loopback", flush=True)
        rec = reader.recorder
        if args.recordings is None:
            # the default folder is made at start, not at the first recording: a host service reports it as soon as the reader is up (step 3); a folder
            # that was set is still only reported, never created (an unplugged disk looks like a missing one)
            try:
                rec.folder.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                print(f"outpost-sensor: the default recordings folder {rec.folder} cannot be created: {e}", file=sys.stderr)
        print(f"runs folder: {runs if runs is not None else '(none: ' + runs_why + ')'}", flush=True)
        print(f"recordings folder: {rec.folder}" + ("" if args.recordings is None else " (set)") + ("" if rec.folder.is_dir() or args.recordings is None else " (does not exist: recording will be refused)"), flush=True)
        if address_file is not None:
            _write_address_file(address_file, {
                "contract": CONTRACT, "name": args.name, "pid": os.getpid(),
                "ws": f"ws://{LOOPBACK}:{reader.ws_port}", "control": f"{LOOPBACK}:{control.port}",
                "recordings": f"http://{LOOPBACK}:{served.port}/",
                "device": {"maker": ident.maker, "model": ident.model, "serial": ident.serial},
            })
            written = True
        stop.wait()
    finally:
        if face is not None:
            face.stop()
        served.close()
        control.close()
        reader.revert_settings()  # a closed connection's handler does this too, but on a daemon thread that nothing joins: the process can exit before it is done
        reader.close()
        if written:
            address_file.unlink(missing_ok=True)  # last: its presence says the reader is up, so it goes once everything is closed
    return 0


def cmd_view(args) -> int:
    try:
        server = ViewServer(args.ws, args.control, args.port, recordings=args.recordings)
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

    check = sub.add_parser("check", help="open the real device (no reader running) and run the driver conformance kit: every value read is printed, each check is PASS or FAIL with the value it saw; exits 1 on any FAIL")
    check.add_argument("--device", required=True, help="a registered driver (see `drivers`)")
    check.add_argument("--serial", help="the device's serial, when more than one is plugged in")
    check.add_argument("--streams", help="only these streams' frames are checked, comma separated (default: every stream the device offers)")
    check.add_argument("--frames", type=int, default=5, help="frames to read from each stream (default %(default)s)")
    check.add_argument("--timeout", type=float, default=10.0, help="seconds to wait for those frames (default %(default)g)")
    check.add_argument("--report", type=Path, help="also write the check as a JSON report to this file, the unit's serial removed (the evidence a sensor page's `verified` names; the Workshop's Promote step reads it). Its folder must exist (exit 2 if not)")
    check.set_defaults(run=cmd_check)

    serve = sub.add_parser("serve", help="own a device: the browser face and the control seam, on loopback")
    serve.add_argument("--device", required=True, help="a registered driver (see `drivers`)")
    serve.add_argument("--serial", help="the device's serial, when more than one is plugged in")
    serve.add_argument("--name", required=True, help="the sensor's name: its channels are /<name>/...; lower case letters, digits and hyphens (the Workshop's rule), and not belief, truth, depth, map, tf or miniview")
    serve.add_argument("--ws-port", required=True, type=int, help="the browser face's port; 0 for a free one")
    serve.add_argument("--control-port", required=True, type=int, help="the control seam's port; 0 for a free one")
    serve.add_argument("--recordings-port", required=True, type=int, help="the port the reader serves its recordings on, GET only and byte-ranged, for a page to replay (printed as recordings: http://127.0.0.1:PORT/); 0 for a free one")
    serve.add_argument("--allow-host", action="append", default=[], metavar="HOST", help=f"a public host name a browser on another machine reaches this reader at, through a TLS terminator on this machine (reader.example.net, lab.example.net:8445; "
                       f"repeat it for each: the reader's own and the page's). Needs the token in ${TOKEN_ENV} (never an argument); with it, the browser face and the recordings server answer a request that is not local only with an allowed Host, "
                       "an allowed Origin and the token as the query parameter `token`. Loopback is always allowed and answered as before; the control seam is loopback only (ADR-0042's amendment of 2026-12-23)")
    serve.add_argument("--start", help="streams to start at once, comma separated (else a controller starts them)")
    serve.add_argument("--recordings", type=Path, help="the folder recordings and snapshots are written to, on any disk (an external one too); it must exist, and one that is set and missing is reported, never created. Unset: <state>/recordings")
    serve.add_argument("--state", type=Path, help="the reader's state folder (default: the platform's per-user one, outpost/ under XDG_STATE_HOME or ~/.local/state, ~/Library/Application Support on macOS); recordings go to its recordings/ folder when --recordings is unset, and that folder is created")
    serve.add_argument("--installation", type=Path, help="the installation file whose `data` folder the reader writes runs under (<data>/runs): a `record.start` with a `run` header writes a run there, from its first frame. Unset: this machine's own installation file, found when a run is asked for; a reader that records plain files needs none. A named file that cannot be read is exit 2")
    serve.add_argument("--min-free-gb", type=float, default=DEFAULT_MIN_FREE_BYTES / 1_000_000_000, help="a recording is refused, or stops cleanly, when the recordings disk has less than this many GB (10^9 bytes) free (default %(default)g)")
    serve.add_argument("--address-file", type=Path, help="written atomically as JSON once the three servers listen, the device is open and the --start streams run (contract, name, pid, the three addresses, the device's identity), for a host service that started this reader on port 0; removed on a clean stop. Its folder must exist (exit 2 if not)")
    serve.add_argument("--camera-socket", type=Path, help="serve the navigator's camera face (seam 7) on this Unix socket, removed on exit; goes with --camera-config. Its folder must exist (exit 2 if not)")
    serve.add_argument("--camera-config", type=Path, help="the face's values as JSON (hfov_deg, vfov_deg, range_m, period_s, mount, kinds), every key required; generated from the robot's profile by the launcher, never written by hand (CONTRACT.md, \"The navigator's face\"). A bad file is exit 2")
    serve.add_argument("--gate", help="the robot's gate, HOST:PORT or a Unix socket's path: the controller's methods (controller.acquire, streams.start and stop, settings.apply, record.start and stop, snapshot) are refused, -32000 with data.code lease_held_by_other, lease_not_held or gate_unreachable, unless `gate.who` says the lease is held by the Workshop's client (`workshop`). Reads stay free. Unset: the desk's rule, no gate asked (ADR-0042 decision 7)")
    serve.set_defaults(run=cmd_serve)

    view = sub.add_parser("view", help="the standalone viewer page on loopback: it reads a reader's browser face, and its control seam when given; it records nothing")
    view.add_argument("--port", required=True, type=int, help="the page's port; 0 for a free one (printed)")
    view.add_argument("--ws", required=True, help="the reader's browser face, ws://127.0.0.1:PORT (loopback only)")
    view.add_argument("--control", help="the reader's control seam, 127.0.0.1:PORT: the page then shows the device and may set a stats region; without it the page is view only")
    view.add_argument("--recordings", help="the reader's recordings address, http://127.0.0.1:PORT/ (its --recordings-port): the page then replays a recording from the reader itself; this server forwards nothing")
    view.set_defaults(run=cmd_view)

    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
