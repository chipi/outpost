"""The video export's MuJoCo engine for the LEGO robots (ADR-0017): robots.json has an entry for the NXT, the EV3 base and the Track3r;
the chassis height is the model's own (`stand_z_m`); the job the engine is given names the robot's model by an absolute path in the
repository's robots/. Rendering runs in the engine's MuJoCo Python (the duck's, robots.json `python`) on the generated robot.xml and
meshes/ (`make ldraw-fetch build-robot ROBOT=lego`): where either is missing the rendering part says NOT RUN.
The rendering check: the robot's pixels (the picture with the robot where the track puts it, minus the same picture with it far away)
are at the image's centre when the camera looks at it, and move by what the pinhole says when the camera looks 0.3 m to one side.
Run: cd apps/observatory && uv run python tests/test_video_lego.py"""

import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from helpers import Checks, make_run, tick
from runfile import keys
from observatory import video

check = Checks("VIDEO LEGO")
ROBOTS = ("nxt-shooterbot", "ev3-base", "ev3-track3r")
REPO = video.REPO
PY = video.python_of(video.ROBOTS["nxt-shooterbot"]["mujoco"])
SCENE = {"boxes": [{"name": "wall", "cx": 1.0, "cy": 1.5, "hx": 1.0, "hy": 0.05, "z0": 0.0, "z1": 0.3}], "hazards": [], "bounds": [-1, 3, -1, 2]}
SIGS = [{"name": "joint_left", "kind": "number", "unit": "rad"}, {"name": "joint_right", "kind": "number", "unit": "rad"}]


def records(truth_3d: bool):
    out = []
    for k in range(20):
        t = round(1.0 + 0.1 * k, 3)
        kw = {"truth": [0.5 + 0.02 * k, 0.2, 0.3], "belief": [0.02 * k, 0.0, 0.0], "cmd": [0.1, 0.0]}
        if truth_3d:
            kw["truth_3d"] = {"z": 0.07, "quat": [0.988771, 0.0, 0.0, 0.149438]}
        out.append(tick(t, 0.0, **kw))
        out.append((round(t + 0.05, 3), "signals", {"values": {"joint_left": 0.1 * k, "joint_right": 0.2 * k}, "t_src": round(t + 0.05, 3)}))
    return sorted(out, key=lambda r: r[0]) + [(3.0, "end", {"verdict": "reached"})]


for r in ROBOTS:
    m = video.ROBOTS[r]["mujoco"]
    xml = REPO / m["model_root"] / m["model"]
    check(f"{r}: robots.json has a MuJoCo entry whose model is robots/{r}/robot.xml, with the free joint the model has",
          xml.is_file() and f'<freejoint name="{m["free_joint"]}"/>' in xml.read_text() and "keyframes_from" not in m and "stand_z" not in m, m)
    want = float(next(ln for ln in xml.read_text().splitlines() if 'name="stand_z_m"' in ln).split('data="')[1].split('"')[0])
    check(f"{r}: the chassis height is the model's stand_z_m ({want}), not a constant", video._model_stand_z(m) == want and 0.02 < want < 0.12, (video._model_stand_z(m), want))
check("the duck keeps its own robots.json height", video._model_stand_z(video.ROBOTS["duck"]["mujoco"]) == 0.116)

