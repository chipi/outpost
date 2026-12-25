#!/usr/bin/env python3
"""B2 tier T1 (docs/wip/ARM-GEMINI-EXPERIMENT.md section 4): do the vision models find coloured cubes in a MuJoCo render?

NOT THE CORE PATH, and never an evaluated run. It assembles its own stack (a plain scene of a floor and a few cubes, rendered with
outpost_mujoco.render) and its results are a table in the document, not a run of the lab. It calls models only through
outpost_modelgate.Gateway (RFC-0052), never a provider.

Three steps, each its own command, run in the libs/mujoco environment (it has MuJoCo and numpy; the gateway is standard library):

    outpost-host lock -- libs/mujoco/.venv/bin/python scripts/experiments/b2_vision.py render --out DIR
    libs/mujoco/.venv/bin/python scripts/experiments/b2_vision.py call --out DIR --env-file ~/robotics-lab/vision-litellm.env
    libs/mujoco/.venv/bin/python scripts/experiments/b2_vision.py score --out DIR
    libs/mujoco/.venv/bin/python scripts/experiments/b2_vision.py score --out datasets/b2-vision-t1      # the committed run, offline

`render` writes DIR/frames/fNNN.png and DIR/truth.json (the only step that needs the simulator, so the only one under the lock).
`call` makes the live calls with a cost guard, writes every call record to DIR/calls.jsonl and seals a cache from them
(DIR/cache.jsonl, DIR/cache.sha256). `score` loads the sealed cache and replays every request in replay mode: it needs no key and makes
no network call (scripts/experiments/test_b2_vision.py proves it with the network blocked). What replay cannot give is read from the live
records instead: latency, cost, and the reason of a call that gave no answer (a sealed cache holds answers only).

Coordinates. Truth is in pixels of a 640x480 frame, from the pinhole camera of outpost_mujoco.render. A box is the projected 3D corners'
bounding box clipped to the frame; the "visible centre" is the centroid of the object's own pixels in a segmentation render, so an
occluded object's centre is where its visible part is. An object seen in less than half of its projected silhouette is skipped and
recorded as such."""

import argparse
import base64
import json
import math
import os
import statistics
import struct
import sys
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "libs" / "modelgate" / "src"), str(REPO / "libs" / "mujoco" / "src")]

import numpy as np  # noqa: E402

from outpost_modelgate import Gateway, ModelEntry, Registry, SealedCache  # noqa: E402
from outpost_modelgate.keyfile import read_key_file  # noqa: E402

SEED = 20261225
WIDTH, HEIGHT, FOVY = 640, 480, 50.0
N_FRAMES = 200
DETECT_EVERY = 4
MIN_VISIBLE = 0.5
REPEATS = 5
REPEAT_FRAME = 0
GUARD_FRAMES, GUARD_USD, CAP_USD = 10, 1.50, 2.00
COLOURS = {"red": (0.85, 0.08, 0.08), "blue": (0.10, 0.22, 0.88), "green": (0.08, 0.62, 0.15), "yellow": (0.95, 0.85, 0.08)}
FLOORS = [(0.78, 0.78, 0.75), (0.55, 0.55, 0.55), (0.35, 0.35, 0.38), (0.80, 0.70, 0.55), (0.25, 0.22, 0.20), (0.9, 0.9, 0.9)]
# each model's own coordinate convention goes with its registry entry (RFC-0052 section 6, ARM-GEMINI-EXPERIMENT 3a)
MODELS = {"robot-er2": "yx1000", "robot-vlm": "xy1000"}
BASE_PLACEHOLDER = "https://litellm.invalid/v1"        # replay never connects; the base is not part of a request's key
BLOCK_WORDS = ("cube", "block", "box", "cuboid")      # a label that names the kind of object, whatever the colour
VISION_TIMEOUT_S = 60                                  # ER 2 thinks by default; the library's 20 s was set for a faster model


