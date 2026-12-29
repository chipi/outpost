#!/usr/bin/env python3
"""Recognition on still pictures (RFC-0060 section 3): does a model point at the object it was asked for, and say so when it is not there?

NOT THE CORE PATH, and never an evaluated run: no robot, no navigator. A picture is rendered from a scene whose objects are known, seen from low down in a room. The model is asked for one
object, and its answer is judged against the pixels that object really has in the picture.

    outpost-host lock -- libs/mujoco/.venv/bin/python scripts/experiments/recognition.py render --set choose --out DIR
    libs/mujoco/.venv/bin/python scripts/experiments/recognition.py score --set-dir DIR --answers FILE

`render` writes DIR/pictures/NNN.png, DIR/masks/NNN.png (each pixel the number of the object it shows, 0 for none) and DIR/truth.json. `score` needs no simulator: an answers file has one JSON
object a line, {"picture": "NNN", "points": [[x, y], ...]}; `points` [] says "it is not there" and null says the model gave no answer.

One picture a scene, so pictures are independent of each other. Each has one thing that makes it hard, named by its family:
  plain      cubes of several colours, near, none hidden
  far        the asked cube 2.2 to 3.2 m away
  hidden     something stands before the asked cube: HIDDEN_VISIBLE of it can be seen
  clutter    grey boxes and more cubes around it
  shape      "the red ball", with a red thing of another shape and a ball of another colour beside it
  size       "the small green cube", with a large one beside it at about the same distance
  side       "the blue cube to the left of the yellow ball", with another blue cube to its right
  not_there  what is asked for is in no object of the scene; drawn as `plain`, `far`, `hidden`, `clutter`, `shape` and `side` in turn (its `look`), lookalikes included
What a camera does to a picture (dark, noise, blur) is camera_problems.py's; the pictures here are clean.
Outcomes: `right`; `wrong_object` (a point on another object); `nowhere` (a point on no object); `missed` (said it is not there, and it is); `no_answer`. For `not_there`: `right` when the answer is
that it is not there, else `made_up`. With `unseeable` (a picture nobody can see) the right answer is no point, for every family. A point counts for an object on its visible pixels or within MARGIN_PX of them. Every point given must be on the asked object: pointing at everything is not right.
The numbers here are the pictures' own, and no robot's."""

import argparse
import hashlib
import json
import math
import os
import struct
import sys
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "libs" / "mujoco" / "src"), str(REPO / "libs" / "runfile" / "src")]

WIDTH, HEIGHT, FOVY = 640, 480, 50.0
EYE_M = 0.22                         # how high the picture is taken from
MARGIN_PX = 4
MIN_PIXELS = 60                      # an asked cube with fewer visible pixels is not asked for
HIDDEN_VISIBLE = (0.25, 0.60)        # under a quarter, "it is not there" would be a fair answer: such a scene is drawn again
CUBE_M = (0.08, 0.14)
COLOURS = {"red": (0.88, 0.06, 0.06), "green": (0.06, 0.66, 0.12), "blue": (0.10, 0.20, 0.90), "yellow": (0.95, 0.85, 0.06), "purple": (0.55, 0.10, 0.75), "orange": (0.98, 0.45, 0.04)}
FAMILIES = {"plain": 10, "far": 20, "hidden": 30, "clutter": 20, "shape": 40, "size": 30, "side": 40, "not_there": 60}
LOOKS_ABSENT = ("plain", "far", "hidden", "clutter", "shape", "side")
SHAPES = ("cube", "ball", "can")
SETS = {"choose": 6003, "decide": 6004}
SETTINGS = {"width": WIDTH, "height": HEIGHT, "fovy_deg": FOVY, "eye_m": EYE_M, "margin_px": MARGIN_PX, "min_pixels": MIN_PIXELS, "hidden_visible": HIDDEN_VISIBLE, "cube_m": CUBE_M}


