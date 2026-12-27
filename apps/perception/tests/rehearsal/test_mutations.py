"""Does the rehearsal catch a wrong mount, axis, colour or timing? Each mutation of the code under test is run through the same poses as test_rehearsal.py and the score is compared with the oracle's
geometry (judge.diffs): a mutation is CAUGHT when the shipped code no longer scores what the geometry says. A mutation that is NOT caught is printed as such and is a gap of the rehearsal, never hidden.
Run: cd apps/perception && uv run python tests/rehearsal/test_mutations.py
"""

import contextlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pipeline as P  # noqa: E402
import judge  # noqa: E402
import mutations as M  # noqa: E402
from pipeline import Track  # noqa: E402
from rig import Checks  # noqa: E402
from test_rehearsal_poses import H, POSES  # noqa: E402

check = Checks("REHEARSAL MUTATIONS")
STEP = 3_000_000_000


def tilted(d):
    m = d["sensors"]["depth_camera"]["mount"]
    m["yaw_deg"], m["roll_deg"] = 8.0, 3.0


def setup(poses):
    caps = [P.T0 + i * STEP for i in range(len(poses))]
    return Track(list(zip(caps, [p for _, p in poses]))), caps


track, caps = setup(POSES)
# a robot that turns between captures: the same poses, but the pose between two captures is a turn, so a pose looked up at the answer (1.6 s after the capture) is another one
LAG = 1_600_000_000
rows = []


def trial(name, mutation, expect_caught, edit=None, truth_hz=None, tr=None, cp=None, note="", hit_edit=None, far_tol=0.03):
    clean = P.run(tr or track, cp or caps, profile_edit=edit, truth_hz=truth_hz)
    base = judge.diffs(clean, far_tol=far_tol)
    mut = mutation() if mutation else contextlib.nullcontext()
    both = (lambda d: (edit(d) if edit else None, hit_edit(d)) and None) if hit_edit else edit
    hit = P.run(tr or track, cp or caps, profile_edit=both, truth_hz=truth_hz, mutations=[mut])
    d = judge.diffs(hit, far_tol=far_tol)
    s = P.score(hit)
    caught = bool(d)
    rows.append((name, caught, len(d), s["false"], s["max"], note))
    check(f"unmutated baseline is clean: {name}", base == [], base[:2])
    check(f"{name}: {'caught' if expect_caught else 'NOT caught (expected: a gap, see the note)'}" + (f" ({len(d)} differences, {s['false']} false, max error {s['max']} m)" if caught else ""), caught == expect_caught, d[:2])


trial("mount x negated", M.mount_x_negated, True)
trial("mount pitch sign flipped", M.mount_pitch_flipped, True)
trial("camera height off by 5 cm", M.camera_height_off_5cm, True)
trial("x and y swapped in the detection", M.xy_swapped_in_detection, True)
trial("red and green swapped", M.red_green_swapped, True)
trial("mount yaw sign flipped, the real mount (yaw 0)", M.mount_yaw_flipped, False, note="the real mount has yaw 0: a sign cannot show")
trial("mount roll sign flipped, the real mount (roll 0)", M.mount_roll_flipped, False, note="the real mount has roll 0: a sign cannot show")
trial("mount yaw sign flipped, a mount with yaw 8 and roll 3", M.mount_yaw_flipped, True, edit=tilted, far_tol=0.07, note="far_tol 0.07: the code adds the standing pitch to the Euler pitch, which is not the rigid tilt for a mount turned in yaw and roll; 3 cm at 4 m, none on the real mount")
trial("mount roll sign flipped, a mount with yaw 8 and roll 3", M.mount_roll_flipped, True, edit=tilted, far_tol=0.07, note="as above")


def no_standing_pitch(d):
    d["sensors"]["perception"].pop("standing_pitch_deg", None)


def wrong_sign_standing_pitch(d):
    d["sensors"]["perception"]["standing_pitch_deg"] = -d["sensors"]["perception"]["standing_pitch_deg"]


def no_standing_z(d):
    d["sensors"]["perception"].pop("standing_z_m", None)


trial("the profile's standing pitch missing (the settled camera is 1.24 degrees less down)", None, True, hit_edit=no_standing_pitch)
trial("the profile's standing pitch with the wrong sign", None, True, hit_edit=wrong_sign_standing_pitch)
trial("the profile's standing height missing (the camera is 1.3 mm higher)", None, True, hit_edit=no_standing_z, note="1.3 mm of height is 5 cm at the far cube (ground plane, 4.1 m); inside the band it is under a millimetre")
trial("the step back by the radius missing (a depth point left on the cube's face)", M.no_radius_step, True)
# the pose used is the answer's, not the capture's: a robot turning 0.25 rad/s between captures
turn_poses = [("turning", (0.0, 2.3, -H - 0.9 + 0.25 * i * 3.0)) for i in range(6)]
tt, tc = setup(turn_poses)
trial("pose at the answer (1.6 s late) used while the robot turns 0.25 rad/s", lambda: M.pose_at_answer_not_capture(LAG), True, tr=tt, cp=tc, truth_hz=20.0)
stand = [("standing", (0.0, 2.3, -H)) for _ in range(6)]
st, sc = setup(stand)
trial("pose at the answer used while the robot stands still", lambda: M.pose_at_answer_not_capture(LAG), False, tr=st, cp=sc, truth_hz=20.0, note="a standing robot has the same pose at both instants")
trial("the check ignoring the camera's yaw (its field of view), mount yaw 8", M.check_ignores_mount_yaw, True, edit=tilted, far_tol=0.07, note="shows in `missed` only, not in an error")

wire = P.run(track, caps, coords="xy1000")
dw = judge.diffs(wire)
rows.append(("y and x swapped in the answer (the model speaks yx1000, the gateway is told xy1000)", bool(dw), len(dw), P.score(wire)["false"], P.score(wire)["max"], ""))
check("y and x swapped in the answer on the wire: caught", bool(dw), dw[:2])

print("\n| mutation | caught | differences | false | max error m | note |\n|---|---|---|---|---|---|")
for r in rows:
    print(f"| {r[0]} | {'yes' if r[1] else 'NO'} | {r[2]} | {r[3]} | {r[4]} | {r[5]} |")
check.done()