def registry(base_url):
    entries = [ModelEntry(alias=alias, provider_model_id=alias, adapter="openai", base_url=base_url,
                          segments=("vision.point", "vision.detect"), coords=coords, timeout_s={"vision": VISION_TIMEOUT_S})
               for alias, coords in MODELS.items()]
    return Registry(entries, {"vision.point": "robot-er2", "vision.detect": "robot-er2"})


# ---- the scene and its truth ----------------------------------------------------------------------------------------------


def write_png(path, rgb):
    h, w, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[y].tobytes() for y in range(h))

    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                           + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def _footprint(o):
    """The four corners of an object's rectangle on the floor."""
    c, s = math.cos(o["yaw"]), math.sin(o["yaw"])
    return [(o["x"] + c * sx * o["hx"] - s * sy * o["hy"], o["y"] + s * sx * o["hx"] + c * sy * o["hy"]) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def _overlap(a, b, margin=0.003):
    """Whether two rectangles on the floor overlap or come within `margin`: the separating axis test."""
    pa, pb = _footprint(a), _footprint(b)
    for o in (a, b):
        for ang in (o["yaw"], o["yaw"] + math.pi / 2):
            ax = (math.cos(ang), math.sin(ang))
            ra = [p[0] * ax[0] + p[1] * ax[1] for p in pa]
            rb = [p[0] * ax[0] + p[1] * ax[1] for p in pb]
            if max(ra) + margin < min(rb) or max(rb) + margin < min(ra):
                return False
    return True


def sample_scene(rng):
    """The camera, the lights, the floor and 1 to 4 objects, all from `rng`."""
    n = int(rng.integers(1, 5))
    colours = list(rng.choice(list(COLOURS), size=n, replace=False))
    objects = []
    for colour in colours:
        for _ in range(200):
            if rng.random() < 0.5:
                side = float(rng.uniform(0.025, 0.060))
                half, shape = (side / 2,) * 3, "cube"
            else:
                half, shape = tuple(float(v) / 2 for v in rng.uniform(0.025, 0.060, size=3)), "box"
                if max(half) / min(half) < 1.3:
                    continue
            r, a = 0.10 * math.sqrt(rng.random()), rng.uniform(0, 2 * math.pi)
            o = {"colour": colour, "shape": shape, "hx": half[0], "hy": half[1], "hz": half[2], "x": r * math.cos(a), "y": r * math.sin(a),
                 "yaw": float(rng.uniform(0, 2 * math.pi))}
            if not any(_overlap(o, p) for p in objects):
                o["label"] = f"{colour} {shape}"
                objects.append(o)
                break
    az, el, dist = rng.uniform(0, 2 * math.pi), math.radians(rng.uniform(35, 75)), rng.uniform(0.40, 0.65)
    target = [float(rng.uniform(-0.02, 0.02)), float(rng.uniform(-0.02, 0.02)), 0.0]
    eye = [target[0] + dist * math.cos(el) * math.cos(az), target[1] + dist * math.cos(el) * math.sin(az), dist * math.sin(el)]
    sun_el, sun_az = math.radians(rng.uniform(30, 85)), rng.uniform(0, 2 * math.pi)
    light = {"ambient": float(rng.uniform(0.12, 0.45)), "headlight": float(rng.uniform(0.15, 0.55)),
             "sun_diffuse": float(rng.uniform(0.25, 0.9)), "sun_tint": [float(v) for v in rng.uniform(0.9, 1.0, size=3)],
             "sun_dir": [-math.cos(sun_el) * math.cos(sun_az), -math.cos(sun_el) * math.sin(sun_az), -math.sin(sun_el)]}
    floor = [float(v) for v in FLOORS[int(rng.integers(len(FLOORS)))]]
    return {"objects": objects, "eye": eye, "target": target, "light": light, "floor": floor}


def build_model(scene):
    import mujoco
    spec = mujoco.MjSpec()
    spec.visual.global_.offwidth, spec.visual.global_.offheight = WIDTH, HEIGHT
    lt = scene["light"]
    spec.visual.headlight.ambient = [lt["ambient"]] * 3
    spec.visual.headlight.diffuse = [lt["headlight"]] * 3
    spec.visual.headlight.specular = [0.0] * 3
    spec.worldbody.add_geom(name="floor", type=mujoco.mjtGeom.mjGEOM_PLANE, size=[1.0, 1.0, 0.1], rgba=[*scene["floor"], 1.0])
    spec.worldbody.add_light(name="sun", type=mujoco.mjtLightType.mjLIGHT_DIRECTIONAL, pos=[0, 0, 2.0], dir=lt["sun_dir"],
                             diffuse=[lt["sun_diffuse"] * t for t in lt["sun_tint"]], specular=[0.1] * 3, castshadow=True)
    for i, o in enumerate(scene["objects"]):
        spec.worldbody.add_geom(name=f"obj{i}", type=mujoco.mjtGeom.mjGEOM_BOX, size=[o["hx"], o["hy"], o["hz"]], pos=[o["x"], o["y"], o["hz"]],
                                quat=[math.cos(o["yaw"] / 2), 0, 0, math.sin(o["yaw"] / 2)], rgba=[*COLOURS[o["colour"]], 1.0])
    return spec.compile()


def _hull(pts):
    pts = sorted(map(tuple, pts))
    def half(seq):
        h = []
        for p in seq:
            while len(h) >= 2 and (h[-1][0] - h[-2][0]) * (p[1] - h[-2][1]) - (h[-1][1] - h[-2][1]) * (p[0] - h[-2][0]) <= 0:
                h.pop()
            h.append(p)
        return h
    lo, up = half(pts), half(pts[::-1])
    return lo[:-1] + up[:-1]


def _area(poly):
    return abs(sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1] for i in range(len(poly)))) / 2


