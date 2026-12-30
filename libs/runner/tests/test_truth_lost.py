"""A goal whose truth sampler stopped on the way has no verdict (two-places-ab, 2026-12-30: one read timed out, 15 s of truth for a drive of 205 s, and the record read as a sound run).
Run: cd libs/runner && uv run python tests/test_truth_lost.py"""

import sys
import time
import types

from outpost_runner.navapi import GoalWatch

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


def summary(error=None, rtf_low=None, sampled=True):
    sampler = types.SimpleNamespace(error=error, samples=299, clock=lambda: {"rtf": 1.0}, timing=dict) if sampled else None
    goal = types.SimpleNamespace(
        key="r/s/1", state="reached", broken=None, guard=None, not_enforced=[], sampler=sampler, clock=time, rtf_low=rtf_low, runner=types.SimpleNamespace(rtf_low=0.95, evaluator_scene=None),
        copy=types.SimpleNamespace(stats=dict), route={}, evaluator=None, navigator_profile=None, evaluator_truth={"available": True}, build=None, sensor_noise=None, map_record=None, part_summary=dict)
    return GoalWatch.summary(goal)


lost = summary(error="TimeoutError: timed out")
check("a sampler that stopped leaves the run with no verdict, and says why", lost["no_verdict"] == "truth_lost: TimeoutError: timed out", lost["no_verdict"])
check("a sampler that ran to the end changes nothing", summary()["no_verdict"] is None)
check("a slow simulator is still said first", summary(error="x", rtf_low={"rtf": 0.5})["no_verdict"].startswith("rtf_low: 0.5"))
check("a robot with no truth (a real one) is not a lost truth", summary(sampled=False)["no_verdict"] is None)
print("TRUTH LOST", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
