"""The parts of `outpost-runner bench run` that need no simulator (RFC-0042's amendment of 2026-12-22): reading `robot.state.range_m` through a gate with no lease (None is no echo), the
default run name, and the note about the simulated sensor's rounding against the rule. The whole command, on a private host service, is `make test-bench-rig`.
A stand-in gate on a loopback port speaks `hello` and `robot.state`; it refuses any other method, as a gate refuses a move without a lease.
Run: cd libs/runner && uv run python tests/test_bench_run.py"""

import datetime
import json
import socket
import threading

from outpost_runner import bench, bench_run
from outpost_runner.main import COMMANDS

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail and not cond else ""))
    if not cond:
        failures.append(name)


calls = []
ranges = [1.38, 1.38, None, 0.5]


def serve(listener):
    conn, _ = listener.accept()
    f = conn.makefile("rw")
    for line in f:
        msg = json.loads(line)
        calls.append(msg["method"])
        if msg["method"] == "hello":
            result = {"name": "ev3-gate", "version": "1", "protocol": 1}
        elif msg["method"] == "robot.state":
            result = {"connected": True, "range_m": ranges[min(calls.count("robot.state") - 1, len(ranges) - 1)], "has_range": True}
        else:
            f.write(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32000, "message": "no lease", "data": {"gate": "no_lease"}}}) + "\n")
            f.flush()
            continue
        f.write(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result}) + "\n")
        f.flush()


listener = socket.socket()
listener.bind(("127.0.0.1", 0))
listener.listen(1)
threading.Thread(target=serve, args=(listener,), daemon=True).start()
got = bench_run.read_ranges(f"127.0.0.1:{listener.getsockname()[1]}", 4, 0.0)
check("four readings of robot.state.range_m, None kept as no echo", got == [1.38, 1.38, None, 0.5], got)
check("it said hello once, asked for four states, took no lease and sent nothing else", calls == ["hello"] + ["robot.state"] * 4, calls)
try:
    bench_run.read_ranges("127.0.0.1:1", 1, 0.0)
    why = None
except bench.BenchError as exc:
    why = str(exc)
check("a gate that does not answer is a sentence naming it", why is not None and "127.0.0.1:1" in why, why)

raw = bench.load(bench.__file__.replace("libs/runner/src/outpost_runner/bench.py", "sensors/benches/range/ev3-us-distance.json"))
now = datetime.datetime(2026, 12, 22, 10, 15, 0, tzinfo=datetime.timezone.utc)
check("the default run name is the bench's id and the UTC start, a key part", bench_run.default_run(raw, now) == "ev3-us-distance-20261222t101500z")

note = bench_run.quantisation_note(10.0)
check("the simulated sensor's 1 cm rounding is a note: its half step 5 mm against the 10 mm rule, half of it", note["kind"] == "quantisation" and note["half_step_mm"] == 5.0 and note["rule_mm"] == 10.0
      and note["share_of_rule"] == 0.5 and "5 mm" in note["text"] and "10 mm" in note["text"], note)
check("a rule much looser than the rounding has none", bench_run.quantisation_note(100.0) is None)
check("the subcommand is `bench run`", COMMANDS[("bench", "run")] == "outpost_runner.bench_run")
print("test_bench_run FAIL: " + ", ".join(failures) if failures else "test_bench_run PASS")
raise SystemExit(1 if failures else 0)
