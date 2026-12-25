# camera.image against the renderer: a key-by-key check of RFC-0053 section 4.3

**Date:** 2026-12-25. **From:** the computer vision session, for the robotics lab session, who owns
[RFC-0053](../rfc/RFC-0053-the-model-gateway-runner-and-host-side.md). **Status:** a check, not a
decision. RFC-0053 is not edited here; section 3 lists the changes to ask for.

**The answer:** the renderer gives the image, the depth and the intrinsics 4.3 asks for, with one
conversion (metres to millimetres), one missing encoder (PNG), and five things 4.3 does not say yet:
the camera frame, the depth's meaning, the pixel convention, the offscreen size limit and what the
renderer does not add (impairment, minimum range). The profile already has most of the keys 4.3
calls
"new".

## 1. What was read and run

- **The renderer:** `libs/mujoco/src/outpost_mujoco/render.py`, read in the worktree
  `/work/robotics-lab/b2-vision` (commit `3f291177`). **It is not on `main`.** The module is
  truth-side code that no navigator, runner, duck or Mission Control unit may import (its own
  docstring and the boundary self-test in that commit).
- **Run** (2026-12-25, MuJoCo 3.10.0, `MUJOCO_GL=egl`, the EV3 base's `robot.xml` from `main`, an
  empty 6 m square world, in a scratch script outside the repository): a render at 640x480, the
  same at 800x600 and 1,024x768, a camera at a mount with a 15 degree downward pitch, a PNG
  encoder written with `zlib` and `struct`, and a profile with a declared depth camera loaded by
  `runfile.profile.load_profile`.
- **Not run:** a world with boxes under a model, a render of the duck, any render inside a gate
  program, any real device.

## 2. Key by key

