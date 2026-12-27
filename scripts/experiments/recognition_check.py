#!/usr/bin/env python3
"""Combine two models on a recognition set: one finds, a second question checks (RFC-0060 S3). PAID in `ask`.

    libs/mujoco/.venv/bin/python scripts/experiments/recognition_check.py check|ask|report --set-dir DIR --first DIR2 --out DIR3 [--env-file FILE --cap-usd 1.20]

DIR2 holds recognition_ask.py's answers on the clean pictures: the first question is not asked again. The ways, written before the first call:
  crop      robot-vlm's point; robot-vlm names what is in a square cut round it (no hint of what was asked); colour and shape must match
  list      robot-vlm's point; robot-vlm lists everything in the whole picture; code looks for the colour and shape, and works out left and right
  crop_er2  robot-vlm's point; robot-er2 is asked for the thing in the same square
  twice     robot-er2 alone; when it saw nothing, once more on the brightened and noise-free picture
A check that gives no answer leaves the first answer as it was. crop and crop_er2 cannot check left, right or size: a square holds one object."""

import argparse
import base64
import json
import random
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
import recognition_ask as Q  # noqa: E402

B, C, R = Q.B, Q.C, Q.R
HALF, UP = 64, 4
SHAPES = {"cube": ("cube", "box", "block", "square", "cuboid"), "ball": ("ball", "sphere", "orb"), "can": ("can", "cylinder", "tin")}
COLOURS = ("red", "green", "blue", "yellow", "orange", "purple")
SAME = {"violet": "purple", "magenta": "purple"}


def words(text):
    w = [SAME.get(x, x) for x in text.lower().replace("-", " ").replace("_", " ").split()]
    return next((c for c in COLOURS if c in w), None), next((s for s, names in SHAPES.items() if any(x in names for x in w)), None)


def split(asked):
    """(the thing, "left" or "right" or None, the thing it is beside)"""
    for side in ("left", "right"):
        if (cut := f" to the {side} of the ") in asked:
            head, ref = asked.split(cut)
            return head, side, ref
    return asked, None, None


def middle(i):
    b = i["box"]
    return (b["x0"] + b["x1"]) / 2, (b["y0"] + b["y1"]) / 2


def is_it(label, thing):
    return words(label) == words(thing)


def by_list(asked, point, items):
    """The point to give, or None: the listed thing that is what was asked for, on the right side, nearest to the first answer."""
    head, side, ref = split(asked)
    hits = [i for i in items if is_it(i["label"], head)]
    if side:
        refs = [middle(i)[0] for i in items if is_it(i["label"], ref)]
        hits = [i for i in hits if any(middle(i)[0] < x if side == "left" else middle(i)[0] > x for x in refs)]
    if not hits:
        return None
    best = min(hits, key=lambda i: (middle(i)[0] - point[0]) ** 2 + (middle(i)[1] - point[1]) ** 2)
    b = best["box"]
    return point if b["x0"] <= point[0] <= b["x1"] and b["y0"] <= point[1] <= b["y1"] else middle(best)


def by_crop(asked, items):
    if not items:
        return False
    c = HALF * UP
    best = min(items, key=lambda i: (middle(i)[0] - c) ** 2 + (middle(i)[1] - c) ** 2)
    return is_it(best["label"], split(asked)[0])


def square(rgb, point):
    h, w = rgb.shape[:2]
    x, y = (min(max(int(v), HALF), n - HALF) for v, n in zip(point, (w, h)))
    return np.repeat(np.repeat(rgb[y - HALF:y + HALF, x - HALF:x + HALF], UP, 0), UP, 1)


def first_answers(a):
    return {(x["model"], x["picture"]): x["points"] or [] for x in Q.lines(Path(a.first) / "answers.jsonl") if x["cell"] == "none/none"}


def plan(doc, first):
    todo = []
    for p in doc["pictures"]:
        if first["robot-vlm", p["picture"]]:
            todo += [("crop", p), ("list", p), ("crop_er2", p)]
        if not first["robot-er2", p["picture"]]:
            todo.append(("twice", p))
    random.Random(61).shuffle(todo)
    return todo


