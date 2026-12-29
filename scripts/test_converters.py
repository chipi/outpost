"""Both converters carry a whole world, or refuse it and name what they cannot carry (RFC-0063 section 14): the example worlds and a made-up one, through the LEGO robots' converter
(outpost_mujoco.mj_scene) and the duck's (outpost_host.duckworld), each compiled by MuJoCo and compared with the world file. No simulator is started.
It spans three libraries, so it is no library's own test. Run: cd libs/mujoco && uv run --extra mujoco python ../../scripts/test_converters.py"""

import atexit
import hashlib
import json
import math
import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import mujoco
import numpy as np

REPO = Path(__file__).resolve().parents[1]
for lib in ("worlds", "simhost", "navcore", "runfile"):
    sys.path.insert(0, str(REPO / "libs" / lib / "src"))

from outpost_host import duckworld  # noqa: E402
from outpost_host.drivers import _duck_scene  # noqa: E402
from outpost_host.service import Refused  # noqa: E402
from outpost_mujoco import mj_scene  # noqa: E402
from outpost_mujoco.world import load_scene  # noqa: E402
from runfile import scenefile  # noqa: E402
from worlds import build  # noqa: E402

EXAMPLES = REPO / "libs/worlds/src/worlds/examples"
UPSTREAM = """<mujoco>
    <include file="robot_groundcontact_backlash.xml" />
    <asset><material name="groundplane" rgba="1 1 1 1"/></asset>
    <worldbody>
        <geom name="floor" size="0 0 0.05" pos="0 0 0" type="plane" material="groundplane" />
    </worldbody>
</mujoco>"""
tmp = Path(tempfile.mkdtemp(prefix="converters-"))
atexit.register(shutil.rmtree, tmp, True)
pollen = tmp / "pollen"
(pollen / "assets").mkdir(parents=True)
(pollen / "scene_backlash.xml").write_text(UPSTREAM)
(pollen / "robot_allcollisions_backlash.xml").write_text('<mujocoinclude><option timestep="0.005"/></mujocoinclude>')
HOST = SimpleNamespace(scene_dir=pollen, scenarios=tmp / "scenarios")
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail != "" else ""))
    if not cond:
        failures.append(name)


def file_of(scene):
    p = tmp / "worlds" / scene["id"] / "scene.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(scene))
    return p


def lego(scene):
    boxes, bounds, meta = load_scene(file_of(scene))
    return mujoco.MjModel.from_xml_string(mj_scene.scene_mjcf(boxes, bounds, meta.get("objects", []), meta.get("markings", []), meta.get("ground")))


def duck(scene):
    return mujoco.MjModel.from_xml_path(str(duckworld.world(HOST, _duck_scene(file_of(scene)))))


CONVERTERS = {"LEGO": lego, "duck": duck}
CYL, BOX, BALL = mujoco.mjtGeom.mjGEOM_CYLINDER, mujoco.mjtGeom.mjGEOM_BOX, mujoco.mjtGeom.mjGEOM_SPHERE


def lost(scene, m):
    """What of the world file is not in the compiled model as it says."""
    out = []

    def geom(name, pos, size, yaw, colour, kind, solid=True):
        g = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, name)
        if g < 0:
            return out.append(f"{name}: not there")
        want = [size[0], size[2]] if kind == CYL else size[:1] if kind == BALL else size
        q = [math.cos(yaw / 2), 0, 0, math.sin(yaw / 2)]
        for what, ok in (("shape", m.geom_type[g] == kind), ("place", pos is None or np.allclose(m.geom_pos[g][:len(pos)], pos, atol=1e-3)),
                         ("size", np.allclose(m.geom_size[g][:1 if kind == BALL else 2 if len(size) < 3 or kind == CYL else 3], want[:3], atol=1e-3)),
                         ("turn", kind == CYL or abs(abs(np.dot(m.geom_quat[g], q)) - 1) < 1e-4), ("colour", colour is None or np.allclose(m.geom_rgba[g], colour, atol=1e-3)),
                         ("solid", bool(m.geom_contype[g] | m.geom_conaffinity[g]) == solid)):
            if not ok:
                out.append(f"{name}: {what}")

    for b in scene["boxes"]:
        geom(b["name"], [b["cx"], b["cy"], (b["z0"] + b["z1"]) / 2], [b["hx"], b["hy"], (b["z1"] - b["z0"]) / 2], b.get("yaw", 0), b.get("colour"), CYL if b.get("shape") == "cylinder" else BOX)
    for o in scene.get("objects", []):
        geom(f"obj/{o['id']}", [o["pose"]["x"], o["pose"]["y"], o["size_m"][2] / 2], [v / 2 for v in o["size_m"]], o["pose"]["yaw"], o["colour"], BOX) if "parts" not in o else None
        c, s = math.cos(o["pose"]["yaw"]), math.sin(o["pose"]["yaw"])
        for i, q in enumerate(o.get("parts", [])):
            x, y, z = q["at"]
            geom(f"obj/{o['id']}" + (f"/{i}" if i else ""), [o["pose"]["x"] + c * x - s * y, o["pose"]["y"] + s * x + c * y, z], [v / 2 for v in q["size"]], o["pose"]["yaw"], q["colour"],
                 {"box": BOX, "cylinder": CYL, "ball": BALL}[q["shape"]])
    for i, k in enumerate(scene.get("markings", [])):
        geom(f"mark/{i}", [k["cx"], k["cy"]], [k["hx"], k["hy"]], k["yaw"], k["colour"], BOX, solid=False)
    floors = [g for g in range(m.ngeom) if (mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, g) or "").startswith("floor")]
    if scene.get("ground") and not (floors and all(np.allclose(m.geom_rgba[g], scene["ground"]["colour"], atol=1e-3) for g in floors)):
        out.append("the ground's colour")
    return out


