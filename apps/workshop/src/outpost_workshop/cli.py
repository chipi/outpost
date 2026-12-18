"""`outpost-workshop serve --port P --units PATH --state DIR [--sensors DIR] [--catalog DIR] [--installation PATH]`"""
import argparse
import sys
from pathlib import Path

from . import api, catalogs, seam
from .server import WorkshopServer

DEFAULT_SENSORS = Path(__file__).resolve().parents[4] / "sensors"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="outpost-workshop", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    serve = sub.add_parser("serve", help="serve the API and the pages on loopback")
    serve.add_argument("--port", required=True, type=int, help="the port; 0 for a free one (printed)")
    serve.add_argument("--host", default="127.0.0.1", help="loopback only; any other address is refused")
    serve.add_argument("--units", required=True, type=Path, help="the units file (RFC-0043 section 3.3)")
    serve.add_argument("--sensors", type=Path, default=DEFAULT_SENSORS, help="the SHARED catalog's sensor pages folder (default: the repository's sensors/); the private and other catalogs are the installation's `catalog` and `catalogs` (RFC-0046 A3)")
    serve.add_argument("--catalog", type=Path, help="the private catalog's folder for this run, over the installation's `catalog`; with neither, the default folder in your documents (created when the Workshop starts); a folder that is set and missing is reported, never created")
    serve.add_argument("--state", required=True, type=Path, help="the Workshop's state folder, where presets are kept as presets/<sha256>.json (no default)")
    serve.add_argument("--installation", type=Path, help='the installation file (JSON) that names the sensor readers: {"readers": {NAME: {"host"?, "control", "ws"?, "recordings"?}}, "recordings"?: FOLDER}: the control seam, and the browser face (Foxglove) and the recordings server the page opens itself; loopback only; FOLDER is the recordings folder every reader\'s own --recordings must be, checked against each one\'s. Without it no reader is configured')
    serve.add_argument("--reader", help=argparse.SUPPRESS)  # removed: readers come from the installation (ADR-0042 decision 3); refused with a message below
    args = parser.parse_args(argv)
    try:
        if args.reader is not None:
            raise ValueError("--reader is gone: readers are named in the installation file (--installation PATH, JSON {\"readers\": {NAME: {\"control\": P, \"ws\": P, \"recordings\": P}}}), which is where ADR-0042 decision 3 says their addresses come from")
        if args.installation is not None and not args.installation.is_file():
            raise ValueError(f"--installation {args.installation} is not a file")
        readers, ws_ports, recordings_ports, recordings = seam.load_installation(args.installation) if args.installation else ({}, {}, {}, None)
        private, others = seam.load_catalog_settings(args.installation) if args.installation else (None, [])
        if not args.sensors.is_dir():
            raise ValueError(f"--sensors {args.sensors} is not a folder")
        if not args.units.is_file():
            raise ValueError(f"--units {args.units} is not a file")
        if args.state.exists() and not args.state.is_dir():
            raise ValueError(f"--state {args.state} is not a folder")
        cats = catalogs.Catalogs.build(args.sensors, private, others, args.catalog)
        workshop = api.Workshop(args.sensors, args.units, readers, args.state, ws_ports, recordings_ports, recordings, cats)
        server = WorkshopServer(args.port, workshop, args.host)
        # last, so a refused start leaves nothing behind: the default private folder is made once the Workshop is going to run
        if cats.ensure_default():
            print(f"catalog: made the private catalog {cats.private.folder}", flush=True)
    except (ValueError, OSError) as e:
        print(f"outpost-workshop: {e}", file=sys.stderr)
        return 2
    print(f"workshop: http://{args.host}:{server.port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