def request(a, doc, first, way, p):
    rgb = C.read(Path(a.set_dir) / "pictures" / f"{p['picture']}.png")
    if way.startswith("crop"):
        rgb = square(rgb, first["robot-vlm", p["picture"]][0])
    if way == "twice":
        rgb = C.prepare(rgb, "both")
    f = Path(a.out) / f"{way}-{p['picture']}-{threading.get_ident()}.png"
    R.write_png(f, np.ascontiguousarray(rgb))
    data = base64.b64encode(f.read_bytes()).decode()
    f.unlink()
    names = way in ("crop", "list")
    thing = split(p["asked"])[0] if way == "crop_er2" else p["asked"]
    return {"contract_version": 1, "segment": "vision.detect" if names else "vision.point", "model": "robot-vlm" if names else "robot-er2", "mode": "live",
            "query": {"labels": ["*"] if names else [f"the {thing}"]},
            "frame": {"id": f"recognition-{p['picture']}", "width": rgb.shape[1], "height": rgb.shape[0], "encoding": "png", "data": data, "captured_at_ns": 1_798_000_000_000_000_000, "origin": "sim"}}


def decide(way, p, first, items):
    """The points the way ends with. `items` is None when the check gave no answer."""
    if way == "twice":
        return first["robot-er2", p["picture"]] or [[i["x"], i["y"]] for i in items or []]
    pts = first["robot-vlm", p["picture"]]
    if not pts or items is None:
        return pts
    if way == "list":
        q = by_list(p["asked"], pts[0], items)
        return [list(q)] if q else []
    return pts if (by_crop(p["asked"], items) if way == "crop" else items) else []


def cmd_check(a):
    """The rules on perfect lists read from the masks, then every request made and none sent."""
    from outpost_modelgate import SealedCache
    doc, first = R.load(a.set_dir), first_answers(a)
    bad = []
    for p in doc["pictures"]:
        w, h, _, rows = R.read_png(Path(a.set_dir) / "masks" / f"{p['picture']}.png")
        m, items = np.frombuffer(b"".join(rows), np.uint8).reshape(h, w), []
        for v in np.unique(m):
            y, x = np.nonzero(m == v)
            if v:
                items.append({"label": p["objects"][v - 1]["label"], "box": {"x0": int(x.min()), "x1": int(x.max()), "y0": int(y.min()), "y1": int(y.max())}})
        pts = first["robot-vlm", p["picture"]]
        got = decide("list", p, first, items) if pts else pts
        if R.judge(p, got, rows) != "right":
            bad.append((p["picture"], p["family"], p["look"], p["asked"], R.judge(p, got, rows), len(items), len(p["objects"])))
    print(f"list rule on perfect lists: {len(doc['pictures']) - len(bad)} of {len(doc['pictures'])} right; not right: {bad[:6]}")
    gw, why, n = Q.Gateway(B.registry(B.BASE_PLACEHOLDER), SealedCache([])), {}, {}
    for way, p in plan(doc, first):
        reply, _ = gw.call({**request(a, doc, first, way, p), "mode": "replay"})
        why[reply.get("reason")] = why.get(reply.get("reason"), 0) + 1
        n[way] = n.get(way, 0) + 1
    cost = (n["crop"] + n["list"]) * 0.0002 + (n["crop_er2"] + n["twice"]) * 0.00255
    print(f"requests {n}, none sent; an empty cache answered {why}; about ${cost:.2f}")


def cmd_ask(a):
    doc, first, out = R.load(a.set_dir), first_answers(a), Path(a.out)
    if doc["set"] == "decide":
        raise SystemExit("the deciding set is not asked here: it is spent once it is read")
    done = {(x["way"], x["picture"]) for x in Q.lines(out / "answers.jsonl")}
    todo = [t for t in plan(doc, first) if (t[0], t[1]["picture"]) not in done]
    spent = sum(x.get("cost_usd") or 0 for x in Q.lines(out / "calls.jsonl"))
    key, base = Q.read_key_file(a.env_file, var="LITELLM_API_KEY"), Q.read_key_file(a.env_file, var="LITELLM_API_BASE")
    gw, lock, spend, stop, made = Q.Gateway(B.registry(base)), threading.Lock(), B.Spend(), [], [0]
    with (out / "answers.jsonl").open("a") as answers, (out / "calls.jsonl").open("a") as calls:
        def one(t):
            if stop:
                return
            way, p = t
            meta = {}
            reply, rec = gw.call(request(a, doc, first, way, p), key=key, meta=meta)
            with lock:
                calls.write(json.dumps(rec) + "\n")
                calls.flush()
                spend.add(rec, meta)
                made[0] += 1
                if reply.get("reason") == "over_budget":
                    return stop.append("the key says over budget")
                answers.write(json.dumps({"way": way, "picture": p["picture"], "items": reply["items"] if reply["status"] == "answer" else None, "reason": reply.get("reason"), "latency_ms": rec.get("latency_ms")}) + "\n")
                answers.flush()
                top, used = meta.get("key_max_budget_usd"), meta.get("key_spend_usd")
                if top is not None and used is not None and top - used < a.keep_usd:
                    stop.append(f"the key has ${top - used:.2f} left, under the ${a.keep_usd:.2f} kept for others")
                if spent + spend.usd >= a.cap_usd - 0.02:
                    stop.append(f"${spent + spend.usd:.3f} spent, at the ${a.cap_usd:.2f} cap")
                if made[0] == Q.GUARD_CALLS and spend.missing > Q.GUARD_CALLS // 4 and spend.key_delta is None:
                    stop.append("the cost cannot be read")
        with ThreadPoolExecutor(4) as ex:
            list(ex.map(one, todo))
    print(f"ask {'STOPPED: ' + stop[0] if stop else 'PASS'}: {made[0]} of {len(todo)} calls, ${spent + spend.usd:.4f} in all")
    return 1 if stop else 0


