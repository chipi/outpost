"""Evaluations over synthetic NXT runs, for the comparison's tests (RFC-0051): a data folder whose runs are written by the recorder (a goal reached or refused, a belief that
drifts, or no truth), and the evaluation.json files that name them, in the runner's shape."""

import json
from pathlib import Path

from helpers import T0_NS, run_record, tick
from runfile import keys, mcapio

ROBOT = "nxt-shooterbot"
NO_PATH = {"rule": "refused", "reason": "no path on the map", "values": {}}


def write_run(data: Path, name: str, scene: str, outcome: str = "reached", drift: float = 0.1, truth: bool = True, goals: bool = True, close: bool = True, n: int = 0):
    """A finished run of `scene`: one place, reached or refused (outcome), its belief `drift` m from the truth, no truth when `truth` is False, no goal when `goals` is
    False. `n` staggers the start so the runs have an order. The run's key."""
    key = f"{ROBOT}/{scene}/{name}"
    rec = mcapio.Recorder(keys.run_dir(data, key), run_record(key, started_at_ns=T0_NS + n * 10**9, kind="challenge"))
    recs = [(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]})]
    recs += [tick(i * 0.5, i * 0.05, truth=[i * 0.05 + drift, 0.0, 0.0] if truth else None) for i in range(1, 41)]
    if goals:
        recs.append((1.0, "event", {"kind": "plan_kept", "text": "", "notable": True, "t_src": 1.0, "raw": {"goal": [1.0, 0.0]}}))
        end = {"goal": [1.0, 0.0], "held_off_m": None} if outcome == "reached" else {"goal": [1.0, 0.0]}
        recs.append((18.0, "event", {"kind": "reached" if outcome == "reached" else "refused", "text": "", "notable": True, "t_src": 18.0, "raw": end,
                                     **({} if outcome == "reached" else {"decision": NO_PATH})}))
    recs.append((20.5, "end", {"verdict": "ended"}))
    for r in sorted(recs, key=lambda r: r[0]):
        rec.add(*r)
    if close:
        rec.close()
    return key


def run_row(item: str, pid: str, seed: int, key: str | None, verdict: str, **more) -> dict:
    row = {"seed": seed, "tag": f"evaluation:{pid}/{item}/{seed}", "run": key, "scene": f"s{seed}", "verdict": verdict,
           "final_error_m": 0.1 if verdict in ("pass", "fail") else None, **more}
    if key is None:
        row.pop("run")
    return row


def evaluation(pid: str, items: list, dataset: dict | None = None, started: str = "2026-12-20T10:00:00", commit: str | None = None, label: str | None = None) -> dict:
    return {"evaluation": 1, "id": pid, "label": label, "state": "complete", "started": started,
            "dataset": dataset or {"name": "profile-check", "rev": 2, "sha256": "a" * 64, "path": "datasets/profile-check.json"},
            "load": {"limit": 8.0, "start": 1.5}, "arm": {"commit": (commit or pid).ljust(40, "0"), "branch": "main", "dirty": False, "changed_count": 0, "profiles": {}},
            "items": items}


def item(iid: str, pid: str, rows: list, band: int = 1, robot: str = ROBOT) -> dict:
    return {"id": iid, "robot": robot, "env": "mujoco", "challenge": "1", "seeds": [r["seed"] for r in rows], "band": band, "thin": [], "runs": rows,
            "counts": {v: sum(r["verdict"] == v for r in rows) for v in ("pass", "fail", "no_verdict", "missing", "refused")}}


def put(data: Path, doc: dict) -> None:
    folder = Path(data) / "evaluations" / doc["id"]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "evaluation.json").write_text(json.dumps(doc))


SEEDS = list(range(1, 12))


def scenario(data: Path) -> dict:
    """Two evaluations of eleven seeds of one item, before and after, a third of another dataset, and a folder that is no evaluation (compare's tests and the pages').
    Returns the runs' keys of each side."""
    def runs(side: str, spec: dict) -> dict:
        """seed -> the run's key, written to the data folder: spec[seed] is the keyword arguments of write_run, or None for a key no run has."""
        out = {}
        for s, kw in spec.items():
            out[s] = write_run(data, f"{side}{s}", f"s{s}", n=s, **kw) if kw is not None else f"{ROBOT}/s{s}/{side}{s}"
        return out

    good = {"outcome": "reached"}
    bad = {"outcome": "refused"}
    before = runs("a", {1: good, 2: good, 3: bad, 4: good, 5: good, 6: good, 7: good, 8: good, 9: bad, 10: good, 11: good})
    after = runs("b", {1: bad, 2: {**good, "drift": 0.3}, 3: good, 4: {**good, "goals": False}, 5: good, 6: None, 7: {**good, "truth": False}, 8: good, 9: bad, 10: bad, 11: bad})
    PASS = lambda s: "pass" if s in (1, 2, 4, 5, 6, 7, 8, 10, 11) else "fail"            # noqa: E731  A's verdict; seed 3 and 9 failed
    PASS_B = lambda s: "pass" if s in (2, 3, 4, 5, 6, 7, 8) else "fail"                    # noqa: E731
    rows_a = [run_row("i1", "before", s, before[s], PASS(s)) for s in SEEDS]
    rows_b = [run_row("i1", "after", s, after[s], PASS_B(s)) for s in SEEDS]
    rows_b[4].update(verdict="no_verdict", no_verdict="load", load_peak=15.0)               # seed 5: set aside for load in B
    rows_b[5]["verdict"] = "pass"
    doc_a = evaluation("before", [item("i1", "before", rows_a, band=2), item("i2", "before", [run_row("i2", "before", 1, before[1], "pass")])], started="2026-12-19T09:00:00")
    doc_b = evaluation("after", [item("i1", "after", rows_b, band=2)], started="2026-12-20T09:00:00", commit="after")
    doc_b["arm"]["dirty"], doc_b["arm"]["changed_count"] = True, 2
    other = {"name": "profile-check", "rev": 3, "sha256": "b" * 64, "path": "datasets/profile-check.json"}
    doc_c = evaluation("elsewhere", [item("i1", "elsewhere", [run_row("i1", "elsewhere", s, before[s], PASS(s)) for s in (1, 2, 3)], band=2),
                                       item("i3", "elsewhere", [run_row("i3", "elsewhere", 1, before[1], "pass")])], dataset=other, started="2026-12-21T09:00:00")
    for d in (doc_a, doc_b, doc_c):
        put(data, d)
    (Path(data) / "evaluations" / "junk").mkdir(parents=True)
    (Path(data) / "evaluations" / "junk" / "evaluation.json").write_text('{"x": 1}')
    return {"before": before, "after": after}
