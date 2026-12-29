"""The echo record: what the navigator did with one echo of a 1-D range sensor (stored, known already, a known wall's, too far, no pose), by the obstacle memory or by the
safety stop. Written, checked and read like a range frame, its frame named by sensor and seq; the run's format stays 2 (ADR-0034 decision 3).
Run: cd libs/runfile && uv run python tests/test_echo_record.py"""

import atexit
import shutil
import tempfile
from pathlib import Path

from helpers import Checks
from runfile import keys, mcapio, validate
from runfile.store import build

check = Checks("ECHO RECORD")
tmp = Path(tempfile.mkdtemp(prefix="echo-record-"))
atexit.register(shutil.rmtree, tmp, True)


def echo(seq=3, by="memory", outcome="stored", pose=(0.1, 0.0, 0.0), stored=None, wall=None, **more) -> dict:
    return {"seq": seq, "sensor": "range", "range_m": 0.42, "by": by, "outcome": outcome, "pose": None if pose is None else list(pose), "stored": stored, "wall": wall, **more}


ECHOES = [(1.0, "echo", echo(stored=[0.6, 0.0], t_src=1.0)), (1.05, "echo", echo(by="reflex", outcome="already_known", stored=[0.61, 0.0])),
          (1.1, "echo", echo(4, outcome="known_wall", wall=[0.55, 0.12])), (1.15, "echo", echo(7, outcome="same_look")), (1.2, "echo", echo(5, outcome="too_far")), (1.3, "echo", echo(6, outcome="no_pose", pose=None))]


def written(name: str, records: list) -> Path:
    key = keys.make_key("nxt", "unmapped", name)
    robot = {"name": "nxt", "radius": 0.10, "height": 0.12}
    return mcapio.write(keys.run_dir(tmp, key), mcapio.new_run(key, robot, "unmapped", "goal-run", 1_700_000_000_000_000_000), records)


run = written("with-echoes", ECHOES + [(1.4, "end", {"verdict": "reached"})])
back = [(round(t, 3), k, p) for t, k, p in mcapio.read(run.parent, keep_raw=True) if k == "echo"]
check("every outcome is written and read back as the writer gave it", back == ECHOES, back)
view = [p for _, k, p in mcapio.read(run.parent) if k == "echo"]
check("the pages' view leaves out t_src and keeps the rest", "t_src" not in view[0] and view[1:] == [p for _, _, p in ECHOES[1:]], view[0])
d = build(mcapio.read(run.parent))
check("the run is built with no reject, its echoes in order, one frame with one by the memory and one by the safety stop",
      d.run["rejects"] == 0 and [(e["seq"], e["by"]) for e in d.echoes] == [(3, "memory"), (3, "reflex"), (4, "memory"), (7, "memory"), (5, "memory"), (6, "memory")] and d.counts["echoes"] == 6,
      (d.run["first_error"], d.echoes))
check("the run's format is still 2", mcapio.read(run.parent)[0][2]["format"] == 2)
plain = build(mcapio.read(written("without", [(1.0, "end", {"verdict": "reached"})]).parent))
check("a run without echoes has none, and the same streams", plain.echoes == [] and [s["id"] for s in plain.run["streams"]] == [s["id"] for s in d.run["streams"]])
for name, p in {"no seq": {**echo(stored=[0, 0]), "seq": None}, "no sensor": {**echo(stored=[0, 0]), "sensor": ""}, "an unknown reader": echo(by="planner", stored=[0, 0]),
                "an unknown outcome": echo(outcome="ignored"), "a stored echo with no point": echo(), "a known wall with no cell": echo(outcome="known_wall"),
                "a wall for a stored echo": echo(stored=[0, 0], wall=[0, 0]), "a pose for no_pose": echo(outcome="no_pose"), "no pose for a stored one": echo(pose=None, stored=[0, 0]),
                "a range that is no number": {**echo(outcome="too_far"), "range_m": float("nan")}}.items():
    check(f"the validator refuses {name}", validate.check(1.0, "echo", p, 0.0) is not None, p)

check.done()
