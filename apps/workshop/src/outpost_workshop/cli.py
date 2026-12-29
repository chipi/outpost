"""`outpost-workshop serve --port P [--units PATH] [--state DIR] [--sensors DIR] [--lessons DIR] [--catalog DIR] [--installation PATH]`
`outpost-workshop mcp --url U`: the read-only MCP server over stdio, a client of a running `serve` (OUTPOST_WORKSHOP_URL)"""
import argparse
import json
import os
import signal
import sys
from pathlib import Path

from runfile import installation, layout, registry
from worlds import designer

from . import api, carried, catalogs, modelask, seam
from . import datasets as datasets_mod
from . import server as server_mod
from .server import WorkshopServer

DEFAULT_SENSORS = Path(__file__).resolve().parents[4] / "sensors"
DEFAULT_LESSONS = Path(__file__).resolve().parents[4] / "lessons"

LIVE_EVERY_S = 5.0  # how often the Workshop asks the readers for the inventory's Live column


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="outpost-workshop", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    serve = sub.add_parser("serve", help="serve the API and the pages on loopback")
    serve.add_argument("--port", required=True, type=int, help="the port; 0 for a free one (printed)")
    serve.add_argument("--host", default="127.0.0.1", help="loopback only; any other address is refused")
    serve.add_argument("--units", type=Path, help="the units file (RFC-0043 section 3.3), over the installation's `units`; with neither, <data>/state/workshop/units.json (made empty when the Workshop starts)")
    serve.add_argument("--sensors", type=Path, default=DEFAULT_SENSORS, help="the SHARED catalog's sensor pages folder (default: the repository's sensors/); the private and other catalogs are the installation's `catalog` and `catalogs` (RFC-0046 A3)")
    serve.add_argument("--lessons", type=Path, default=DEFAULT_LESSONS, help="the lessons folder (RFC-0049; default: the repository's lessons/): a folder per lesson and constants.json. Held for the lesson routes of step L-2; nothing serves it yet")
    serve.add_argument("--catalog", type=Path, help="the private catalog's folder for this run, over the installation's `catalog`; with neither, the default folder in your documents (created when the Workshop starts); a folder that is set and missing is reported, never created")
    serve.add_argument("--state", type=Path, help="the Workshop's state folder, where presets are kept as presets/<sha256>.json; default <data>/state/workshop")
    serve.add_argument("--designer", type=Path, help="the model that makes worlds from words: a planner.json (base_url, model, token_file, timeout_s); default <state>/designer.json; with neither, worlds start from an example")
    serve.add_argument("--installation", type=Path, help=f"the lab's installation file (runfile.installation; default ${installation.ENV}, else {installation.DEFAULT}): its `observatory` (the URL the unit page reads a unit's runs from), its `gateway` (the model tools' LiteLLM base, key file and models; RFC-0055), its `readers` "
                       '({NAME: {"host"?, "control", "ws"?, "recordings"?}}, loopback only), `units`, `catalog` and `catalogs`. '
                       "Without a file no reader is configured")
    serve.add_argument("--reader", help=argparse.SUPPRESS)  # removed: readers come from the installation (ADR-0042 decision 3); refused with a message below
    mcp = sub.add_parser("mcp", help="the read-only MCP server for an agent, over stdio, a client of a running Workshop (RFC-0042 seam 21)")
    mcp.add_argument("--url", default=os.environ.get("OUTPOST_WORKSHOP_URL"), help="the Workshop's address (OUTPOST_WORKSHOP_URL); there is no default")
    args = parser.parse_args(argv)
    if args.cmd == "mcp":
        if not args.url:
            parser.error("mcp needs the Workshop's address: --url URL or OUTPOST_WORKSHOP_URL (there is no default)")
        from .mcp_server import build_server  # the MCP SDK is only needed here

        build_server(args.url).run("stdio")
        return 0
    try:
        if args.reader is not None:
            raise ValueError("--reader is gone: readers are named in the installation file (`readers`, {NAME: {\"control\": P, \"ws\": P, \"recordings\": P}}), which is where ADR-0042 decision 3 says their addresses come from")
        inst = load(args.installation)
        readers, ws_ports, recordings_ports, private, others = seam.from_installation(inst)
        ws_public, recordings_public = seam.public_from_installation(inst)
        if not args.sensors.is_dir():
            raise ValueError(f"--sensors {args.sensors} is not a folder")
        if not args.lessons.is_dir():
            raise ValueError(f"--lessons {args.lessons} is not a folder")
        units_default = args.units is None and (inst is None or inst.units is None)
        units = args.units or need(layout.units, inst, "--units FILE")
        state = args.state or need(layout.workshop, inst, "--state DIR")
        if not units.is_file() and not (units_default and not units.exists()):
            raise ValueError(f"{'--units ' if args.units else 'the units file '}{units} is not a file")
        if state.exists() and not state.is_dir():
            raise ValueError(f"--state {state} is not a folder")
        try:
            datasets = layout.datasets(inst)   # where W1c keeps its datasets (RFC-0056 section 1); a Workshop whose installation names no data folder offers no Label
        except installation.NotNamed:
            datasets = None
        if datasets is not None and inst is not None and inst.gateway is not None and (why_off := datasets_mod.Datasets.off_reason(datasets)):
            print(why_off, file=sys.stderr, flush=True)
        desk, why_not = modelask.ModelDesk.from_installation(inst.gateway if inst is not None else None, state, datasets)
        if why_not:
            print(f"modelgate: not offered: {why_not}", flush=True)   # a typo in the settings is not silent; the Workshop still starts, without the model tools
        cats = catalogs.Catalogs.build(args.sensors, private, others, args.catalog)
        workshop = api.Workshop(args.sensors, units, readers, state, ws_ports, recordings_ports, cats, observatory=inst.observatory if inst is not None else None, lessons=args.lessons, live_every=LIVE_EVERY_S, ws_public=ws_public, recordings_public=recordings_public, models=desk, robot_pictures=robot_pictures(inst), carried=lambda: carried.of(inst),
                                trainers=None if inst is None else lambda: installation.load(args.installation).trainers)
        asked = designer.load(args.designer or state / "designer.json")
        if asked is not None:
            workshop.designer = (asked, "")
        elif args.designer:
            raise ValueError(f"--designer {args.designer} is not a file")
        server = WorkshopServer(args.port, workshop, args.host, server_mod.read_token())
        # last, so a refused start leaves nothing behind: the default private folder and the default units file are made once the Workshop is going to run
        if cats.ensure_default():
            print(f"catalog: made the private catalog {cats.private.folder}", flush=True)
        if not units.exists():
            units.parent.mkdir(parents=True, exist_ok=True)
            units.write_text("{}\n")
            print(f"units: made an empty units file {units}", flush=True)
    except (ValueError, OSError) as e:
        print(f"outpost-workshop: {e}", file=sys.stderr)
        return 2
    signal.signal(signal.SIGTERM, _terminate)      # `docker stop`: as a container's first process it would otherwise ignore SIGTERM and be killed after the grace period
    try:
        print(f"workshop: http://{args.host}:{server.port}/", flush=True)  # inside the try: a SIGTERM sent as soon as this is read must not land outside it
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0