def object_corners(o):
    c, s = math.cos(o["yaw"]), math.sin(o["yaw"])
    return np.array([[o["x"] + c * sx * o["hx"] - s * sy * o["hy"], o["y"] + s * sx * o["hx"] + c * sy * o["hy"], o["hz"] + sz * o["hz"]]
                     for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)])


def object_truth(cam, o, seg, gid, project):
    uv, z = project(cam, object_corners(o))
    if (z <= 0.01).any():
        return {**o, "skipped": "a corner is behind the camera"}
    full_box = [float(uv[:, 0].min()), float(uv[:, 1].min()), float(uv[:, 0].max()), float(uv[:, 1].max())]
    box = [max(0.0, full_box[0]), max(0.0, full_box[1]), min(float(WIDTH), full_box[2]), min(float(HEIGHT), full_box[3])]
    silhouette = _area(_hull(uv))
    ys, xs = np.nonzero(seg == gid)
    seen = int(len(xs))
    fraction = min(1.0, seen / silhouette) if silhouette > 0 else 0.0
    out = {**o, "corners_px": uv.round(2).tolist(), "box_px": [round(v, 2) for v in box], "full_box_px": [round(v, 2) for v in full_box],
           "visible_pixels": seen, "silhouette_px2": round(silhouette, 1), "visible_fraction": round(fraction, 3)}
    if seen:
        out["visible_centre_px"] = [round(float(xs.mean()) + 0.5, 2), round(float(ys.mean()) + 0.5, 2)]
    if fraction < MIN_VISIBLE or not seen or box[2] <= box[0] or box[3] <= box[1]:
        out["skipped"] = f"visible fraction {fraction:.2f} is under {MIN_VISIBLE}"
    return out


