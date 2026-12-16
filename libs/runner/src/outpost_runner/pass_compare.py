"""`outpost-runner pass compare A B`: two passes of one dataset, item by item, as Markdown (RFC-0045 section 4.7 and Amendment 1).

    outpost-runner pass compare passes/20261216-1130-before passes/20261216-1630-after [--out compare.md]

A and B are passes' folders or their pass.json. Per robot, one table: for each item the passed, failed and no-verdict counts of each pass, the median and the largest final error of
the judged runs, the item's band (set in the dataset beforehand) and whether the difference in the passed counts is within it. Then the seeds whose verdict differs, each with the
tag that finds its run in the Observatory, and the item's thin seeds (the ones that pass by a small margin) in both passes. The two passes' arms and loads are at the top: a pass
that ran at a higher load is said to have. Nothing is judged beyond the band: whatever differs is opened run by run.

Exit status: 0 every item within its band, 1 an item outside it (or the two passes' seeds differ, so no band applies), 2 refused: not passes, or not of the same dataset (name, rev
and sha256 of the file)."""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path


class Refused(Exception):
    pass


def load_pass(arg) -> dict:
    p = Path(arg)
    p = p / "pass.json" if p.is_dir() else p
    try:
        doc = json.loads(p.read_text())
    except (OSError, ValueError) as e:
        raise Refused(f"{arg}: not a pass: {e}") from None
    if not isinstance(doc, dict) or doc.get("pass") != 1 or not isinstance(doc.get("items"), list):
        raise Refused(f"{arg}: not a pass.json of this version")
    return doc


def tally(item: dict) -> dict:
    runs = item["runs"]
    n = lambda v: sum(r["verdict"] == v for r in runs)      # noqa: E731
    errors = sorted(r["final_error_m"] for r in runs if r["verdict"] in ("pass", "fail") and isinstance(r.get("final_error_m"), (int, float)))
    return {"pass": n("pass"), "fail": n("fail"), "no_verdict": n("no_verdict"), "missing": n("missing"), "refused": n("refused"), "n": len(runs),
            "median": statistics.median(errors) if errors else None, "max": errors[-1] if errors else None}


def m(v) -> str:
    return "-" if v is None else f"{v:.3f}"


def by_seed(item: dict) -> dict:
    return {r["seed"]: r for r in item["runs"]}


def describe(doc: dict) -> str:
    a = doc["arm"]
    return (f"`{doc['id']}`: arm `{(a.get('commit') or '?')[:12]}`{' (tree not clean: ' + str(a.get('changed_count')) + ' changed)' if a.get('dirty') else ''}"
            f", dataset {doc['dataset']['name']} rev {doc['dataset']['rev']}, load {doc['load']['start']:g} at the start (limit {doc['load']['limit']:g}), {doc['state']}")


