"""The duck's odometry against the simulator's truth, straight walks and arcs and a turn on the spot at 0.2 and 0.3 m/s (RFC-0035; the
2026-12-24 map-drift correction, docs/wip/LEARNING-ARC-FINDINGS.md): what robotd publishes (`robot.state` odom, the stream mapd builds from)
and the body server's trunk, on duck-sim's open `backlash` scene, on a host service of its own (the operator's is not touched).

Per segment and per class: truth path / odometry path, and the odometry's error less the truth's per metre walked, forward and to the
left of the heading, over 1 s windows in each one's own heading frame (the analysis's definition: odometry minus truth, so the
patched robotd's `lateral_by_speed` shows as a sideways term near 0 and `scale_by_speed` as a forward term near 0), and the segment's end
position error (the odometry's displacement turned by the heading difference at the start, against the truth's).

Run under the simulator lock, from the checkout whose patch is on Pollen's tree:
    OUTPOST_POLLEN_DIR=/work/pollen outpost-host lock -- robots/duck/.venv/bin/python robots/duck/sim/probes/odom_correction_check.py OUT [seconds 6] [repeats 1]
OUT/rows.json has every segment's rows, so a run before and after can be compared (`--compare BEFORE_DIR AFTER_DIR` prints the two tables)."""
import json
import math
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO / "robots" / "duck" / "src"))

SPAN_S = 1.0
SEGMENTS = [   # (class, vx, vyaw): straight, arcs both ways (radius vx / vyaw), a turn on the spot
    ("straight 0.2", 0.2, 0.0), ("straight 0.3", 0.3, 0.0),
    ("arc 0.2 left", 0.2, 0.4), ("arc 0.2 right", 0.2, -0.4),
    ("arc 0.3 left", 0.3, 0.4), ("arc 0.3 right", 0.3, -0.4),
    ("straight 0.2", 0.2, 0.0), ("straight 0.3", 0.3, 0.0),
    ("spot", 0.0, 1.0),
]


def yaw_of(q):
    w, x, y, z = q
    return math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))


def unwrap(ys):
    out, off = [], 0.0
    for i, y in enumerate(ys):
        if i and y - ys[i - 1] > math.pi:
            off -= 2 * math.pi
        elif i and y - ys[i - 1] < -math.pi:
            off += 2 * math.pi
        out.append(y + off)
    return out


def frame(series, t0, t1):
    """Every sample (t, x, y, yaw) of the segment, yaw unwrapped."""
    rows = [r for r in series if t0 <= r[0] <= t1]
    ys = unwrap([r[3] for r in rows])
    return [(r[0], r[1], r[2], y) for r, y in zip(rows, ys)]


def at(rows, t):
    return min(rows, key=lambda r: abs(r[0] - t))


def windows(rows):
    """Per 1 s window: the displacement in the window's own mean-heading frame: (forward, left, length)."""
    out = []
    t = rows[0][0]
    while t + SPAN_S <= rows[-1][0]:
        a, b = at(rows, t), at(rows, t + SPAN_S)
        mid = [r[3] for r in rows if t <= r[0] <= t + SPAN_S]
        m = sum(mid) / len(mid)
        dx, dy = b[1] - a[1], b[2] - a[2]
        out.append((math.cos(m) * dx + math.sin(m) * dy, -math.sin(m) * dx + math.cos(m) * dy, math.hypot(dx, dy)))
        t += SPAN_S
    return out


def measure(truth, odom, t0, t1):
    tr, od = frame(truth, t0, t1), frame(odom, t0, t1)
    wt, wo = windows(tr), windows(od)
    n = min(len(wt), len(wo))
    wt, wo = wt[:n], wo[:n]
    d_t, d_o = sum(w[2] for w in wt), sum(w[2] for w in wo)
    # the odometry's frame is the IMU's: turn its displacement by the heading difference at the start
    eps = tr[0][3] - od[0][3]
    ox, oy = od[-1][1] - od[0][1], od[-1][2] - od[0][2]
    rx, ry = math.cos(eps) * ox - math.sin(eps) * oy, math.sin(eps) * ox + math.cos(eps) * oy
    tx, ty = tr[-1][1] - tr[0][1], tr[-1][2] - tr[0][2]
    return {"metres_truth": d_t, "metres_odom": d_o,
            "forward_err_per_m": (sum(w[0] for w in wo) - sum(w[0] for w in wt)) / d_t if d_t > 0.05 else None,
            "left_err_per_m": (sum(w[1] for w in wo) - sum(w[1] for w in wt)) / d_t if d_t > 0.05 else None,
            "turn_truth_rad": tr[-1][3] - tr[0][3], "turn_odom_rad": od[-1][3] - od[0][3],
            "end_err_m": math.hypot(rx - tx, ry - ty), "windows": n}