def robot_pictures(inst) -> dict:
    """{robot: its picture} for the robots the installation registers. One whose registration cannot be read has no picture here: Mission Control is where that is said."""
    out = {}
    for name in registry.names(inst):
        try:
            image = getattr(registry.module(name, inst), "IMAGE", None)
        except (LookupError, registry.RegistrationError):
            continue
        if image is not None:
            out[name] = image
    return out


def _terminate(*_):
    raise KeyboardInterrupt


def load(path):
    """The lab's installation (`--installation`, else $OUTPOST_INSTALLATION, else the default), or None when no file is there and none was named.
    A file of the Workshop's own shape from before integration (no `installation` key) is refused with what to change."""
    try:
        return installation.load(path, required=path is not None)
    except installation.InstallationError as e:
        where = installation.where(path)
        try:
            doc = json.loads(where.read_text())
        except (OSError, ValueError):
            doc = None
        if isinstance(doc, dict) and "installation" not in doc and set(doc) & {"readers", "recordings", "catalog", "catalogs", "units"}:
            raise ValueError(f"{where} is a Workshop installation file of before integration: add \"installation\": 1 to it, and it is the lab's one "
                             f"installation file (ADR-0042 decision 3)") from None
        raise ValueError(str(e)) from None


def need(folder, inst, flag) -> Path:
    try:
        return folder(inst)
    except installation.NotNamed as e:
        raise ValueError(f"{e}; or start the Workshop with {flag}") from None


if __name__ == "__main__":
    sys.exit(main())
