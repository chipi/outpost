#!/usr/bin/env python3
"""RFC-0053 c9: what the model was shown. For a scratch folder DIR of slow_loop_c9.sh run with --keep-frames, each kept frame is checked, at no cost:

    apps/perception/.venv/bin/python scripts/slow_loop_c9_frames.py DIR

  (a) its size and encoding against the profile's camera block (`depth_camera`: width_px, height_px; the frame is PNG);
  (b) its colour order: the pixels of the red cube must read red (R over G and B), not blue (BGR);
  (c) the scene's objects that the truth puts in the camera's field at the capture instant (the truth track's nearest sample, the profile's camera mount, hfov, and the vertical
      field from the sensor's aspect), with the pixel each projects to and whether the colour there is the object's (`seen`), and the counts of pure-yellow pixels (the gate's
      drawn rays, if any, are yellow lines in the image).

The frame is found from the perception recording: an answer's `request_sha256` is a call's, whose `image_sha256` names the file. Diagnostic only: it reads the truth track and the scene, which
a navigator never does, and it changes nothing. Standard library, runfile and the repository's files."""

import hashlib
import json
import math
import struct
import sys
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ROBOT, SCENE = "ev3-base-oak", "apartment-objects"


def decode_png(data: bytes):
    """(width, height, rgb rows as bytes) of an 8-bit RGB PNG with filter 0 on every scanline (what the image face writes); ValueError otherwise."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos, idat, ihdr = 8, b"", None
    while pos < len(data):
        n, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        if kind == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat += body
        pos += 12 + n
    w, h, depth, ctype = ihdr[:4]
    if (depth, ctype) != (8, 2):
        raise ValueError(f"PNG depth {depth} colour type {ctype}: not 8-bit RGB")
    raw = zlib.decompress(idat)
    stride = w * 3
    rows = []
    for y in range(h):
        row = raw[y * (stride + 1):(y + 1) * (stride + 1)]
        if row[0] != 0:
            raise ValueError(f"scanline {y} has filter {row[0]}")
        rows.append(row[1:])
    return w, h, rows


def pixel(rows, x, y):
    return tuple(rows[y][3 * x:3 * x + 3])


def patch(rows, w, h, u, v, r=6):
    px = [pixel(rows, x, y) for y in range(max(0, int(v) - r), min(h, int(v) + r + 1)) for x in range(max(0, int(u) - r), min(w, int(u) + r + 1))]
    return tuple(round(sum(p[i] for p in px) / len(px), 1) for i in range(3)) if px else None


def dominant(rgb, name):
    """Whether the mean colour of a patch is dominated by the object's colour: its strongest channel(s) over the others."""
    r, g, b = rgb
    return {"red": r > 1.5 * max(g, b, 1), "green": g > 1.4 * max(r, b, 1), "blue": b > 1.4 * max(r, g, 1), "yellow": min(r, g) > 1.5 * max(b, 1) and abs(r - g) < 0.4 * max(r, g, 1)}.get(name, False)


