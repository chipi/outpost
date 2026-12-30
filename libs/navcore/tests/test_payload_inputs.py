"""A course's navigator keeps what it is told when asked (`--inputs FILE`, RFC-0067): the file is open before the navigator is built, which listens from its first line on, and holds the goal; with no
option there is no file.
Run: cd libs/navcore && uv run python tests/test_payload_inputs.py"""

import sys
import tempfile
from pathlib import Path

from navcore import generic_payload, payload, playback
from runfile import told
from support import check, finish

tmp = Path(tempfile.mkdtemp(prefix="inputs-"))
PROFILE = Path(__file__).resolve().parents[3] / "robots" / "ev3-base-oak" / "profile.json"


class Built(Exception):
    pass


def main(*extra):
    """The command up to where it builds its navigator: was a file being kept by then, and for which sockets?"""
    seen = {}

    def build(sockets, *a, **kw):
        kept = told.kept()
        if kept is not None:
            kept.heard("/x/r.sock", "stream", '{"method": "robot.state"}')
            kept.heard("/x/other.sock", "stream", '{"method": "not.ours"}')
        seen["kept"] = kept is not None
        raise Built

    real = generic_payload.Payload
    sys.argv = ["p", "--robot", "/x/r.sock", "--depth", "/x/d.sock", "--bind", "/x/p.sock", "--out", str(tmp), "--data", str(tmp), "--scene", "s", "--name", "n", "--profile", str(PROFILE), *extra]
    generic_payload.Payload = build
    try:
        generic_payload.main()
    except Built:
        pass
    finally:
        generic_payload.Payload = real
        told.stop()
    return seen["kept"]


check("no --inputs: nothing is kept", main() is False and not list(tmp.glob("*.jsonl")))
kept = main("--inputs", str(tmp / "inputs.jsonl"))
rows = playback.read(tmp / "inputs.jsonl") if kept else []
check("--inputs: the file is open before the navigator is built, and holds what came on its own sockets only",
      kept and [(r["kind"], r.get("link")) for r in rows] == [("about", None), ("stream", "robot")], rows)


class Nav:
    range = None

    def clear_stop(self):
        pass


class P(payload.Payload):
    kinds = ("point",)

    def __init__(self):
        import threading
        self.nav, self.state, self._lock, self.camera = Nav(), "idle", threading.Lock(), None
        self.runlog = type("Log", (), {"key": "k"})()

    def _work(self, kind, spec):
        pass


payload.keep_inputs(tmp / "goal.jsonl", {"robot": "/x/r.sock"}, "p", "1", "sim")
spec = {"kind": "point", "params": {"x": 1.0, "y": 2.0}}
P()._start(spec)
told.stop()
goal = [r for r in playback.read(tmp / "goal.jsonl") if r.get("what") == "goal"]
check("the goal it is given is in the file", len(goal) == 1 and goal[0]["spec"] == spec, goal)
finish("PAYLOAD-INPUTS")
