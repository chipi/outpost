#!/usr/bin/env python3
"""The robot stands still in a showroom, turns, and is asked for things by name: does the model point at the right one, and say so when it is not in the picture?

NOT THE CORE PATH, and never an evaluated run: still pictures from the camera robot's own camera (its height, tilt and field, from the profile), no navigator, nothing driven.

    outpost-host lock -- libs/mujoco/.venv/bin/python scripts/experiments/turntable.py render --out DIR
    libs/mujoco/.venv/bin/python scripts/experiments/turntable.py ask --set-dir DIR --model NAME --coords xy1000 --key-file FILE --base-var NAME --cap-usd 0 [--stand 0]
    libs/mujoco/.venv/bin/python scripts/experiments/turntable.py report --set-dir DIR

`render` stands at STANDS in both showrooms and looks 8 ways from each. A picture is asked for up to two things in it and for one that is not: a lookalike of what is there (its colour or its shape)
when the room has one. `ask` writes DIR/answers-MODEL.jsonl, goes on with what has no line yet, and stops before `--cap-usd`: at 0 it stops at the first call that has a price.
The outcomes are recognition.py's: right, wrong_object, nowhere, missed (it is there), made_up (it is not), no_answer. Written before the first call: a model is good enough to look for things in these rooms
when it is right on at least 9 of 10 of what is there and makes up at most 1 of 10 of what is not, in each room."""

import argparse
import base64
import json
import math
import os
import random
import sys
import time
from pathlib import Path

os.environ.setdefault("MUJOCO_GL", "egl")
REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).resolve().parent), *(str(REPO / p / "src") for p in ("libs/mujoco", "libs/runfile", "libs/worlds", "libs/worldmodel", "libs/navcore", "libs/harness", "libs/modelgate", "apps/perception"))]

import recognition as R  # noqa: E402

ROOMS = ("showroom-shapes", "showroom-things")
STANDS = ((0.0, 0.0), (0.9, 0.5), (-0.7, -0.9))
TURNS = 8
WIDTH, HEIGHT = 640, 480
EDGE_PX = 6            # a thing cut by the picture's edge is neither asked for nor counted as not there


def camera_of():
    from runfile.profile import load_profile
    p = load_profile(REPO / "robots" / "ev3-base-oak" / "profile.json", "sim")
    return next(s for s in p.get("sensors").values() if isinstance(s, dict) and s.get("source") == "image")


def alike(a, b):
    """Two kinds that share a word: a red ball and a red cube, a red mug and a blue mug."""
    return a != b and bool(set(a.split("_")) & set(b.split("_")))