def compare(a: dict, b: dict) -> tuple:
    """(the Markdown, whether every item is within its band)."""
    for k in ("name", "rev", "sha256"):
        if a["dataset"][k] != b["dataset"][k]:
            raise Refused(f"the two passes are of different datasets: {k} {a['dataset'][k]!r} against {b['dataset'][k]!r}")
    ia, ib = {i["id"]: i for i in a["items"]}, {i["id"]: i for i in b["items"]}
    out = [f"# Pass comparison: {a['dataset']['name']} rev {a['dataset']['rev']}", "", f"- A {describe(a)}", f"- B {describe(b)}"]
    if a["load"]["start"] != b["load"]["start"] and abs(a["load"]["start"] - b["load"]["start"]) >= 2:
        out.append(f"- The loads at the start differ by {abs(a['load']['start'] - b['load']['start']):g}: timing-bound items (the duck's) are read with that in mind")
    ok = True
    robots = sorted({i["robot"] for i in [*a["items"], *b["items"]]})
    rows_diff, thin = [], []
    for robot in robots:
        notes: list = []
        out += ["", f"## {robot}", "", "| item | band | passed A | passed B | difference | failed A / B | refused A / B | no verdict A / B | median error m A / B | largest error m A / B | within band |",
                "| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | --- | --- |"]
        for iid in [i for i in ia if ia[i]["robot"] == robot] + [i for i in ib if ib[i]["robot"] == robot and i not in ia]:
            if iid not in ia or iid not in ib:
                out.append(f"| {iid} | | | | | | | | | | only in {'A' if iid in ia else 'B'} |")
                ok = False
                continue
            x, y = ia[iid], ib[iid]
            ta, tb = tally(x), tally(y)
            if x["seeds"] != y["seeds"]:
                out.append(f"| {iid} | {x['band']} | {ta['pass']} of {ta['n']} | {tb['pass']} of {tb['n']} | | | | | | | seeds differ: no band applies |")
                ok = False
                continue
            diff = abs(ta["pass"] - tb["pass"])
            within = diff <= x["band"]
            ok = ok and within
            note = "yes" if within else "NO"
            if ta["no_verdict"] or tb["no_verdict"] or ta["missing"] or tb["missing"]:
                note += f" (no verdict or missing: {ta['no_verdict'] + ta['missing']} / {tb['no_verdict'] + tb['missing']})"
            out.append(f"| {iid} | {x['band']} | {ta['pass']} of {ta['n']} | {tb['pass']} of {tb['n']} | {diff} | {ta['fail']} / {tb['fail']} | {ta['refused']} / {tb['refused']} | {ta['no_verdict']} / {tb['no_verdict']} | "
                       f"{m(ta['median'])} / {m(tb['median'])} | {m(ta['max'])} / {m(tb['max'])} | {note} |")
            if x.get("kind") == "goal":
                g = x["goal"]
                notes.append(f"- {iid}: a goal item: to ({g['x']:.1f}, {g['y']:.1f}) in {g['within_s']:g} s from ({x['start'][0]:.1f}, {x['start'][1]:.1f}), {x['map']} map, "
                             f"{len(x['seeds'])} repeats; \"passed\" is reached by the simulator's truth, \"refused\" a placement or goal the referee or the navigator refused")
            sa, sb = by_seed(x), by_seed(y)
            for s in x["seeds"]:
                if sa[s]["verdict"] != sb[s]["verdict"]:
                    rows_diff.append((iid, s, sa[s], sb[s]))
            for s in x.get("thin", []):
                thin.append((iid, s, sa.get(s), sb.get(s)))
        if notes:
            out += ["", *notes]
    out += ["", "## Seeds whose verdict differs", ""]
    if rows_diff:
        out += ["| item | seed | A | B | tag A | tag B |", "| --- | ---: | --- | --- | --- | --- |"]
        out += [f"| {i} | {s} | {ra['verdict']} | {rb['verdict']} | `{ra['tag']}` | `{rb['tag']}` |" for i, s, ra, rb in rows_diff]
    else:
        out.append("None.")
    if thin:
        out += ["", "## Thin seeds (a pass by a small margin: a start that could go either way)", "", "| item | seed | A | B |", "| --- | ---: | --- | --- |"]
        out += [f"| {i} | {s} | {ra['verdict']}, error {m(ra.get('final_error_m'))} m | {rb['verdict']}, error {m(rb.get('final_error_m'))} m |" for i, s, ra, rb in thin if ra and rb]
    out += ["", f"BAND CHECK: {'every item within its band' if ok else 'an item is outside its band, or cannot be compared'}"]
    return "\n".join(out) + "\n", ok


def main() -> int:
    ap = argparse.ArgumentParser(prog="outpost-runner pass compare", description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("a", help="pass A: its folder or pass.json (the before)")
    ap.add_argument("b", help="pass B: its folder or pass.json (the after)")
    ap.add_argument("--out", type=Path, help="also write the Markdown to this file")
    args = ap.parse_args()
    try:
        text, ok = compare(load_pass(args.a), load_pass(args.b))
    except Refused as e:
        print(f"pass compare: {e}", file=sys.stderr)
        return 2
    print(text, end="")
    if args.out:
        args.out.write_text(text)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
