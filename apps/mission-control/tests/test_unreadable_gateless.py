"""A robot whose file could not be read has no gate and no lease (RFC-0044): a lease number there would be a robot value with no robot behind it. It is still
listed, with its detail and its reason; STOP is accepted and not confirmed, a goal is the offline answer, a lock or a takeover is refused cleanly (503
robot_unreadable), and nothing answers with a crash.
Run: cd apps/mission-control && uv run python tests/test_unreadable_gateless.py"""

from common import Clock, check, finish, run_for

from mission_control.core import MissionControl

from mission_control.errors import ApiError
from mission_control.robots import unreadable_config

REASON = "the registration folder is not mounted"
clock = Clock()
cfg = unreadable_config("lost-1", REASON)
check("an unreadable robot's config holds no lease, no deadman and nobody who may take over (no robot behind them)",
      cfg.lease_s is None and cfg.takeover == [] and cfg.control == {}, (cfg.lease_s, cfg.takeover, cfg.control))

mc = MissionControl([cfg], clock=clock, wall=clock)
run_for(mc, clock, 1.0)
rt = mc.robots["lost-1"]
check("it has no gate to take a lease on: the null gate, with no lease_s", type(rt.gate).__name__ == "NoGate" and not hasattr(rt.gate, "lease_s"))

listed = {r["id"]: r for r in mc.list_robots()}
check("it is listed, offline, with its reason", "lost-1" in listed and listed["lost-1"]["online"] is False and REASON in listed["lost-1"]["offline_reason"], listed.get("lost-1"))
detail = mc.get_robot("lost-1")
check("its detail answers: the reason, an empty control block, nobody holding a lock",
      REASON in detail["offline_reason"] and detail["control"] == {} and detail["lock"].get("holder") is None, detail)


def refusal(fn, *a, **kw):
    try:
        fn(*a, **kw)
    except ApiError as exc:
        return exc
    except Exception as exc:        # a crash is the failure this test is for
        return exc
    return None


stop = mc.robot("lost-1").stop("operator")
check("STOP is accepted and not confirmed, never raised", stop["confirmed"] is False and stop["online"] is False, stop)
err = refusal(mc.run_adhoc, {"goal": {"kind": "point", "params": {"x": 1.0, "y": 0.0}}, "robots": ["lost-1"]})
check("a goal is the offline answer, nothing queued", isinstance(err, ApiError) and err.code == "robot_offline", repr(err))
err = refusal(mc.robot("lost-1").acquire, "operator", takeover=True)
check("a takeover is refused cleanly: 503 robot_unreadable, with the reason", isinstance(err, ApiError) and err.status == 503 and err.code == "robot_unreadable"
      and REASON in str(err), repr(err))
err = refusal(mc.robot("lost-1").acquire, "operator")
check("so is a lock", isinstance(err, ApiError) and err.code == "robot_unreadable", repr(err))
err = refusal(mc.robot("lost-1").renew, "no-such-session")
check("a renew of a session it never had is the usual no_lease", isinstance(err, ApiError) and err.code == "no_lease", repr(err))
run_for(mc, clock, 2.0)
check("ticking on does not crash it", mc.robots["lost-1"].online() is False)

finish("test_unreadable_gateless")