def render(out):
    import mujoco
    import numpy as np
    from outpost_mujoco import mj_scene, world
    from outpost_mujoco.render import Camera, OffscreenRenderer, look_at
    from worlds import build, cli
    cam, rng, pictures = camera_of(), random.Random(7001), []
    mount, down = cam["mount"], math.tan(math.radians(cam["mount"]["pitch_deg"]))
    fovy = math.degrees(2 * math.atan(math.tan(math.radians(cam["hfov_deg"]) / 2) * HEIGHT / WIDTH))
    for sub in ("pictures", "masks"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    for room in ROOMS:
        f = out / f"{room}.scene.json"
        f.write_text(json.dumps(build.build(cli.read(room))))
        boxes, bounds, meta = world.load_scene(f)
        objects = meta["objects"]
        spec = mj_scene.scene_spec(boxes, bounds, objects, meta.get("markings", ()), meta.get("ground"))
        spec.visual.global_.offwidth, spec.visual.global_.offheight = WIDTH, HEIGHT
        model = spec.compile()
        data = mujoco.MjData(model)
        mujoco.mj_forward(model, data)
        number = np.zeros(model.ngeom + 1, np.uint8)
        for g in range(model.ngeom):
            name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_GEOM, g) or ""
            if name.startswith("obj/"):
                number[g] = 1 + next(i for i, o in enumerate(objects) if o["id"] == name.split("/")[1])
        with OffscreenRenderer(model, WIDTH, HEIGHT, data) as r:
            for s, (x, y) in enumerate(STANDS):
                for k in range(TURNS):
                    a = 2 * math.pi * k / TURNS
                    eye = (x + mount["x_m"] * math.cos(a), y + mount["x_m"] * math.sin(a), mount["z_m"])
                    view = Camera(WIDTH, HEIGHT, fovy, eye, tuple(map(tuple, look_at(eye, (eye[0] + math.cos(a), eye[1] + math.sin(a), eye[2] - down)))))
                    rgb, mask = r.render(view)[0], number[r.segmentation(view)]
                    there, cut = [], []
                    for i, o in enumerate(objects):
                        v, u = np.nonzero(mask == i + 1)
                        if not len(u):
                            continue
                        whole = len(u) >= R.MIN_PIXELS and u.min() >= EDGE_PX and u.max() < WIDTH - EDGE_PX
                        (there if whole else cut).append({"kind": o["kind"], "number": i + 1, "pixels": int(len(u)), "away_m": round(math.dist((x, y), (o["pose"]["x"], o["pose"]["y"])), 2)})
                    seen = {t["kind"] for t in there + cut}
                    gone = [o["kind"] for o in objects if o["kind"] not in seen]
                    near = [g for g in gone if any(alike(g, t["kind"]) for t in there)]
                    asks = [{"kind": t["kind"], "target": t["number"], "pixels": t["pixels"], "away_m": t["away_m"]} for t in rng.sample(there, min(2, len(there)))]
                    asks.append({"kind": rng.choice(near or gone), "target": None, "lookalike": bool(near)})
                    pid = f"{room.split('-')[1]}-{s}-{k}"
                    R.write_png(out / "pictures" / f"{pid}.png", rgb)
                    R.write_png(out / "masks" / f"{pid}.png", mask.copy())
                    pictures.append({"picture": pid, "room": room, "stand": s, "turn": k, "there": there, "asks": asks})
    (out / "truth.json").write_text(json.dumps({"set": "turntable", "pictures": pictures}, indent=1))
    asks = [q for p in pictures for q in p["asks"]]
    print(f"render PASS: {len(pictures)} pictures, {len(asks)} questions, {sum(q['target'] is None for q in asks)} of them for what is not there ({sum(q.get('lookalike', False) for q in asks)} with a lookalike in the picture)")


def words(kind):
    return "the " + {"shoes": "shoe"}.get(kind, kind.replace("_", " "))


def lines(p):
    return [json.loads(x) for x in p.read_text().splitlines() if x] if p.exists() else []


