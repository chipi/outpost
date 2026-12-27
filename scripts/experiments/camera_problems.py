#!/usr/bin/env python3
"""What a real camera does to a clean rendered picture, and what software can do about it before a model sees it (RFC-0060 section 3).

    libs/mujoco/.venv/bin/python scripts/experiments/camera_problems.py --set-dir DIR --out DIR2 --problem noise --level 2 [--prepare both]

Problems, each at levels 1 (mild), 2 and 3 (severe). The light is worked out in linear units, with the noise of the light itself and of reading the sensor:
  dark    too little light and nothing done about it
  noise   as little light, and the camera's own gain brings it back up, noise and all
  blur    the camera turned during the exposure (a sideways smear)
  bright  too much light: the bright parts are clipped
  black   so little light that an object differs from what is around it by far less than the noise, even averaged over all its pixels: nobody can see, and "I cannot see it" is the right answer
Preparations: brighten (the software's own exposure), denoise (a 5 by 5 median), both (denoise, then brighten).
The levels are chosen here and are measured on no camera. The same picture, problem and level give the same pixels: the noise's seed is their name."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import recognition as R  # noqa: E402

GAMMA = 2.2
WELL_E, READ_E = 10_000.0, 5.0          # electrons at full scale, and the noise of reading one pixel
LEVELS = {"dark": (0.25, 0.05, 0.01), "noise": (0.04, 0.01, 0.003), "blur": (7, 15, 31), "bright": (2.0, 4.0, 8.0), "black": (1e-6,)}
PREPARATIONS = ("none", "brighten", "denoise", "both")


def _linear(rgb):
    return (rgb / 255.0) ** GAMMA


def _picture(linear):
    return np.round(255 * np.clip(linear, 0, 1) ** (1 / GAMMA)).astype(np.uint8)


def view(rgb, problem, level, name):
    """`rgb` as a camera with this problem gives it."""
    if problem == "none":
        return rgb
    v, light = LEVELS[problem][level - 1], _linear(rgb)
    if problem == "blur":
        pad = np.pad(light, ((0, 0), (v // 2, v // 2), (0, 0)), mode="edge")
        light = np.lib.stride_tricks.sliding_window_view(pad, v, axis=1).mean(axis=-1)
        exposure = 1.0
    else:
        exposure = v
    rng = np.random.default_rng(int.from_bytes(hashlib.sha256(f"{name}/{problem}/{level}".encode()).digest()[:8], "big"))
    read = rng.poisson(light * exposure * WELL_E) + rng.normal(0, READ_E, light.shape)
    return _picture(np.clip(read, 0, WELL_E) / WELL_E / (exposure if problem == "noise" else 1.0))


def prepare(rgb, how):
    if how in ("denoise", "both"):
        pad = np.pad(rgb, ((2, 2), (2, 2), (0, 0)), mode="edge")
        w = np.lib.stride_tricks.sliding_window_view(pad, (5, 5), axis=(0, 1))
        rgb = np.median(w.reshape(*w.shape[:3], 25), axis=-1).astype(np.uint8)
    if how in ("brighten", "both"):
        light = _linear(rgb)
        rgb = _picture(light * 0.8 / max(float(np.percentile(light, 99)), 1e-6))
    return rgb


def read(path):
    w, h, _, rows = R.read_png(path)
    return np.frombuffer(b"".join(rows), dtype=np.uint8).reshape(h, w, 3)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--problem", choices=["none", *LEVELS], default="none")
    ap.add_argument("--level", type=int, default=1)
    ap.add_argument("--prepare", choices=PREPARATIONS, default="none")
    a = ap.parse_args(argv)
    if a.problem != "none" and not 1 <= a.level <= len(LEVELS[a.problem]):
        ap.error(f"{a.problem} has levels 1 to {len(LEVELS[a.problem])}")
    out, doc = Path(a.out), R.load(a.set_dir)
    if out.exists():
        raise SystemExit(f"{out} exists")
    out.mkdir(parents=True)
    for p in doc["pictures"]:
        n = p["picture"]
        R.write_png(out / f"{n}.png", prepare(view(read(Path(a.set_dir) / "pictures" / f"{n}.png"), a.problem, a.level, f"{doc['set']}/{n}"), a.prepare))
    (out / "view.json").write_text(json.dumps({"set": doc["set"], "problem": a.problem, "level": a.level, "prepare": a.prepare}) + "\n")
    print(f"view PASS: {len(doc['pictures'])} pictures in {out}")


if __name__ == "__main__":
    main()
