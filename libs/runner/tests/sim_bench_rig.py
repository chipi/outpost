"""`make test-bench-rig`: the bench rig in MuJoCo, end to end, on a private host service (RFC-0042's amendment of 2026-12-22). NOT in CI.

    cd libs/runner && outpost-host lock -- uv run --frozen python tests/sim_bench_rig.py

What it checks, in order: the host service brings `bench-rig` up in `mujoco` through hostsession.Session with the bench's scene by content (no connector: the profile has no locomotion, so no robot socket); the
truth pose is the start the scene named; at four distances the robot is placed and the gate's `robot.state.range_m` is within the simulated sensor's half step (5 mm) of `bench.truth_range_m`, read
from the truth pose, the wall and the profile's mount, and is a whole centimetre; `robot.move` is refused; the robot goes down. Then `outpost-runner bench run sensors/benches/range/ev3-us-distance.json` on
the same service: it exits 0, the run exists at `bench-rig/<scene>/<run>`, validates (the Observatory's store reads it with no rejects), is listed for the robot, its four steps are within the rule, and
the report says the rounding; the robot is down afterwards and no `scenes/` entry was made. The sim truth has error 0: this tests the simulated sensor's conformance, not a real sensor. The operator's
services are not read or touched; the time it takes is printed."""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from outpost_host import lock
from outpost_runner import bench, bench_run, hostsession
from outpost_runner.placement import HostService
from outpost_runner.privatehost import PrivateHost
from runfile import installation, keys, mcapio
from runfile.catalog import Catalog
from runfile.scratch import scratch_root
from runfile.store import build

REPO = Path(__file__).resolve().parents[3]
FILE = REPO / "sensors" / "benches" / "range" / "ev3-us-distance.json"
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:600]}]" if detail else ""), flush=True)
    if not cond:
        failures.append(name)


