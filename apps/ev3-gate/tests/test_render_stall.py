"""A render that stalls must not stall the gate (the robotics lab's review of 2026-12-26): the render thread answers a caller within a timeout and fails the calls that come while it is stuck,
a thread that died is rebuilt, `close` fails the jobs still queued, and on a gate with a camera a render that never comes leaves the drive, the brake, the read and the truth as fast as
ever (the lock is let go before the drawing). The renderer here is a stand-in that blocks: no OpenGL is needed. The hardware half builds the oak's world (MuJoCo, the meshes) and
SKIPs without them.
Run: make test-gate ROBOT=ev3-base, or robots/nxt-shooterbot/.venv/bin/python apps/ev3-gate/tests/test_render_stall.py"""

import sys
import threading
import time
from pathlib import Path

from ev3test import check, finish

REPO = Path(__file__).resolve().parents[3]
try:
    import mujoco  # noqa: F401
except ImportError:
    print("SKIP the render stall: this interpreter has no mujoco (nxt-web's venv does: make sync-gate)")
    sys.exit(0)
import ev3_sim_mujoco  # noqa: E402
from ev3_sim_mujoco import RenderFailed, RenderThread  # noqa: E402

# ---- the render thread alone ------------------------------------------------------------------------------------------------------------------------------------------------------
made = []
release = threading.Event()


class Renderer:
    def __init__(self):
        made.append(threading.current_thread().name)

    def close(self):
        made.append("closed")


t = RenderThread(Renderer)
check("a job runs in the render thread, which makes the renderer once, in itself", t.call(lambda r: threading.current_thread().name, 2.0) == "render" and t.call(lambda r: 7, 2.0) == 7 and made == ["render"], made)
try:
    t.call(lambda r: 1 / 0, 2.0)
    raised = None
except RenderFailed as exc:
    raised = str(exc)
check("a renderer that raises is RenderFailed with its words, not a hang or a bare ZeroDivisionError", raised is not None and "ZeroDivisionError" in raised, raised)

t0 = time.monotonic()
try:
    t.call(lambda r: release.wait(30), 0.4)
    first = None
except RenderFailed as exc:
    first = str(exc)
check("a render that does not answer in its timeout is RenderFailed at the timeout (0.4 s), not a wait for ever", first is not None and "did not answer" in first and 0.35 < time.monotonic() - t0 < 1.5, (first, time.monotonic() - t0))
t0 = time.monotonic()
try:
    t.call(lambda r: 2, 5.0)
    second = None
except RenderFailed as exc:
    second = str(exc)
check("while it is stuck the next call fails at once (not queued behind it, not another timeout): stalled", second is not None and "stalled" in second and time.monotonic() - t0 < 0.2, (second, time.monotonic() - t0))
release.set()
time.sleep(0.2)
check("when the stuck job ends the thread serves again", t.call(lambda r: 3, 2.0) == 3)

t._jobs.put(None)               # the thread ends, as one that died would
time.sleep(0.2)
check("a thread that died is rebuilt by the next call (a new renderer, in a new thread)", t.call(lambda r: threading.current_thread().is_alive(), 2.0) is True and made.count("render") == 2, made)

def _try(thread, fn, timeout):
    try:
        return thread.call(fn, timeout)
    except RenderFailed as exc:
        return "RenderFailed: " + str(exc)


hold, queued = threading.Event(), {}
t2 = RenderThread(Renderer)
threading.Thread(target=lambda: queued.setdefault("first", _try(t2, lambda r: hold.wait(30), 3.0)), daemon=True).start()


time.sleep(0.3)
waiter = threading.Thread(target=lambda: queued.setdefault("second", _try(t2, lambda r: 9, 20.0)), daemon=True)
waiter.start()
time.sleep(0.3)
t0 = time.monotonic()
t2.close()
waiter.join(3.0)
check("close fails a job still queued (its caller is told, within a moment, and does not wait out its 20 s)", not waiter.is_alive() and "closed" in str(queued.get("second")) and time.monotonic() - t0 < 4.0, (queued, time.monotonic() - t0))
check("and a call after close is refused", _try(t2, lambda r: 1, 1.0).startswith("RenderFailed") and "closed" in _try(t2, lambda r: 1, 1.0))
hold.set()

# ---- a gate with a camera: a render that never comes does not hold the lock ----------------------------------------------------------------------------------------------------------
OAK = REPO / "robots" / "ev3-base-oak"
XML = (OAK / "robot.xml").resolve()
if not (XML.parent / "meshes" / "chassis_collision.stl").is_file():
    print("SKIP the gate half: no meshes (make ldraw-fetch build-robot ROBOT=lego builds them)")
    finish("test_render_stall")
    sys.exit(0)
from runfile.profile import load_profile  # noqa: E402

profile = load_profile(OAK / "profile.json", "sim")
hw = ev3_sim_mujoco.MujocoHardware(XML, params=ev3_sim_mujoco.WorldParams.from_profile(profile), us_port="4")
stuck = threading.Event()
hw._render = RenderThread(lambda: (stuck.wait(30), None)[1])            # a renderer whose construction never returns: a GL driver that hangs
ev3_sim_mujoco.RENDER_TIMEOUT_S = 2.0
out = {}


def ask():
    t0 = time.monotonic()
    try:
        hw.sim_render()
        out["render"] = ("answered", time.monotonic() - t0)
    except RenderFailed as exc:
        out["render"] = (str(exc), time.monotonic() - t0)


asker = threading.Thread(target=ask, daemon=True)
asker.start()
time.sleep(0.5)


def timed(fn, *args):
    t0 = time.monotonic()
    fn(*args)
    return time.monotonic() - t0


slow = {name: timed(fn, *args) for name, fn, args in (("set_duty", hw.set_duty, (40, 40)), ("read", hw.read, ()), ("sim_truth", hw.sim_truth, ()), ("sim_posture", hw.sim_posture, ()),
                                                      ("brake", hw.brake, ()))}
check("with a render stuck in the GL driver the drive, the read, the truth, the posture and the brake each answer within 0.25 s (the lock is not held for the drawing)", max(slow.values()) < 0.25, slow)
asker.join(6.0)
check("the render's own caller is told RenderFailed at the timeout (2 s)", "did not answer" in out.get("render", ("",))[0] and 1.8 < out["render"][1] < 3.5, out)
t0 = time.monotonic()
try:
    hw.sim_render()
    again = None
except RenderFailed as exc:
    again = str(exc)
check("and the next render fails at once while the thread is stuck, and the world still answers", again is not None and time.monotonic() - t0 < 0.5 and hw.sim_truth()["z"] > 0, (again, time.monotonic() - t0))
stuck.set()
finish("test_render_stall")
