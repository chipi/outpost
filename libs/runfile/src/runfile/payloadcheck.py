"""The payload check of a body with a kit (RFC-0039's revision of 2026-12-25, R7): which body can carry which kit, as a record beside the robot's registration.

The scenario (apps/mission-control/tests/sim_ev3.py, opt-in `--only payload`) drives the variant and, in the same scenario, its vanilla body through four cases at the profile's own
limits and reads the chassis's posture from the gate's truth port (`/api/sim/posture`); this module holds the rules that turn those readings into a verdict and the record's shape and
writer, so they are tested without a simulator.

    record = payloadcheck.build(variant, body, runs, ...)          # runs: {"variant": run, "vanilla": run}, each as the scenario reads it
    payloadcheck.write(registration, record)                        # robots/<variant>/payload-check.json, or under `out`

A run is `{cases: {start|stop|pivot|arc: {peak_pitch_deg, peak_roll_deg, pitch_t, roll_t, lift_longest_s, lift_element}}, rest_z_m, steady_speed_mps, tacho_error, mass_kg, com_m, margins, mujoco}`.
The verdict, every threshold chosen and the operator's to change:
  - `inconclusive` until the added mass is shown not to have changed what the model's start and stop mean: the steady speed in the start case within SPEED_TOL_MPS of the vanilla body's,
    the tacho's error against the truth's distance within TACHO_TOL of the vanilla body's, the chassis's resting height within REST_Z_TOL_M of the vanilla body's; a run with no baseline is
    inconclusive too;
  - else `FAIL` when any case's peak pitch or roll is FAIL_DEG or more, or any drive element was off the floor FAIL_LIFT_S or more;
  - else `MARGINAL` when any case's peak tilt is more than MARGINAL_DEG above the vanilla body's peak in the same case (pitch and roll each);
  - else `PASS`.
A FAIL changes nothing but the record (the operator reads it; RFC-0039 Q-M)."""

from __future__ import annotations

import json
import re
from pathlib import Path

CASES = ("start", "stop", "pivot", "arc")
FAIL_DEG, FAIL_LIFT_S, MARGINAL_DEG = 30.0, 0.1, 5.0
SPEED_TOL_MPS = 0.03        # the tolerance the EV3 suite's drive scenario holds the steady speed to (its velocity check)
TACHO_TOL = 0.02            # chosen: the tacho's relative error against the truth's distance may differ from the vanilla body's by 2 percent of the distance
REST_Z_TOL_M = 0.003        # chosen: the chassis may rest 3 mm lower or higher than the vanilla body's, the contact's softness under 0.76 kg
EPS = 1e-9                  # a difference that is the tolerance, in floating point, is within it
RESULTS = ("PASS", "MARGINAL", "FAIL", "inconclusive")
CASE_FIELDS = ("peak_pitch_deg", "peak_roll_deg", "pitch_t", "roll_t", "lift_longest_s", "lift_element")
RUN_FIELDS = ("cases", "rest_z_m", "steady_speed_mps", "tacho_error", "mass_kg", "com_m", "margins", "mujoco")
FIELDS = ("check", "variant", "body", "result", "inconclusive_because", "thresholds", "survival", "cases", "margins_to_thresholds", "variant_run", "vanilla_run", "kit_mass_kg",
          "profile_sha256", "mujoco", "commit", "date")


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def check_run(run, where: str) -> None:
    """ValueError naming what is wrong with a run's shape: every case of CASES with CASE_FIELDS, and RUN_FIELDS."""
    if not isinstance(run, dict) or set(run) != set(RUN_FIELDS):
        raise ValueError(f"{where}: a run has exactly {list(RUN_FIELDS)}, not {sorted(run) if isinstance(run, dict) else run!r}")
    if set(run["cases"]) != set(CASES):
        raise ValueError(f"{where}: cases are {list(CASES)}, not {sorted(run['cases'])}")
    for name, c in run["cases"].items():
        if set(c) != set(CASE_FIELDS) or not all(_num(c[k]) for k in CASE_FIELDS if k != "lift_element"):
            raise ValueError(f"{where}: case {name!r} has {list(CASE_FIELDS)} (numbers but the lift's element), not {c!r}")
    for k in ("rest_z_m", "steady_speed_mps", "tacho_error", "mass_kg"):
        if not _num(run[k]):
            raise ValueError(f"{where}: {k} must be a number, not {run[k]!r}")


def survival(variant: dict, vanilla: dict, cruise_mps: float) -> list:
    """The three checks that the model's start and stop still mean what they did with the added mass: [{check, ok, ...numbers}]."""
    ds = abs(variant["steady_speed_mps"] - vanilla["steady_speed_mps"])
    dt = abs(variant["tacho_error"] - vanilla["tacho_error"])
    dz = abs(variant["rest_z_m"] - vanilla["rest_z_m"])
    return [{"check": "speed", "ok": ds <= SPEED_TOL_MPS + EPS, "variant_mps": variant["steady_speed_mps"], "vanilla_mps": vanilla["steady_speed_mps"], "cruise_mps": cruise_mps,
             "difference_mps": round(ds, 4), "tolerance_mps": SPEED_TOL_MPS},
            {"check": "tacho", "ok": dt <= TACHO_TOL + EPS, "variant_error": variant["tacho_error"], "vanilla_error": vanilla["tacho_error"], "difference": round(dt, 4), "tolerance": TACHO_TOL},
            {"check": "rest_height", "ok": dz <= REST_Z_TOL_M + EPS, "variant_m": variant["rest_z_m"], "vanilla_m": vanilla["rest_z_m"], "difference_m": round(dz, 5), "tolerance_m": REST_Z_TOL_M}]