def main() -> int:
    if os.environ.get(lock.HELD) != lock.path():
        print("sim_bench_rig: run it under the simulator lock: outpost-host lock -- ...", file=sys.stderr)
        return 2
    began = time.monotonic()
    tmp = Path(tempfile.mkdtemp(prefix="sb-", dir=scratch_root()))
    data = tmp / "data"
    data.mkdir()
    raw = bench.load(FILE)
    robot = raw["robot"]
    try:
        with PrivateHost(REPO, [(robot, "mujoco")], data) as host:
            os.environ[installation.ENV] = str(host.installation)
            from runfile import registry
            from runfile.profile import load_profile
            merged = load_profile(registry.profile_file(robot), "sim")
            mount = bench.mount_of(merged.data, raw["kind"])
            check("the private service is not the operator's 8050", host.url.startswith("http://127.0.0.1:") and not host.url.endswith(":8050"), host.url)
            first = bench.place_pose(raw, raw["steps"][0]["distance_m"], mount)
            content = bench.scene_content(raw, first)
            s = hostsession.Session(robot, environment="mujoco", url=host.url)
            h = s.up(content)
            row = s.row()
            check("up: the robot is up with the bench's scene by content, no referee, and no connector (no robot or depth socket)", row["up"] and not row.get("referee") and not (row.get("sockets") or {}), row)
            readers = (row.get("sensors") or {}).get(robot, {})
            check("up: the rig's sensor reader (its profile names the ev3-us page, driver lego, on a port) started and is not a failed row", len(readers) == 1 and all(r.get("state") != "failed" and r.get("control") for r in readers.values()), row.get("sensors"))
            check("the host is the EV3 gate program on MuJoCo with the rig's own model", h.gate_program == "ev3-gate" and h.model == REPO / "robots" / robot / "robot.xml" and h.connector is None, (h.gate_program, h.model))
            pose = bench_run.truth_pose(h)
            check("the truth pose equals the start the scene named (1 mm, 1 mrad)", all(abs(a - b) < 1e-3 for a, b in zip(pose, first)), (pose, first))
            for i, step in enumerate(raw["steps"]):
                want = bench.place_pose(raw, step["distance_m"], mount)
                if i:
                    h = s.restart(start=want)
                time.sleep(bench_run.SETTLE_S + bench_run.SENSOR_EVERY_S)
                pose = bench_run.truth_pose(h)
                truth = bench.truth_range_m(raw, pose, mount)
                got = bench_run.read_ranges(h.gate, 3)
                check(f"{step['distance_m']:g} m: the gate's range_m is the truth within the simulated half step (5 mm) and a whole centimetre",
                      all(g is not None and abs(g - truth) <= 0.0051 and abs(g * 100 - round(g * 100)) < 1e-6 for g in got), (got, round(truth, 5)))
            with socket.create_connection((h.gate.rpartition(":")[0], int(h.gate.rpartition(":")[2])), timeout=5) as sock:
                f = sock.makefile("rw")
                for line in ({"jsonrpc": "2.0", "id": 1, "method": "hello", "params": {"client": "sim-bench-rig"}}, {"jsonrpc": "2.0", "id": 2, "method": "robot.move", "params": {"left": 50, "right": 50}}):
                    f.write(json.dumps(line) + "\n")
                    f.flush()
                    reply = json.loads(f.readline())
                check("robot.move is refused (no lease, and no drive)", "error" in reply, reply)
            s.down()
            svc = HostService(host.url, "")
            check("down: the service says the robot is down", svc.status(robot).get("state") == "down", svc.status(robot))
            t_bench = time.monotonic()
            r = subprocess.run([sys.executable, "-m", "outpost_runner.main", "bench", "run", str(FILE), "--host-service", host.url, "--data", str(data), "--run", "sim-bench-rig"],
                               capture_output=True, text=True, env=host.env())
            print(r.stdout, end="")
            print(r.stderr, end="", file=sys.stderr)
            check("bench run ended 0", r.returncode == 0, (r.returncode, r.stderr[-600:]))
            key = f"{robot}/{raw['scene']['id']}/sim-bench-rig"
            run_dir = keys.run_dir(data, key)
            check("the run exists at robot/scene/run, finished, with a report beside it", (run_dir / "run.mcap").is_file() and (run_dir / "report.json").is_file() and not (run_dir / "writer.lock").exists(), sorted(p.name for p in run_dir.glob("*")))
            built = build(mcapio.read(run_dir))
            session = built.run.get("session") or {}
            check("it validates: no rejects, kind bench, the robot its key's first part, the provenance block there", built.run["rejects"] == 0 and built.run["kind"] == "bench" and built.run["robot"]["name"] == robot
                  and built.run.get("provenance"), (built.run["rejects"], built.run["first_error"]))
            check("four steps, each within the rule, the score the mean error (the sim truth has error 0: this is the adapter against the page)", len(session.get("steps", [])) == 4 and all(x["within_rule"] for x in session["steps"])
                  and session["score"]["within_rules"] and session["score"]["value"] <= raw["rules"]["range_error_mm"], session.get("score"))
            check("every reading is a whole centimetre, and the truth in each step is the truth pose's, within 2 mm of the distance asked", all(abs(abs(x["truth_m"] - x["distance_m"])) < 0.002 for x in session["steps"])
                  and all(abs(v * 100 - round(v * 100)) < 1e-6 for x in session["steps"] for v in x["readings_m"] if v is not None), [x["truth_m"] for x in session["steps"]])
            report = json.loads((run_dir / "report.json").read_text())
            check("the report says the sensor's rounding against the 10 mm rule", any(n["kind"] == "quantisation" and n["half_step_mm"] == 5.0 for n in report.get("notes", [])), report.get("notes"))
            cat = Catalog(data, tmp / "index.sqlite")
            cat.scan()
            check("the Observatory's list for the robot has the run", [x["key"] for x in cat.list_runs(robot=robot)] == [key], cat.list_runs(robot=robot))
            check("no scenes/ entry was made for the bench's scene", not (REPO / "scenes" / raw["scene"]["id"]).exists() and not (data / "scenes" / raw["scene"]["id"]).exists())
            check("the bench took the robot down", svc.status(robot).get("state") == "down", svc.status(robot))
            print(f"bench run took {time.monotonic() - t_bench:.1f} s", flush=True)
    finally:
        shutil.rmtree(tmp, True)
    print(f"test_bench_rig took {time.monotonic() - began:.1f} s", flush=True)
    print("test_bench_rig FAIL" if failures else "test_bench_rig PASS")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