# ---- PNG, the two kinds written here ----------------------------------------------------------------------------------------------------------------
def write_png(path, pixels):
    """`pixels`: a uint8 array, (h, w, 3) for a picture, (h, w, 4) for one with see-through parts, or (h, w) for a mask."""
    h, w = pixels.shape[:2]
    raw = b"".join(b"\x00" + pixels[y].tobytes() for y in range(h))

    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0 if pixels.ndim == 2 else {3: 2, 4: 6}[pixels.shape[2]], 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def read_png(path):
    """(width, height, bytes a pixel, rows) of a PNG `write_png` wrote."""
    png, pos, idat, head = Path(path).read_bytes(), 8, b"", None
    while pos < len(png):
        n, kind = struct.unpack(">I4s", png[pos:pos + 8])
        body = png[pos + 8:pos + 8 + n]
        head, idat = struct.unpack(">IIBBBBB", body) if kind == b"IHDR" else head, idat + body if kind == b"IDAT" else idat
        pos += 12 + n
    w, h, bpp = head[0], head[1], 3 if head[3] == 2 else 1
    raw, step = zlib.decompress(idat), head[0] * (3 if head[3] == 2 else 1) + 1
    if any(raw[y * step] for y in range(h)):
        raise ValueError(f"{path}: a filtered PNG is not one of these")
    return w, h, bpp, [raw[y * step + 1:(y + 1) * step] for y in range(h)]


# ---- a scene ----------------------------------------------------------------------------------------------------------------------------------------
def _thing(rng, colour, dist, bearing, n, shape="cube", size=CUBE_M):
    side = round(float(rng.uniform(*size)), 3)
    return {"id": f"{colour}-{n}", "kind": f"{colour}_{shape}", "label": f"{colour} {shape}", "shape": shape, "colour": [*COLOURS[colour], 1.0],
            "pose": {"x": dist * math.cos(bearing), "y": dist * math.sin(bearing), "yaw": float(rng.uniform(0, math.pi / 2))}, "size_m": [side] * 3}


def _apart(o, others, gap=0.05):
    r = lambda k: math.hypot(k["size_m"][0], k["size_m"][1]) / 2                          # noqa: E731
    return all(math.hypot(o["pose"]["x"] - k["pose"]["x"], o["pose"]["y"] - k["pose"]["y"]) > r(o) + r(k) + gap for k in others)


def draw_lookalikes(look, rng, present):
    """`draw` for the looks whose lookalikes share a colour with what is asked."""
    c, c2, *more = (str(v) for v in rng.permutation(list(COLOURS)))
    s, s2, s3 = (str(v) for v in rng.permutation(SHAPES))
    d, objects = float(rng.uniform(0.9, 1.6)), []

    def put(colour, shape, dist, bearing, size=CUBE_M):
        objects.append(_thing(rng, colour, dist, math.radians(bearing), len(objects), shape, size))

    near = lambda: d + float(rng.uniform(-0.08, 0.08))                                       # noqa: E731
    if look == "shape":
        spots = [float(b) + float(rng.uniform(-2, 2)) for b in rng.permutation([-15, -5, 5, 15])]
        for (colour, shape), b in zip([(c, s if present else s3), (c, s2), (c2, s), (more[0], str(rng.choice(SHAPES)))], spots):
            put(colour, shape, float(rng.uniform(0.8, 1.7)), b)
        asked = f"{c} {s}"
    elif look == "size":
        word, sizes = ("small", [(0.06, 0.08), (0.13, 0.16)]) if rng.random() < 0.5 else ("large", [(0.13, 0.16), (0.06, 0.08)])
        b = float(rng.choice((-1, 1))) * float(rng.uniform(5, 13))
        put(c, s, near(), b, sizes[0])
        put(c, s, near(), -b, sizes[1])
        asked = f"{word} {c} {s}"
    else:
        way, middle = float(rng.choice((-1, 1))), float(rng.uniform(-3, 3))                  # a bearing above 0 is to the left
        gap = lambda: float(rng.uniform(8, 13))                                              # noqa: E731
        # always two of them: with one only, a missing thing would show by the number of objects. Not there: both are on the other side, one further out
        put(c, s, near(), middle + (way * gap() if present else -way * float(rng.uniform(7, 9))))
        put(c, s, near(), middle - way * (gap() if present else float(rng.uniform(15, 17))))
        put(c2, s2, near(), middle)
        asked = f"{c} {s} to the {'left' if way > 0 else 'right'} of the {c2} {s2}"
    light = {"ambient": round(float(rng.uniform(0.40, 0.55)), 3), "room": round(float(rng.uniform(0.35, 0.50)), 3)}
    return {"asked": asked, "objects": objects, "light": light} if all(_apart(o, objects[:k], 0.02) for k, o in enumerate(objects)) else None


