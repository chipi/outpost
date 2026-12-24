"""Planner alone on each run's own scene (the runner's conversion, scenemap.to_grid, at several cells), with the robot's rings: does A* find a way from the start to the goal?"""
import json, glob, sys
from pathlib import Path
from runfile import scenefile, scenemap
from navcore.grid import CostGrid, plan, LETHAL_COST
RINGS = {"nxt-shooterbot": (0.14, 0.30, 0.12), "ev3-base": (0.15, 0.31, 0.115)}
CELLS = (0.05, 0.04, 0.03, 0.025, 0.02, 0.0125)
P = "/home/marko/.cache/rls/phase-e"
rows = {}
for f in sorted(glob.glob(f"{P}/base/out/*/*/*/*/scene.json")):
    parts = f.split("/"); robot, ch = parts[-5], parts[-4]
    r = json.load(open(Path(f).parent / "result.json"))
    scene = scenefile.from_dict({"rooms": [], **json.load(open(f))}, Path(f))
    lethal, inflate, height = RINGS[robot]
    out = []
    for cell in CELLS:
        g = scenemap.to_grid(scene, cell, height)
        cg = CostGrid.from_map_grid(g, lethal_m=lethal, inflate_m=inflate)
        cg = cg.covering([(0.0, 0.0), tuple(r["goal"])])
        way = plan(cg, (0.0, 0.0), tuple(r["goal"]))
        out.append("P" if way else "-")
    rows[(robot, int(ch), r["seed"])] = (r["notes"].get("gap_m"), out)
print("robot ch seed gap | " + " ".join(f"{c:g}" for c in CELLS))
tot = {}
for k in sorted(rows):
    gap, out = rows[k]
    print(f"{k[0][:3]} {k[1]} s{k[2]:<2} {gap} | " + " ".join(f"{o:>5}" for o in out))
    for c, o in zip(CELLS, out):
        tot.setdefault((k[0][:3], k[1]), {}).setdefault(c, 0)
        tot[(k[0][:3], k[1])][c] += o == "P"
print("\ntotals of 10 seeds with a way on the prior map:")
for k in sorted(tot):
    print(k, {c: n for c, n in tot[k].items()})
