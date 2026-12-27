"""The core's navigator as a payload (navcore.generic_payload, the courses' navigator for the NXT and the EV3): the options of the duck's payload that this robot's navigator does
not have are refused at the command line, naming why, before any socket is opened; the map options go together; its goal kinds are the ones it can run (a point on the map it
was given: it has no live map to explore with). The run on a simulator is `outpost-runner challenge` (libs/runner/tests/test_course_scene_map.py is its map, `make test-core-path ROBOT=nxt-shooterbot ENV=mujoco` the robot).
Run: cd libs/navcore && uv run python tests/test_generic_payload.py"""

import contextlib
import io
import sys
from pathlib import Path

from navcore import generic, generic_payload

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


BASE = ["--robot", "/x/r.sock", "--depth", "/x/d.sock", "--bind", "/x/p.sock", "--out", "/x/out", "--data", "/x/data", "--scene", "s", "--name", "n", "--profile", "/x/p.json"]


class Built(Exception):
    pass


def refused(*extra, module=generic_payload, built=None) -> tuple:
    """The command's exit code and what it said. With `built`, the navigator it would build is not built: the sockets it was handed are put there."""
    err = io.StringIO()
    base = [v for i, v in enumerate(BASE) if module is generic_payload or "--name" not in (v, BASE[i - 1])]       # the navigator API takes no --name
    sys.argv = [module.__name__, *base, *extra]
    cls = "Payload" if module is generic_payload else "NavServer"
    real = getattr(module, cls)

    def build(sockets, *a, **kw):
        built.update(sockets)
        raise Built

    if built is not None:
        setattr(module, cls, build)
    with contextlib.redirect_stderr(err):
        try:
            module.main()
            return None, err.getvalue()
        except SystemExit as e:
            return e.code, err.getvalue()
        except Built:
            return None, err.getvalue()
        finally:
            setattr(module, cls, real)


for option in (["--nav-fix", "detour"], ["--recover-refusals"], ["--camera", "/x/c.sock"], ["--local-controller", "learned", "--model", "/x/m.onnx"]):
    code, err = refused(*option)
    check(f"{option[0]}: refused at the command line (exit 2), naming the option", code == 2 and option[0] in err, (code, err[-200:]))
# `--perception` (contract 1.13, RFC-0053 3.4): the socket of the perception process, only for a robot whose profile has one
ROBOTS = Path(__file__).resolve().parents[3] / "robots"
OAK, BASE_ROBOT = ROBOTS / "ev3-base-oak" / "profile.json", ROBOTS / "ev3-base" / "profile.json"
for module in (generic_payload, generic):
    code, err = refused("--perception", "/x/p.sock", "--profile", str(BASE_ROBOT), module=module)
    check(f"{module.__name__} --perception on a robot whose profile has no perception sensor: refused at the command line, naming both", code == 2 and "--perception" in err
          and "no perception" in err and "unrecognized" not in err, (code, err[-200:]))
    built = {}
    code, err = refused("--perception", "/x/p.sock", "--profile", str(OAK), module=module, built=built)
    check(f"{module.__name__} --perception on ev3-base-oak: taken, and handed on as a link of the navigator's", built.get("perception") == Path("/x/p.sock"), (built, code, err[-200:]))
    built = {}
    refused("--profile", str(OAK), module=module, built=built)
    check(f"{module.__name__} with no --perception: the links are the robot's and the depth's only, as before", set(built) == {"robot", "depth"}, built)
    code, err = refused("--perception", "/x/p.sock", "--profile", str(OAK), "--variant", "real", module=module)
    check(f"{module.__name__} --perception on the oak's real variant: refused, the block is the simulator's only (ADR-0028)", code == 2 and "no perception" in err, (code, err[-200:]))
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
