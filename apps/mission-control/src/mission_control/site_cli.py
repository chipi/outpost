"""mission-control site: the sites the operator keeps, through a running Mission Control's API (RFC-0014 section 3.5).

A client of the API like the MCP server is: it opens no state folder and imports no robot, so a site made here is the one the page shows.
`sim-areas` draws the simulated apartment's rooms as a site's areas, the room outlines moved into the site frame by a run's start.json."""

import json
import math
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_URL = "http://127.0.0.1:8060"


def _compose(a, b):
    c, s = math.cos(a[2]), math.sin(a[2])
    return a[0] + c * b[0] - s * b[1], a[1] + s * b[0] + c * b[1], a[2] + b[2]


def _inverse(a):
    c, s = math.cos(a[2]), math.sin(a[2])
    return -c * a[0] - s * a[1], s * a[0] - c * a[1], -a[2]


def room_outlines(start: dict, rooms) -> list:
    """(name, corners) of each room `(name, x0, x1, y0, y1)` in the site frame: `start`'s map pose is where the world's truth pose is on the site map."""
    map_from_world = _compose(tuple(start["map"]), _inverse(tuple(start["truth"])))
    return [(name, [_compose(map_from_world, (x, y, 0.0))[:2] for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))])
            for name, x0, x1, y0, y1 in rooms]


class Client:
    def __init__(self, url: str, token: str | None = None):
        self.base = url.rstrip("/") + "/api/v1"
        self.token = token

    def call(self, method: str, path: str, body: dict | None = None) -> dict:
        headers = {"Content-Type": "application/json", "X-Client": "mission-control-site"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode() if body is not None else None, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            try:
                err = json.loads(exc.read())["error"]
                raise SystemExit(f"{err['code']}: {err['message']}") from None
            except (ValueError, KeyError, TypeError):
                raise SystemExit(f"http_{exc.code}: {method} {path}") from None
        except urllib.error.URLError as exc:
            raise SystemExit(f"unreachable: Mission Control at {self.base} did not answer ({exc.reason})") from None


def add_arguments(sub) -> None:
    p = sub.add_parser("site", help="the sites the operator keeps, through a running Mission Control's API")
    p.add_argument("--url", default=os.environ.get("MISSION_CONTROL_URL", DEFAULT_URL), help="Mission Control's address (env MISSION_CONTROL_URL)")
    p.add_argument("--token", default=os.environ.get("MISSION_CONTROL_TOKEN"), help="the token the calls carry (env MISSION_CONTROL_TOKEN)")
    s = p.add_subparsers(dest="site_cmd", required=True)
    c = s.add_parser("create", help="a new site: mission-control site create --name Home --kind apartment")
    c.add_argument("--name", required=True)
    c.add_argument("--kind", required=True, help="apartment, office, warehouse, garden, ...")
    s.add_parser("list", help="the sites")
    sh = s.add_parser("show", help="a site's areas and objects")
    sh.add_argument("id")
    n = s.add_parser("name", help="name an object: mission-control site name home fridge_1 'the big fridge'")
    n.add_argument("id")
    n.add_argument("object")
    n.add_argument("label")
    a = s.add_parser("area", help="draw an area: mission-control site area home --name Kitchen --type kitchen --outline '0,0 2,0 2,1.5 0,1.5' (site frame, metres)")
    a.add_argument("id")
    a.add_argument("--name", required=True)
    a.add_argument("--type", help="kitchen, bedroom, office, ... (optional)")
    a.add_argument("--outline", required=True, help="x,y points in order, separated by spaces")
    sa = s.add_parser("sim-areas", help="the simulated apartment's six rooms as a site's areas (the scoreboard's outlines, moved into the site frame by a run's start.json)")
    sa.add_argument("id")
    sa.add_argument("--start", type=Path, required=True, help="a run's start.json (the dock: map and truth)")


def run(args) -> int:
    api = Client(args.url, args.token)
    sid = getattr(args, "id", None)
    if args.site_cmd == "create":
        site = api.call("POST", "/sites", {"name": args.name, "kind": args.kind})["site"]
        print(f"site {site['id']} ({site['name']}, {site['kind']})")
    elif args.site_cmd == "list":
        for site in api.call("GET", "/sites")["sites"]:
            print(f"{site['id']}: {site['name']} ({site['kind']})")
    elif args.site_cmd == "show":
        site = api.call("GET", f"/sites/{sid}")["site"]
        areas = api.call("GET", f"/sites/{sid}/areas")["areas"]
        objects = api.call("GET", f"/sites/{sid}/objects")["objects"]
        print(f"{site['id']}: {site['name']} ({site['kind']}), {len(areas)} areas, {len(objects)} objects")
        for ar in areas:
            print(f"  area {ar['id']}: {ar['name']}" + (f" ({ar['type']})" if ar.get("type") else "") + f", {len(ar['outline'])} points")
        for o in objects:
            print(f"  {o['id']:20s} {o['kind']:14s} ({o['x']:+.2f}, {o['y']:+.2f})" + (f'  "{o["label"]}"' if o.get("label") else ""))
    elif args.site_cmd == "name":
        api.call("POST", f"/sites/{sid}/objects/{args.object}/label", {"label": args.label})
        print(f'{args.object} at {sid} is now "{args.label}"')
    elif args.site_cmd == "area":
        try:
            outline = [[float(v) for v in p.split(",")] for p in args.outline.split()]
        except ValueError as exc:
            sys.exit(str(exc))
        area = api.call("POST", f"/sites/{sid}/areas", {"name": args.name, "type": args.type, "outline": outline})["area"]
        print(f"area {area['id']} {area['name']} at {sid}")
    elif args.site_cmd == "sim-areas":
        from runfile import scenefile

        drawn = 0
        rooms = ((r.name, r.x0, r.x1, r.y0, r.y1) for r in scenefile.load("apartment").rooms)
        for room, corners in room_outlines(json.loads(args.start.read_text()), rooms):
            try:
                api.call("POST", f"/sites/{sid}/areas", {"name": room, "type": room, "outline": [list(c) for c in corners]})
                drawn += 1
            except SystemExit as exc:
                print(f"skipped {room}: {exc}")
        print(f"{sid}: {drawn} areas drawn")
    return 0
