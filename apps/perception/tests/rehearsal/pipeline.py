"""oracle -> the real perception process code -> detections -> the real perception_check -> a score, with no simulator, no lock and no GL.

The real code run here: `outpost_perception.ask.Asker` (the process's one ask), `imageclient` over a Unix socket, `outpost_modelgate.Gateway` and its adapter (the wire the model speaks), `convert`,
`record.Recording`, and `outpost_runner.perceptioncheck.check` on a `runfile.truthcopy.TruthLog`. The stand-in is the face (`RehearsalFace`: a frame is its pose as bytes, and a depth image cast by the
oracle's own ray tracer) and the model (`oracle.Oracle` behind the gateway library's fake provider on 127.0.0.1). No paid call, no key.
"""

import contextlib
import dataclasses
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))        # apps/perception/tests: rig
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[3] / "libs" / "runner" / "src"))      # outpost_runner: perceptioncheck (the perception venv has no runner; its imports are runfile's)

import base64  # noqa: E402
import struct  # noqa: E402

import oracle as oracle_mod  # noqa: E402
import world  # noqa: E402
from outpost_modelgate import Gateway  # noqa: E402
from outpost_perception import ask, config, record  # noqa: E402
from outpost_runner import perceptioncheck  # noqa: E402
from rig import HEIGHT, INTRINSICS, T0, WIDTH, Face, fakes, scratch  # noqa: E402
from runfile import mcapio, modelcallmsg, perceptionmsg  # noqa: E402
from runfile.truthcopy import TruthLog  # noqa: E402

PERIOD_NS = 3_000_000_000


class Track:
    """A robot's path as keyframes (t_ns, (x, y, yaw)), yaw unwrapped, linear in between: where it was at any instant."""

    def __init__(self, keys):
        self.keys = sorted(keys)

    def pose_at(self, t_ns: int) -> tuple:
        k = self.keys
        if t_ns <= k[0][0]:
            return tuple(k[0][1])
        for (t0, p0), (t1, p1) in zip(k, k[1:]):
            if t0 <= t_ns <= t1:
                a = (t_ns - t0) / (t1 - t0)
                return tuple(p0[i] + a * (p1[i] - p0[i]) for i in range(3))
        return tuple(k[-1][1])

    def truth_log(self, hz: float | None, captures_ns: list) -> TruthLog:
        """The referee's truth log: a sample every 1/hz from before the first capture to after the last (the sampler's 20 Hz), or, with hz None, one at each capture instant (no timing error)."""
        log = TruthLog()
        if hz is None:
            times = list(captures_ns)
        else:
            step = int(1e9 / hz)
            times = list(range(captures_ns[0] - 40 * step, captures_ns[-1] + 40 * step, step))      # 2 s either side: a lookup at an answer's instant is still in the log
        for t in times:
            log.add(t, self.pose_at(t))
        return log


class RehearsalFace(Face):
    """The image socket with a frame per capture the test planned: the frame's bytes name its pose (registered in `frames`), its depth is the oracle's ray cast of the scene from that pose."""

    def __init__(self, path, captures, frames, camera, solids, centres_of):
        super().__init__(path)
        self.captures, self.frames, self.camera, self.solids, self.centres_of = captures, frames, camera, solids, centres_of

    def answer(self, method):
        if method != "camera.image":
            return super().answer(method)
        self.calls += 1
        t_ns, pose = self.captures[self.calls - 1]
        png = b"\x89PNG\r\n\x1a\n" + f"rehearsal frame {self.calls} at {pose}".encode()
        self.frames.add(png, pose, t_ns)
        depth = self.camera and oracle_mod.depth_patches(self.camera, pose, self.solids, self.centres_of(pose))
        frame = {"id": f"oak-{self.calls:06d}", "width": WIDTH, "height": HEIGHT, "encoding": "png", "data": base64.b64encode(png).decode(), "captured_at_ns": t_ns, "origin": "sim"}
        return {"status": "answer", "frame": frame, "intrinsics": dict(INTRINSICS),
                "depth": {"width": WIDTH, "height": HEIGHT, "encoding": "uint16-mm", "data": base64.b64encode(depth).decode(), "impairment": {"applied": False, "preset": None}}}


def read(path):
    got = mcapio.PartFollower(Path(path)).poll()
    return ([modelcallmsg.decode_record(g[4]) for g in got if g[0].endswith("/calls")], [perceptionmsg.decode_record(g[4]) for g in got if g[0].endswith("/answers")])


def run(track: Track, capture_ns: list, variant=None, profile_edit=None, truth_hz=None, latency_s: float = 1.6, mutations=(), segment=None, coords="yx1000", with_depth=True, world_pitch_deg=0.0) -> dict:
    """One goal's worth of asks over `track`, a frame at each of `capture_ns`; the score of the real check. `mutations` are context managers (see mutations.py) entered around the code under test."""
    data = world.profile_data(profile_edit)
    cfg = config.from_profile(data)
    if segment:
        cfg = dataclasses.replace(cfg, segment=segment)
    camera = oracle_mod.Camera.from_profile(data)
    if world_pitch_deg:      # the camera the world really has differs from the profile's stated mount (a chassis that rests tilted): the oracle sees the world's, the code under test has the profile's
        camera = dataclasses.replace(camera, mount={**camera.mount, "pitch_deg": camera.mount["pitch_deg"] + world_pitch_deg})
    objects = world.objects()
    furniture, cubes = oracle_mod.solids_of(world.boxes(), objects)
    frames = oracle_mod.Frames()
    model = oracle_mod.Oracle(camera, world.boxes(), objects, frames.pose_of, variant)
    tmp = scratch("rh-")
    captures = [(t, track.pose_at(t)) for t in capture_ns]
    face = RehearsalFace(tmp / "f.sock", captures, frames, camera if with_depth else None, furniture + cubes, lambda pose: model.depth_centres(pose, cfg.segment))
    provider = fakes.FakeProvider(model.respond)
    recording = record.Recording(tmp / "rec", cfg.segment)
    recording.start()
    now = [0]
    with contextlib.ExitStack() as stack:
        for m in mutations:
            stack.enter_context(m)
        asker = ask.Asker(cfg, tmp / "f.sock", Gateway(fakes.registry(provider.url, coords=coords)), fakes.KEY, recording, clock_ns=lambda: now[0])
        for t, _ in captures:
            now[0] = t + int(latency_s * 1e9)
            asker.ask_once()
        recording.stop()
        truth = track.truth_log(truth_hz, capture_ns)
        report = perceptioncheck.check(recording.path, truth, objects, data)
    calls, answers = read(recording.path)
    face.close()
    provider.close()
    return {"check": report, "answers": answers, "calls": calls, "oracle": model, "captures": captures, "cfg": cfg, "camera": camera}


def errors_of(result: dict) -> list:
    """Every matched detection's error in metres, with the answer's seq and the object, from the check's own rows."""
    return [(row["seq"], m["object"], m["error_m"]) for row in result["check"]["per_answer"] for m in row.get("matches", []) if "error_m" in m]


def score(result: dict) -> dict:
    c = result["check"]
    errs = [e for _, _, e in errors_of(result)]
    return {"state": c["state"], "answers": c["answers"], "placed": c["answers_placed"], "detections": c["detections"], "matched": c["matched"], "false": c["false_detections"],
            "missed": c["missed"], "median": (c["match_error_m"] or {}).get("median"), "max": (c["match_error_m"] or {}).get("max"), "errors": errs}