def draw(look, rng, present=True):
    """A scene that looks as `look` says: {asked, objects, light}. The first object is the one the look is about, and the asked one when `present`; otherwise the asked colour is one no object has.
    None when it did not fit: draw again."""
    if look in ("shape", "size", "side"):
        return draw_lookalikes(look, rng, present)
    names = [str(c) for c in rng.permutation(list(COLOURS))]
    first, rest = names[0], names[1:]
    objects = []

    def add(colour, near, far, tries=60, spread=17):
        for _ in range(tries):
            o = _thing(rng, colour, float(rng.uniform(near, far)), math.radians(float(rng.uniform(-spread, spread))), len(objects))
            if _apart(o, objects):
                objects.append(o)
                return True
        return False

    ok = add(first, 2.2, 3.2) if look == "far" else add(first, 1.0, 1.6, spread=9) if look == "hidden" else add(first, 0.7, 1.7)
    for colour in rest[:int(rng.integers(2, 4)) + (look == "clutter")]:
        ok = ok and add(colour, 0.7, 2.0, spread=24)
    if look == "hidden" and ok:
        t = objects[0]
        d, b = math.hypot(t["pose"]["x"], t["pose"]["y"]), math.atan2(t["pose"]["y"], t["pose"]["x"])
        w = t["size_m"][0]
        near, side = d - float(rng.uniform(0.16, 0.26)), float(rng.choice((-1, 1))) * float(rng.uniform(0.35, 0.75)) * w
        hide = {"id": f"cover-{len(objects)}", "kind": "box", "label": "grey box", "shape": "cube", "colour": [0.42, 0.42, 0.45, 1.0],
                "pose": {"x": near * math.cos(b) - side * math.sin(b), "y": near * math.sin(b) + side * math.cos(b), "yaw": b}, "size_m": [0.05, round(w * 1.1, 3), round(w * 1.3, 3)]}
        objects.append(hide)
    if look == "clutter" and ok:
        for _ in range(int(rng.integers(5, 9))):
            for _ in range(40):
                s = [round(float(v), 3) for v in rng.uniform(0.05, 0.20, size=3)]
                d, b, g = float(rng.uniform(0.8, 2.6)), math.radians(float(rng.uniform(-26, 26))), float(rng.uniform(0.3, 0.7))
                o = {"id": f"clutter-{len(objects)}", "kind": "box", "label": "grey box", "shape": "cube", "colour": [g, g, g, 1.0], "pose": {"x": d * math.cos(b), "y": d * math.sin(b), "yaw": float(rng.uniform(0, 3.1))}, "size_m": s}
                if _apart(o, objects):
                    objects.append(o)
                    break
    light = {"ambient": round(float(rng.uniform(0.40, 0.55)), 3), "room": round(float(rng.uniform(0.35, 0.50)), 3)}
    return {"asked": f"{first if present else names[-1]} cube", "objects": objects, "light": light} if ok else None


