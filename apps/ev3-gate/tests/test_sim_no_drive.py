"""The EV3 gate program on a robot with no drive (RFC-0042's amendment of 2026-12-22, the bench rig): the profile has no `locomotion`, so the simulated brick assumes no wheels and no tachos,
its `robot.state` says it has none (no positions, joints, tacho or speeds), the ultrasonic reads from the model's site, `robot.move` is refused with a sentence that says why, STOP still answers,
and the truth is the pose the world was started at. Subprocess on free loopback ports, as test_sim_mujoco.py; no meshes needed (a model written here).
Run: make test-gate ROBOT=ev3-base, or robots/nxt-shooterbot/.venv/bin/python apps/ev3-gate/tests/test_sim_no_drive.py"""

import json
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from ev3test import SIM_PROGRAM, Wire, check, finish

try:
    import mujoco  # noqa: F401
except ImportError:
    print("SKIP the EV3 gate with no drive: this interpreter has no mujoco (nxt-web's venv does: make sync-gate)")
    sys.exit(0)

tmp = Path(tempfile.mkdtemp(prefix="gate-nodrive-"))
(tmp / "robot.xml").write_text("""<mujoco model="rig">
  <compiler angle="radian"/>
  <option timestep="0.002" integrator="implicitfast"/>
  <custom><numeric name="stand_z_m" data="0.01"/></custom>
  <worldbody>
    <body name="chassis" pos="0 0 0.0105">
      <freejoint name="chassis_free"/>
      <inertial pos="0 0 0" mass="0.3" diaginertia="0.001 0.001 0.001"/>
      <geom type="cylinder" size="0.05 0.01" pos="0 0 -0.0005" contype="2" conaffinity="1" group="3" density="0"/>
      <site name="ultrasonic" pos="0.02 0 0.1" zaxis="1 0 0" size="0.002" group="4"/>
    </body>
  </worldbody>
</mujoco>
""")
(tmp / "profile.json").write_text(json.dumps({
    "profile_version": 4, "id": "rig", "label": "rig", "kind": "rig", "factsheet": {"typeSpecification": {"seriesName": "rig", "mobileRobotKinematics": "DIFFERENTIAL"}},
    "control": {"deadman_s": 0.6, "lease_s": 20.0, "takeover": []}, "body": {"drive": "none"}, "footprint": {"radius_m": 0.05, "height_m": 0.12}, "plugins": {"range_sensing": "range1d@1"},
    "sensors": {"range": {"kind": "range", "port": "3", "range_m": 2.55, "fov_deg": 30, "mount": {"x_m": 0.02, "y_m": 0.0}}}, "variants": {"sim": {}, "real": {}}}))
(tmp / "scene.json").write_text(json.dumps({"id": "wall", "name": "wall", "kind": "bench", "frame": "world", "bounds": [-1, 3, -1, 1], "boxes": [
    {"name": "wall", "cx": 1.55, "cy": 0.0, "z0": 0.0, "z1": 0.5, "hx": 0.05, "hy": 0.9, "yaw": 0.0}], "rooms": [], "hazards": []}))

proc = subprocess.Popen([sys.executable, SIM_PROGRAM, "--model", str(tmp / "robot.xml"), "--profile", str(tmp / "profile.json"), "--world", str(tmp / "scene.json"),
                         "--start", "0.1", "0", "0", "--port", "0", "--truth-port", "0"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
try:
    ports = {}
    for line in [proc.stdout.readline(), proc.stdout.readline()]:
        for what in ("truth on ", "listening on "):
            if what in line:
                ports[what] = int(line.split(what)[1].split()[0].rsplit(":", 1)[1])
    if len(ports) != 2:
        raise RuntimeError("the program did not start: " + repr(proc.stdout.read()))
    w = Wire(ports["listening on "], "nodrive-test")
    time.sleep(0.2)
    st = w.call("robot.state")
    check("it is simulated, connected, and has a range sensor", st["simulated"] is True and st["connected"] is True and st["has_range"] is True, st)
    check("the ultrasonic is in `sensors` on the port the profile names (3), in centimetres, as the gate reads it: 138 cm", st["sensors"] == {"3": {"kind": "ultrasonic", "unit": "cm", "value": 138.0}}, st["sensors"])
    check("it has no wheels: no positions, joints, tacho, speeds or joint velocities in its state", all(st[k] is None for k in ("positions", "joints", "tacho", "speeds", "joint_velocities")),
          {k: st.get(k) for k in ("positions", "joints", "tacho", "speeds")})
    check("the ultrasonic reads from the model's site: the wall's face at 1.5 m, the site 0.12 m from the body: 1.38 m", st["range_m"] == 1.38, st["range_m"])
    w.call("gate.acquire")
    refused = w.send("robot.move", {"left": 50, "right": 50})
    err = refused.get("error", {})
    check("robot.move is refused with the gate's typed error `no_drive` (-32000, data.gate), not an internal error, and says why", err.get("code") == -32000 and (err.get("data") or {}).get("gate") == "no_drive"
          and "no drive" in err.get("message", ""), refused)
    check("the refusal changed nothing: no stop is latched, the lease is still the client's", w.call("robot.state")["stops"] == {"deadman_stop": False, "obstacle_stop": False} and w.call("gate.keepalive") is not None)
    check("a stop is not refused", w.call("robot.stop").get("ok") is True)
    with urllib.request.urlopen("http://127.0.0.1:{}/api/sim/truth".format(ports["truth on "]), timeout=30) as r:
        t = json.loads(r.read())
    check("the truth is the pose the world was started at", abs(t["pose"][0] - 0.1) < 1e-3 and abs(t["pose"][1]) < 1e-3 and abs(t["pose"][2]) < 1e-3, t)
    time.sleep(0.7)
    with urllib.request.urlopen("http://127.0.0.1:{}/api/sim/truth".format(ports["truth on "]), timeout=30) as r:
        t2 = json.loads(r.read())
    check("it has not moved (nothing drives it)", abs(t2["pose"][0] - 0.1) < 1e-3, t2)
finally:
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
    proc.stdout.close()
finish("test_sim_no_drive")
