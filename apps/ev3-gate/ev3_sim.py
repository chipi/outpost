"""The EV3's gate on a simulated brick (LEGO-V1 step 2, RFC-0037; ADR-0040 decisions 8 and 10), for the workstation only.

The brick's program (ev3_gate.py, loaded from beside this file) runs unchanged on ev3_sim_mujoco.MujocoHardware: the lease, the 0.6 s deadman
and the 15 cm stop are the brick's own. What only a simulator has, the world's truth, is not on the gate's port: this program serves it on
a port of its own over HTTP, as nxt-web serves the NXT's, so a navigator that holds the gate cannot read it and the referee counts the
connections to it (ADR-0022):

| request | answers |
| --- | --- |
| `GET /api/sim/truth` | `{wall_ns, pose: [x, y, yaw], z, sim_time}`, the chassis pose and height from the world, and its own time in seconds; the shape of nxt-web's |
| `GET /api/sim/geometry` | `{sprocket_diameter_m, track_width_m}`, what the model's tachos imply (measured on first use, a few seconds) |
| `GET /api/sim/posture` | `{wall_ns, sim_time, z, pitch_deg, roll_deg, peak, touching, off_floor_longest_s, static}`: the chassis's tilt, its peaks and each drive element's floor contact since the first read, and the centre of mass and tipping lines (RFC-0039 R7, the payload check) |
| `GET /api/sim/render` | `{wall_ns, pose, z, width, height, rgb, depth, camera}`, the depth camera's RGB and depth with the pose of the same instant (RFC-0039's revision of 2026-12-25); 404 `no_camera` for a robot whose profile declares none, 500 `render_failed`; this and `/api/sim/posture` are served only with $OUTPOST_TRUTH_TOKEN set (403 `token_required` without) |

Both are read-only and need no lease. Run it under nxt-web's interpreter (MuJoCo and outpost_mujoco are in its venv): it prints
`ev3-sim truth on HOST:PORT` and then the gate's own `ev3-gate listening on HOST:PORT`, each with the port it got (0 picks a free one).
"""

import argparse
import importlib.util
import hmac
import json
import math
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLOCK_UP_S = 2.0             # as the NXT's: a stepped clock runs this long by itself, for the first samples, and then stands until a goal
CLOCK_LIMIT_S = 90.0         # real seconds without a turn that end a stepped run: over the 60 s a vision model may take for one answer


