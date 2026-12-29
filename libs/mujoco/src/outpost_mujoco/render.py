"""An offscreen render of a MuJoCo world from a pinhole camera you place: RGB, metric depth and a geom-id image.

TRUTH-SIDE CODE, outside the core path. It reads the simulator's own model and data, so a navigator must never import it
(`scripts/check_boundaries.py` gives no navigator unit this module's package). It is for experiments, the Workshop's simulated
sensors and tests that need to know where something is in a picture.

    cam = Camera(width=640, height=480, fovy_deg=60.0, pos=(0.3, 0.0, 0.4), rot=look_at((0.3, 0.0, 0.4), (0, 0, 0)))
    with OffscreenRenderer(world, 640, 480) as r:            # an MjWorld, or a MjModel (then pass data=)
        rgb, depth = r.render(cam)                           # uint8 (H, W, 3); float32 metres along the optical axis (H, W)
        geom_ids = r.segmentation(cam)                       # int32 (H, W): the geom id seen at each pixel, -1 for the sky
    uv, z = project(cam, points_world)                       # the same camera's pixels, to compare with what was rendered

Conventions. The camera is the computer-vision one: x right, y down, z forward (the optical axis); `rot` is the 3x3 matrix whose
columns are those axes in the world frame, so a world point p is `rot.T @ (p - pos)` in the camera. Intrinsics follow from the
vertical field of view: fx = fy = (height / 2) / tan(fovy / 2), the principal point at the image centre (width / 2, height / 2); a
pixel's own coordinates are continuous, with the top-left corner of the image at (0, 0), so the first pixel's centre is (0.5, 0.5).
Depth is the z of the camera frame (not the distance along the ray), as an OAK's or a RealSense's depth image is.

Needs MuJoCo and numpy (this library's `mujoco` extra) and an OpenGL backend: set MUJOCO_GL=egl (headless, the one tested) or
osmesa before the first import of `mujoco`. Close a renderer (or use `with`) before the process ends: a context freed at interpreter
shutdown prints an EGL error to stderr."""

import math
from dataclasses import dataclass

import mujoco
import numpy as np


@dataclass(frozen=True)
class Camera:
    width: int
    height: int
    fovy_deg: float
    pos: tuple
    rot: tuple          # 3x3, columns x right, y down, z forward, in the world frame

    @property
    def fy(self) -> float:
        return (self.height / 2.0) / math.tan(math.radians(self.fovy_deg) / 2.0)

    @property
    def fx(self) -> float:
        return self.fy

    @property
    def cx(self) -> float:
        return self.width / 2.0

    @property
    def cy(self) -> float:
        return self.height / 2.0


def look_at(eye, target, up=(0.0, 0.0, 1.0)) -> np.ndarray:
    """The `rot` of a camera at `eye` looking at `target`, its image's top towards `up` as far as it can."""
    eye, target, up = (np.asarray(v, dtype=float) for v in (eye, target, up))
    z = target - eye
    n = np.linalg.norm(z)
    if n < 1e-9:
        raise ValueError("eye and target are the same point")
    z /= n
    x = np.cross(z, up)
    if np.linalg.norm(x) < 1e-9:
        raise ValueError("the camera looks along `up`: give another up vector")
    x /= np.linalg.norm(x)
    y = np.cross(z, x)                  # down: z x x with x to the right
    return np.stack([x, y, z], axis=1)


def project(camera: Camera, points):
    """(pixels (N, 2), depth (N,)) of world points. A point at or behind the camera has depth <= 0 and a meaningless pixel."""
    p = (np.asarray(points, dtype=float).reshape(-1, 3) - np.asarray(camera.pos, dtype=float)) @ np.asarray(camera.rot, dtype=float)
    z = p[:, 2]
    safe = np.where(z > 1e-9, z, np.nan)
    uv = np.stack([camera.fx * p[:, 0] / safe + camera.cx, camera.fy * p[:, 1] / safe + camera.cy], axis=1)
    return uv, z


NEAR_M = 0.01       # nothing nearer to the camera than this is drawn


class OffscreenRenderer:
    """One GL context for a model; `render` and `segmentation` place the camera on every call. It reads `data` and never changes it; of the model it sets the near plane, which is
    drawing only."""

    def __init__(self, world_or_model, width: int, height: int, data=None):
        if hasattr(world_or_model, "model"):
            self.model, self.data = world_or_model.model, data if data is not None else world_or_model.data
        else:
            if data is None:
                raise ValueError("a model needs its data")
            self.model, self.data = world_or_model, data
        self.width, self.height = width, height
        # MuJoCo's near plane is a share of the model's extent: 18 cm in an apartment, where a cube 15 cm ahead had no front (2026-12-29)
        self.model.vis.map.znear = NEAR_M / self.model.stat.extent
        self._r = mujoco.Renderer(self.model, height, width)
        # a camera frame shows what a real camera would: no rangefinder rays (the ultrasonic's fan drew 9 yellow lines, c9 2026-12-26)
        self._opt = mujoco.MjvOption()
        self._opt.flags[mujoco.mjtVisFlag.mjVIS_RANGEFINDER] = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self) -> None:
        if self._r is not None:
            self._r.close()
            self._r = None

    def _place(self, camera: Camera) -> None:
        if (camera.width, camera.height) != (self.width, self.height):
            raise ValueError(f"the camera is {camera.width}x{camera.height} and the renderer {self.width}x{self.height}")
        free = mujoco.MjvCamera()
        free.type = mujoco.mjtCamera.mjCAMERA_FREE
        self._r.update_scene(self.data, camera=free, scene_option=self._opt)
        rot = np.asarray(camera.rot, dtype=float)
        # a mjvGLCamera looks along `forward` with `up` up; its frustum is a window on the near plane, whose half-height is near * tan(fovy / 2)
        for gl in self._r.scene.camera:
            gl.pos[:] = camera.pos
            gl.forward[:] = rot[:, 2]
            gl.up[:] = -rot[:, 1]
            gl.frustum_center = 0.0
            gl.frustum_top = gl.frustum_near * math.tan(math.radians(camera.fovy_deg) / 2.0)
            gl.frustum_bottom = -gl.frustum_top

    def render(self, camera: Camera):
        """(rgb uint8 (H, W, 3), depth float32 (H, W) in metres along the optical axis; 0 where nothing is within the far plane)."""
        self._place(camera)
        self._r.disable_segmentation_rendering()
        rgb = self._r.render().copy()
        self._r.enable_depth_rendering()
        depth = self._r.render().copy()
        self._r.disable_depth_rendering()
        # MuJoCo's own depth is along the optical axis already; a pixel past the far plane reads the far plane
        far = self._r.scene.camera[0].frustum_far
        depth[depth >= far - 1e-3] = 0.0
        return rgb, depth

    def segmentation(self, camera: Camera):
        """int32 (H, W): the id of the geom seen at each pixel, -1 where there is none."""
        self._place(camera)
        self._r.enable_segmentation_rendering()
        seg = self._r.render().copy()
        self._r.disable_segmentation_rendering()
        ids = seg[:, :, 0].astype(np.int32)
        ids[seg[:, :, 1] != int(mujoco.mjtObj.mjOBJ_GEOM)] = -1
        return ids


def render(world_or_model, camera: Camera, data=None):
    """One frame: (rgb, depth), in a context made and closed for it. Use OffscreenRenderer for more than one."""
    with OffscreenRenderer(world_or_model, camera.width, camera.height, data) as r:
        return r.render(camera)
