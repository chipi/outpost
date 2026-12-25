"""b2_vision.py: the scoring maths, the cost guard, and that scoring from a sealed cache makes no network call.
Run: MUJOCO_GL=egl libs/mujoco/.venv/bin/python scripts/experiments/test_b2_vision.py   (a fake provider on 127.0.0.1 only; never a real model)

The render step needs MuJoCo's offscreen GL; without it the end-to-end parts print SKIP and the maths still run."""

import contextlib
import json
import os
import socket
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("MUJOCO_GL", "egl")
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "libs" / "modelgate" / "tests")]

import b2_vision as b  # noqa: E402
import fakes  # noqa: E402

failures = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail is not None else ""))
    if not cond:
        failures.append(name)


# ---- the maths ---------------------------------------------------------------------------------------------------------------
check("iou of a box with itself is 1, of disjoint boxes 0, of half-overlapping 1/3",
      b.iou([0, 0, 10, 10], [0, 0, 10, 10]) == 1 and b.iou([0, 0, 1, 1], [5, 5, 6, 6]) == 0 and abs(b.iou([0, 0, 10, 10], [5, 0, 15, 10]) - 1 / 3) < 1e-9)
check("percentiles interpolate", b.pct([1, 2, 3, 4], 0.5) == 2.5 and b.pct([1, 2, 3, 4, 5], 0.9) == 4.6 and b.pct([], 0.5) is None)
T = [{"box_px": [0, 0, 10, 10]}, {"box_px": [50, 50, 60, 60]}]
ignored = [{"box_px": [100, 100, 120, 120]}]
dets = [{"box": [1, 1, 10, 10]}, {"box": [0, 0, 10, 10]}, {"box": [100, 100, 120, 120]}, {"box": [200, 200, 210, 210]}]
matches, fp = b.match_boxes(T, ignored, dets)
check("matching is one-to-one by IoU; a duplicate and a stray are false positives, a box on a skipped object is ignored",
      [(m[0], m[1]) for m in matches] == [(1, 0)] and fp == [0, 3], (matches, fp))
a, c = {"x": 0.0, "y": 0.0, "hx": 0.02, "hy": 0.02, "yaw": 0.0}, {"x": 0.03, "y": 0.0, "hx": 0.02, "hy": 0.02, "yaw": 0.0}
check("two footprints that overlap are refused, two that are apart are not", b._overlap(a, c) and not b._overlap(a, {**c, "x": 0.06}))


class Net:
    """Counts, and refuses, every attempt to open a connection."""

    def __init__(self):
        self.attempts = 0

    def __enter__(self):
        self._c, self._cc, self._g = socket.socket.connect, socket.create_connection, socket.getaddrinfo

        def refuse(*a, **k):
            self.attempts += 1
            raise OSError("network blocked by the test")
        socket.socket.connect, socket.create_connection, socket.getaddrinfo = refuse, refuse, refuse
        return self

    def __exit__(self, *e):
        socket.socket.connect, socket.create_connection, socket.getaddrinfo = self._c, self._cc, self._g


def serve(cost):
    def respond(path, headers, body):
        text = body["messages"][0]["content"][0]["text"]
        answer = '[{"label": "red cube", "box": [400, 400, 600, 600]}]' if '"box":' in text else '[{"label": "red cube", "point": [500, 500]}]'
        return fakes.reply(payload=fakes.chat(answer, cost=cost))
    return fakes.FakeProvider(respond)


def run(argv):
    with contextlib.redirect_stdout(open(os.devnull, "w")):
        return b.main(argv)


# ---- the committed run, scored offline from the repository ---------------------------------------------------------------------
import shutil  # noqa: E402

COMMITTED = HERE.parents[1] / "datasets" / "b2-vision-t1"
with Net() as net:
    got = b.report(b.score(COMMITTED))
    check("the committed run scores offline (manifest checked, cache identity checked) with no connection attempt", net.attempts == 0, net.attempts)
stored = json.loads((COMMITTED / "results.json").read_text())["rows"]
check("and its rows are the committed results.json's, to the last digit", json.loads(json.dumps(got)) == stored)
check("the sealed cache's identity is the one the experiment page names",
      (COMMITTED / "cache.sha256").read_text().startswith("550a27d5476d2d68") and len(list((COMMITTED / "frames").glob("f*.png"))) == 200)
with tempfile.TemporaryDirectory() as tmp:
    copy = Path(tmp) / "copy"
    shutil.copytree(COMMITTED, copy)
    (copy / "truth.json").write_text((copy / "truth.json").read_text().replace("red", "rEd", 1))
    try:
        b.score(copy)
        check("a changed file fails the manifest check", False)
    except SystemExit as e:
        check("a changed file fails the manifest check", "MANIFEST.json" in str(e), str(e)[:80])

