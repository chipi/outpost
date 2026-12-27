"""The verdict of a rehearsal: what the shipped code scored against what the oracle's own geometry says it should."""

import expect
import oracle as O
import world


def expected(result: dict, segment: str = "vision.point", with_depth: bool = True) -> list:
    furniture, cubes = O.solids_of(world.boxes(), world.objects())
    return expect.predict(result["camera"], result["oracle"].log, furniture + cubes, world.objects(), segment, with_depth)


def diffs(result: dict, segment: str = "vision.point", with_depth: bool = True, tol: float = 0.006, far_tol: float = 0.03) -> list:
    """Every way the check's per-answer rows differ from the prediction: a different pairing, a false detection that was not expected, an error more than `tol` metres from the expected one, a different
    set of missed objects. A far ground-plane placement (4 m or more: a pixel is 0.36 m of range there, so the 0.003 degree between the measured and the profile's pitch is 1 cm) is held to `far_tol`. Empty means the shipped code did what the geometry says. The check's `missed` is restated here from its stated rule (in band and in the horizontal field, occlusion not modelled)."""
    import math
    exp = expected(result, segment, with_depth)
    rows = result["check"]["per_answer"]
    cam, objects, out = result["camera"], world.objects(), []
    half = math.radians(result["cfg"].hfov_deg) / 2
    for i, (e, row, (_, pose)) in enumerate(zip(exp, rows, result["captures"]), 1):
        got = row.get("matches", [])
        if not row.get("placed"):
            out.append(f"answer {i}: not placed")
            continue
        if len(got) != len(e["pairs"]):
            out.append(f"answer {i}: {len(got)} detections, expected {len(e['pairs'])}")
            continue
        for g, w in zip(got, e["pairs"]):
            if ("false" in g) != (w[1] is None):
                out.append(f"answer {i}: {w[0]} false={'false' in g}, expected false={w[1] is None}")
            elif w[1] is not None and (g["object"] != w[1] or abs(g["error_m"] - w[2]) > (far_tol if w[3] else tol)):
                out.append(f"answer {i}: {w[0]} paired {g['object']} at {g['error_m']} m, expected {w[1]} at {w[2]:.4f} m")
        matched = {w[1] for w in e["pairs"] if w[1]}
        missed = sorted(o["id"] for o in objects if o["id"] not in matched and expect.in_field(cam, half, pose, o))
        if sorted(row.get("missed", [])) != missed:
            out.append(f"answer {i}: missed {sorted(row.get('missed', []))}, expected {missed}")
    return out
