"""mission-control site (src/mission_control/site_cli.py): the sites through a running API: create, list, show, an area drawn, and the
simulated apartment's rooms drawn in the site frame by a run's start.json (what duck-site did on the files). A real socket, a real state folder.
Run: cd apps/mission-control && uv run python tests/test_site_cli.py"""

import contextlib
import io
import json
import tempfile
import threading
from pathlib import Path

from common import Clock, check, finish, make_mc

from mission_control import cli, site_cli
from mission_control.api import serve
from runfile import scenefile

tmp = Path(tempfile.mkdtemp(prefix="site-cli-"))
mc = make_mc(Clock(), state_dir=tmp / "state")
server = serve(mc, "127.0.0.1", 0)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{server.server_address[1]}"


def run(*argv):
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            code = cli.main(["site", "--url", URL, *argv])
    except SystemExit as exc:
        code = str(exc)
    return code, out.getvalue()


code, out = run("create", "--name", "The simulated apartment", "--kind", "apartment")
sid = out.split()[1]
check("create prints the site's id", code == 0 and sid and "apartment" in out, out)
code, out = run("list")
check("list shows it", code == 0 and sid in out, out)
code, out = run("area", sid, "--name", "Kitchen", "--type", "kitchen", "--outline", "0,0 2,0 2,1.5 0,1.5")
check("an area is drawn", code == 0 and "Kitchen" in out, out)
code, out = run("area", sid, "--name", "Bad", "--outline", "0,0 1,1")
check("a refused outline is said, not crashed", code != 0 and code is not None, (code, out))
code, out = run("show", sid)
check("show lists the area", code == 0 and "1 areas" in out and "Kitchen (kitchen)" in out, out)

start = {"map": [0.0, 0.0, 0.0], "truth": [0.05, 0.0, 0.0], "scale": 0.91}
start_file = tmp / "start.json"
start_file.write_text(json.dumps(start))
code, out = run("create", "--name", "Flat", "--kind", "apartment")
flat = out.split()[1]
code, out = run("sim-areas", flat, "--start", str(start_file))
check("sim-areas draws the six rooms", code == 0 and "6 areas drawn" in out, out)
code, out = run("show", flat)
check("... typed by their names", all(f"({r})" in out for r in ("kitchen", "living", "office", "bedroom", "bath", "corridor")), out)

rooms = [(r.name, r.x0, r.x1, r.y0, r.y1) for r in scenefile.load("apartment").rooms]
office = dict(site_cli.room_outlines(start, rooms))["office"]
xs = [p[0] for p in office]
check("... in the site frame: the world's x is moved by the dock's start (0.05 m)",
      abs(min(xs) - (min(r[1] for r in rooms if r[0] == "office") - 0.05)) < 1e-9, office)

server.shutdown()
finish("test_site_cli")
