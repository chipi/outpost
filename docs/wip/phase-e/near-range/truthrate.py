import json, math, bisect, sys, glob, collections
from pathlib import Path
sys.path[:0] = ["/work/robotics-lab/main/libs/runner/src", "/work/robotics-lab/main/libs/worldmodel/src"]
from outpost_runner.sim_camera import SimCamera
sim = Path("/work/robotics-lab/main/robots/duck/sim")
cam = SimCamera(sim / "apartment_layout.json", sim / "apartment_objects.json", config={"hfov_deg": 60, "range_m": 3.0, "p_detect": 0.8})
B = collections.defaultdict(lambda: [0, 0, 0])   # bin -> [visible (in view, no wall), seen, occluded-but-in-field]
looks = 0
for d in sorted(glob.glob("/home/marko/.cache/w7-keep/fullb-3.dir/state/host/duck-pollen/nav/mc*/")):
    try:
        truth = [json.loads(l) for l in open(d + "truth.jsonl")]
    except FileNotFoundError:
        continue
    tw = [r["wall_ns"] for r in truth]
    for l in open(d + "ticks.jsonl"):
        r = json.loads(l)
        if r.get("event") != "sighting": continue
        i = min(max(bisect.bisect_left(tw, r["wall_ns"]), 0), len(tw) - 1)
        tp = tuple(truth[i]["pose"]); looks += 1
        half = math.radians(60) / 2
        for oid, kind, parts in cam.objects:
            vis = cam.visible(tp, parts)
            # in the field and range but behind a wall?
            rs = [math.dist(tp[:2], (q.x, q.y)) for q in parts]
            bs = [abs(math.atan2(math.sin(math.atan2(q.y - tp[1], q.x - tp[0]) - tp[2]), math.cos(math.atan2(q.y - tp[1], q.x - tp[0]) - tp[2]))) for q in parts]
            infield = [rr for rr, bb in zip(rs, bs) if rr <= 3.0 and bb <= half]
            if vis is None:
                if infield:
                    B[round(math.floor(min(infield) * 10) / 10, 1)][2] += 1
                continue
            k = round(math.floor(vis * 10) / 10, 1)
            seen = any(s["kind"] == kind and abs(s["range_m"] - vis) < 0.05 for s in r["seen"])
            B[k][0] += 1; B[k][1] += seen
print(f"fullb-3: {looks} looks; per truth-range bin: visible (in field, no wall) / seen / and objects in the field but behind a wall")
print("bin        visible  seen   rate   model   occluded")
for k in sorted(B):
    n, s, occ = B[k]
    model = 0.8 * (1 - 0.5 * (k + 0.05) / 3.0)
    print(f"{k:.1f}-{k+0.1:.1f}  {n:6d} {s:6d}  {100*s/n if n else 0:5.1f}%  {100*model:5.1f}%  {occ:6d}")