def cmd_render(args):
    os.environ.setdefault("MUJOCO_GL", "egl")
    import mujoco
    from outpost_mujoco.render import Camera, OffscreenRenderer, look_at, project
    out = Path(args.out)
    (out / "frames").mkdir(parents=True, exist_ok=True)
    frames, t0 = [], time.monotonic()
    for i in range(args.frames):
        for attempt in range(50):
            rng = np.random.default_rng([SEED, i, attempt])
            scene = sample_scene(rng)
            model = build_model(scene)
            data = mujoco.MjData(model)
            mujoco.mj_forward(model, data)
            cam = Camera(WIDTH, HEIGHT, FOVY, tuple(scene["eye"]), tuple(map(tuple, look_at(scene["eye"], scene["target"]))))
            with OffscreenRenderer(model, WIDTH, HEIGHT, data) as r:
                rgb, _depth = r.render(cam)
                seg = r.segmentation(cam)
            objs = [object_truth(cam, o, seg, mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, f"obj{k}"), project)
                    for k, o in enumerate(scene["objects"])]
            usable = [k for k, o in enumerate(objs) if "skipped" not in o]
            if usable:
                break
        else:
            raise SystemExit(f"frame {i}: no scene with a usable object in 50 attempts")
        name = f"f{i:03d}.png"
        write_png(out / "frames" / name, rgb)
        target = usable[int(np.random.default_rng([SEED, i, attempt, 1]).integers(len(usable)))]
        frames.append({"index": i, "file": f"frames/{name}", "seed": [SEED, i, attempt], "attempt": attempt, "camera": {
            "width": WIDTH, "height": HEIGHT, "fovy_deg": FOVY, "pos": scene["eye"], "look_at": scene["target"]},
            "light": scene["light"], "floor": scene["floor"], "objects": objs, "point_target": target,
            "detect": i % DETECT_EVERY == 0, "skipped": [k for k, o in enumerate(objs) if "skipped" in o]})
    (out / "truth.json").write_text(json.dumps({"seed": SEED, "width": WIDTH, "height": HEIGHT, "fovy_deg": FOVY, "min_visible": MIN_VISIBLE,
                                                "frames": frames}, indent=1))
    skipped = sum(len(f["skipped"]) for f in frames)
    print(f"render PASS: {len(frames)} frames in {time.monotonic() - t0:.0f} s, {sum(len(f['objects']) for f in frames)} objects, {skipped} skipped as under "
          f"{MIN_VISIBLE:.0%} visible, in {out}")


# ---- requests -----------------------------------------------------------------------------------------------------------------


def load_truth(out):
    return json.loads((Path(out) / "truth.json").read_text())


def make_request(out, frame, kind, model, mode="live"):
    png = (Path(out) / frame["file"]).read_bytes()
    if kind == "point":
        labels = [f"the {frame['objects'][frame['point_target']]['label']}"]
    else:
        labels = ["*"]
    return {"contract_version": 1, "segment": f"vision.{kind}", "model": model, "mode": mode, "query": {"labels": labels},
            "frame": {"id": f"t1-f{frame['index']:03d}", "width": WIDTH, "height": HEIGHT, "encoding": "png",
                      "data": base64.b64encode(png).decode(), "captured_at_ns": 1_798_000_000_000_000_000 + frame["index"] * 1_000_000_000,
                      "origin": "sim"}}


def plan(truth):
    """(frame, kind, model) in the order they are called."""
    for f in truth["frames"]:
        for m in MODELS:
            yield f, "point", m
            if f["detect"]:
                yield f, "detect", m


# ---- the live calls ------------------------------------------------------------------------------------------------------------


class Spend:
    """What the calls cost: the sum of the records' cost_usd, and what the key's own spend header says it rose by; the larger counts."""

    def __init__(self):
        self.total, self.missing, self.first_key, self.last_key = 0.0, 0, None, None

    def add(self, record, meta):
        cost = record.get("cost_usd")
        if cost is None:
            if record["status"] == "answer":
                self.missing += 1
        else:
            self.total += cost
        key = meta.get("key_spend_usd")
        if key is not None:
            if self.first_key is None:
                self.first_key = key - (cost or 0.0)
            self.last_key = key

    @property
    def key_delta(self):
        return None if self.first_key is None else self.last_key - self.first_key

    @property
    def usd(self):
        return max(self.total, self.key_delta or 0.0)


