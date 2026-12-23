"""runfile.evaluation_pairs (RFC-0051 step C-0): the band between two evaluations' items, the items they share, and the record's reader. Run: cd libs/runfile && uv run python tests/test_evaluation_pairs.py"""

import json
import tempfile
from pathlib import Path

from runfile import evaluation_pairs as ep

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


def item(iid, verdicts, band=1, aside=()):
    runs = [{"seed": s, "tag": f"t/{iid}/{s}", "verdict": "no_verdict" if s in aside else v, **({"no_verdict": "load"} if s in aside else {})} for s, v in verdicts.items()]
    return {"id": iid, "seeds": list(verdicts), "band": band, "runs": runs}


def doc(items, sha="a" * 64):
    return {"evaluation": 1, "id": "x", "dataset": {"name": "d", "rev": 1, "sha256": sha}, "items": items}


six = {n: "pass" for n in range(1, 7)}
b = ep.band(item("i", six), item("i", {**six, 2: "fail"}))
check("one seed less passed, band 1: within, the difference 1, the seed that differs named", b["within"] and b["diff"] == 1 and [s for s, _, _ in b["differs"]] == [2], b)
b = ep.band(item("i", six), item("i", {**six, 2: "fail", 3: "fail"}))
check("two seeds less, band 1: outside", not b["within"] and b["diff"] == 2, b)
b = ep.band(item("i", six, band=0), item("i", {**six, 2: "fail"}, aside=(2,)))
check("a seed set aside for load in either is not compared", b["within"] and b["aside"] == [2] and b["seeds"] == [1, 3, 4, 5, 6] and b["differs"] == [], b)
b = ep.band(item("i", six), item("i", six, aside=tuple(six)))
check("no seed both have a verdict for: not within", not b["within"] and b["seeds"] == [], b)
b = ep.band(item("i", six), item("i", {1: "pass", 2: "pass"}))
check("different seeds: no band applies", not b["same_seeds"] and not b["within"] and b["diff"] is None, b)
check("an item against itself: within, nothing differs", ep.band(item("i", six, band=0), item("i", six, band=0))["differs"] == [])
check("the items they share, in A's order, and each side's own", ep.shared_items(doc([item("a", six), item("b", six)]), doc([item("b", six), item("c", six)])) == (["b"], ["a"], ["c"]))
check("the dataset is the same by name, rev and sha256", ep.same_dataset(doc([]), doc([])) and not ep.same_dataset(doc([]), doc([], sha="b" * 64)))

tmp = Path(tempfile.mkdtemp(prefix="evaluation-pairs-", dir=None))
(tmp / "evaluation.json").write_text(json.dumps(doc([])))
check("a folder's evaluation.json is read", ep.read(tmp)["id"] == "x")
old = tmp / "old"
old.mkdir()
(old / "pass.json").write_text(json.dumps({"pass": 1, "id": "o", "items": []}))
check("an old pass.json in a folder is read", ep.read(old)["id"] == "o")
(tmp / "junk.json").write_text("{}")
for p, why in ((tmp / "junk.json", "not an evaluation.json"), (tmp / "nope.json", "not an evaluation")):
    try:
        ep.read(p, "label")
        check(f"refused: {why}", False)
    except ep.Refused as e:
        check(f"refused: {why}, naming what the caller gave", str(e).startswith("label: ") and why in str(e), e)

print("test_evaluation_pairs FAIL" if failures else "test_evaluation_pairs PASS")
raise SystemExit(1 if failures else 0)