def cmd_report(a):
    doc, first = R.load(a.set_dir), first_answers(a)
    got = {(x["way"], x["picture"]): x for x in Q.lines(Path(a.out) / "answers.jsonl")}
    if lack := [t for t in plan(doc, first) if (t[0], t[1]["picture"]) not in got]:
        raise SystemExit(f"not finished: {len(lack)} checks have no answer line")
    rows = {p["picture"]: R.read_png(Path(a.set_dir) / "masks" / f"{p['picture']}.png")[3] for p in doc["pictures"]}
    ways = {"robot-vlm alone": lambda p: first["robot-vlm", p["picture"]], "robot-er2 alone": lambda p: first["robot-er2", p["picture"]]}
    ways |= {w: (lambda p, w=w: decide(w, p, first, got.get((w, p["picture"]), {}).get("items"))) for w in ("crop", "list", "crop_er2", "twice")}
    res = {w: {p["picture"]: R.judge(p, f(p), rows[p["picture"]]) for p in doc["pictures"]} for w, f in ways.items()}
    there = [p["picture"] for p in doc["pictures"] if p["target"] is not None]
    print("| way | right of 250 | found, of 190 there | wrong object | right to say no, of 60 |\n| --- | ---: | ---: | ---: | ---: |")
    for w, r in res.items():
        print(f"| {w} | {sum(v == 'right' for v in r.values())} | {sum(r[i] == 'right' for i in there)} | {sum(v == 'wrong_object' for v in r.values())} | {sum(v == 'right' for i, v in r.items() if i not in set(there))} |")
    fam = {p["picture"]: p["family"] if p["target"] is not None else f"not there, like {p['look']}" for p in doc["pictures"]}
    print("\n| family | " + " | ".join(res) + " | of |\n| --- |" + " ---: |" * (len(res) + 1))
    for f in dict.fromkeys(fam.values()):
        ids = [i for i in fam if fam[i] == f]
        print(f"| {f} | " + " | ".join(str(sum(r[i] == "right" for i in ids)) for r in res.values()) + f" | {len(ids)} |")
    print()
    for x, y in (("list", "robot-vlm alone"), ("crop", "robot-vlm alone"), ("crop_er2", "robot-vlm alone"), ("twice", "robot-er2 alone"), ("list", "twice"), ("list", "crop_er2")):
        a10 = sum(res[x][i] == "right" and res[y][i] != "right" for i in fam)
        a01 = sum(res[y][i] == "right" and res[x][i] != "right" for i in fam)
        print(f"- {x} against {y}: only the first right {a10}, only the second right {a01}, p = {Q.sign_p(a10, a01):.3g}")
    print("- checks without an answer:", {w: sum(v["items"] is None for k, v in got.items() if k[0] == w) for w in ("crop", "list", "crop_er2", "twice")})


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, f in (("check", cmd_check), ("ask", cmd_ask), ("report", cmd_report)):
        s = sub.add_parser(name)
        s.set_defaults(run=f)
        for o in ("--set-dir", "--first", "--out"):
            s.add_argument(o, required=True)
        if name == "ask":
            s.add_argument("--env-file", required=True)
            s.add_argument("--cap-usd", type=float, required=True)
            s.add_argument("--keep-usd", type=float, default=0.50)
    a = ap.parse_args(argv)
    Path(a.out).mkdir(parents=True, exist_ok=True)
    return a.run(a) or 0


if __name__ == "__main__":
    sys.exit(main())