try:
    import mujoco  # noqa: F401
    from outpost_mujoco.render import OffscreenRenderer  # noqa: F401
    with tempfile.TemporaryDirectory() as tmp:
        run(["render", "--out", str(Path(tmp) / "probe"), "--frames", "1"])
except Exception as e:                                             # no GL here
    print(f"SKIP the render, call and score steps: {type(e).__name__}: {str(e)[:100]}")
    print("B2 VISION", "FAIL " + ", ".join(failures) if failures else "PASS")
    sys.exit(1 if failures else 0)

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    out = tmp / "t1"
    run(["render", "--out", str(out), "--frames", "12"])
    truth = b.load_truth(out)
    f0 = truth["frames"][0]
    t = f0["objects"][f0["point_target"]]
    check("12 frames and their truth were written, each with a usable object and a visible centre inside its box",
          len(truth["frames"]) == 12 and all((out / f["file"]).is_file() and f["objects"] for f in truth["frames"])
          and t["box_px"][0] <= t["visible_centre_px"][0] <= t["box_px"][2] and t["box_px"][1] <= t["visible_centre_px"][1] <= t["box_px"][3])
    check("a skipped object is never the point target, and every frame says which it skipped",
          all(f["point_target"] not in f["skipped"] for f in truth["frames"]))
    again = tmp / "again"
    run(["render", "--out", str(again), "--frames", "3"])
    check("the same seed renders the same frame", (out / "frames" / "f002.png").read_bytes() == (again / "frames" / "f002.png").read_bytes())

    env = tmp / "fake.env"
    cheap = serve(cost=0.0001)
    try:
        env.write_text(f"# test\nLITELLM_API_KEY={fakes.KEY}\nLITELLM_API_BASE={cheap.url}/v1\n")
        env.chmod(0o600)
        code = run(["call", "--out", str(out), "--env-file", str(env)])
        n_calls = len((out / "calls.jsonl").read_text().splitlines())
        check("the call step ran every frame, the repeats too, and sealed a cache", code == 0 and n_calls == (12 + 3) * 2 + 2 * b.REPEATS and (out / "cache.sha256").is_file(), (code, n_calls))
        check("no record holds the key", fakes.KEY not in (out / "calls.jsonl").read_text())
        try:
            run(["call", "--out", str(out), "--env-file", str(env)])
            check("a second call step is refused, so it cannot spend twice", False)
        except SystemExit:
            check("a second call step is refused, so it cannot spend twice", True)
    finally:
        cheap.close()

    with Net() as net:
        results = b.score(out)
        check("scoring from the sealed cache made no connection attempt", net.attempts == 0, net.attempts)
        live_gw = b.Gateway(b.registry("http://127.0.0.1:9/v1"))
        doc, _ = live_gw.call(b.make_request(out, f0, "point", "robot-er2"), key=fakes.KEY)
        check("the block is real: a live call under it gives no answer and was refused a connection", doc["status"] == "no_answer" and net.attempts > 0, (doc["status"], net.attempts))
    er2 = results["models"]["robot-er2"]
    check("every request replayed from the cache: no misses, 12 point and 3 detect calls per model", er2["replay_misses"] == 0 and er2["point"]["answered"] == 12
          and er2["detect"]["answered"] == 3, (er2["point"]["n"], er2["detect"]["n"], er2["replay_misses"]))
    check("the repeats are read from the live records: 1 + 5 calls on frame 0", er2["repeat"]["calls"] == 1 + b.REPEATS, er2["repeat"])
    check("cost and latency come from the live records", abs(er2["cost_usd"] - 0.0001 * 15) < 1e-9 and len(er2["latency_ms"]) == 15, (er2["cost_usd"], len(er2["latency_ms"])))

    dear = tmp / "dear"
    run(["render", "--out", str(dear), "--frames", "12"])
    pricey = serve(cost=0.05)
    try:
        env.write_text(f"LITELLM_API_KEY={fakes.KEY}\nLITELLM_API_BASE={pricey.url}/v1\n")
        code = run(["call", "--out", str(dear), "--env-file", str(env)])
        n = len((dear / "calls.jsonl").read_text().splitlines())
        check("the guard stops after 10 frames when 200 would cost over $1.50, before the repeats", code == 1 and n == (10 + 3) * 2, (code, n))
    finally:
        pricey.close()

    broke = tmp / "broke"
    run(["render", "--out", str(broke), "--frames", "12"])
    over = fakes.FakeProvider(lambda *a: fakes.reply(429, fakes.BUDGET_429))
    try:
        env.write_text(f"LITELLM_API_KEY={fakes.KEY}\nLITELLM_API_BASE={over.url}/v1\n")
        code = run(["call", "--out", str(broke), "--env-file", str(env)])
        n = len((broke / "calls.jsonl").read_text().splitlines())
        check("an over_budget answer stops the run at once", code == 1 and n == 2, (code, n))
    finally:
        over.close()

print("B2 VISION", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
