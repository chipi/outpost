"""Two evaluations paired, run for run, and the band between them (RFC-0045 section 4.7, RFC-0051 section 3.5).

One reader of an evaluation's record, and one place that says which items and seeds two evaluations share and whether the passed counts differ by more than the item's band. `outpost-runner
evaluation compare` (its exit status) and the Observatory's comparison page both read the pairing here, so they agree by construction. An evaluation is `evaluation.json` (or, for a record written
before the rename, `pass.json`, `"pass": 1`, tags `pass:`)."""

from __future__ import annotations

import json
import statistics
from pathlib import Path


class Refused(Exception):
    pass


def record_file(p: Path) -> Path:
    """The record in a folder: evaluation.json, else the old pass.json."""
    p = Path(p)
    if not p.is_dir():
        return p
    return p / "pass.json" if not (p / "evaluation.json").exists() and (p / "pass.json").exists() else p / "evaluation.json"


def read(p: Path, label=None) -> dict:
    """The evaluation at `p` (a folder or its record), or Refused naming `label` (what the caller was given, else the path)."""
    label = p if label is None else label
    try:
        doc = json.loads(record_file(p).read_text())
    except (OSError, ValueError) as e:
        raise Refused(f"{label}: not an evaluation: {e}") from None
    if not isinstance(doc, dict) or 1 not in (doc.get("evaluation"), doc.get("pass")) or not isinstance(doc.get("items"), list):
        raise Refused(f"{label}: not an evaluation.json (or a pass.json) of this version")
    why = shape(doc)
    if why:
        raise Refused(f"{label}: not an evaluation of this shape: {why}")
    return doc


def shape(doc: dict) -> str | None:
    """What a record lacks that the pairing reads (the dataset's name, rev and sha256; each item's id, robot, seeds, band and runs, each run's seed and verdict, and a run
    for every seed), or None."""
    ds = doc.get("dataset")
    if not isinstance(ds, dict) or any(k not in ds for k in ("name", "rev", "sha256")):
        return "no dataset with a name, rev and sha256"
    for it in doc["items"]:
        if not isinstance(it, dict) or not isinstance(it.get("id"), str) or not isinstance(it.get("robot"), str):
            return "an item with no id or robot"
        if not isinstance(it.get("seeds"), list) or isinstance(it.get("band"), bool) or not isinstance(it.get("band"), (int, float)) or not isinstance(it.get("runs"), list):
            return f"item {it['id']}: no seeds, band or runs"
        runs = it["runs"]
        if not all(isinstance(r, dict) and "seed" in r and isinstance(r.get("verdict"), str) for r in runs):
            return f"item {it['id']}: a run with no seed or verdict"
        if not set(it["seeds"]) <= {r["seed"] for r in runs}:
            return f"item {it['id']}: a seed with no run"
    return None


def same_dataset(a: dict, b: dict) -> bool:
    return all(a["dataset"][k] == b["dataset"][k] for k in ("name", "rev", "sha256"))


def tally(item: dict) -> dict:
    runs = item["runs"]
    n = lambda v: sum(r["verdict"] == v for r in runs)      # noqa: E731
    errors = sorted(r["final_error_m"] for r in runs if r["verdict"] in ("pass", "fail") and isinstance(r.get("final_error_m"), (int, float)))
    return {"pass": n("pass"), "fail": n("fail"), "no_verdict": n("no_verdict"), "missing": n("missing"), "refused": n("refused"), "n": len(runs),
            "median": statistics.median(errors) if errors else None, "max": errors[-1] if errors else None}


def load_aside(item: dict) -> list:
    """The item's seeds that were set aside for load (no_verdict `load`): not judged, so not compared."""
    return [r["seed"] for r in item["runs"] if r.get("no_verdict") == "load"]


def by_seed(item: dict) -> dict:
    return {r["seed"]: r for r in item["runs"]}


def band(x: dict, y: dict) -> dict:
    """The item `x` (of A) against `y` (of B): {same_seeds, aside (seeds set aside for load in either), seeds (those both have a verdict for), diff (the passed counts' difference
    over them), within (diff within A's band, and some seed to compare), differs: [(seed, A's run, B's run)] over those seeds}. With different seeds no band applies: within False."""
    if x["seeds"] != y["seeds"]:
        return {"same_seeds": False, "aside": [], "seeds": [], "diff": None, "within": False, "differs": []}
    sa, sb = by_seed(x), by_seed(y)
    aside = sorted({*load_aside(x), *load_aside(y)})
    seeds = [s for s in x["seeds"] if s not in aside]
    diff = abs(sum(sa[s]["verdict"] == "pass" for s in seeds) - sum(sb[s]["verdict"] == "pass" for s in seeds))
    return {"same_seeds": True, "aside": aside, "seeds": seeds, "diff": diff, "within": bool(seeds) and diff <= x["band"],
            "differs": [(s, sa[s], sb[s]) for s in seeds if sa[s]["verdict"] != sb[s]["verdict"]]}


def shared_items(a: dict, b: dict) -> tuple:
    """(the ids of the items both have, in A's order; those only A has; those only B has)."""
    ia, ib = {i["id"] for i in a["items"]}, {i["id"] for i in b["items"]}
    return [i["id"] for i in a["items"] if i["id"] in ib], [i["id"] for i in a["items"] if i["id"] not in ib], [i["id"] for i in b["items"] if i["id"] not in ia]
