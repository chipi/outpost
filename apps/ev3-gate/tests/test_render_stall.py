"""A render that stalls must not stall the gate (the robotics lab's review of 2026-12-26): the render thread answers a caller within a timeout, abandons a thread that hung for a fresh one (three times, then "restart the gate"),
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
check("the thread that hung is abandoned: the next call is served by a fresh thread (a new renderer) at once, though the old one is still stuck", t.call(lambda r: threading.current_thread().name, 2.0) == "render"
      and time.monotonic() - t0 < 1.0 and made.count("render") == 2, (made, time.monotonic() - t0))
release.set()
time.sleep(0.2)
check("when the abandoned thread comes back from the driver it ends (its renderer closed), and the fresh one goes on", made.count("closed") == 1 and t.call(lambda r: 3, 2.0) == 3, made)

# a renderer that hangs once and then works: render_failed once, then success
tries = []


class Once:
    def __init__(self):
        tries.append(1)
        if len(tries) == 1:
            threading.Event().wait(30)             # the first renderer's construction never returns


t3 = RenderThread(Once)
try:
    t3.call(lambda r: 1, 0.3)
    once = None
except RenderFailed as exc:
    once = str(exc)
check("a renderer that hangs once and then works: RenderFailed once (at its timeout)...", once is not None and "did not answer" in once, once)
check("... and then success, from a new thread and a new renderer", t3.call(lambda r: 5, 2.0) == 5 and len(tries) == 2, tries)

# the cap: a driver that hangs every time
t4 = RenderThread(lambda: threading.Event().wait(30))
told = []
for n in range(4):
    try:
        t4.call(lambda r: 1, 0.2)
    except RenderFailed as exc:
        told.append(str(exc))
t0 = time.monotonic()
try:
    t4.call(lambda r: 1, 5.0)
    capped = None
except RenderFailed as exc:
    capped = str(exc)
check("a driver that hangs every time: each call fails at its timeout, the first three threads are replaced and, after the fourth hang, every call says `restart the gate` at once, without a thread",
      all("did not answer" in x for x in told) and capped is not None and "restart the gate" in capped and time.monotonic() - t0 < 0.2, (told, capped))

before = made.count("render")
t._jobs.put(None)               # the thread ends, as one that died would
time.sleep(0.2)
check("a thread that died is rebuilt by the next call (a new renderer, in a new thread)", t.call(lambda r: threading.current_thread().is_alive(), 2.0) is True and made.count("render") == before + 1, made)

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
stuck, hangs = threading.Event(), []


class FakeRenderer:
    """What a renderer gives after the driver recovers: a frame of the camera's size (no OpenGL needed)."""

    data = None

    def render(self, camera):
        import numpy as np
        return np.zeros((camera.height, camera.width, 3), dtype=np.uint8), np.ones((camera.height, camera.width), dtype=np.float32)

    def close(self):
        pass


def make():
    hangs.append(1)
    if len(hangs) == 1:
        stuck.wait(30)                                 # the first renderer's construction never returns: a GL driver that hangs
    return FakeRenderer()


hw._render = RenderThread(make)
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
again = hw.sim_render()
check("the next render is served by a fresh thread and gives a frame (the first hung once and the gate did not need a restart), and the world still answers",
      again["width"] == 640 and again["height"] == 480 and len(again["rgb"]) > 0 and time.monotonic() - t0 < 1.5 and hw.sim_truth()["z"] > 0 and len(hangs) == 2, (time.monotonic() - t0, len(hangs)))
stuck.set()
finish("test_render_stall")