def evaluate(variant: dict | None, vanilla: dict | None, cruise_mps: float) -> dict:
    """`{result, inconclusive_because, survival, cases, margins_to_thresholds}`: the verdict of the rules in the module's text. `cases` repeats each case's peaks beside the vanilla body's,
    and `margins_to_thresholds` is, per case, the room left under each threshold (degrees under FAIL_DEG, seconds under FAIL_LIFT_S, degrees under the vanilla peak plus MARGINAL_DEG): negative
    where it is passed."""
    if variant is None or vanilla is None:
        return {"result": "inconclusive", "inconclusive_because": ["no_baseline"], "survival": [], "cases": {}, "margins_to_thresholds": {}}
    check_run(variant, "the variant's run")
    check_run(vanilla, "the vanilla body's run")
    surv = survival(variant, vanilla, cruise_mps)
    cases, margins, fail, marginal = {}, {}, False, False
    for name in CASES:
        v, b = variant["cases"][name], vanilla["cases"][name]
        pitch, roll = abs(v["peak_pitch_deg"]), abs(v["peak_roll_deg"])
        cases[name] = {"variant": v, "vanilla": b}
        margins[name] = {"pitch_to_fail_deg": round(FAIL_DEG - pitch, 3), "roll_to_fail_deg": round(FAIL_DEG - roll, 3), "lift_to_fail_s": round(FAIL_LIFT_S - v["lift_longest_s"], 4),
                         "pitch_to_marginal_deg": round(abs(b["peak_pitch_deg"]) + MARGINAL_DEG - pitch, 3), "roll_to_marginal_deg": round(abs(b["peak_roll_deg"]) + MARGINAL_DEG - roll, 3)}
        fail = fail or pitch >= FAIL_DEG or roll >= FAIL_DEG or v["lift_longest_s"] >= FAIL_LIFT_S
        marginal = marginal or pitch > abs(b["peak_pitch_deg"]) + MARGINAL_DEG or roll > abs(b["peak_roll_deg"]) + MARGINAL_DEG
    broken = [x["check"] for x in surv if not x["ok"]]
    result = "inconclusive" if broken else "FAIL" if fail else "MARGINAL" if marginal else "PASS"
    return {"result": result, "inconclusive_because": broken, "survival": surv, "cases": cases, "margins_to_thresholds": margins}


def build(variant: str, body: str, runs: dict, *, cruise_mps: float, kit_mass_kg: float, profile_sha256: str, commit: str, date: str) -> dict:
    """The whole record of a payload check: the verdict, both runs, the thresholds, the kit's mass, the profile's checksum, MuJoCo's version, the commit and the date."""
    verdict = evaluate(runs.get("variant"), runs.get("vanilla"), cruise_mps)
    mujoco = (runs.get("variant") or {}).get("mujoco")
    record = {"check": 1, "variant": variant, "body": body, "result": verdict["result"], "inconclusive_because": verdict["inconclusive_because"],
              "thresholds": {"fail_deg": FAIL_DEG, "fail_lift_s": FAIL_LIFT_S, "marginal_deg": MARGINAL_DEG},
              "survival": verdict["survival"], "cases": verdict["cases"], "margins_to_thresholds": verdict["margins_to_thresholds"],
              "variant_run": runs.get("variant"), "vanilla_run": runs.get("vanilla"), "kit_mass_kg": kit_mass_kg, "profile_sha256": profile_sha256, "mujoco": mujoco,
              "commit": commit, "date": date}
    check_record(record)
    return record


def check_record(r: dict) -> None:
    """The record's exact shape and nothing of this machine: ValueError naming what is wrong. No field outside FIELDS, a known result, a commit, a checksum, a date, and no text that is a path."""
    if not isinstance(r, dict) or set(r) != set(FIELDS):
        raise ValueError(f"the record has exactly {list(FIELDS)}: unknown {sorted(set(r) - set(FIELDS))}, missing {sorted(set(FIELDS) - set(r))}")
    if r["result"] not in RESULTS:
        raise ValueError(f"the result is one of {list(RESULTS)}, not {r['result']!r}")
    if r["result"] == "inconclusive" and not r["inconclusive_because"]:
        raise ValueError("an inconclusive record says which check did not hold")
    if not re.fullmatch(r"[0-9a-f]{40}", str(r["commit"])) or not re.fullmatch(r"[0-9a-f]{64}", str(r["profile_sha256"])) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(r["date"])):
        raise ValueError("the commit, the profile's checksum and the date must be a 40-digit commit, 64 hex digits and YYYY-MM-DD")
    for run in (r["variant_run"], r["vanilla_run"]):
        if run is not None:
            check_run(run, "a run")
    stack = [r]
    while stack:
        v = stack.pop()
        if isinstance(v, dict):
            stack.extend(v.values())
        elif isinstance(v, list):
            stack.extend(v)
        elif isinstance(v, str) and (v.startswith("/") or "/home/" in v or "/dev/shm" in v):
            raise ValueError(f"the record names a path of this machine: {v!r}")


def write(registration, record: dict, out=None) -> Path:
    """`payload-check.json` beside `registration`, or under `out/<variant>/` (a folder: the checkout is left as it is), as the verified record is written (runfile.verifyrun.write).
    ValueError, and nothing written, for a record `check_record` refuses or one whose variant is not the registration's."""
    registration = Path(registration)
    check_record(record)
    if json.loads(registration.read_text()).get("name") != record["variant"]:
        raise ValueError(f"the record is of {record['variant']!r}, the registration {registration} is another robot's")
    folder = registration.parent if out is None else Path(out) / record["variant"]
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "payload-check.json"
    path.write_text(json.dumps(record, indent=2) + "\n")
    return path