def load_gate(path=None):
    """The brick's program, loaded by path: the program is a script for another machine and is not installed anywhere."""
    path = Path(path) if path else HERE / "ev3_gate.py"
    spec = importlib.util.spec_from_file_location("ev3_gate", str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules["ev3_gate"] = module
    spec.loader.exec_module(module)
    return module


TRUTH_TOKEN_ENV = "OUTPOST_TRUTH_TOKEN"
TOKEN_REQUIRED = ("/api/sim/render", "/api/sim/posture")        # served only with a token set, whatever else the port allows


def truth_server(hardware, host, port):
    """With $OUTPOST_TRUTH_TOKEN set (the host service sets it, per `up`; never an argument), a request without `Authorization: Bearer <token>` is 401: the token
    is the referee's, and a navigator that finds the port still cannot read it (ADR-0022)."""
    token = os.environ.get(TRUTH_TOKEN_ENV)

    class Handler(BaseHTTPRequestHandler):
        def send(self, status, answer):
            body = json.dumps(answer).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path in TOKEN_REQUIRED and not token:
                # a render and a posture are only for the referee and the image face, which hold the token the host service made: with none set (a gate started by hand) they are not served
                self.send(403, {"error": "token_required"})
                return
            if token and not hmac.compare_digest((self.headers.get("Authorization") or "").replace("Bearer ", "", 1).encode(), token.encode()):
                body = json.dumps({"error": "unauthorized"}).encode()
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            reads = {"/api/sim/truth": hardware.sim_truth, "/api/sim/geometry": hardware.sim_geometry}
            if hasattr(hardware, "sim_render"):
                reads["/api/sim/render"] = hardware.sim_render
            if hasattr(hardware, "sim_posture"):
                reads["/api/sim/posture"] = hardware.sim_posture
            read = reads.get(path)
            status = 200 if read else 404
            try:
                answer = read() if read else {"error": "not found"}
            except getattr(hardware, "NoCamera", ()) as exc:   # a robot with no camera: said, not a server error
                status, answer = 404, {"error": str(exc)}
            except getattr(hardware, "RenderFailed", ()) as exc:      # a render that did not come (a stalled or lost GL context): the image face says render_failed
                status, answer = 500, {"error": "render_failed", "detail": str(exc)}
            except Exception as exc:                    # any other read that failed is that read's: never a render's
                status, answer = 500, {"error": "internal", "detail": "{}: {}".format(type(exc).__name__, exc)}
            self.send(status, answer)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server


def main(argv=None):
    ap = argparse.ArgumentParser(description="The EV3's gate program on a MuJoCo brick, and the world's truth on a port of its own")
    ap.add_argument("--model", required=True, metavar="ROBOT_XML", help="the robot's MuJoCo model, e.g. robots/ev3-base/robot.xml")
    ap.add_argument("--profile", metavar="PROFILE_JSON", help="the robot's profile: its range sensor, footprint and locomotion (and a kit's payload and camera) are the world's numbers "
                    "(default: profile.json beside the model, which is the model's own robot: a model reached through a symlink, a kit variant's, is not, and needs this)")
    ap.add_argument("--world", metavar="SCENE_JSON", help="the scene's boxes and bounds (default: a bare floor)")
    ap.add_argument("--start", nargs=3, type=float, metavar=("X", "Y", "YAW_DEG"), default=(0.0, 0.0, 0.0), help="the start pose, metres and degrees")
    ap.add_argument("--host", default="127.0.0.1", help="the address both ports listen on (no authentication)")
    ap.add_argument("--port", type=int, default=8001, help="the gate's port")
    ap.add_argument("--truth-port", type=int, required=True, help="the truth's HTTP port")
    ap.add_argument("--takeover", action="append", default=[], metavar="NAME", help="a client name that may take the lease over (repeatable)")
    ap.add_argument("--clock", type=Path, metavar="SOCK", help="a stepped run (RFC-0062): the simulated world's clock is everyone's, served on this Unix socket for the connector, "
                    "the navigator and the referee; it stands still between goals")
    args = ap.parse_args(argv)
    gate = load_gate()
    timing = {}
    if args.clock:
        from runfile import clock, steppedclock

        clock.use(steppedclock.SteppedClock(idle_after_s=CLOCK_UP_S, limit_s=CLOCK_LIMIT_S))
        for name in (steppedclock.CONNECTOR, "gate-watchdog"):      # before the clock can be reached: time starts when both are there, not at a moment the machine chose
            clock.current().expect(name)
        steppedclock.serve(args.clock, clock.current())
        timing = {"clock": clock.time.monotonic, "wall": clock.time.time, "wait": clock.time.sleep,
                  "thread": lambda name, target, args: clock.thread(name, target, args, expected=True)}
    import ev3_sim_mujoco       # nxt-web's venv: MuJoCo and outpost_mujoco

    us_port = None
    try:
        profile = None if not args.profile else ev3_sim_mujoco.load_profile(args.profile, "sim")
        params = None if profile is None else ev3_sim_mujoco.WorldParams.from_profile(profile)
        us_port = ev3_sim_mujoco.range_port(profile)
    except (OSError, ValueError) as exc:
        ap.error("--profile {}: {}".format(args.profile, exc))
    hardware = ev3_sim_mujoco.MujocoHardware(args.model, args.world, (args.start[0], args.start[1], math.radians(args.start[2])), params=params, us_port=us_port)
    server = truth_server(hardware, args.host, args.truth_port)
    threading.Thread(target=server.serve_forever, name="truth", daemon=True).start()
    sys.stdout.write("ev3-sim truth on {}:{}\n".format(args.host, server.server_address[1]))
    sys.stdout.flush()
    gate.serve(hardware, args.host, args.port, args.takeover, " (MuJoCo simulation)", **timing)


if __name__ == "__main__":
    main()
