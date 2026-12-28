"""runfile.decision: the rule that says better, worse or not shown (RFC-0059 section 4.2)."""

import itertools
import random
import sys
from fractions import Fraction
from math import comb
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from helpers import Checks  # noqa: E402
from runfile import decision  # noqa: E402

check = Checks("DECISION")
OFF = {"applied": False, "seed": None, "source": None}
DS = {"name": "rooms", "rev": 1, "sha256": "a" * 64}


def ev(shares, n=1, dataset=DS, **run):
    """An evaluation of one test: shares[i] of scene i's n runs passed."""
    rows = [{"seed": s, "verdict": "pass" if k <= got else "fail", "rtf": 1.0, "sensor_noise": OFF, **({"repeat": k} if n > 1 else {}), **run} for s, got in enumerate(shares) for k in range(1, n + 1)]
    rows = [{k: v for k, v in r.items() if v is not ...} for r in rows]      # `...`: the row has no such key, as an older run's
    return {"state": "complete", "dataset": dataset, "items": [{"id": "t", "robot": "duck", "seeds": list(range(len(shares))), "band": 0, "runs": rows, **({"runs_per_seed": n} if n > 1 else {})}]}


def brute(diffs):
    seen = abs(sum(diffs))
    sums = [abs(sum(s * d for s, d in zip(signs, diffs))) for signs in itertools.product((1, -1), repeat=len(diffs))]
    return Fraction(sum(x >= seen for x in sums), len(sums))


