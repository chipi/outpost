"""The things a world is furnished with: each a real size, made of simple shapes. A part is (dx, dy, width, depth, height, from the floor, colour[, "round" or "ball"]), in metres, in the thing's own
frame: its back is at +y. `kind` is the name libs/worldmodel has for it, where it has one. `surprise`: it is not on the robot's map unless a step says so."""

import math

COLOURS = {"wall": (0.80, 0.80, 0.77), "wood": (0.65, 0.45, 0.28), "dark": (0.25, 0.22, 0.20), "white": (0.93, 0.93, 0.93), "steel": (0.65, 0.70, 0.77), "blue": (0.20, 0.42, 0.80),
           "red": (0.80, 0.22, 0.20), "yellow": (0.90, 0.75, 0.15), "green": (0.20, 0.50, 0.25), "soft": (0.85, 0.75, 0.58), "sofa": (0.27, 0.45, 0.60), "stone": (0.55, 0.55, 0.53),
           "grass": (0.25, 0.52, 0.24), "grass2": (0.29, 0.58, 0.28), "sand": (0.86, 0.76, 0.50), "black": (0.08, 0.08, 0.09), "orange": (0.92, 0.50, 0.15),
           "cream": (0.93, 0.89, 0.78), "grey": (0.42, 0.44, 0.47), "teal": (0.20, 0.48, 0.48), "pink": (0.86, 0.60, 0.62), "walnut": (0.40, 0.27, 0.18), "tile": (0.72, 0.80, 0.84),
           "brick": (0.62, 0.32, 0.25)}


def _on_legs(w, d, h, c, leg=0.05, top=0.04):
    return [(0, 0, w, d, top, h - top, c)] + [(sx * (w - leg) / 2, sy * (d - leg) / 2, leg, leg, h - top, 0, c) for sx in (1, -1) for sy in (1, -1)]


def _thing(parts, kind=None, surprise=False):
    return {"parts": parts, "kind": kind, "surprise": surprise}