def ask(a):
    from outpost_modelgate import Gateway
    from outpost_modelgate.keyfile import read_key_file
    from outpost_perception.gatewayconf import registry
    doc, out = json.loads((a.set_dir / "truth.json").read_text()), a.set_dir / f"answers-{a.model}.jsonl"
    done = {(x["picture"], x["kind"]) for x in lines(out)}
    todo = [(p, q) for p in doc["pictures"] if a.stand is None or p["stand"] == a.stand for q in p["asks"] if (p["picture"], q["kind"]) not in done]
    gw, key = Gateway(registry(read_key_file(a.key_file, var=a.base_var), a.model, a.coords)), read_key_file(a.key_file, var="LITELLM_API_KEY")
    spent, t0 = sum(x.get("usd") or 0 for x in lines(out)), time.monotonic()
    most = 0.0
    with out.open("a") as f:
        for n, (p, q) in enumerate(todo, 1):
            if a.cap_usd and spent + most > a.cap_usd:
                print(f"ask STOPPED: ${spent:.4f} spent, and one more could pass ${a.cap_usd:.2f}")
                return 1
            png = (a.set_dir / "pictures" / f"{p['picture']}.png").read_bytes()
            reply, rec = gw.call({"contract_version": 1, "segment": "vision.point", "model": a.model, "mode": "live", "query": {"labels": [words(q["kind"])]},
                                  "frame": {"id": p["picture"], "width": WIDTH, "height": HEIGHT, "encoding": "png", "data": base64.b64encode(png).decode(), "captured_at_ns": 1_798_000_000_000_000_000,
                                            "origin": "sim"}}, key=key, meta={})
            usd = rec.get("cost_usd")
            spent, most = spent + (usd or 0), max(most, usd or 0)
            good = reply["status"] == "answer"
            f.write(json.dumps({"picture": p["picture"], "kind": q["kind"], "points": [[i["x"], i["y"]] for i in reply["items"]] if good else None, "reason": reply.get("reason"), "usd": usd,
                                "latency_ms": rec.get("latency_ms")}) + "\n")
            f.flush()
            if not a.cap_usd and usd:
                print(f"ask STOPPED: this model has a price (${usd:.4f} for one call), and nothing may be spent")
                return 1
            if a.cap_usd and usd is None and good:
                print("ask STOPPED: the cost of a call cannot be read")
                return 1
            if n % 25 == 0:
                print(f"  {n} of {len(todo)}, ${spent:.4f}, {time.monotonic() - t0:.0f} s", flush=True)
    print(f"ask PASS: {len(todo)} questions, ${spent:.4f} in all, {time.monotonic() - t0:.0f} s")
    return 0


def report(a):
    doc = json.loads((a.set_dir / "truth.json").read_text())
    for f in sorted(a.set_dir.glob("answers-*.jsonl")):
        got = {(x["picture"], x["kind"]): x for x in lines(f)}
        rows = []
        for p in doc["pictures"]:
            mask = None
            for q in p["asks"]:
                x = got.get((p["picture"], q["kind"]))
                if x is None:
                    continue
                mask = mask or R.read_png(a.set_dir / "masks" / f"{p['picture']}.png")[3]
                rows.append({**q, "picture": p["picture"], "room": p["room"], "outcome": R.judge(q, x["points"], mask), "points": x["points"], "ms": x["latency_ms"]})
        ms = sorted(r["ms"] for r in rows if r["ms"] is not None)
        print(f"\n{f.stem[8:]}: {len(rows)} questions, ${sum(x.get('usd') or 0 for x in got.values()):.4f}, half answered within {ms[len(ms) // 2] / 1000 if ms else 0:.1f} s")
        for room in ROOMS:
            for name, part in (("in the picture", [r for r in rows if r["room"] == room and r["target"]]), ("not in it", [r for r in rows if r["room"] == room and not r["target"]])):
                kinds = {}
                for r in part:
                    kinds[r["outcome"]] = kinds.get(r["outcome"], 0) + 1
                print(f"  {room}, {name}: {kinds.get('right', 0)} of {len(part)} right {({k: v for k, v in kinds.items() if k != 'right'}) or ''}")
        for r in rows:
            if r["outcome"] != "right":
                print(f"    {r['outcome']:13} {r['picture']:11} {words(r['kind']):16} {'' if r['target'] is None else str(r['away_m']) + ' m, ' + str(r['pixels']) + ' px'} {r['points']}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("render").add_argument("--out", type=Path, required=True)
    s = sub.add_parser("ask")
    s.add_argument("--model", required=True)
    s.add_argument("--coords", required=True, choices=("xy1000", "yx1000"))
    s.add_argument("--key-file", type=Path, required=True)
    s.add_argument("--base-var", default="LITELLM_API_BASE", help="the variable of the key file that holds the proxy's address")
    s.add_argument("--cap-usd", type=float, required=True)
    s.add_argument("--stand", type=int, help="only the pictures of this stand")
    for q in (s, sub.add_parser("report")):
        q.add_argument("--set-dir", type=Path, required=True)
    a = ap.parse_args()
    return render(a.out) if a.cmd == "render" else ask(a) if a.cmd == "ask" else report(a)


if __name__ == "__main__":
    sys.exit(main())
