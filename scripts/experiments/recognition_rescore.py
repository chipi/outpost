#!/usr/bin/env python3
"""AFTER THE FACT, no calls: recognition_check.py's list and crop answers again, with the colour read from the picture where the model gave none.

    libs/mujoco/.venv/bin/python scripts/experiments/recognition_rescore.py SET_DIR FIRST_DIR CHECK_DIR"""

import colorsys
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
import recognition_check as K  # noqa: E402

HUES = {"red": 0, "orange": 30, "yellow": 54, "green": 126, "blue": 232, "purple": 282}


def colour(rgb, b):
    """The hue most of the box's strongly coloured pixels are nearest to, or None."""
    part = rgb[max(0, int(b["y0"])):int(b["y1"]) + 1, max(0, int(b["x0"])):int(b["x1"]) + 1].reshape(-1, 3)[::7] / 255.0
    n = {}
    for r, g, bl in part:
        h, s, v = colorsys.rgb_to_hsv(r, g, bl)
        if s > 0.45 and v > 0.12:
            c = min(HUES, key=lambda k: min(abs(h * 360 - HUES[k]), 360 - abs(h * 360 - HUES[k])))
            n[c] = n.get(c, 0) + 1
    return max(n, key=n.get) if n and sum(n.values()) > 0.2 * len(part) else None


def main(set_dir, first_dir, check_dir):
    doc, first = K.R.load(set_dir), K.first_answers(SimpleNamespace(first=first_dir))
    got = {(x["way"], x["picture"]): x["items"] for x in K.Q.lines(Path(check_dir) / "answers.jsonl")}
    res = {"list": {}, "crop": {}}
    for p in doc["pictures"]:
        rgb = K.C.read(Path(set_dir) / "pictures" / f"{p['picture']}.png")
        rows = K.R.read_png(Path(set_dir) / "masks" / f"{p['picture']}.png")[3]
        pts = first["robot-vlm", p["picture"]]
        for way in res:
            items = got.get((way, p["picture"]))
            if items:
                img = rgb if way == "list" else np.ascontiguousarray(K.square(rgb, pts[0]))
                items = [i if K.words(i["label"])[0] else {**i, "label": f"{colour(img, i['box'])} {i['label']}"} for i in items]
            res[way][p["picture"]] = (p["family"], p["look"], K.R.judge(p, K.decide(way, p, first, items), rows), p["asked"], [i["label"] for i in items or []])
    for way, r in res.items():
        there = [v for v in r.values() if v[0] != "not_there"]
        no = [v for v in r.values() if v[0] == "not_there"]
        print(f"{way}, colour from the picture: {sum(v[2] == 'right' for v in r.values())} of {len(r)}; found {sum(v[2] == 'right' for v in there)} of {len(there)}, wrong object {sum(v[2] == 'wrong_object' for v in there)}; "
              f"right to say no {sum(v[2] == 'right' for v in no)} of {len(no)}")
        print("   by family", {f: f"{sum(v[2] == 'right' for v in there if v[0] == f)} of {sum(v[0] == f for v in there)}" for f in dict.fromkeys(v[0] for v in there)})
        for v in [v for v in r.values() if v[2] != "right"][:8]:
            print("   ", v)


if __name__ == "__main__":
    main(*sys.argv[1:4])