THINGS = {
    "sofa": _thing([(0, -0.1, 2.0, 0.65, 0.42, 0, "sofa"), (0, 0.325, 2.0, 0.2, 0.8, 0, "sofa")], "sofa"),
    "bed": _thing([(0, 0, 1.5, 2.0, 0.45, 0, "soft"), (0, 0.8, 1.3, 0.35, 0.12, 0.45, "white")], "bed"),
    "child bed": _thing([(0, 0, 0.9, 1.9, 0.45, 0, "blue")], "bed"),
    "table": _thing(_on_legs(1.3, 0.8, 0.74, "wood")),
    "round table": _thing([(0, 0, 0.8, 0.8, 0.04, 0.70, "wood", "round"), (0, 0, 0.1, 0.1, 0.70, 0, "dark", "round")]),
    "low table": _thing(_on_legs(1.0, 0.6, 0.38, "wood"), "coffee_table"),
    "chair": _thing(_on_legs(0.42, 0.42, 0.45, "dark", 0.04) + [(0, 0.19, 0.42, 0.04, 0.45, 0.45, "dark")], "chair"),
    "desk": _thing(_on_legs(1.3, 0.65, 0.74, "wood"), "desk"),
    "wardrobe": _thing([(0, 0, 1.4, 0.55, 1.8, 0, "wood")], "wardrobe"),
    "shelf": _thing([(0, 0, 0.9, 0.3, 1.8, 0, "wood")], "shelf"),
    "counter": _thing([(0, 0, 3.0, 0.6, 0.9, 0, "white")], "counter"),
    "fridge": _thing([(0, 0, 0.65, 0.65, 1.7, 0, "steel")], "fridge"),
    "bath": _thing([(0, 0, 1.7, 0.7, 0.55, 0, "white")], "bathtub"),
    "basin": _thing([(0, 0, 0.5, 0.45, 0.85, 0, "white")], "vanity"),
    "toilet": _thing([(0, 0, 0.38, 0.65, 0.42, 0, "white")], "toilet"),
    "tv bench": _thing([(0, 0, 1.5, 0.35, 0.45, 0, "dark"), (0, 0, 1.2, 0.06, 0.65, 0.45, "black")], "tv_stand"),
    "plant": _thing([(0, 0, 0.3, 0.3, 0.35, 0, "red", "round"), (0, 0, 0.5, 0.5, 0.6, 0.35, "green", "round")], "plant"),
    "tree": _thing([(0, 0, 0.3, 0.3, 1.8, 0, "wood", "round"), (0, 0, 2.2, 2.2, 1.6, 1.8, "green", "round")]),
    "bush": _thing([(0, 0, 0.9, 0.9, 0.8, 0, "green", "round")]),
    "bench": _thing([(0, 0, 1.6, 0.45, 0.45, 0, "wood")]),
    "rock": _thing([(0, 0, 0.5, 0.4, 0.25, 0, "stone")]),
    "pillar": _thing([(0, 0, 0.4, 0.4, 2.5, 0, "stone", "round")]),
    "light mast": _thing([(0, 0, 0.8, 0.8, 34.0, 0, "steel", "round"), (0, 0, 6.0, 0.6, 3.0, 34.0, "white")]),
    "goal": _thing([(-3.66, 0, 0.12, 0.12, 2.44, 0, "white"), (3.66, 0, 0.12, 0.12, 2.44, 0, "white"), (0, 0, 7.44, 0.12, 0.12, 2.44, "white")]),
    "rack": _thing([(-1.31, 0, 0.08, 1.0, 2.6, 0, "blue"), (1.31, 0, 0.08, 1.0, 2.6, 0, "blue")]
                   + [(0, 0, 2.54, 1.0, 0.06, 0.10 + k * 0.85, "yellow") for k in range(3)] + [(0, 0, 1.7, 0.8, 0.45, 0.16 + k * 0.85, "wood") for k in range(3)], "shelf"),
    "pallet": _thing([(0, 0, 1.2, 0.8, 0.14, 0, "wood"), (0, 0, 1.0, 0.7, 0.6, 0.14, "soft")]),
    "toy": _thing([(0, 0, 0.09, 0.09, 0.09, 0, "yellow")], surprise=True),
    "book": _thing([(0, 0, 0.2, 0.05, 0.27, 0, "red"), (0.006, 0, 0.196, 0.04, 0.262, 0.004, "white"), (0, -0.026, 0.13, 0.002, 0.035, 0.18, "cream"), (0, -0.026, 0.09, 0.002, 0.015, 0.15, "cream"),
                    (-0.085, -0.026, 0.012, 0.002, 0.27, 0, "yellow")], surprise=True),        # it stands: lying down it is a line to a camera this low
    "ball": _thing([(0, 0, 0.16, 0.16, 0.16, 0, "blue", "ball")], surprise=True),
    "shoe": _thing([(0, 0, 0.25, 0.09, 0.022, 0, "white"), (0.125, 0, 0.09, 0.09, 0.022, 0, "white", "round"), (-0.125, 0, 0.09, 0.09, 0.022, 0, "white", "round"), (0.115, 0, 0.075, 0.075, 0.075, 0.004, "white", "ball")]
                   + [(0.09 - 0.022 * k, 0, 0.08 + 0.002 * k, 0.08 + 0.002 * k, 0.08 + 0.002 * k, 0.006 + 0.007 * k, "blue", "ball") for k in range(7)]
                   + [(-0.09, 0, 0.095, 0.095, 0.12, 0.022, "blue", "round"), (-0.09, 0, 0.075, 0.075, 0.002, 0.142, "black", "round")]
                   + [(0.062 - 0.022 * k, 0, 0.01, 0.05, 0.012, 0.078 + 0.011 * k, "white") for k in range(4)], "shoes", surprise=True),
    "cube": _thing([(0, 0, 0.1, 0.1, 0.1, 0, "grey")], surprise=True),        # what a robot looks for by its colour: a red one is a `red_cube` (build.keep), the name its camera's model is asked for
    "box": _thing([(0, 0, 0.4, 0.3, 0.3, 0, "wood")], surprise=True),
    "shut door": _thing([(0, 0, 0.8, 0.05, 2.0, 0, "wood")], surprise=True),       # stands in a doorway the map shows open
    "armchair": _thing([(0, -0.08, 0.8, 0.64, 0.42, 0, "teal"), (0, 0.32, 0.8, 0.16, 0.85, 0, "teal")]),
    "bedside table": _thing([(0, 0, 0.42, 0.38, 0.5, 0, "wood")]),
    "floor lamp": _thing([(0, 0, 0.3, 0.3, 0.03, 0, "dark", "round"), (0, 0, 0.04, 0.04, 1.3, 0.03, "dark", "round"), (0, 0, 0.36, 0.36, 0.28, 1.33, "cream", "round")]),
    "washing machine": _thing([(0, 0, 0.6, 0.6, 0.85, 0, "white"), (0, -0.305, 0.34, 0.01, 0.34, 0.28, "dark")]),
    "bin": _thing([(0, 0, 0.3, 0.3, 0.5, 0, "grey", "round")]),
    "meeting table": _thing(_on_legs(2.2, 1.0, 0.74, "walnut", 0.08)),
    "whiteboard": _thing([(-0.75, 0, 0.05, 0.4, 0.9, 0, "grey"), (0.75, 0, 0.05, 0.4, 0.9, 0, "grey"), (0, 0, 1.6, 0.05, 1.0, 0.9, "white")]),
    "street lamp": _thing([(0, 0, 0.16, 0.16, 4.2, 0, "dark", "round"), (0, 0, 0.45, 0.45, 0.3, 4.2, "cream", "round")]),
    "picnic table": _thing([(0, 0, 1.8, 0.7, 0.06, 0.70, "wood"), (0, -0.62, 1.8, 0.28, 0.45, 0, "wood"), (0, 0.62, 1.8, 0.28, 0.45, 0, "wood"), (0, 0, 0.12, 0.5, 0.70, 0, "wood")]),
    "can": _thing([(0, 0, 0.1, 0.1, 0.13, 0.012, "green", "round"), (0, 0, 0.084, 0.084, 0.012, 0, "white", "round"), (0, 0, 0.09, 0.09, 0.009, 0.142, "white", "round"), (0, 0, 0.078, 0.078, 0.007, 0.151, "white", "round"),
                   (0, 0, 0.022, 0.012, 0.002, 0.158, "dark"), (0, 0, 0.102, 0.102, 0.035, 0.06, "white", "round")], surprise=True),        # its rims and band: from the side a plain cylinder is a block
    "cone": _thing([(0, 0, 0.2, 0.2, 0.02, 0, "orange")] + [(0, 0, 0.15 - 0.022 * k, 0.15 - 0.022 * k, 0.045, 0.02 + 0.045 * k, "white" if k == 3 else "orange", "round") for k in range(6)], surprise=True),
    "mug": _thing([(0, 0, 0.1, 0.1, 0.12, 0, "red", "round"), (0, 0, 0.084, 0.084, 0.002, 0.12, "dark", "round"), (0.062, 0, 0.03, 0.016, 0.016, 0.085, "red"), (0.062, 0, 0.03, 0.016, 0.016, 0.025, "red"),
                   (0.077, 0, 0.016, 0.016, 0.076, 0.025, "red")], surprise=True),
    "bottle": _thing([(0, 0, 0.09, 0.09, 0.19, 0, "green", "round"), (0, 0, 0.06, 0.06, 0.03, 0.19, "green", "round"), (0, 0, 0.035, 0.035, 0.06, 0.22, "green", "round"),
                      (0, 0, 0.04, 0.04, 0.02, 0.28, "white", "round")], surprise=True),
    "teddy": _thing([(0, 0, 0.17, 0.17, 0.17, 0.02, "wood", "ball"), (0, -0.02, 0.13, 0.13, 0.13, 0.16, "wood", "ball"), (0, -0.075, 0.055, 0.055, 0.055, 0.185, "cream", "ball")]
                    + [(x, 0, 0.05, 0.05, 0.05, 0.265, "wood", "ball") for x in (-0.05, 0.05)] + [(x, -0.03, 0.06, 0.06, 0.06, 0.1, "wood", "ball") for x in (-0.09, 0.09)]
                    + [(x, -0.08, 0.075, 0.075, 0.075, 0, "wood", "ball") for x in (-0.055, 0.055)] + [(x, -0.077, 0.016, 0.016, 0.016, 0.235, "black", "ball") for x in (-0.025, 0.025)], surprise=True),
    "rubber duck": _thing([(0, 0, 0.16, 0.16, 0.16, 0, "yellow", "ball"), (0, -0.05, 0.1, 0.1, 0.1, 0.13, "yellow", "ball"), (0, -0.108, 0.05, 0.035, 0.018, 0.165, "orange"),
                           (0, 0.085, 0.05, 0.05, 0.05, 0.08, "yellow", "ball")] + [(x, -0.09, 0.016, 0.016, 0.016, 0.19, "black", "ball") for x in (-0.024, 0.024)], surprise=True),
    "toy car": _thing([(0, 0, 0.26, 0.12, 0.055, 0.03, "blue"), (-0.015, 0, 0.13, 0.105, 0.05, 0.085, "blue"), (-0.015, 0, 0.1, 0.109, 0.03, 0.095, "black")]
                      + [(x, y, 0.06, 0.06, 0.06, 0, "black", "ball") for x in (-0.08, 0.08) for y in (-0.05, 0.05)], surprise=True),
    # sitting, facing you: pointed ears wide apart on a round head, the tail round its side; standing on four legs it was called a dog (2026-12-29)
    "cat": _thing([(0, 0.02, 0.17, 0.17, 0.17, 0, "orange", "ball"), (0, 0, 0.14, 0.14, 0.14, 0.1, "orange", "ball"), (0, -0.045, 0.075, 0.075, 0.075, 0.115, "white", "ball"),
                   (0, -0.015, 0.135, 0.135, 0.135, 0.2, "orange", "ball"), (0, -0.081, 0.014, 0.014, 0.014, 0.252, "pink", "ball")]
                  + [(x, -0.065, 0.034, 0.034, 0.14, 0, "orange", "round") for x in (-0.03, 0.03)] + [(x, -0.08, 0.042, 0.042, 0.042, 0, "white", "ball") for x in (-0.03, 0.03)]
                  + [(x, -0.068, 0.036, 0.036, 0.036, 0.226, "white", "ball") for x in (-0.014, 0.014)] + [(x, -0.074, 0.022, 0.022, 0.022, 0.27, "green", "ball") for x in (-0.028, 0.028)]
                  + [(x, -0.084, 0.006, 0.006, 0.018, 0.272, "black") for x in (-0.028, 0.028)]
                  + [(side * (0.042 + 0.0025 * k), -0.015, 0.046 - 0.007 * k, 0.018, 0.0105, 0.31 + 0.01 * k, "orange") for side in (-1, 1) for k in range(6)]
                  + [(round(0.085 + 0.02 * math.sin(k / 2.2), 4), 0.07 - 0.026 * k, 0.034, 0.034, 0.034, 0.002, "orange", "ball") for k in range(7)], surprise=True),
}

NAMED_BY_COLOUR = ("cube", "ball", "can", "mug")       # a red one is a `red_cube`: what a person asks for, and what tells it from its lookalikes