with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp)
    (data / "scenes" / "room").mkdir(parents=True)
    (data / "scenes" / "room" / "scene.json").write_text(json.dumps(SCENE))
    for r in ROBOTS:
        make_run(data, f"{r}/room/solid", records(True), signals=SIGS)
    make_run(data, "ev3-base/room/flat", records(False), signals=SIGS)
    tr = video.track(keys.run_dir(data, "nxt-shooterbot/room/solid"), fps=10, stand_z=video._model_stand_z(video.ROBOTS["nxt-shooterbot"]["mujoco"]))
    check("a LEGO run's track is in the world frame, from the truth, with the joints the run sampled",
          tr["frame"] == "world" and tr["source"] == "truth" and set(tr["frames"][0]["joints"]) == {"left", "right"}, tr["frames"][0])
    flat = video.track(keys.run_dir(data, "ev3-base/room/flat"), fps=10, stand_z=video._model_stand_z(video.ROBOTS["ev3-base"]["mujoco"]))
    check("a run with no whole pose stands at the model's height", all(f["pos"][2] == video._model_stand_z(video.ROBOTS["ev3-base"]["mujoco"]) and 0 < f["pos"][2] < 0.2 for f in flat["frames"]), flat["frames"][0]["pos"])

    seen = {}
    dump = Path(tmp) / "dump_engine.py"
    dump.write_text("import json, sys\njob = json.load(open(sys.argv[1]))\nopen(job['out'], 'w').write(json.dumps({'robot': job['robot'], 'insets': job['insets']}))\n")
    keep = {k: os.environ.get(k) for k in ("VIDEO_MUJOCO_SCRIPT", "VIDEO_MUJOCO_PYTHON")}
    os.environ["VIDEO_MUJOCO_SCRIPT"], os.environ["VIDEO_MUJOCO_PYTHON"] = str(dump), sys.executable
    for r in ROBOTS:
        out = video.export(data, f"{r}/room/solid", "mujoco", Path(tmp) / f"{r}.json", fps=5, insets=("eye", "hud"))
        seen[r] = json.loads(out.read_text())
    for k, v in keep.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    rb = seen["nxt-shooterbot"]["robot"]
    check("the job names the model by an absolute path in the repository, and carries no keyframes file and no eye camera",
          rb["model_root"] == str((REPO / "robots" / "nxt-shooterbot").resolve()) and rb["name"] == "nxt-shooterbot" and "eye_camera" not in rb and "keyframes_from" not in rb, rb)

    ok = Path(PY).is_file() and all((REPO / "robots" / r / "meshes" / "chassis_collision.stl").is_file() for r in ROBOTS)
    if not ok:
        print(f"NOT RUN rendering: needs the engine's MuJoCo Python ({PY}; VIDEO_MUJOCO_PYTHON) and robots/<robot>/meshes/chassis_collision.stl (make ldraw-fetch build-robot ROBOT=lego)")
    else:
        PROBE = '''
import json, sys, tempfile, math
from pathlib import Path
sys.path.insert(0, sys.argv[2])
import mujoco_engine as E          # first: it sets MUJOCO_GL before MuJoCo is loaded
import mujoco, numpy as np
job = json.load(open(sys.argv[1]))
W, H = job["size"]
with tempfile.TemporaryDirectory() as tmp:
    m = E.build(job, Path(tmp))
d = mujoco.MjData(m)
free = m.jnt_qposadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, job["robot"]["free_joint"])]
r = mujoco.Renderer(m, height=H, width=W)
DIST = 1.0

def shot(xy, lookat):
    d.qpos[:] = m.qpos0
    d.qpos[free:free + 3] = [xy[0], xy[1], job["z"]]
    d.qpos[free + 3:free + 7] = [1, 0, 0, 0]
    mujoco.mj_forward(m, d)
    cam = mujoco.MjvCamera()
    cam.type = mujoco.mjtCamera.mjCAMERA_FREE
    cam.lookat[:] = [lookat[0], lookat[1], 0.0]
    cam.distance, cam.elevation, cam.azimuth = DIST, -89.9, 90.0       # straight down, +y up the image
    r.update_scene(d, cam)
    return r.render().astype(int)

def centroid(xy, lookat):
    mask = np.abs(shot(xy, lookat) - shot((40.0, 40.0), lookat)).max(axis=2) > 25
    ys, xs = np.nonzero(mask)
    return int(mask.sum()), (float(xs.mean()), float(ys.mean())) if len(xs) else None
P = job["at"]
n0, c0 = centroid(P, P)
n1, c1 = centroid(P, [P[0], P[1] - 0.3])
r.close()
print(json.dumps({"n0": n0, "c0": c0, "n1": n1, "c1": c1, "size": [W, H], "room": [mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, n) >= 0 for n in ("floor", "b0")]}))
'''
        probe = Path(tmp) / "probe.py"
        probe.write_text(PROBE)
        for r in ROBOTS:
            mj = video.ROBOTS[r]["mujoco"]
            rbj = dict(mj, name=r, model_root=str((REPO / mj["model_root"]).resolve()))
            at = [1.0, 0.5]
            jobf = Path(tmp) / f"job-{r}.json"
            jobf.write_text(json.dumps({"track": {"frame": "world", "frames": [], "fps": 30}, "scene": SCENE, "robot": rbj, "size": [320, 180], "z": video._model_stand_z(mj), "at": at}))
            p = subprocess.run([PY, str(probe), str(jobf), str(Path(video.__file__).resolve().parent / "engines")], capture_output=True, text=True)
            try:
                res = json.loads(p.stdout.strip().splitlines()[-1])
            except (ValueError, IndexError):
                res = None
            check(f"{r}: the engine builds the room (the floor and the scene's box among the geoms) round the robot's model", res is not None and res["room"] == [True, True], (p.stderr or p.stdout)[-300:])
            if res is None:
                continue
            check(f"{r}: the robot's pixels are a few hundred and at the image's centre when the camera looks at it",
                  res["n0"] > 150 and abs(res["c0"][0] - 160) < 8 and abs(res["c0"][1] - 90) < 8, res)
            # 0.3 m to the side of the camera's axis: the pinhole's shift at the robot's distance (the camera 1.0 m up, fovy 45 degrees)
            want = 0.3 * 180 / (2 * 1.0 * math.tan(math.radians(22.5)))
            check(f"{r}: with the camera 0.3 m south of it the robot is {want:.0f} px above the centre, as the pinhole says (within 15 percent)",
                  res["c1"] is not None and abs((90 - res["c1"][1]) - want) < 0.15 * want and abs(res["c1"][0] - 160) < 8, (res["c1"], want))

        out = Path(tmp) / "clip.mp4"
        clip_env = dict(os.environ, VIDEO_MUJOCO_PYTHON=PY)
        for k in ("VIDEO_MUJOCO_SCRIPT",):
            clip_env.pop(k, None)
        code = ("import sys; from pathlib import Path; from observatory import video; "
                f"video.export(Path({str(data)!r}), 'nxt-shooterbot/room/solid', 'mujoco', Path({str(out)!r}), fps=5, size=(320, 180), t_to=1.6, insets=('eye', 'top', 'hud'))")
        e = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=clip_env)
        check("a short clip of an NXT run with every inset asked renders to a video file; the eye inset is left out for a model with no camera, and says so",
              e.returncode == 0 and out.is_file() and out.stat().st_size > 1000 and "eye inset is left out" in e.stdout, (e.stderr or e.stdout)[-300:])

    # The top inset before the robot's first map (a duck run's first grid can come 10 s in): the room's outlines, not a blank square.
    if not Path(PY).is_file():
        print(f"NOT RUN top inset before the first map: needs the engine's MuJoCo Python ({PY})")
    else:
        TOP = '''
import json, sys
sys.path.insert(0, sys.argv[1])
import mujoco_engine as E
import numpy as np
scene = json.loads(sys.argv[2])
size = 200
px = lambda x, y: (size / 2 + (x - 1.0) * 50, size / 2 - (y - 0.5) * 50)
def lit(img):
    return int((np.asarray(img).reshape(-1, 3) != np.array(E.MAP_UNKNOWN)).any(axis=1).sum())
print(json.dumps({"before": lit(E._top_map(None, size, px, scene, True)), "no_scene": lit(E._top_map(None, size, px, None, True)),
                  "hidden": lit(E._top_map(None, size, px, None, False))}))
'''
        t = subprocess.run([PY, "-c", TOP, str(Path(video.__file__).resolve().parent / "engines"), json.dumps(SCENE)], capture_output=True, text=True)
        try:
            res = json.loads(t.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            res = None
        check("the top inset before the robot has a map draws the scene's outlines (pixels off the unknown colour); with no scene it is the unknown colour only",
              res is not None and res["before"] > 50 and res["no_scene"] == 0 and res["hidden"] == 0, (res, (t.stderr or t.stdout)[-300:]))

check.done()
