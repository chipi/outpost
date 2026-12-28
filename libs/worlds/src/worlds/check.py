"""What a robot can do in a world, without a simulator (RFC-0063 section 4). The map is the navigator's own (`runfile.scenemap`, `navcore.grid`) with the clearances of the robot's profile, so a
doorway is passable here exactly when it is for the navigator. A world is "ready" only after a run in the simulator: this check never says so."""

from collections import deque

from navcore.grid import LETHAL_COST, CostGrid
from runfile import scenefile, scenemap

from . import build

PLANNER_CELLS = 500_000     # one route over 480,000 cells took 0.9 s, over 9.2 million 46 s (the robotics lab, 2026-12-28)


def _reached(scene: dict, robot: dict) -> tuple:
    """(free cells, those reached from the start, whether the start is free)."""
    world = scenefile.from_dict(scene)
    grid = CostGrid.from_map_grid(scenemap.to_grid(world, robot["cell_m"], robot["height_m"]), lethal_m=robot["lethal_m"], inflate_m=robot["inflate_m"])
    free = {i for i, c in enumerate(grid.cost) if c < LETHAL_COST}
    x, y, _ = scene["starts"]["default"]
    cx, cy = grid.cell(x, y)
    first = cy * grid.width + cx
    if first not in free:
        return len(free), 0, False
    seen, todo = {first}, deque([first])
    while todo:
        i = todo.popleft()
        for j in ((i - 1) if i % grid.width else -1, (i + 1) if (i + 1) % grid.width else -1, i - grid.width, i + grid.width):
            if j in free and j not in seen:
                seen.add(j)
                todo.append(j)
    return len(free), len(seen), True


def robot_of(profile) -> dict:
    """The four numbers the check needs, from a loaded profile (`runfile.profile.load_profile(path, "sim")`)."""
    out = {"height_m": profile.get("footprint.height_m"), "lethal_m": profile.get("footprint.lethal_m"), "inflate_m": profile.get("footprint.inflate_m"), "cell_m": profile.get("localisation.grid_res_m")}
    missing = [k for k, v in out.items() if v is None]
    if missing:
        raise ValueError(f"this robot's profile has no {', '.join(missing)}: it cannot drive by a map yet")
    return {k: float(v) for k, v in out.items()}


def check(description: dict, robot: dict) -> dict:
    """{shapes, size_m, start_free, reach, reach_with_surprises, narrowest_door, notes, missions}. `reach` is the share of the free floor, 0 to 1, or None when it was not worked out. `missions`: whether
    nothing found here speaks against sending a robot on missions in it."""
    scene = build.build(description)
    x0, x1, y0, y1 = scene["bounds"]
    cells = (x1 - x0) * (y1 - y0) / robot["cell_m"] ** 2
    widths = [d["width"] for d in build.doors(description)]
    out = {"shapes": len(scene["boxes"]) + len(scene.get("objects", [])) + len(scene.get("markings", [])), "size_m": [round(x1 - x0, 3), round(y1 - y0, 3)], "start_free": None, "reach": None,
           "reach_with_surprises": None, "narrowest_door": min(widths) if widths else None, "notes": [], "missions": True}

    def note(text, stops=False):
        out["notes"].append(text)
        out["missions"] = out["missions"] and not stops

    if scene.get("terrain"):
        note("The robot's map is flat, so it can't drive on hills yet.", True)
    if any(s["do"] == "stairs" or (s["do"] == "slab" and s["top"] > 1) for s in description["steps"]):
        note("The robot's map has one floor, so it can't use the upper one yet.", True)
    if cells > PLANNER_CELLS:
        note(f"Too large for the robot's route planner: {cells / 1e6:.1f} million map cells, and it copes with {PLANNER_CELLS / 1e6:.1f} million.", True)
    if scene.get("terrain") or cells > PLANNER_CELLS:
        return out
    free, got, start = _reached(scene, robot)
    out.update(start_free=start, reach=round(got / free, 4) if free else 0.0)
    if not start:
        note("The robot would start too close to something, or inside it.", True)
    elif out["reach"] < 0.6:
        note(f"The robot reaches only {out['reach']:.0%} of the free floor.", True)
    elif out["reach"] < 0.98:
        note(f"The robot reaches {out['reach']:.0%} of the free floor.")
    if scene.get("objects") and start:
        free2, got2, start2 = _reached({**scene, "boxes": scene["boxes"] + [build.as_box(o) for o in scene["objects"]]}, robot)
        out["reach_with_surprises"] = round(got2 / free, 4) if start2 else 0.0
        if out["reach_with_surprises"] < 0.8 * out["reach"]:
            note(f"With the things that are not on its map, it reaches {out['reach_with_surprises']:.0%}.")
    tight = [d for d in build.doors(description) if d["width"] < 2 * robot["lethal_m"]]
    if tight:
        note(f"{len(tight)} doorway{'s are' if len(tight) > 1 else ' is'} too narrow for this robot: it needs more than {2 * robot['lethal_m'] * 100:.0f} cm.")
    return out
