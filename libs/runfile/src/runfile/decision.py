"""Is the candidate better than the baseline on a set of scenes: the rule of RFC-0059 section 4.2, one place for the Observatory's comparison and the project page.

The unit is the scene (an item's seed), the number is the difference in its passes over the same number of runs, and the test flips the signs of those differences: two-sided and always
exact, for every difference is a whole number of passes and the distribution of their sum is built scene by scene. No sampling and no seed. With one run a scene it is the exact sign test.
There is no verdict until every run of both sides is judged and sound; which runs are missing is said instead. "not shown" is never "equal"."""

from __future__ import annotations

import math
from fractions import Fraction

from runfile import evaluation_pairs as pairs

ALPHA = 0.05
RTF_MIN = 0.95                                   # a run whose simulator ran slower is redone, on either side, never for its outcome
JUDGED = ("pass", "fail", "refused")             # refused is a judged no, as in the comparison


def sign_flip(diffs) -> Fraction:
    """The chance, with each difference's sign a fair coin, of a sum at least as far from zero as the one seen."""
    if any(isinstance(d, bool) or not isinstance(d, int) for d in diffs):
        raise ValueError("the differences are whole numbers of passes")
    ways = {0: 1}
    for d in (abs(d) for d in diffs if d):
        after = {}
        for total, n in ways.items():
            for t in (total + d, total - d):
                after[t] = after.get(t, 0) + n
        ways = after
    seen = abs(sum(diffs))
    return Fraction(sum(n for t, n in ways.items() if abs(t) >= seen), sum(ways.values()))


def not_sound(run: dict) -> str | None:
    """Why this run cannot be counted, or None."""
    if run["verdict"] not in JUDGED:
        return run.get("no_verdict") or run["verdict"]
    rtf = run.get("rtf")
    if rtf is None:
        return None                              # not recorded (an old record, or a host with no simulator clock): counted, and said (`rtf_not_recorded`)
    if isinstance(rtf, bool) or not isinstance(rtf, (int, float)) or not math.isfinite(rtf):
        return "its real-time factor is not a number"
    return f"the simulator ran at {rtf:.2f} of real time" if rtf < RTF_MIN else None


def judge(diffs, readings: int = 1, alpha: float = ALPHA) -> dict:
    """The verdict on the scenes' differences (candidate less baseline, in passes): {verdict: better | worse | not_shown, p, level, up, down, level_scenes}."""
    if isinstance(readings, bool) or not isinstance(readings, int) or readings < 1:
        raise ValueError("readings is a whole number from 1")
    if not diffs:
        raise ValueError("no scene to judge")
    p, total = sign_flip(diffs), sum(diffs)
    return {"verdict": ("better" if total > 0 else "worse") if p <= Fraction(str(alpha)) / readings and total else "not_shown", "p": float(p), "level": alpha / readings,
            "up": sum(d > 0 for d in diffs), "down": sum(d < 0 for d in diffs), "level_scenes": sum(d == 0 for d in diffs)}


def good_enough(baseline: int, candidate: int, at_most_fewer: int) -> dict:
    """RFC-0059 section 4.2a, for a goal that asks for no more than "about as good": the candidate's passes against the baseline's over the same scenes and repeats. A count, not a test: what it can
    tell apart is in that section. {verdict: good_enough | not_good_enough, fewer} (fewer is negative when the candidate passed more). The limits are the caller's."""
    for n in (baseline, candidate, at_most_fewer):
        if isinstance(n, bool) or not isinstance(n, int) or n < 0:
            raise ValueError("passes and the margin are whole numbers from 0")
    fewer = baseline - candidate
    return {"verdict": "good_enough" if fewer <= at_most_fewer else "not_good_enough", "fewer": fewer}


def decide(baseline: dict, candidate: dict, readings: int = 1) -> dict:
    """`candidate` against `baseline`, two evaluations of one set (evaluation_pairs.read). `readings` is how many candidates the project said beforehand the set would serve: each is read
    at 0.05 / readings. {verdict: better | worse | not_shown | None, why (with no verdict), p, level, scenes, runs_per_scene, passes: {baseline, candidate, of}, up, down, level_scenes,
    redone: {baseline, candidate}, open: [{side, item, seed, repeat, why}], rtf_not_recorded: {baseline, candidate}}."""
    if isinstance(readings, bool) or not isinstance(readings, int) or readings < 1:
        raise ValueError("readings is a whole number from 1")
    sides = {"baseline": baseline, "candidate": candidate}
    out = {"verdict": None, "why": None, "p": None, "level": ALPHA / readings, "scenes": 0, "runs_per_scene": None, "passes": None, "up": None, "down": None, "level_scenes": None,
           "redone": {k: sum(len(r.get("redone") or []) for i in e["items"] for r in i["runs"]) for k, e in sides.items()}, "open": [],
           "rtf_not_recorded": {k: sum(r.get("rtf") is None for i in e["items"] for r in i["runs"]) for k, e in sides.items()}}
    going = [k for k, e in sides.items() if e.get("state") != "complete"]
    if going:                                    # the items not played yet are not in the record at all: its verdict would be about another, smaller set
        return {**out, "why": " and ".join(f"the {k} is {sides[k].get('state') or 'not marked as complete'}" for k in going)}
    part = [k for k, e in sides.items() if any((e.get("selection") or {}).values())]
    if part:
        return {**out, "why": f"only a part of the set was played by the {' and the '.join(part)}"}
    if not pairs.same_dataset(baseline, candidate):
        return {**out, "why": "the two did not play the same set"}
    ia, ib = ({i["id"]: i for i in e["items"]} for e in (baseline, candidate))
    if set(ia) != set(ib) or not ia:
        return {**out, "why": "the two did not play the same tests of the set"}
    unlike = [k for k in ia if any(ia[k].get(f) != ib[k].get(f) for f in ("robot", "env", "challenge")) or not pairs.same_conditions(ia[k], ib[k])]
    if unlike:
        return {**out, "why": f"not played alike: {', '.join(unlike)}"}
    unsaid = sum(r["verdict"] in JUDGED and pairs.noise_of(r) is None for i in (*ia.values(), *ib.values()) for r in i["runs"])
    if unsaid:
        return {**out, "why": f"{unsaid} runs do not say whether the sensor's noise was on"}
    if not all(i["seeds"] and len(set(i["seeds"])) == len(i["seeds"]) for i in ia.values()):
        return {**out, "why": "a test of the set has no scene, or one listed twice"}
    repeats = {i.get("runs_per_seed") or 1 for i in ia.values()}
    if len(repeats) != 1:
        return {**out, "why": "the tests of the set have different numbers of runs a scene"}
    n = repeats.pop()
    diffs, passes, still = [], {"baseline": 0, "candidate": 0}, []
    for iid, item in ia.items():
        runs = {"baseline": pairs.by_run(item), "candidate": pairs.by_run(ib[iid])}
        for seed in item["seeds"]:
            got = {}
            for side, rows in runs.items():
                for k in range(1, n + 1):
                    if why := not_sound(rows[seed, k]):
                        still.append({"side": side, "item": iid, "seed": seed, "repeat": k, "why": why})
                got[side] = sum(rows[seed, k]["verdict"] == "pass" for k in range(1, n + 1))
                passes[side] += got[side]
            diffs.append(got["candidate"] - got["baseline"])
    out |= {"scenes": len(diffs), "runs_per_scene": n, "open": still}
    if still:
        return {**out, "why": f"{len(still)} of {2 * n * len(diffs)} runs are not judged and sound yet"}
    return {**out, **judge(diffs, readings), "passes": {**passes, "of": n * len(diffs)}}
