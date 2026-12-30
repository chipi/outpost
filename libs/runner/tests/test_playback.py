"""outpost-runner playback (RFC-0067 4.2): the error against the truth by hand, and the whole command on a made recording with the camera robot's own program: with the code that drove the positions are the
drive's own, and a drive that was not recorded is refused naming how to record one.
Run: cd libs/runner && uv run python tests/test_playback.py"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from outpost_runner import playback

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


S = 1_000_000_000
truth = [(k * S, [float(k), 0.0, 0.0]) for k in range(5)]
e = playback.error([(0, [0.0, 0.1, 0.0]), (S, [1.0, 0.2, 0.0]), (2 * S + 10_000_000, [2.0, 0.5, 0.0])], truth)
check("the error is each position against the truth of its moment", e == {"median": 0.2, "worst": 0.5, "of": 3}, e)
check("must not count: a position with no truth near its moment", playback.error([(int(2.5 * S), [9.0, 9.0, 0.0])], truth) is None)

tmp = Path(tempfile.mkdtemp(prefix="playback-cmd-"))
run = tmp / "run"
run.mkdir()
inst = tmp / "installation.json"           # this checkout's robot, whatever the machine has registered
inst.write_text(json.dumps({"installation": 1, "data": str(tmp / "data"), "index": str(tmp / "index.sqlite"), "state": str(tmp / "state"),
                            "robots": {"ev3-base-oak": {"registration": str(Path(__file__).resolve().parents[3] / "robots" / "ev3-base-oak" / "registration.json")}}}))
ENV = {**os.environ, "OUTPOST_INSTALLATION": str(inst)}
cmd = [sys.executable, "-m", "outpost_runner.main", "playback", str(run), "--position", "--robot", "ev3-base-oak"]
p = subprocess.run(cmd, capture_output=True, text=True, env=ENV)
check("a drive that was not recorded: refused, naming --inputs", p.returncode != 0 and "--inputs" in p.stderr, p.stderr[-300:])

rows = [{"kind": "about", "about": {"program": "made", "wall_ns": 100 * S}}, {"kind": "note", "what": "place", "pose": [1.0, 2.0, 0.0]}]
for n in range(40):
    rows.append({"link": "robot", "kind": "stream", "msg": {"method": "robot.state", "params": {"t_ns": S + n * S // 20, "odom": {"position": [0.01 * n, 0.0, 0.0], "yaw": 0.0}}}})
rows[1], rows[2] = rows[2], rows[1]          # the robot is placed once it has said where its wheels are
rows += [{"kind": "note", "what": "fix"}, {"kind": "note", "what": "fixed", "taken": False, "pose": [1.39, 2.0, 0.0]}]
(run / "inputs.jsonl").write_text("".join(json.dumps({"i": i, "t": 50.0 + 0.05 * i, **r}) + "\n" for i, r in enumerate(rows)))
(run / "truth.jsonl").write_text("".join(json.dumps({"wall_ns": 100 * S + k * S // 20, "pose": [1.0 + 0.01 * (k - 2), 2.1, 0.0]}) + "\n" for k in range(1, 45)))
p = subprocess.run(cmd, capture_output=True, text=True, env=ENV)
out = json.loads(p.stdout) if p.returncode == 0 else {}
check("the whole command: this code's position is the drive's own", out.get("apart", {}).get("answered_otherwise") == 0 and out["apart"]["m"]["max"] < 1e-9, (p.returncode, out, p.stderr[-300:]))
check("... and its error is against the truth of the same moments", out.get("error_m", {}).get("of", 0) >= 38 and abs(out["error_m"]["median"] - 0.1) < 0.002 and abs(out["error_m"]["worst"] - 0.1) < 0.02, out.get("error_m"))
print("PLAYBACK-CMD", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