def main() -> int:
    d = Path(sys.argv[1])
    sys.path.insert(0, str(REPO / "libs" / "runfile" / "src"))
    from runfile import mcapio, modelcallmsg, perceptionmsg
    entry = next((d / "state" / "host").glob("*"))
    frames = entry / "perception" / "frames"
    recording = sorted((entry / "perception" / "recordings").glob("*.mcap"))[-1]
    truth_file = sorted((entry / "nav").glob("*/truth.jsonl"), key=lambda p: p.stat().st_mtime)[-1]
    profile = json.loads((REPO / "robots" / ROBOT / "profile.json").read_text())
    cam = profile["sensors"]["depth_camera"]
    W, H, hfov = cam["width_px"], cam["height_px"], math.radians(cam["hfov_deg"])
    fx = (W / 2) / math.tan(hfov / 2)
    mount, pitch = cam["mount"], math.radians(cam["mount"].get("pitch_deg", 0.0))
    objects = json.loads((REPO / "scenes" / SCENE / "scene.json").read_text())["objects"]
    truth = [json.loads(line) for line in truth_file.read_text().splitlines() if line.strip()]
    calls, answers = {}, []
    for topic, _, _, _, data in mcapio.PartFollower(recording).poll():
        if topic.endswith("/calls"):
            c = modelcallmsg.decode_record(data)
            calls[c["request_sha256"]] = c
        elif topic.endswith("/answers"):
            answers.append(perceptionmsg.decode_record(data))
    print(f"frames {frames}; recording {recording.name}; truth {truth_file} ({len(truth)} samples); camera {W}x{H} hfov {cam['hfov_deg']} pitch {math.degrees(pitch):g} mount {mount['x_m']},{mount['y_m']},{mount['z_m']}")
    for o in objects:
        near = min(math.hypot(t["pose"][0] - o["pose"]["x"], t["pose"][1] - o["pose"]["y"]) for t in truth)
        print(f"track: closest approach of the robot's centre to {o['id']}: {near:.2f} m (the cube's half-diagonal is 0.07 m; the robot's footprint is the profile's)")
    bad = 0
    for a in answers:
        sha = a.get("request_sha256")
        call = calls.get(sha)
        if not call or not call.get("image_sha256"):
            continue
        name = call["image_sha256"]
        path = next(iter(frames.glob(name + ".*")), None)
        if path is None:
            print(f"seq {a['seq']}: NO FILE for image_sha256 {name}")
            bad += 1
            continue
        data = path.read_bytes()
        sample = min(truth, key=lambda s: abs(s["wall_ns"] - a["captured_at_ns"]))
        x, y, yaw = sample["pose"][:3]
        w, h, rows = decode_png(data)
        problems = []
        if hashlib.sha256(data).hexdigest() != name:
            problems.append("file hash differs from its name")
        if (w, h) != (W, H):
            problems.append(f"size {w}x{h}, the profile says {W}x{H}")
        flat = len({row for row in rows}) <= 1 or all(max(row) < 8 for row in rows)
        if flat:
            problems.append("black or one flat colour")
        yellow = sum(1 for row in rows for i in range(0, len(row), 3) if row[i] > 200 and row[i + 1] > 200 and row[i + 2] < 60)
        print(f"seq {a['seq']} {path.name} {w}x{h} PNG, truth pose ({x:.2f}, {y:.2f}, yaw {math.degrees(yaw):.0f} deg) at {(sample['wall_ns'] - a['captured_at_ns']) / 1e6:+.0f} ms from capture, pure-yellow pixels {yellow}")
        cx_, cy_ = x + mount["x_m"] * math.cos(yaw) - mount["y_m"] * math.sin(yaw), y + mount["x_m"] * math.sin(yaw) + mount["y_m"] * math.cos(yaw)
        for o in objects:
            px, py, pz = o["pose"]["x"], o["pose"]["y"], o["size_m"][2] / 2
            dx, dy, dz = px - cx_, py - cy_, pz - mount["z_m"]
            fwd, left = dx * math.cos(yaw) + dy * math.sin(yaw), -dx * math.sin(yaw) + dy * math.cos(yaw)
            zc, yc, xc = fwd * math.cos(pitch) - dz * math.sin(pitch), -fwd * math.sin(pitch) - dz * math.cos(pitch), -left
            if zc <= 0:
                print(f"    {o['id']} ({px:.2f}, {py:.2f}): behind the camera")
                continue
            u, v = W / 2 + fx * xc / zc, H / 2 + fx * yc / zc
            inside = 0 <= u < W and 0 <= v < H
            if not inside:
                print(f"    {o['id']} ({px:.2f}, {py:.2f}): range {math.hypot(fwd, left):.2f} m, projects to ({u:.0f}, {v:.0f}): outside the image")
                continue
            colour = patch(rows, w, h, u, v)
            seen = dominant(colour, o["label"].split()[0])
            print(f"    {o['id']} ({px:.2f}, {py:.2f}): range {math.hypot(fwd, left):.2f} m, in the field, pixel ({u:.0f}, {v:.0f}), patch rgb {colour}, own colour dominant: {seen}")
            if o["id"] == "red-cube" and colour is not None and colour[2] > colour[0]:
                problems.append("the red cube reads blue: BGR?")
        if problems:
            bad += 1
            print(f"    PROBLEM {name} {path}: {'; '.join(problems)}")
    print("FRAMES CHECK", "PASS" if not bad else f"{bad} frame(s) with a problem")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
