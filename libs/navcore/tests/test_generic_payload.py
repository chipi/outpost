"""The core's navigator as a payload (navcore.generic_payload, the courses' navigator for the NXT and the EV3): the options of the duck's payload that this robot's navigator does
not have are refused at the command line, naming why, before any socket is opened; the map options go together; its goal kinds are the ones it can run (a point on the map it
was given: it has no live map to explore with). The run on a simulator is `outpost-runner challenge` (libs/runner/tests/test_course_scene_map.py is its map, `make test-core-path ROBOT=nxt-shooterbot ENV=mujoco` the robot).
Run: cd libs/navcore && uv run python tests/test_generic_payload.py"""

import contextlib
import io
import sys

from navcore import generic, generic_payload

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


BASE = ["--robot", "/x/r.sock", "--depth", "/x/d.sock", "--bind", "/x/p.sock", "--out", "/x/out", "--data", "/x/data", "--scene", "s", "--name", "n", "--profile", "/x/p.json"]


def refused(*extra) -> tuple:
    err = io.StringIO()
    sys.argv = ["generic_payload", *BASE, *extra]
    with contextlib.redirect_stderr(err):
        try:
            generic_payload.main()
            return None, err.getvalue()
        except SystemExit as e:
            return e.code, err.getvalue()


for option in (["--nav-fix", "detour"], ["--recover-refusals"], ["--camera", "/x/c.sock"], ["--local-controller", "learned", "--model", "/x/m.onnx"]):
    code, err = refused(*option)
    check(f"{option[0]}: refused at the command line (exit 2), naming the option", code == 2 and option[0] in err, (code, err[-200:]))
code, err = refused("--map-file", "/x/m.yaml")
check("a map file with no checksum, source or start pose is refused: they go together", code == 2 and "go together" in err, (code, err[-200:]))
code, err = refused("--map-file", "/x/m.yaml", "--map-sha256", "ab", "--map-source", "scene", "--start-pose", "1,2")
check("a start pose that is not X,Y,YAW is refused", code == 2 and "X,Y,YAW" in err, (code, err[-200:]))
# the runner hands every navigator `--models DIR` when the installation names a models folder (RFC-0044 section 4.3); these robots have no learned plugin and take it unused
for module in (generic_payload, generic):
    out = io.StringIO()
    sys.argv = [module.__name__, "--help"]
    with contextlib.redirect_stdout(out):
        try:
            module.main()
        except SystemExit:
            pass
    check(f"{module.__name__} accepts --models DIR (the runner hands it on), and takes no model of its own", "--models" in out.getvalue(), out.getvalue()[-300:])
code, err = refused("--models", "/x/models", "--nav-fix", "detour")
check("--models beside an option refused for another reason: that reason is what is said, not an unknown option", code == 2 and "--nav-fix" in err and "unrecognized" not in err, err[-200:])
check("its goal kinds are a point on the map it was given", generic_payload.Payload.kinds == ("point",))

print("\nGENERIC PAYLOAD " + ("FAIL" if failures else "PASS"))
raise SystemExit(1 if failures else 0)