def cmd_call(args):
    out = Path(args.out)
    truth = load_truth(out)
    calls = out / "calls.jsonl"
    if calls.exists() and not args.resume:
        raise SystemExit(f"{calls} exists: a second run would spend again; remove it or pass --resume")
    key = read_key_file(args.env_file, var="LITELLM_API_KEY")
    base = read_key_file(args.env_file, var="LITELLM_API_BASE")
    gw = Gateway(registry(base))
    lock, spend, stop = threading.Lock(), Spend(), {"why": None}
    n_calls = {"live": 0}
    sink = calls.open("a")

    def one(frame, kind, model, tag=""):
        req = make_request(out, frame, kind, model)
        meta = {}
        doc, rec = gw.call(req, key=key, meta=meta)
        with lock:
            sink.write(json.dumps(rec) + "\n")
            sink.flush()
            spend.add(rec, meta)
            n_calls["live"] += 1
            if doc["status"] == "no_answer" and doc["reason"] == "over_budget":
                stop["why"] = f"over_budget on {model} {kind} frame {frame['index']}: {doc['detail'][:120]}"
            if spend.usd >= args.cap_usd:
                stop["why"] = stop["why"] or f"spend ${spend.usd:.4f} reached the ${args.cap_usd:.2f} cap"
        return doc

    def frame_calls(frame):
        def per_model(m):
            one(frame, "point", m)
            if frame["detect"] and not stop["why"]:
                one(frame, "detect", m)
        with ThreadPoolExecutor(len(MODELS)) as ex:
            for fut in [ex.submit(per_model, m) for m in MODELS]:
                fut.result()

    t0 = time.monotonic()
    done = 0
    for frame in truth["frames"][:args.max_frames or None]:
        frame_calls(frame)
        done += 1
        if stop["why"]:
            break
        if done == GUARD_FRAMES:
            if spend.missing or (spend.total == 0 and spend.key_delta is None):
                stop["why"] = f"after {GUARD_FRAMES} frames the cost cannot be read ({spend.missing} answers without cost_usd, no key spend header)"
                break
            est = spend.usd / done * len(truth["frames"])
            print(f"guard: {GUARD_FRAMES} frames cost ${spend.usd:.4f} (records ${spend.total:.4f}, key spend delta "
                  f"{'n/a' if spend.key_delta is None else f'${spend.key_delta:.4f}'}); {len(truth['frames'])} frames would cost ${est:.2f}", flush=True)
            if est > args.guard_usd:
                stop["why"] = f"extrapolated ${est:.2f} for {len(truth['frames'])} frames exceeds the ${args.guard_usd:.2f} guard"
                break
        if done % 20 == 0:
            print(f"  {done} frames, {n_calls['live']} calls, ${spend.usd:.4f}, {time.monotonic() - t0:.0f} s", flush=True)
    if not stop["why"] and not args.max_frames:
        frame0 = truth["frames"][REPEAT_FRAME]
        with ThreadPoolExecutor(len(MODELS)) as ex:
            for fut in [ex.submit(lambda m=m: [one(frame0, "point", m) for _ in range(REPEATS) if not stop["why"]]) for m in MODELS]:
                fut.result()
    sink.close()
    seal(out)
    print(f"call {'STOPPED: ' + stop['why'] if stop['why'] else 'PASS'}: {done} frames, {n_calls['live']} calls, spend ${spend.usd:.4f} "
          f"(records ${spend.total:.4f}, key delta {'n/a' if spend.key_delta is None else f'${spend.key_delta:.4f}'}), {time.monotonic() - t0:.0f} s")
    return 1 if stop["why"] else 0


def seal(out):
    """The sealed cache of a call folder: every live record that gave an answer, and its identity."""
    out = Path(out)
    records = [json.loads(line) for line in (out / "calls.jsonl").read_text().splitlines() if line]
    answers = sorted((r for r in records if r["status"] == "answer" and r["mode"] == "live"), key=lambda r: (r["request_sha256"], r["started_at_ns"]))
    cache = SealedCache(answers)
    (out / "cache.jsonl").write_text("".join(json.dumps(r) + "\n" for r in answers))
    (out / "cache.sha256").write_text(cache.sha256 + "\n")
    print(f"sealed {len(cache)} requests from {len(answers)} answered of {len(records)} calls ({cache.duplicates} repeats), identity {cache.sha256}")
    return cache


