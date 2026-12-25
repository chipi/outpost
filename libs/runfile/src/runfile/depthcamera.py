"""A depth camera's intrinsics from its profile block, in the one place that does the arithmetic (RFC-0039's revision of 2026-12-25, R4).

    from runfile import depthcamera
    k = depthcamera.intrinsics(profile.get("sensors.depth_camera"))     # {fx, fy, cx, cy, width, height, hfov_deg, vfov_deg}

The block is a `depth_image` sensor of the profile: `width_px`, `height_px` and `hfov_deg` (the horizontal field of view). The vertical one follows from them for square
pixels, `vfov = 2 atan(tan(hfov / 2) * height / width)`, then `fx = fy = (height / 2) / tan(vfov / 2)` (which is `width / 2 / tan(hfov / 2)`), `cx = width / 2`, `cy = height / 2`:
the camera model of `outpost_mujoco.render.Camera`, whose own `fy`, `fx`, `cx` and `cy` this must equal. The pixel origin is the image's top-left corner (the first pixel's centre
is (0.5, 0.5)); the camera frame is x right, y down, z forward, and a depth is the z of that frame, not the length of the ray. The gate's render, the image face and the render's
test all call this; nothing else derives a focal length. Standard library only."""

import math

KEYS = ("width_px", "height_px", "hfov_deg")


def vfov_deg(block) -> float:
    """The vertical field of view in degrees of a depth camera's block."""
    w, h, hfov = _read(block)
    return math.degrees(2.0 * math.atan(math.tan(math.radians(hfov) / 2.0) * h / w))


def intrinsics(block) -> dict:
    """{fx, fy, cx, cy, width, height, hfov_deg, vfov_deg} of a `depth_image` block (a dict, or a `Profile` block with `.data`); ValueError naming the key when one is missing or not a number above 0."""
    w, h, hfov = _read(block)
    vfov = vfov_deg(block)
    fy = (h / 2.0) / math.tan(math.radians(vfov) / 2.0)
    return {"fx": fy, "fy": fy, "cx": w / 2.0, "cy": h / 2.0, "width": w, "height": h, "hfov_deg": float(hfov), "vfov_deg": vfov}


def _read(block) -> tuple:
    d = getattr(block, "data", block)
    if not isinstance(d, dict):
        raise ValueError("a depth camera's block is the profile's sensors.<id> object (kind depth_image)")
    out = []
    for key in KEYS:
        v = d.get(key)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not v > 0 or not math.isfinite(v) or (key == "hfov_deg" and not v < 180):
            raise ValueError(f"the depth camera's {key} must be a number above 0 (and the field of view under 180 degrees), not {v!r}")
        out.append(v)
    return int(out[0]), int(out[1]), float(out[2])