def refusal(convert, scene):
    try:
        convert(scene)
    except (Refused, scenefile.SceneError) as exc:
        return f"{exc} {getattr(exc, 'message', '')}"
    except Exception as exc:  # noqa: BLE001
        return f"NOT A REFUSAL {type(exc).__name__}: {exc}"
    return None


# ---- the examples, whole or refused -----------------------------------------------------------------------------------
for p in sorted(EXAMPLES.glob("*.json")):
    scene = build.build(json.loads(p.read_text()))
    check(f"{p.stem}: every robot starts at the origin", scene["starts"]["default"] == [0.0, 0.0, 0.0], scene["starts"])
    for who, convert in CONVERTERS.items():
        if "terrain" in scene:
            check(f"{p.stem}, {who}: hills are refused by name, not made flat", "scene_version" in str(refusal(convert, scene)), refusal(convert, scene))
        else:
            gone = lost(scene, convert(scene))
            check(f"{p.stem}, {who}: all of it is there", not gone, f"{len(gone)} lost: {gone[:4]}" if gone else f"{len(scene['boxes'])} solid, {len(scene.get('objects', []))} loose, {len(scene.get('markings', []))} painted")

# ---- what no converter knows is refused, not left out ---------------------------------------------------------------------
PLAIN = {"id": "plain", "name": "Plain", "kind": "made", "frame": "world", "bounds": [-2, 2, -1, 1], "rooms": [], "hazards": [],
         "boxes": [{"name": "wall_1", "cx": 1.0, "cy": 0.25, "z0": 0.0, "z1": 0.5, "hx": 0.02, "hy": 0.5, "yaw": 0.3}]}
box = PLAIN["boxes"][0]
toy = {"id": "toy", "kind": "toy", "label": "toy", "colour": [1, 0, 0, 1], "pose": {"x": 0.5, "y": 0, "yaw": 0}, "size_m": [0.1, 0.1, 0.1]}
part = {"shape": "ball", "at": [0, 0, 0.05], "size": [0.1, 0.1, 0.1], "colour": [1, 0, 0, 1]}
for name, scene, words in (
        ("a field of the world nobody knows", {**PLAIN, "weather": "rain"}, "weather"),
        ("a field of a box nobody knows", {**PLAIN, "boxes": [{**box, "slope": 0.2}]}, "slope"),
        ("a shape nobody knows", {**PLAIN, "boxes": [{**box, "shape": "cone"}]}, "cone"),
        ("a cylinder that is not round", {**PLAIN, "boxes": [{**box, "shape": "cylinder"}]}, "round"),
        ("a box no sensor would see", {**PLAIN, "boxes": [{**box, "colour": [1, 0, 0, 0]}]}, "see"),
        ("a thing no sensor would see", {**PLAIN, "objects": [{**toy, "colour": [1, 0, 0, 0]}]}, "see"),
        ("a part of a shape nobody knows", {**PLAIN, "objects": [{**toy, "parts": [{**part, "shape": "cone"}]}]}, "cone"),
        ("a ball that is not round", {**PLAIN, "objects": [{**toy, "parts": [{**part, "size": [0.1, 0.1, 0.05]}]}]}, "round"),
        ("a part outside the size the truth goes by", {**PLAIN, "objects": [{**toy, "parts": [{**part, "at": [0.03, 0, 0.05]}]}]}, "size_m"),
        ("a thing of no parts", {**PLAIN, "objects": [{**toy, "parts": []}]}, "at least one"),
        ("a marking that is not one", {**PLAIN, "markings": [{"name": "line"}]}, "marking"),
        ("a ground that is not one", {**PLAIN, "ground": "grass"}, "ground")):
    for who, convert in CONVERTERS.items():
        why = refusal(convert, scene)
        check(f"{who}: {name} is refused", why is not None and "NOT A REFUSAL" not in why and words in why, why)

# ---- a name is text, whatever is in it ------------------------------------------------------------------------------------
odd = 'the "red" <b> & co'
for who, convert in CONVERTERS.items():
    m = convert({**PLAIN, "id": "odd", "boxes": [{**box, "name": odd}]})
    check(f"{who}: a name with quotes and angle brackets stays a name", mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, odd) >= 0)

# ---- a world with none of it is written as it always was -------------------------------------------------------------------
text = duckworld.world(HOST, _duck_scene(file_of(PLAIN))).read_text()
check("the duck's file of a plain world is unchanged, to the letter",
      '<geom name="floor_0_0" type="box" size="2.0000 1.0000 0.0050" pos="0.0000 0.0000 -0.0050" quat="1.000000 0 0 0.000000" rgba="0.45 0.5 0.55 1"/>\n        '
      '<geom name="wall_1" type="box" size="0.0200 0.5000 0.2500" pos="1.0000 0.2500 0.2500" quat="0.988771 0 0 0.149438" rgba="0.75 0.75 0.78 1"/>\n    </worldbody>' in text, text[-420:])
boxes, bounds, _ = load_scene(file_of(PLAIN))
check("the LEGO robots' file of a plain world is unchanged, to the letter", hashlib.sha256(mj_scene.scene_mjcf(boxes, bounds).encode()).hexdigest() == "bd62193397428eca2cbfde008b3e1d7c94f1fc4f780d6839603e340e02406019", hashlib.sha256(mj_scene.scene_mjcf(boxes, bounds).encode()).hexdigest())

print(f"{'FAIL' if failures else 'PASS'}: {len(failures)} failed")
sys.exit(1 if failures else 0)
