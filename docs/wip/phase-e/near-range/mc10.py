import json, math, bisect, sys
from pathlib import Path
sys.path[:0] = ["/work/robotics-lab/main/libs/runner/src", "/work/robotics-lab/main/libs/worldmodel/src"]
from outpost_runner.sim_camera import SimCamera, _segment_hits_box
sim = Path("/work/robotics-lab/main/robots/duck/sim")
cam = SimCamera(sim / "apartment_layout.json", sim / "apartment_objects.json", config={"hfov_deg": 60, "range_m": 3.0, "p_detect": 0.8})
parts = dict(cam.truth_objects("red_cylinder"))["lm_kitchen"]
d = Path("/home/marko/.cache/w7-keep/fullb-3.dir/state/host/duck-pollen/nav/mc10-20261215-022143")
truth = [json.loads(l) for l in open(d / "truth.jsonl")]
tw = [r["wall_ns"] for r in truth]
rows = [json.loads(l) for l in open(d / "ticks.jsonl")]
def truth_at(wall):
    i = bisect.bisect_left(tw, wall); i = min(max(i, 0), len(tw) - 1)
    return truth[i]["pose"], (tw[i] - wall) / 1e6
rc1 = None
for r in rows:
    ev = r.get("event")
    if ev == "semantic":
        for o in r["objects"]:
            if o["id"] == "red_cylinder_1":
                rc1 = o
                print(f"SEM t={r['t']:.1f} rc1 x={o['x']} y={o['y']} misses={o.get('misses')} gone={o.get('gone')} conf={o.get('confidence')} changes={r.get('changes')}")
    if ev == "sighting":
        p = r["pose"]; tp, dt = truth_at(r["wall_ns"])
        ox, oy = (rc1["x"], rc1["y"]) if rc1 else (-1.45, 2.55)
        rb = math.dist(p[:2], (ox, oy)); bb = math.degrees(math.atan2(math.atan2(oy - p[1], ox - p[0]) and math.sin(math.atan2(oy - p[1], ox - p[0]) - p[2]), math.cos(math.atan2(oy - p[1], ox - p[0]) - p[2])))
        rt = math.dist(tp[:2], (-1.45, 2.55)); bt = math.atan2(2.55 - tp[1], -1.45 - tp[0]) - tp[2]; bt = math.degrees(math.atan2(math.sin(bt), math.cos(bt)))
        vis = cam.visible(tuple(tp), parts)
        wall = [w["name"] for w in cam.walls if _segment_hits_box(tp[:2], (-1.45, 2.55), w)]
        kinds = [(s["kind"], round(s.get("range_m", -1), 2)) for s in r["seen"]]
        print(f"LOOK t={r['t']:6.1f} belief=({p[0]:.2f},{p[1]:.2f},{p[2]:.2f}) truth=({tp[0]:.2f},{tp[1]:.2f},{tp[2]:.2f}) dt={dt:+.0f}ms | rc1 belief r={rb:.2f} b={bb:+.0f} | truth r={rt:.2f} b={bt:+.0f} visible={vis} walls={wall} | seen={kinds}")
