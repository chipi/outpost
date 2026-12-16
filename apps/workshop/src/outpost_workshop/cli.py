"""`outpost-workshop serve --port P --units PATH --state DIR [--sensors DIR] [--reader NAME=HOST:CONTROL/WS/RECORDINGS,...]`"""
import argparse
import sys
from pathlib import Path

from . import api, seam
from .server import WorkshopServer

DEFAULT_SENSORS = Path(__file__).resolve().parents[4] / "sensors"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="outpost-workshop", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    serve = sub.add_parser("serve", help="serve the API and the pages on loopback")
    serve.add_argument("--port", required=True, type=int, help="the port; 0 for a free one (printed)")
    serve.add_argument("--host", default="127.0.0.1", help="loopback only; any other address is refused")
    serve.add_argument("--units", required=True, type=Path, help="the units file (RFC-0043 section 3.3)")
    serve.add_argument("--sensors", type=Path, default=DEFAULT_SENSORS, help="the sensor pages' folder (default: the repository's sensors/)")
    serve.add_argument("--state", required=True, type=Path, help="the Workshop's state folder, where presets are kept as presets/<sha256>.json (no default)")
    serve.add_argument("--reader", default="", help="sensor readers, NAME=HOST:CONTROL/WS/RECORDINGS of each: the control seam, and the browser face (Foxglove) and the recordings server the page opens itself; /WS/RECORDINGS may be left out together; comma separated, loopback only")
    args = parser.parse_args(argv)
    try:
        if not args.sensors.is_dir():
            raise ValueError(f"--sensors {args.sensors} is not a folder")
        if not args.units.is_file():
            raise ValueError(f"--units {args.units} is not a file")
        if args.state.exists() and not args.state.is_dir():
            raise ValueError(f"--state {args.state} is not a folder")
        workshop = api.Workshop(args.sensors, args.units, seam.parse_readers(args.reader), args.state, seam.parse_ws_ports(args.reader),
                                seam.parse_recordings_ports(args.reader))
        server = WorkshopServer(args.port, workshop, args.host)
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
