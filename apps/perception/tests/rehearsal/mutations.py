"""Mutations of the code under test, as context managers: each patches one shipped function for the length of a `with`, on the loaded module (nothing on disk changes)."""

import contextlib
from unittest import mock

from outpost_perception import convert
from outpost_runner import perceptioncheck
from runfile.truthcopy import TruthLog


def _mount(fn_names, change):
    """Patch each named convert function so it sees `change(mount)` in place of the mount it was given (first argument)."""
    stack = contextlib.ExitStack()
    for name in fn_names:
        orig = getattr(convert, name)
        stack.enter_context(mock.patch.object(convert, name, lambda mount, *a, _o=orig, **k: _o(change(mount), *a, **k)))
    return stack


PLACERS = ("to_robot", "on_plane")       # at_depth calls to_robot; on_plane is the ground-plane path


def mount_x_negated():
    return _mount(PLACERS, lambda m: {**m, "x_m": -m["x_m"]})


def mount_yaw_flipped():
    return _mount(PLACERS, lambda m: {**m, "yaw_deg": -m["yaw_deg"]})


def mount_pitch_flipped():
    return _mount(PLACERS, lambda m: {**m, "pitch_deg": -m["pitch_deg"]})


def mount_roll_flipped():
    return _mount(PLACERS, lambda m: {**m, "roll_deg": -m["roll_deg"]})


def camera_height_off_5cm():
    return _mount(PLACERS, lambda m: {**m, "z_m": m["z_m"] + 0.05})


def xy_swapped_in_detection():
    orig = convert.detections

    def swapped(*a, **k):
        found, dropped, unranged = orig(*a, **k)
        for d in found:
            d["x"], d["y"] = d["y"], d["x"]
        return found, dropped, unranged

    return mock.patch.object(convert, "detections", swapped)


def red_green_swapped():
    orig = convert.kind_of
    swap = {"red_cube": "green_cube", "green_cube": "red_cube"}
    return mock.patch.object(convert, "kind_of", lambda label, vocab: swap.get(orig(label, vocab), orig(label, vocab)))


def pose_at_answer_not_capture(lag_ns):
    """The check looks the pose up at the answer's instant (capture + `lag_ns`) instead of the capture's: the 'current pose' while the robot turns."""
    orig = TruthLog.pose_at
    return mock.patch.object(TruthLog, "pose_at", lambda self, wall_ns, max_gap_ns=100_000_000: orig(self, wall_ns + lag_ns, max_gap_ns))


def check_ignores_mount_yaw():
    """perceptioncheck._camera reads the mount's yaw for the field of view only; this drops it, as if the check forgot the camera is turned."""
    orig = perceptioncheck._camera

    def no_yaw(data):
        cam = orig(data)
        if cam:
            cam["yaw"] = 0.0
        return cam

    return mock.patch.object(perceptioncheck, "_camera", no_yaw)


def no_radius_step():
    """The depth's face point is taken for the cube's centre (the step back by the radius is missing)."""
    return mock.patch.object(convert, "behind_face", lambda mount, point, by_m: point)