# ---- scoring from a replay --------------------------------------------------------------------------------------------------


def pct(xs, q):
    xs = sorted(xs)
    if not xs:
        return None
    k = (len(xs) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def match_boxes(truths, ignored, dets, thr=0.5):
    """(matches [(det, truth, iou)], false positives): greedy one-to-one by IoU; a detection that matches a skipped object is ignored."""
    pairs = sorted(((iou(d["box"], t["box_px"]), di, ti) for di, d in enumerate(dets) for ti, t in enumerate(truths)), reverse=True)
    used_d, used_t, matches = set(), set(), []
    for v, di, ti in pairs:
        if v < thr:
            break
        if di in used_d or ti in used_t:
            continue
        used_d.add(di)
        used_t.add(ti)
        matches.append((di, ti, v))
    fp = [di for di in range(len(dets)) if di not in used_d and not any(iou(dets[di]["box"], g["box_px"]) >= thr for g in ignored)]
    return matches, fp


def box_of(item):
    b = item["box"]
    return [b["x0"], b["y0"], b["x1"], b["y1"]]


def manifest_files(out):
    out = Path(out)
    return sorted(p for p in out.rglob("*") if p.is_file() and p.name != "MANIFEST.json" and p.name != "README.md")


def make_manifest(out):
    """MANIFEST.json: the sha256 and size of every file of a call folder, and the sealed cache's identity."""
    import hashlib
    out = Path(out)
    files = {str(p.relative_to(out)): {"sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "bytes": p.stat().st_size} for p in manifest_files(out)}
    doc = {"dataset": "b2-vision-t1", "cache_sha256": (out / "cache.sha256").read_text().strip(), "files": files}
    (out / "MANIFEST.json").write_text(json.dumps(doc, indent=1) + "\n")
    return doc


def check_manifest(out):
    """Raise SystemExit if a file of a folder that has a MANIFEST.json is missing, changed or not listed."""
    import hashlib
    out = Path(out)
    m = out / "MANIFEST.json"
    if not m.exists():
        return
    doc = json.loads(m.read_text())
    have = {str(p.relative_to(out)) for p in manifest_files(out)}
    bad = sorted(set(doc["files"]) ^ have) + sorted(f for f, v in doc["files"].items() if f in have and hashlib.sha256((out / f).read_bytes()).hexdigest() != v["sha256"])
    if bad:
        raise SystemExit(f"{out}: MANIFEST.json does not match these files: {', '.join(bad[:5])}")


def score(out):
    out = Path(out)
    check_manifest(out)
    truth = load_truth(out)
    cache_text = (out / "cache.jsonl").read_text()
    cache = SealedCache([json.loads(line) for line in cache_text.splitlines() if line], expected_sha256=(out / "cache.sha256").read_text().strip())
    gw = Gateway(registry(BASE_PLACEHOLDER), cache)
    live = {}
    for line in (out / "calls.jsonl").read_text().splitlines():
        if line:
            r = json.loads(line)
            live.setdefault(r["request_sha256"], []).append(r)
    for rs in live.values():
        rs.sort(key=lambda r: r["started_at_ns"])
    called = {r["image_sha256"] for rs in live.values() for r in rs}
    import hashlib
    sha_of = {f["index"]: hashlib.sha256((out / f["file"]).read_bytes()).hexdigest() for f in truth["frames"]}
    res = {}
    for model in MODELS:
        m = {"frames": 0, "point": {"n": 0, "answered": 0, "empty": 0, "in_box": 0, "errors_px": [], "by_shape": {}}, "detect": {"n": 0, "answered": 0, "truths": 0, "truths_all": 0,
              "dets": 0, "matched": 0, "fp": 0, "label_ok": 0, "label_block": 0}, "reasons": {}, "latency_ms": [], "latency_kind": {"point": [], "detect": []}, "cost_usd": 0.0, "cost_missing": 0, "replay_misses": 0, "unexplained_misses": 0}
        for frame in truth["frames"]:
            if sha_of[frame["index"]] not in called:
                continue
            m["frames"] += 1
            for kind in ("point", "detect"):
                if kind == "detect" and not frame["detect"]:
                    continue
                req = make_request(out, frame, kind, model, mode="replay")
                doc, rec = gw.call(req)
                seen_live = live.get(rec["request_sha256"], [])
                if not seen_live:
                    continue
                first = seen_live[0]
                if first["status"] == "answer":
                    m["latency_ms"].append(first["latency_ms"])
                    m["latency_kind"][kind].append(first["latency_ms"])
                if first["cost_usd"] is None:
                    m["cost_missing"] += 1
                else:
                    m["cost_usd"] += first["cost_usd"]
                stats = m[kind]
                stats["n"] += 1
                if kind == "point":
                    shape = frame["objects"][frame["point_target"]]["shape"]
                    by = stats["by_shape"].setdefault(shape, {"n": 0, "answered": 0, "empty": 0, "in_box": 0})
                    by["n"] += 1
                else:
                    stats["truths_all"] += sum("skipped" not in o for o in frame["objects"])
                if doc["status"] == "no_answer":
                    m["replay_misses"] += 1
                    if first["status"] == "answer":
                        m["unexplained_misses"] += 1
                    else:
                        m["reasons"][first["reason"]] = m["reasons"].get(first["reason"], 0) + 1
                    continue
                stats["answered"] += 1
                items = doc["items"]
                if kind == "point":
                    by["answered"] += 1
                    if not items:
                        stats["empty"] += 1
                        by["empty"] += 1
                        continue
                    t = frame["objects"][frame["point_target"]]
                    x, y = items[0]["x"], items[0]["y"]
                    b = t["box_px"]
                    inside = b[0] <= x <= b[2] and b[1] <= y <= b[3]
                    stats["in_box"] += inside
                    by["in_box"] += inside
                    stats["errors_px"].append(math.dist((x, y), t["visible_centre_px"]))
                else:
                    truths = [o for o in frame["objects"] if "skipped" not in o]
                    ignored = [o for o in frame["objects"] if "skipped" in o and "box_px" in o]
                    dets = [{"box": box_of(it), "label": it["label"]} for it in items]
                    matches, fp = match_boxes(truths, ignored, dets)
                    stats["truths"] += len(truths)
                    stats["dets"] += len(dets)
                    stats["matched"] += len(matches)
                    stats["fp"] += len(fp)
                    stats["label_ok"] += sum(truths[ti]["colour"] in dets[di]["label"].lower() for di, ti, _ in matches)
                    stats["label_block"] += sum(any(w in dets[di]["label"].lower() for w in BLOCK_WORDS) for di, ti, _ in matches)
        # the repeats: the earliest live answers of the repeat frame's point request, from the live records (replay gives the same one)
        rf = truth["frames"][REPEAT_FRAME]
        rec = gw.call(make_request(out, rf, "point", model, mode="replay"))[1]
        reps = live.get(rec["request_sha256"], [])
        pts = [(r["answer"]["items"][0]["x"], r["answer"]["items"][0]["y"]) for r in reps if r["status"] == "answer" and r["answer"].get("items")]
        m["repeat"] = {"calls": len(reps), "answers": len(pts)}
        if len(pts) >= 2:
            m["repeat"].update(std_x_px=statistics.pstdev(p[0] for p in pts), std_y_px=statistics.pstdev(p[1] for p in pts),
                               max_pair_px=max(math.dist(a, b) for i, a in enumerate(pts) for b in pts[i + 1:]), distinct=len(set(pts)))
        res[model] = m
    return {"cache_sha256": cache.sha256, "cache_requests": len(cache), "models": res}


def fmt(v, nd=1):
    return "n/a" if v is None else f"{v:.{nd}f}"


def report(results):
    rows = []
    for model, m in results["models"].items():
        p, d = m["point"], m["detect"]
        e = p["errors_px"]
        rows.append({
            "model": model, "point calls": p["n"], "answered": p["answered"], "point-in-box (of all)": f"{p['in_box']}/{p['n']} = {p['in_box'] / p['n']:.1%}" if p["n"] else "n/a",
            "point-in-box (of answered)": f"{p['in_box'] / p['answered']:.1%}" if p["answered"] else "n/a",
            "empty point answers": p["empty"],
            "centre error px median": fmt(pct(e, 0.5)), "centre error px p90": fmt(pct(e, 0.9)),
            "detect calls": d["n"], "detect answered": d["answered"], "detect truths": d["truths"], "detect detections": d["dets"],
            "recall@0.5 (answered frames)": f"{d['matched'] / d['truths']:.1%}" if d["truths"] else "n/a",
            "recall@0.5 (all detect frames, no-answer = missed)": f"{d['matched']}/{d['truths_all']} = {d['matched'] / d['truths_all']:.1%}" if d["truths_all"] else "n/a",
            "precision@0.5": f"{d['matched'] / (d['matched'] + d['fp']):.1%}" if d["matched"] + d["fp"] else "n/a",
            "label names the colour": f"{d['label_ok'] / d['matched']:.1%}" if d["matched"] else "n/a",
            "label names a block-like object": f"{d['label_block'] / d['matched']:.1%}" if d["matched"] else "n/a",
            "point by target shape": p["by_shape"],
            "repeat": m["repeat"], "latency ms median": fmt(pct(m["latency_ms"], 0.5), 0), "latency ms p90": fmt(pct(m["latency_ms"], 0.9), 0),
            "latency ms point (median, p90)": [fmt(pct(m["latency_kind"]["point"], q), 0) for q in (0.5, 0.9)],
            "latency ms detect (median, p90)": [fmt(pct(m["latency_kind"]["detect"], q), 0) for q in (0.5, 0.9)],
            "cost usd total": f"{m['cost_usd']:.4f}", "cost usd per frame": f"{m['cost_usd'] / max(1, m['frames']):.5f}",
            "cost missing": m["cost_missing"], "no-answer reasons": m["reasons"], "replay misses unexplained": m["unexplained_misses"]})
    return rows


def cmd_score(args):
    out = Path(args.out)
    results = score(out)
    rows = report(results)
    results["rows"] = rows
    if args.write:
        (out / "results.json").write_text(json.dumps(results, indent=1))
    for r in rows:
        print(json.dumps(r, indent=1))
    print(f"score PASS: replayed from cache {results['cache_sha256'][:12]} ({results['cache_requests']} requests), no network call made"
          + (f"; wrote {out / 'results.json'}" if args.write else ""))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("render", help="render the frames and write the truth (run under outpost-host lock)")
    r.add_argument("--out", required=True)
    r.add_argument("--frames", type=int, default=N_FRAMES)
    c = sub.add_parser("call", help="the live calls, with the cost guard, and seal a cache from them")
    c.add_argument("--out", required=True)
    c.add_argument("--env-file", required=True)
    c.add_argument("--guard-usd", type=float, default=GUARD_USD)
    c.add_argument("--cap-usd", type=float, default=CAP_USD)
    c.add_argument("--max-frames", type=int, default=0, help="only the first N frames (a trial; no repeats)")
    c.add_argument("--resume", action="store_true")
    s = sub.add_parser("score", help="replay the sealed cache and score it; makes no network call")
    s.add_argument("--out", required=True)
    s.add_argument("--write", action="store_true", help="also write results.json into the folder")
    k = sub.add_parser("manifest", help="write MANIFEST.json (sha256 of every file) into a call folder")
    k.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    code = {"render": cmd_render, "call": cmd_call, "score": cmd_score, "manifest": lambda a: print(f"manifest PASS: {len(make_manifest(a.out)['files'])} files")}[args.cmd](args)
    return code or 0


if __name__ == "__main__":
    sys.exit(main())
