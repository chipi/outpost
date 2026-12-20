"""The lag guard (OPEN-ITEMS, "the simulated duck fails under load"): a challenge run whose navigator decided on a state older than the profile's
`anomalies.state_stale_s` has no verdict (`no_verdict` "lag: ..."), as a run under the real-time factor has (`rtf_low`): the simulator kept its time
while the navigator's input did not keep up, so the run says nothing of the navigator. A run under the limit keeps its verdict, and one that already
has none keeps its own reason. Pure functions; no simulator. Run: cd libs/runner && uv run python tests/test_challenge_lag.py"""

import json
import tempfile
from pathlib import Path

from outpost_runner import challenge
from runfile.profile import load_profile

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


FAILED = {"pass": False, "failed": ["stopped_by_guardrail: the state stream has been silent for 3.2 s, past 3 s"], "status": "stopped_by_guardrail"}
PASSED = {"pass": True, "failed": [], "status": "reached"}

late = challenge.lagged(FAILED, {"state_age_max_s": 14.05, "at_t": 17.4, "ticks": 184, "limit_s": 3.0})
check("must fail: a run whose state was 14.05 s old at a decision, past a limit of 3 s, has no verdict, its failures kept beside",
      late["pass"] is None and late["no_verdict"].startswith("lag: ") and "14.05" in late["no_verdict"] and late["failed"] == FAILED["failed"], late)
check("... a pass past the limit is no verdict too (the evaluation was as unreliable)", challenge.lagged(PASSED, {"state_age_max_s": 3.4, "limit_s": 3.0})["pass"] is None)
check("a run under the limit keeps its verdict, pass or fail", challenge.lagged(PASSED, {"state_age_max_s": 1.23, "limit_s": 3.0}) == PASSED
      and challenge.lagged(FAILED, {"state_age_max_s": 0.06, "limit_s": 3.0}) == FAILED)
check("... and one exactly at it (the limit is passed, not reached)", challenge.lagged(PASSED, {"state_age_max_s": 3.0, "limit_s": 3.0}) == PASSED)
check("a run with no lag recorded (an older navigator) or no limit (a profile with no anomalies block) keeps its verdict",
      challenge.lagged(FAILED, None) == FAILED and challenge.lagged(FAILED, {"state_age_max_s": 9.0, "limit_s": None}) == FAILED)
rtf = {**FAILED, "pass": None, "no_verdict": "rtf_low: 0.8 under 0.95"}
check("a run already without a verdict keeps its own reason", challenge.lagged(rtf, {"state_age_max_s": 9.0, "limit_s": 3.0}) == rtf)

# the run's lag is read from the navigator's rows, the file the navigator flushes row by row: a stall in its last rows is in it
tmp = Path(tempfile.mkdtemp(prefix="challenge-lag-"))
rows = [{"event": "calibration", "t": 0.0}, {"pose": [0, 0, 0], "t": 0.1, "state_age_s": 0.05}, {"pose": [0, 0, 0], "t": 5.2, "state_age_s": 5.03},
        {"event": "guardrail", "t": 5.2, "state_age_s": 99.0}, {"pose": [0, 0, 0], "t": 5.3, "state_age_s": 0.06}, {"pose": [0, 0, 0], "t": 5.4}]
(tmp / "ticks.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n" + '{"pose": [0, 0, 0], "t": 5.5, "state_a')
check("the lag is the largest age a tick row says, the run time of that row and how many said one (an event row's is not a tick's; a half row is skipped)",
      challenge.lag_of(tmp / "ticks.jsonl", 3.0) == {"state_age_max_s": 5.03, "at_t": 5.2, "ticks": 3, "limit_s": 3.0}, challenge.lag_of(tmp / "ticks.jsonl", 3.0))
(tmp / "old.jsonl").write_text(json.dumps({"pose": [0, 0, 0], "t": 0.1}) + "\n")
check("a run whose navigator wrote no age, or whose file is not there, has no lag", challenge.lag_of(tmp / "old.jsonl", 3.0) is None and challenge.lag_of(tmp / "none.jsonl", 3.0) is None)

# the limit is the profile's, never a constant here: the duck's number, and none for a profile with no anomalies block
REPO = Path(__file__).resolve().parents[3]
duck = load_profile(REPO / "robots/duck/profile.json", "sim")
check("the limit is the profile's anomalies.state_stale_s", challenge.lag_limit_s(duck) == duck.get("anomalies.state_stale_s") == 3.0, challenge.lag_limit_s(duck))
nxt = load_profile(REPO / "robots/nxt-shooterbot/profile.json", "sim")
check("... a profile with no such block gives none", nxt.get("anomalies") is None and challenge.lag_limit_s(nxt) is None, nxt.get("anomalies"))

print("CHALLENGE LAG", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