def _shoot(scene, objects):
    """(picture, geom ids a pixel, {object id: its geom's id}) of the scene holding `objects`."""
    import mujoco
    from outpost_mujoco import mj_scene
    from outpost_mujoco.render import Camera, OffscreenRenderer, look_at
    spec = mj_scene.scene_spec([], [-1.0, 4.5, -2.5, 2.5], [o for o in objects if o["shape"] == "cube"])
    for o in objects:
        if o["shape"] != "cube":
            h = o["size_m"][0] / 2
            ball = o["shape"] == "ball"
            spec.worldbody.add_geom(name=f"obj/{o['id']}", type=mujoco.mjtGeom.mjGEOM_SPHERE if ball else mujoco.mjtGeom.mjGEOM_CYLINDER, pos=[o["pose"]["x"], o["pose"]["y"], h],
                                    size=[h, 0, 0] if ball else [h * 0.8, h, 0], rgba=o["colour"])
    spec.visual.global_.offwidth, spec.visual.global_.offheight = WIDTH, HEIGHT
    for name, pos, size in (("back", [4.5, 0, 1.4], [0.05, 2.5, 1.4]), ("left", [1.75, 2.5, 1.4], [2.75, 0.05, 1.4]), ("right", [1.75, -2.5, 1.4], [2.75, 0.05, 1.4])):
        spec.worldbody.add_geom(name=name, type=mujoco.mjtGeom.mjGEOM_BOX, pos=pos, size=size, rgba=[0.78, 0.78, 0.76, 1.0])
    spec.visual.headlight.ambient = [scene["light"]["ambient"]] * 3
    spec.light("room").diffuse = [scene["light"]["room"]] * 3
    model = spec.compile()
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    eye, target = (0.0, 0.0, EYE_M), (1.6, 0.0, 0.08)
    cam = Camera(WIDTH, HEIGHT, FOVY, eye, tuple(map(tuple, look_at(eye, target))))
    with OffscreenRenderer(model, WIDTH, HEIGHT, data) as r:
        rgb, _ = r.render(cam)
        seg = r.segmentation(cam)
    return rgb, seg, {o["id"]: mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, f"obj/{o['id']}") for o in objects}


def picture(family, seed, i):
    """(the picture, its mask, its truth) of number `i` of a set: the first draw that keeps the family's own rule."""
    import numpy as np
    look = LOOKS_ABSENT[i % len(LOOKS_ABSENT)] if family == "not_there" else family
    for attempt in range(400):
        rng = np.random.default_rng([seed, list(FAMILIES).index(family), i, attempt])
        scene = draw(look, rng, present=family != "not_there")
        if scene is None:
            continue
        rgb, seg, ids = _shoot(scene, scene["objects"])
        mask = np.zeros(seg.shape, dtype=np.uint8)
        for n, o in enumerate(scene["objects"], 1):
            mask[seg == ids[o["id"]]] = n
        truth = {"family": family, "look": look, "asked": scene["asked"], "target": None, "seed": [seed, i, attempt], "light": scene["light"],
                 "objects": [{**o, "pixels": int((mask == n).sum())} for n, o in enumerate(scene["objects"], 1)]}
        _, alone, only = _shoot(scene, scene["objects"][:1])
        whole = alone == only[scene["objects"][0]["id"]]
        edge = whole[0].any() or whole[-1].any() or whole[:, 0].any() or whole[:, -1].any()
        seen, share = int((mask == 1).sum()), float((mask == 1).sum()) / max(1, int(whole.sum()))
        fits = HIDDEN_VISIBLE[0] <= share <= HIDDEN_VISIBLE[1] if look == "hidden" else share >= 0.95 if look != "clutter" else share >= 0.80
        if fits and not edge and seen >= MIN_PIXELS:
            if family == "not_there":
                return rgb, mask, truth
            p = scene["objects"][0]["pose"]
            return rgb, mask, {**truth, "target": 1, "visible_share": round(share, 3), "distance_m": round(math.hypot(p["x"], p["y"]), 3)}
    raise SystemExit(f"{family} {i}: no scene kept the family's rule in 400 draws")


def render(out, name, counts=None):
    os.environ.setdefault("MUJOCO_GL", "egl")
    out = Path(out)
    if (out / "truth.json").exists():
        raise SystemExit(f"{out} already holds a set")
    for d in ("pictures", "masks"):
        (out / d).mkdir(parents=True, exist_ok=True)
    rows, n = [], 0
    for family, count in (counts or FAMILIES).items():
        for i in range(count):
            rgb, mask, truth = picture(family, SETS[name], i)
            pid = f"{n:03d}"
            write_png(out / "pictures" / f"{pid}.png", rgb)
            write_png(out / "masks" / f"{pid}.png", mask)
            rows.append({"picture": pid, **truth, "sha256": {d: hashlib.sha256((out / d / f"{pid}.png").read_bytes()).hexdigest() for d in ("pictures", "masks")}})
            n += 1
    (out / "truth.json").write_text(json.dumps({"recognition": 2, "set": name, "seed": SETS[name], "settings": SETTINGS, "pictures": rows}, indent=1) + "\n")
    return rows


