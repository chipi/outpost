#!/usr/bin/env python3
"""The robot stands still in a showroom, turns, and is asked for things by name: does the model point at the right one, and say so when it is not in the picture?

NOT THE CORE PATH, and never an evaluated run: still pictures from the camera robot's own camera (its height, tilt and field, from the profile), no navigator, nothing driven.

    outpost-host lock -- libs/mujoco/.venv/bin/python scripts/experiments/turntable.py render --out DIR
    libs/mujoco/.venv/bin/python scripts/experiments/turntable.py ask --set-dir DIR --model NAME --coords xy1000 --key-file FILE --base-var NAME --cap-usd 0 [--stand 0] [--way named|together|list]
    libs/mujoco/.venv/bin/python scripts/experiments/turntable.py report --set-dir DIR
    libs/mujoco/.venv/bin/python scripts/experiments/turntable.py page --set-dir DIR --date YYYY-MM-DD --out sensors/benches/recognition/NAME

`render` stands at STANDS in both showrooms and looks 8 ways from each. A picture is asked for up to two things in it and for one that is not: a lookalike of what is there (its colour or its shape)
when the room has one. `ask` writes DIR/answers-MODEL.jsonl, goes on with what has no line yet, and stops before `--cap-usd`: at 0 it stops at the first call that has a price.
Three ways to ask: `named`, one question a thing; `together`, one question a picture with all ten names of the room, so lookalikes compete for a name; `list`, everything the model sees, and code
matches the name (the thing's word, and its colour when the name has one). `--round` 2 and 3 stand elsewhere: things were redrawn after the rounds before them were looked at.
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
STANDS = {1: ((0.0, 0.0), (0.9, 0.5), (-0.7, -0.9)), 2: ((0.3, -0.8), (-0.9, 0.4), (0.4, 1.0)), 3: ((0.8, -0.3), (-0.4, 0.8), (-0.5, -0.4))}
SEEDS = {1: 7001, 2: 7002, 3: 7003}
WORDS = {"teddy": ("teddy", "bear"), "shoes": ("shoe", "sneaker", "boot", "trainer"), "toy_car": ("car", "truck", "vehicle"), "rubber_duck": ("duck", "chick", "bird"), "cat": ("cat", "kitten"),
         "bottle": ("bottle",), "book": ("book", "notebook"), "cone": ("cone",), "cube": ("cube", "box", "block", "square"), "ball": ("ball", "sphere"), "can": ("can", "cylinder", "tin"), "mug": ("mug", "cup")}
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


def render(out, which):
    import mujoco
    import numpy as np
    from outpost_mujoco import mj_scene, world
    from outpost_mujoco.render import Camera, OffscreenRenderer, look_at
    from worlds import build, cli
    cam, rng, pictures = camera_of(), random.Random(SEEDS[which]), []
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
            for s, (x, y) in enumerate(STANDS[which]):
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


def named_by(label, kind):
    """Is what the model calls `label` the thing asked for: its word is in it, and its colour when it has one."""
    said, (colour, _, thing) = label.lower().replace("-", " ").replace("_", " ").split(), kind.rpartition("_")
    if kind in WORDS:
        colour, thing = "", kind
    return any(w in said or w + "s" in said for w in WORDS[thing]) and (not colour or colour in said)


def points_of(items, kind, way):
    where = lambda i: [i["x"], i["y"]] if "x" in i else [(i["box"]["x0"] + i["box"]["x1"]) / 2, (i["box"]["y0"] + i["box"]["y1"]) / 2]
    return [where(i) for i in items if way == "named" or (named_by(i["label"], kind) if way == "list" else i["label"].lower().removeprefix("the ") == words(kind)[4:])]


def lines(p):
    return [json.loads(x) for x in p.read_text().splitlines() if x] if p.exists() else []


def ask(a):
    from outpost_modelgate import Gateway
    from outpost_modelgate.keyfile import read_key_file
    from outpost_perception.gatewayconf import registry
    doc, out = json.loads((a.set_dir / "truth.json").read_text()), a.set_dir / f"answers-{a.model}-{a.way}.jsonl"
    done = {(x["picture"], x["kind"]) for x in lines(out)}
    todo = [(p, [q]) for p in doc["pictures"] if a.stand is None or p["stand"] == a.stand for q in p["asks"] if (p["picture"], q["kind"]) not in done]
    if a.way != "named":
        todo = [(p, p["asks"]) for p in doc["pictures"] if (a.stand is None or p["stand"] == a.stand) and (p["picture"], p["asks"][0]["kind"]) not in done]
    names = {room: [words(o["kind"]) for o in json.loads((a.set_dir / f"{room}.scene.json").read_text())["objects"]] for room in ROOMS}
    gw, key = Gateway(registry(read_key_file(a.key_file, var=a.base_var), a.model, a.coords)), read_key_file(a.key_file, var="LITELLM_API_KEY")
    spent, t0 = sum(x.get("usd") or 0 for x in lines(out)), time.monotonic()
    most = 0.0
    with out.open("a") as f:
        for n, (p, qs) in enumerate(todo, 1):
            if a.cap_usd and spent + most > a.cap_usd:
                print(f"ask STOPPED: ${spent:.4f} spent, and one more could pass ${a.cap_usd:.2f}")
                return 1
            png = (a.set_dir / "pictures" / f"{p['picture']}.png").read_bytes()
            reply, rec = gw.call({"contract_version": 1, "segment": "vision.point", "model": a.model, "mode": "live", "query": {"labels": [words(qs[0]["kind"])] if a.way == "named" else names[p["room"]] if a.way == "together" else ["*"]},
                                  "frame": {"id": p["picture"], "width": WIDTH, "height": HEIGHT, "encoding": "png", "data": base64.b64encode(png).decode(), "captured_at_ns": 1_798_000_000_000_000_000,
                                            "origin": "sim"}}, key=key, meta={})
            usd = rec.get("cost_usd")
            spent, most = spent + (usd or 0), max(most, usd or 0)
            good = reply["status"] == "answer"
            for i, q in enumerate(qs):
                f.write(json.dumps({"picture": p["picture"], "kind": q["kind"], "points": points_of(reply["items"], q["kind"], a.way) if good else None, "reason": reply.get("reason"),
                                    "usd": usd if i == 0 else 0, "latency_ms": rec.get("latency_ms"), "said": [x["label"] for x in reply["items"]] if good else None}) + "\n")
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
                rows.append({**q, "picture": p["picture"], "room": p["room"], "outcome": R.judge(q, x["points"], mask), "points": x["points"], "said": x.get("said"), "ms": x["latency_ms"]})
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
                print(f"    {r['outcome']:13} {r['picture']:11} {words(r['kind']):16} {'' if r['target'] is None else str(r['away_m']) + ' m, ' + str(r['pixels']) + ' px'} {r['points']} {r['said'] or ''}")
    return 0


MODELS = (("best", "robot-er2", "Best model"), ("free", "robot-gemma4-12b-local", "Free model"))
NAMES = {"shoes": "Shoe", "cube": "Cube", "ball": "Ball", "can": "Can", "mug": "Mug"}


def page(a):
    """What the Workshop's camera page shows of a set asked `together` by both models: a picture of each thing with nothing round it, how often each model found it, and what was missed."""
    import numpy as np
    from worlds.catalogue import NAMED_BY_COLOUR
    doc, things = json.loads((a.set_dir / "truth.json").read_text()), {}
    got = {m: {(x["picture"], x["kind"]): x for x in lines(a.set_dir / f"answers-{alias}-together.jsonl")} for m, alias, _ in MODELS}
    sizes = {o["kind"]: o["size_m"] for r in ROOMS for o in json.loads((a.set_dir / f"{r}.scene.json").read_text())["objects"]}
    absent, nearest = {"asked": 0, "made_up": {m: 0 for m, _, _ in MODELS}}, {}
    a.out.mkdir(parents=True, exist_ok=True)
    whole = lambda f, n: np.array([list(r) for r in R.read_png(f)[3]], np.uint8).reshape(HEIGHT, WIDTH, *([n] if n > 1 else []))
    for p in doc["pictures"]:
        rgb, mask = whole(a.set_dir / "pictures" / f"{p['picture']}.png", 3), whole(a.set_dir / "masks" / f"{p['picture']}.png", 1)
        judged = {q["kind"]: {m: R.judge(q, got[m][(p["picture"], q["kind"])]["points"], mask.tolist()) for m in got} for q in p["asks"]}
        for q in p["asks"]:
            if q["target"] is None:
                absent["asked"] += 1
                for m in got:
                    absent["made_up"][m] += judged[q["kind"]][m] == "made_up"
        for t in p["there"]:
            tid = t["kind"] if t["kind"] in WORDS and t["kind"] != "shoes" else "shoe" if t["kind"] == "shoes" else t["kind"].rpartition("_")[2]
            size = sizes[t["kind"]]
            o = things.setdefault(tid, {"id": tid, "name": NAMES.get(t["kind"], NAMES.get(tid, tid.replace("_", " ").capitalize())), "wide_m": max(size[:2]), "tall_m": size[2], "picture": f"{tid}.png", "asked": 0,
                                        "found": {m: 0 for m in got}, "narrowest_px": None, "looks": [], "missed": [], "best": 0})
            v, u = np.nonzero(mask == t["number"])
            wide = int(u.max() - u.min() + 1)
            if t["kind"] in judged:
                o["asked"] += 1
                o["narrowest_px"] = min(wide, o["narrowest_px"] or wide)
                o["looks"].append({"away_m": t["away_m"], "wide_px": wide, "found": {m: judged[t["kind"]][m] == "right" for m in got}})
                for m in got:
                    if judged[t["kind"]][m] == "right":
                        o["found"][m] += 1
                        continue
                    x0, y0 = int(np.clip((u.min() + u.max()) // 2 - 120, 0, WIDTH - 240)), int(np.clip((v.min() + v.max()) // 2 - 67, 0, HEIGHT - 135))
                    name = f"{tid}-missed-{len(o['missed']) + 1}.png"
                    R.write_png(a.out / name, rgb[y0:y0 + 135, x0:x0 + 240].copy())
                    o["missed"].append({"model": m, "picture": name, "away_m": t["away_m"], "wide_px": wide})
            if v.min() > EDGE_PX and v.max() < HEIGHT - EDGE_PX:
                cut = np.s_[v.min():v.max() + 1, u.min():u.max() + 1]
                own = [(o, "best", o["picture"])]
                if tid in NAMED_BY_COLOUR:
                    colour = t["kind"].partition("_")[0]
                    o.setdefault("colours", {})[colour] = f"{tid}-{colour}.png"
                    own.append((nearest, (tid, colour), f"{tid}-{colour}.png"))
                for kept, key, name in own:
                    if len(u) > kept.get(key, 0):
                        kept[key] = len(u)
                        R.write_png(a.out / name, np.dstack([rgb[cut], np.where(mask[cut] == t["number"], 255, 0).astype(np.uint8)]))
    for o in things.values():
        del o["best"]
        o["looks"].sort(key=lambda k: k["away_m"])
    (a.out / "result.json").write_text(json.dumps({"recognition_version": 1, "date": a.date, "where": "simulator", "sensor": "oak", "hfov_deg": camera_of()["hfov_deg"], "width_px": WIDTH,
                                                   "models": [{"id": m, "alias": alias, "name": name} for m, alias, name in MODELS], "not_there": absent,
                                                   "things": sorted(things.values(), key=lambda o: o["name"])}, indent=1) + "\n")
    print(f"page PASS: {len(things)} things, {sum(o['asked'] for o in things.values())} asked, {sum(len(o['missed']) for o in things.values())} missed")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("render")
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--round", type=int, choices=STANDS, default=1)
    s = sub.add_parser("ask")
    s.add_argument("--model", required=True)
    s.add_argument("--coords", required=True, choices=("xy1000", "yx1000"))
    s.add_argument("--key-file", type=Path, required=True)
    s.add_argument("--base-var", default="LITELLM_API_BASE", help="the variable of the key file that holds the proxy's address")
    s.add_argument("--cap-usd", type=float, required=True)
    s.add_argument("--way", choices=("named", "together", "list"), default="named")
    s.add_argument("--stand", type=int, help="only the pictures of this stand")
    g = sub.add_parser("page")
    g.add_argument("--date", required=True)
    g.add_argument("--out", type=Path, required=True)
    for q in (s, g, sub.add_parser("report")):
        q.add_argument("--set-dir", type=Path, required=True)
    a = ap.parse_args()
    return render(a.out, a.round) if a.cmd == "render" else ask(a) if a.cmd == "ask" else page(a) if a.cmd == "page" else report(a)


if __name__ == "__main__":
    sys.exit(main())