rnd = random.Random(1)
cases = [[rnd.randint(-3, 3) for _ in range(rnd.randint(1, 10))] for _ in range(200)]
check("the chance is the one counted over every way to flip the signs, 200 cases", all(decision.sign_flip(c) == brute(c) for c in cases))
sign = lambda w, x: min(Fraction(1), Fraction(2 * sum(comb(w + x, k) for k in range(max(w, x), w + x + 1)), 2 ** (w + x)))      # noqa: E731
check("with one run a scene it is the exact sign test", all(decision.sign_flip([1] * w + [-1] * x + [0] * 5) == sign(w, x) for w in range(12) for x in range(12) if w + x))
need = {n: next(w - (n - w) for w in range(n // 2, n + 1) if decision.sign_flip([1] * w + [-1] * (n - w)) <= Fraction(1, 20)) for n in range(6, 27, 2)}
check("the wins needed over losses are RFC-0059's table", need == {6: 6, 8: 8, 10: 8, 12: 8, 14: 10, 16: 10, 18: 10, 20: 10, 22: 12, 24: 12, 26: 12}, need)
check("nothing differs: 1, and a set of a thousand scenes is still exact", decision.sign_flip([0] * 9) == 1 and decision.sign_flip([3, -2, 1, 1] * 250) > 0)
for bad in ([0.5], [True]):
    try:
        decision.sign_flip(bad)
        check("a difference that is no whole number of passes is refused", False, bad)
    except ValueError:
        check("a difference that is no whole number of passes is refused", True)

base = [0, 1, 2, 3] * 10
up = decision.decide(ev(base, 3), ev([min(3, b + 1) for b in base], 3))
check("a planted gain is found: better, with the counts", up["verdict"] == "better" and up["p"] < 1e-6 and up["up"] == 30 and up["down"] == 0 and up["level_scenes"] == 10
      and up["passes"] == {"baseline": 60, "candidate": 90, "of": 120} and up["scenes"] == 40 and up["runs_per_scene"] == 3, up)
check("the same the other way round is worse, at the same p", (d := decision.decide(ev([min(3, b + 1) for b in base], 3), ev(base, 3)))["verdict"] == "worse" and d["p"] == up["p"], d)
found = 0
for _ in range(400):
    share = [rnd.random() for _ in range(40)]
    a, b = ([sum(rnd.random() < s for _ in range(3)) for s in share] for _ in range(2))
    found += decision.decide(ev(a, 3), ev(b, 3))["verdict"] != "not_shown"
check("a planted null is called a difference in no more than about 1 of 20 (400 sets)", found <= 32, found)

six = decision.decide(ev([0] * 6 + [1] * 4), ev([1] * 10))
check("6 wins and no loss of 10: better at 0.05 (p 0.03125); at 0.05 / 2 not shown", six["verdict"] == "better" and six["p"] == 0.03125
      and decision.decide(ev([0] * 6 + [1] * 4), ev([1] * 10), readings=2)["verdict"] == "not_shown", six)
same = decision.decide(ev([1, 0, 1]), ev([1, 0, 1]))
check("no difference is `not_shown`, never equal", same["verdict"] == "not_shown" and same["p"] == 1.0 and same["level_scenes"] == 3, same)

gap = ev([1] * 10)
gap["items"][0]["runs"][3] |= {"verdict": "no_verdict", "no_verdict": "rtf_low: 0.8", "rtf": 0.8}
gap["items"][0]["runs"][4]["redone"] = [{"seed": 4, "verdict": "no_verdict"}]
got = decision.decide(ev([0] * 10), gap)
check("a run that is not judged: no verdict and no p, the run named, the redone counted by side", got["verdict"] is None and got["p"] is None and got["passes"] is None and "1 of 20" in got["why"]
      and got["open"] == [{"side": "candidate", "item": "t", "seed": 3, "repeat": 1, "why": "rtf_low: 0.8"}] and got["redone"] == {"baseline": 0, "candidate": 1}, got)
slow = decision.decide(ev([0] * 10, rtf=0.94), ev([1] * 10))
check("a judged run of a simulator under 0.95 of real time is not sound", slow["verdict"] is None and len(slow["open"]) == 10 and slow["open"][0]["side"] == "baseline", slow["why"])
old = decision.decide(ev([0] * 10, rtf=None), ev([1] * 10))
check("a record with no real-time factor is read, and says so", old["verdict"] == "better" and old["rtf_not_recorded"] == {"baseline": 10, "candidate": 0}, old)
refused = decision.decide(ev([1] * 8), ev([0] * 8, verdict="refused"))
check("a refused run is a judged no", refused["verdict"] == "worse", refused)

noisy = ev([1] * 8)
noisy["items"][0]["depth_impairment"] = True
fewer = ev([1] * 8)
fewer["items"][0]["id"] = "other"
robot = ev([1] * 8)
robot["items"][0]["robot"] = "ev3"
for what, other in (("another robot", robot), ("another set", ev([1] * 8, dataset={**DS, "sha256": "b" * 64})), ("another test", fewer), ("the noise on in one", noisy), ("more runs a scene in one", ev([1] * 8, 3))):
    r = decision.decide(ev([0] * 8), other)
    check(f"{what}: no verdict, and why", r["verdict"] is None and r["why"] and r["p"] is None, r["why"])
for state in ("running", "interrupted", None):
    part = {**ev([1] * 8), "state": state}
    r = decision.decide({**ev([0] * 8), "state": state}, part)
    check(f"an evaluation that is {state or 'not marked as complete'} gets no verdict: its record holds only the tests played so far", r["verdict"] is None and "the candidate is" in r["why"], r["why"])
for sel in ({"only": ["t"], "seeds": None}, {"only": [], "seeds": 3}):
    r = decision.decide({**ev([0] * 8), "selection": sel}, {**ev([1] * 8), "selection": sel})
    check(f"a part of the set gets no verdict ({sel})", r["verdict"] is None and "only a part" in r["why"], r["why"])
check("a whole set is judged", decision.decide({**ev([0] * 8), "selection": {"only": [], "seeds": None}}, ev([1] * 8))["verdict"] == "better")
check("a project's own level is used", decision.judge([1] * 6, 1, 0.01)["verdict"] == "not_shown" and decision.judge([1] * 6)["verdict"] == "better")
for field, value in (("env", "x"), ("challenge", 3)):
    other = ev([1] * 8)
    other["items"][0][field] = value
    check(f"another {field} under the same name is not played alike", decision.decide(ev([0] * 8), other)["verdict"] is None)
on = lambda s: {"applied": True, "seed": s, "source": "option"}      # noqa: E731
build = lambda tail: {"sensor_noise": ..., "build": f"brain@a+ctrl@rules@1+walker@b+sim@c+tof@{tail}"}      # noqa: E731
for what, a, b, verdict in (("on in both with the same seed", {"sensor_noise": on(1)}, {"sensor_noise": on(1)}, "better"), ("on in one, though the set says nothing", {}, {"sensor_noise": on(1)}, None),
                            ("on in both with another seed", {"sensor_noise": on(1)}, {"sensor_noise": on(2)}, None), ("an older run's build says off", build("off-s0"), {}, "better"),
                            ("an older run's build says on", build("nvidia-s1"), {}, None), ("an older run's build and the field agree", build("nvidia-s1"), {"sensor_noise": on(1)}, "better"),
                            ("a run could not tell, and its build says off", {**build("off-s0"), "sensor_noise": None}, {}, None), ("a run says nothing", {"sensor_noise": ...}, {}, None), ("a build that could not tell", build("unknown-s0"), {}, None)):
    r = decision.decide(ev([0] * 8, **a), ev([1] * 8, **b))
    check(f"the sensor's noise: {what}", r["verdict"] == verdict and (verdict or r["why"]), (r["verdict"], r["why"]))
check("a run that does not say is not read as off: the reason says so", "do not say" in decision.decide(ev([0] * 8, sensor_noise=None), ev([1] * 8))["why"])
twice, none = [ev([0] * 6), ev([1] * 6)], [ev([]), ev([])]
for e in twice:
    e["items"][0]["seeds"] = [0] * 6
check("a scene listed twice, or no scene, gives no verdict", all(decision.decide(*x)["verdict"] is None for x in (twice, none)))
for odd in ("0.5", float("nan"), True):
    r = decision.decide(ev([0] * 8, rtf=odd), ev([1] * 8))
    check(f"a real-time factor of {odd!r} is not read as sound", r["verdict"] is None and len(r["open"]) == 8, r["why"])
check.done()
