"""outpost-runner playback (RFC-0067 4.2): the error against the truth by hand, and the whole command on a made recording with the camera robot's own program: with the code that drove the positions are the
drive's own, and a drive that was not recorded is refused naming how to record one.
Run: cd libs/runner && uv run python tests/test_playback.py"""

import hashlib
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
SET = [*cmd, "--set", "made-set", "--as", "new"]
p = subprocess.run(SET, capture_output=True, text=True, env=ENV)
check("--set without the drive's record: refused, and nothing is kept", p.returncode != 0 and "runner.json" in p.stderr and not (tmp / "data" / "playbacks").exists(), p.stderr[-300:])
(run / "runner.json").write_text(json.dumps({"key": "ev3-base-oak/made/r1"}))
p = subprocess.run(SET, capture_output=True, text=True, env=ENV)
kept_file = tmp / "data" / "playbacks" / "made-set" / "new" / "ev3-base-oak~made~r1.json"
kept = json.loads(kept_file.read_text()) if kept_file.is_file() else {}
check("--set keeps the drive under its own name: both paths, how far off, the code", p.returncode == 0 and kept.get("run") == "ev3-base-oak/made/r1" and kept["error_m"] == json.loads(p.stdout)["error_m"]
      and len(kept["points"][0]) == 5 and abs(kept["points"][5][4] - 0.1) < 0.02 and len(kept["truth"][0]) == 4 and kept["code"], (p.stderr[-300:], str(kept)[:200]))
p = subprocess.run([*cmd, "--set", "../out", "--as", "new"], capture_output=True, text=True, env=ENV)
check("a set's name is never a path", p.returncode == 2 and "--set is letters" in p.stderr, p.stderr[-200:])
p = subprocess.run([*cmd, "--set", "made-set"], capture_output=True, text=True, env=ENV)
check("--set needs to know which side this is", p.returncode == 2 and "go together" in p.stderr, p.stderr[-200:])
long = playback.thinned([(k, k) for k in range(5000)])
check("a long drive is thinned and keeps its end", len(long) <= playback.KEEP_MAX + 1 and long[0] == (0, 0) and long[-1] == (4999, 4999), len(long))
# ---- the listed recordings (scripts/playback_set.py, RFC-0067 4.5) ----
REPO = Path(__file__).resolve().parents[3]
kept_in = tmp / "recordings" / "ev3-base-oak" / "made"
kept_in.mkdir(parents=True)
for name in ("inputs.jsonl", "truth.jsonl", "runner.json"):
    (kept_in / name).write_bytes((run / name).read_bytes())
sums = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in kept_in.iterdir()}
listing = tmp / "list.json"
listing.write_text(json.dumps({"folder": str(tmp / "recordings"), "items": [{"robot": "ev3-base-oak", "drive": "made", "files": sums}]}))
SETCMD = [sys.executable, str(REPO / "scripts/playback_set.py"), "--list", str(listing), "--installation", ENV["OUTPOST_INSTALLATION"]]
p = subprocess.run(SETCMD, capture_output=True, text=True, env=ENV)
check("the listed recordings are checked and played", p.returncode == 0 and "apart 0.000 m, answered otherwise 0" in p.stdout and "1 of 1 played" in p.stdout, (p.stdout[-300:], p.stderr[-300:]))
with (kept_in / "inputs.jsonl").open("a") as f:
    f.write("\n")
p = subprocess.run(SETCMD, capture_output=True, text=True, env=ENV)
check("... and a recording that is not the one listed is never played", p.returncode == 1 and "is not the file that was listed" in p.stderr and "apart" not in p.stdout, (p.stdout[-200:], p.stderr[-300:]))
sealed = {(29, s) for s in range(401, 509)} | {(30, s) for s in range(401, 509)} | {(31, s) for s in range(401, 509)}
real = json.loads((REPO / "datasets/playback-recordings.json").read_text())["items"]
check("no hidden room is among the real ones", len(real) == 20 and not {i["drive"] for i in real} & {f"ch{c}-s{s}" for c, s in sealed}, [i["drive"] for i in real])
print("PLAYBACK-CMD", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