def table(rows):
    classes = []
    for r in rows:
        if r["class"] not in classes:
            classes.append(r["class"])
    print(f"{'class':14} {'segs':>4} {'m truth':>8} {'truth/odom':>10} {'fwd err/m':>10} {'left err/m':>10} {'turn odom/truth':>15} {'end err cm (mean)':>18}")
    for c in classes:
        rs = [r for r in rows if r["class"] == c]
        mt, mo = sum(r["metres_truth"] for r in rs), sum(r["metres_odom"] for r in rs)
        wd = [r for r in rs if r["forward_err_per_m"] is not None]
        fe = sum(r["forward_err_per_m"] * r["metres_truth"] for r in wd) / sum(r["metres_truth"] for r in wd) if wd else float("nan")
        le = sum(r["left_err_per_m"] * r["metres_truth"] for r in wd) / sum(r["metres_truth"] for r in wd) if wd else float("nan")
        tt, to = sum(r["turn_truth_rad"] for r in rs), sum(r["turn_odom_rad"] for r in rs)
        print(f"{c:14} {len(rs):4d} {mt:8.2f} {mt / mo if mo else float('nan'):10.3f} {fe:+10.4f} {le:+10.4f} {to / tt if tt else float('nan'):15.3f} "
              f"{100 * sum(r['end_err_m'] for r in rs) / len(rs):18.1f}")


def run(out: Path, seconds: float, reps: int = 1) -> None:
    from outpost_host import lock, simulator
    import outpost_host
    from outpost_runner import hostsession
    from outpost_runner.privatehost import PrivateHost, up_scene
    from navcore.client import StateStream
    from runfile import installation
    from runfile.scratch import scratch_root
    if os.environ.get(lock.HELD) != lock.path():
        sys.exit("odom_correction_check: run it under the simulator lock: outpost-host lock -- ...")
    out.mkdir(parents=True, exist_ok=True)
    data = Path(tempfile.mkdtemp(prefix="occ-", dir=scratch_root()))
    rows = []
    with PrivateHost(REPO, [("duck", "pollen")], data) as svc:
        os.environ[installation.ENV] = str(svc.installation)
        session = hostsession.Session("duck", environment="pollen", url=svc.url)
        try:
            host = session.up(up_scene(REPO, "pollen"))
            simulator.reset(host, "backlash")
            host = session.host()
            body = socket.create_connection(outpost_host.truth_address(host)).makefile("rw")
            body.write(json.dumps({"op": "hello", "protocol": 1, "joints": 15}) + "\n"); body.flush(); body.readline()
            rpc = socket.socket(socket.AF_UNIX); rpc.connect(str(host.sockets["robot"])); rf = rpc.makefile("rw")
            state = StateStream(host.sockets["robot"], hz=50)
            time.sleep(0.5)
            n = [0]

            def call(method, params):
                n[0] += 1
                rf.write(json.dumps({"jsonrpc": "2.0", "id": n[0], "method": method, "params": params}) + "\n"); rf.flush()
                return json.loads(rf.readline()).get("result")

            stop, truth, odom = threading.Event(), [], []

            def sample():
                while not stop.is_set():
                    body.write('{"op":"probe"}\n'); body.flush()
                    p = json.loads(body.readline())
                    o = (state.latest or {}).get("odom") or {}
                    if o.get("position"):
                        truth.append((p["sim_time"], p["trunk"][0], p["trunk"][1], yaw_of(p["trunk"][3:7])))
                        odom.append((p["sim_time"], o["position"][0], o["position"][1], o["yaw"]))
                    time.sleep(0.02)

            th = threading.Thread(target=sample, daemon=True)
            th.start()
            clock = lambda: truth[-1][0]   # noqa: E731 - the simulator's own time
            plan = SEGMENTS * reps
            for k, (cls, vx, vyaw) in enumerate(plan):
                for _ in range(20):
                    call("robot.move", {"vx": 0.0, "vy": 0.0, "vyaw": 0.0}); time.sleep(0.1)
                t0 = clock()
                end = time.monotonic() + seconds
                while time.monotonic() < end:
                    call("robot.move", {"vx": vx, "vy": 0.0, "vyaw": vyaw}); time.sleep(0.1)
                t1 = clock()
                for _ in range(10):
                    call("robot.move", {"vx": 0.0, "vy": 0.0, "vyaw": 0.0}); time.sleep(0.1)
                r = {"class": cls, "vx": vx, "vyaw": vyaw, **measure(truth, odom, t0, t1)}
                rows.append(r)
                print(f"segment {k + 1}/{len(plan)} {cls}: truth {r['metres_truth']:.2f} m, odometry {r['metres_odom']:.2f} m, end error {100 * r['end_err_m']:.1f} cm", flush=True)
            stop.set()
            th.join(2)
        finally:
            session.down()
    (out / "rows.json").write_text(json.dumps(rows, indent=1))
    table(rows)
    print(f"ODOM-CORRECTION-CHECK DONE: {len(rows)} segments, in {out}")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--compare":
        for label, d in (("BEFORE", sys.argv[2]), ("AFTER", sys.argv[3])):
            print(label, d)
            table(json.loads((Path(d) / "rows.json").read_text()))
    else:
        run(Path(sys.argv[1]), float(sys.argv[2]) if len(sys.argv) > 2 else 6.0, int(sys.argv[3]) if len(sys.argv) > 3 else 1)
