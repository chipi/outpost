"""`outpost-workshop serve --port P --units PATH --sensors DIR [--reader NAME=HOST:PORT,...]`"""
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
    serve.add_argument("--reader", default="", help="sensor readers to ask, NAME=HOST:PORT of each control seam, comma separated (loopback only)")
    args = parser.parse_args(argv)
    try:
        if not args.sensors.is_dir():
            raise ValueError(f"--sensors {args.sensors} is not a folder")
        if not args.units.is_file():
            raise ValueError(f"--units {args.units} is not a file")
        server = WorkshopServer(args.port, api.Workshop(args.sensors, args.units, seam.parse_readers(args.reader)), args.host)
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
