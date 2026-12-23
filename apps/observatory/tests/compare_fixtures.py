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