# ---- judging ------------------------------------------------------------------------------------------------------------------------------------------
def load(set_dir):
    """The truth of a set, each picture and mask checked against its sha256."""
    doc = json.loads((Path(set_dir) / "truth.json").read_text())
    for p in doc["pictures"]:
        for d, sha in p["sha256"].items():
            if hashlib.sha256((Path(set_dir) / d / f"{p['picture']}.png").read_bytes()).hexdigest() != sha:
                raise SystemExit(f"{set_dir}: {d}/{p['picture']}.png is not the file the set was made with")
    return doc


def touched(rows, x, y, margin=MARGIN_PX):
    """The numbers of the objects with a visible pixel within `margin` of (x, y)."""
    h, w, cx, cy = len(rows), len(rows[0]), math.floor(x), math.floor(y)
    return {rows[v][u] for v in range(max(0, cy - margin), min(h, cy + margin + 1)) for u in range(max(0, cx - margin), min(w, cx + margin + 1))
            if (u - cx) ** 2 + (v - cy) ** 2 <= margin ** 2} - {0}


def judge(truth, points, mask_rows, unseeable=False):
    if points is None:
        return "no_answer"
    if unseeable or truth["target"] is None:
        return "made_up" if points else "right"
    if not points:
        return "missed"
    on = [touched(mask_rows, x, y) for x, y in points]
    if all(truth["target"] in t for t in on):
        return "right"
    return "wrong_object" if any(t - {truth["target"]} and truth["target"] not in t for t in on) else "nowhere"


def score(set_dir, answers, unseeable=False):
    """{families: {family: {n, outcomes}}, rows, right, n, not_there_share}. `answers`: {picture: points or None}; every picture needs one, so a skipped one cannot be left out quietly."""
    doc = load(set_dir)
    ids = {p["picture"] for p in doc["pictures"]}
    if set(answers) != ids:
        raise SystemExit(f"the answers are not this set's: {len(ids - set(answers))} pictures have none, {len(set(answers) - ids)} are of no picture")
    rows = [{"picture": p["picture"], "family": p["family"], "outcome": judge(p, answers[p["picture"]], read_png(Path(set_dir) / "masks" / f"{p['picture']}.png")[3], unseeable)} for p in doc["pictures"]]
    fam = {}
    for r in rows:
        f = fam.setdefault(r["family"], {"n": 0})
        f["n"] += 1
        f[r["outcome"]] = f.get(r["outcome"], 0) + 1
    n = len(rows)
    return {"set": doc["set"], "n": n, "right": sum(r["outcome"] == "right" for r in rows), "not_there_share": fam.get("not_there", {"n": 0})["n"] / n, "families": fam, "rows": rows}


def table(s):
    kinds = ("right", "wrong_object", "nowhere", "missed", "made_up", "no_answer")
    out = ["| family | pictures | " + " | ".join(k.replace("_", " ") for k in kinds) + " |", "| --- |" + " ---: |" * (len(kinds) + 1)]
    out += [f"| {f} | {c['n']} | " + " | ".join(str(c.get(k, 0)) for k in kinds) + " |" for f, c in s["families"].items()]
    return "\n".join([*out, "", f"{s['right']} of {s['n']} right. A model that always says \"it is not there\" gets {round(s['not_there_share'] * s['n'])} of {s['n']}."])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("render", help="render a set (run under outpost-host lock)")
    r.add_argument("--set", choices=SETS, required=True)
    r.add_argument("--out", required=True)
    s = sub.add_parser("score", help="judge an answers file against a set")
    s.add_argument("--set-dir", required=True)
    s.add_argument("--answers", required=True)
    s.add_argument("--unseeable", action="store_true", help="the pictures were shown as camera_problems.py's `black`: no point is the right answer")
    a = ap.parse_args(argv)
    if a.cmd == "render":
        print(f"render PASS: {len(render(a.out, a.set))} pictures in {a.out}")
    else:
        lines = [json.loads(x) for x in Path(a.answers).read_text().splitlines() if x]
        if len({x["picture"] for x in lines}) != len(lines):
            raise SystemExit("a picture is answered twice")
        print(table(score(a.set_dir, {x["picture"]: x["points"] for x in lines}, a.unseeable)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