| 4.3 item | What the renderer gives | Verdict |
| --- | --- | --- |
| `frame.data`, rgb | `uint8` array `(H, W, 3)` (run: `uint8 (480, 640, 3)`). The renderer encodes nothing. | Needs an encoder. See "Image encoding" below. |
| `frame.encoding` `"png"` or `"jpeg"` | none | PNG: a 25-line encoder on `zlib` and `struct` ran (2.5 ms, 640x480; 1,953 bytes on an empty scene, so the size on a real scene is **not measured**). JPEG: needs a library; `libs/mujoco` depends on `runfile` and the `mujoco` extra only (`pyproject.toml:6-11`). Ask for `"png"` only from the simulated face. |
| `frame.width`, `height` | the camera's, equal to the renderer's (`_place` refuses another size). | As specified. |
| `frame.id` | none | The face assigns it. 4.3 does not give its form; RFC-0052 section 1's example is `cam0-000123` (the sensor's name and a counter). |
| `frame.captured_at_ns` | none: the render reads `data` and has no clock | The face stamps wall-clock ns at the render call. **Not verified:** that the stamp and the pose the render used are the same instant (see Open). |
| `frame.origin` `"sim"` | none | The face sets the constant. The module cannot produce another origin. |
| `depth.data`, `encoding` `"uint16-mm"` | `float32` `(H, W)`, metres (run: `float32 (480, 640)`) | Convert: `round(metres * 1000)`, clipped to 65,535. A uint16 millimetre cell holds up to 65.535 m, far above the renderer's far plane (30.0 m in the run). |
| `depth` "0 for no return" | `0.0` where nothing is within the far plane (the code maps a pixel at the far plane to 0; the run read 0 for 54 percent of a horizontal view of an empty room) | As specified. **The renderer does not zero a surface nearer than a sensor's minimum range.** MuJoCo's near plane is 0.006 m in the run, where the OAK-D Lite's minimum is 0.2 to 0.8 m by mode and the D435f's 0.175 m at 640x480 (`sensors/oak/sensor.json` `min_z_m`, `sensors/d435/sensor.json` `min_z_640x480_m`). The face must apply the profile's `range_min_m`. |
| depth "metres" meaning | the z of the camera frame, **not** the distance along the ray (the docstring says so). The run confirms it: for a camera 0.14 m above the floor pitched 15 degrees down, the centre ray's floor point has z 0.5409 m and the renderer read 0.5388 m, and the 0.002 m difference is the centre pixel's centre being half a pixel below the principal point (computed: 0.5 px at `fy` 465.6 is 0.06 degrees, giving 0.5387 m). For every floor row from 0 to 2 m the renderer and the analytic floor agreed to better than 1e-6 m. | 4.3 does not say z-depth or ray distance. C2's conversion of a pixel to a disc (3.2) depends on it. Say "z along the optical axis". |
| depth is the same size as the frame | one `Camera`, one call: both arrays are `(H, W)` | As specified. By construction the depth is pixel-aligned with the colour; a real stereo depth is not unless the device aligns it (**not verified here**, for either device). |
| `depth.impairment` `{applied: true, preset}` | none: clean geometry | Cannot be `true` at the first build. Ask for `{applied: bool, preset: string or null}`. |
| `intrinsics`: `fx, fy, cx, cy, width, height` | `Camera.fx`, `fy`, `cx`, `cy`, `width`, `height`: **the same names**. `fx = fy = (height / 2) / tan(fovy / 2)`; `cx = width / 2`, `cy = height / 2` | As specified, with two facts 4.3 omits: `fx = fy` always (square pixels), and the pixel origin is the image's top-left **corner**, so the first pixel's centre is (0.5, 0.5). RFC-0052 section 1 uses the same corner origin; an OpenCV calibration puts the first pixel's centre at (0, 0), half a pixel away. |
| frame of the camera | x right, y down, z forward (the OpenCV camera) | 4.3 does not name a frame. Add it. |
| "the latest frame" (params none) | a render at the call, from the world's state then; there is no frame buffer | Reword: "a render at the call". Cost: 9.5 to 14.2 ms for 640x480 colour plus depth, a mean of five calls on this machine (GPU not identified). |
| 1,024 px and 4 MB (the gateway's) | **A render larger than the model's offscreen buffer fails.** MuJoCo's default is 640x480 (run: `offwidth/offheight 640 480`), and 800x600 and 1,024x768 each raised `ValueError: Image width 800 > framebuffer width 640` | The buffer is set in the model (`spec.visual.global_.offwidth`, `offheight`), as the renderer's own test does. `MjWorld` sets neither, so the host that builds the world must set them from the profile's size. Raw 640x480x3 is 921,600 bytes and 1,024x768x3 is 2,359,296 bytes, both under 4 MB before PNG. Whether the 4 MB counts the decoded bytes or the base64 text is not said in RFC-0052. |
| depth's wire size | `(H, W)` uint16: 614,400 bytes at 640x480, 819,200 base64 characters | The answer is one JSON line of about 1 to 2 MB. The face's server code has no line limit that I found (`libs/sensor/src/outpost_sensor/face.py`); **a 2 MB line was not tried**. |

### The keys 4.3 calls "new"

4.3 says the width, height and focal lengths "need new profile keys". Most already exist. The
profile's
sensor kind `depth_image` (and `image`) has `width_px`, `height_px`, `hfov_deg`, `encoding`,
`range_m`, `range_min_m`, `rate_hz`, `frame`, `sensor` and a `mount` with `x_m`, `y_m`, `z_m`,
`roll_deg`, `pitch_deg`, `yaw_deg` (`libs/runfile/src/runfile/profile.py:219-245`). I loaded a
profile
of the EV3 base with a `depth_image` sensor carrying all of these, each number with a provenance and
a
`measured` note, and `load_profile(path, "sim")` accepted it. Two fields it refused:

- `impairment` (the duck's `tof8x8` has the block; `depth_image` does not): `unknown fields
  ['impairment']`.
- `kit`: `unknown fields ['kit']`. Not needed: the existing `sensor` key names the sensor page
  (`oak` or
  `d435`).

`vfov` is not a key of `depth_image`. The renderer takes the vertical field of view, which follows
from
the profile's `hfov_deg` and the size: `fovy = 2 * atan(tan(hfov / 2) * height / width)`. Run: 69
degrees at 640x480 gives 54.54 degrees, near the OAK-D Lite colour camera's stated 54 degrees
(`colour_vfov_deg` in `sensors/oak/sensor.json`).

## 3. Changes to ask for in RFC-0053 4.3 (for the robotics lab session)

1. **State the camera frame and the depth's meaning.** The OpenCV camera: x right, y down, z
   forward.
   Depth is z along the optical axis, not the ray's length.
2. **State the pixel convention.** The origin is the image's top-left corner, the first pixel's
   centre
   is (0.5, 0.5), `cx = width / 2`, and `fx = fy` for a simulated camera.
3. **Replace "the latest frame" with "a render at the call".** The simulated face holds no frame.
   `captured_at_ns` is stamped at that call.
4. **Encoding:** the simulated face sends `"png"`; `"jpeg"` stays in the list for the real face. Say
   that `data` is the base64 of the file's bytes.
5. **Depth:** keep `uint16-mm` and 0 for no return. Add: a value nearer than the profile's
   `range_min_m` is also 0, and the face (not the renderer) does that.
6. **`impairment` is `{applied: boolean, preset: string or null}`.** The renderer's depth is clean.
   Q23 was answered "impaired, and the frame says so", so a clean first build needs the operator to
   amend Q23; until then every answer says `applied: false`.
7. **Correct the intrinsics row.** `width_px`, `height_px` and `hfov_deg` exist on the profile's
   `depth_image` kind; the focal lengths are derived from them in one place, not stored. The new
   profile fields are `impairment` (and its provenance), nothing for `kit` (the `sensor` key does
   it).
   Drop "or the vertical field of view" in favour of "the horizontal field of view the profile
   already holds". Add no `rate_hz`: the render happens at the call and nothing reads a rate.
8. **Name the size rule with its cause.** The longest side must be at most the gateway's limit
   (1,024 px unless the registry says another), and the host sets the model's offscreen buffer to
   the
   profile's size (default 640x480). Say where the check runs: the perception process, at start,
   from the registry; the alternative in 4.3 ("every call is `refused`") finds the fault late.
9. **Say the form of `frame.id`** (the sensor's name and a six-digit counter, as RFC-0052's example)
   and **name two `unavailable` reasons for the simulated face:** `no_camera` (a robot with no kit)
   and `render_failed`. 4.2 says an `unavailable` answer has a `reason` but names none.
10. **Name the renderer's dependency.** 4.4 and 4.6 build the augmented LEGO's render on
    `outpost_mujoco.render`, which is on `b2-vision` (`3f291177`) and not on `main`. Its landing is
    a
    step before 4.6's step 2.
11. **Update 4.8.** "No render has been made" is no longer true: the renderer rendered a LEGO world
    at
    640x480 (above). What remains unverified is in section 4.

## 4. Not verified

- A render of a world with boxes and a colour check of the image: only the floor was compared.
- Any render inside a gate program (`nxt-web`, `ev3-gate`), or of the duck. Whether Pollen's
  simulator
  renders is still unknown (4.8).
- That the world's state cannot change between the pose the face reads and the render. `MjWorld` has
  no lock that I found, and whether a gate program steps it while another thread renders was not
  read.
- The wire: a 1 to 2 MB line on the Unix socket; PNG size on a real scene.
- Whether a real OAK or D435f depth stream is millimetre `uint16` (from memory, not read here), and
  whether a real depth is aligned to its colour image.
- The render time on any other machine.
- The EV3's own body in view at the image edges: the centre column had none (floor depth matched the
  analytic value to 1e-6 m for 0 to 2 m); the other columns were not checked.
