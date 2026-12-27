"""`outpost-runner evaluation compare A B`: two evaluations of one dataset, item by item, as Markdown (RFC-0045 section 4.7 and Amendment 1).

    outpost-runner evaluation compare 20261216-113005-before 20261216-163005-after [--out compare.md]

A and B are an evaluation's id (its folder under `<data>/evaluations`, the data folder of $OBSERVATORY_DATA or the installation), its folder or its evaluation.json; a record written
before the rename is read as well (runfile.evaluation_pairs). Per robot, one table: for each item the passed, failed and no-verdict counts of each evaluation, the median and the largest final error of
the judged runs, the item's band (set in the dataset beforehand) and whether the difference in the passed counts is within it. Then the seeds whose verdict differs, each with the
tag that finds its run in the Observatory, and the item's thin seeds (the ones that pass by a small margin) in both evaluations. The two evaluations' arms and loads are at the top: an evaluation
that ran at a higher load is said to have, each item's highest load is in its row, and the seeds an evaluation set aside for load (`no_verdict` `load`: the load was at or over the limit before
or during them) are named. Such a seed cannot be compared: the band is checked over the seeds both evaluations have a verdict for. Nothing is judged beyond the band: whatever differs is opened
run by run.

The page of the same comparison in the Observatory (`/compare/<A id>/<B id>`, RFC-0051) is named on a last line, `PAGE: <address>`, when `--observatory URL` is given; the Markdown and the exit status are the same either way.

Exit status: 0 every item within its band, 1 an item outside it (or the two evaluations' seeds differ, so no band applies), 2 refused: not evaluations, or not of the same dataset (name, rev
and sha256 of the file)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from urllib.parse import quote

from runfile import evaluation_pairs
from runfile.catalog import default_data, evaluations_folder
from runfile.evaluation_pairs import Refused, band, by_run, named, same_conditions, tally


def evaluation_path(arg) -> Path:
    """A path that exists (or has a slash or ends .json) is the record; a bare name is an evaluation id, under `<data>/evaluations/`."""
    p = Path(arg)
    if p.exists() or "/" in str(arg) or p.suffix == ".json":
        return p
    data = default_data()
    if data is None:
        raise Refused(f"{arg}: not a path, and there is no data folder (OBSERVATORY_DATA or `data` in the installation file) to find it in as an evaluation id")
    return evaluations_folder(data) / arg


def load_evaluation(arg) -> dict:
    return evaluation_pairs.read(evaluation_path(arg), arg)


def m(v) -> str:
    return "-" if v is None else f"{v:.3f}"


def peak(item: dict) -> str:
    v = item.get("load_peak")
    return "-" if v is None else f"{v:g}"


def models(doc: dict) -> list:
    """What drove each robot: the learned models its profile names, by the start of their sha256, or that it names none. A record from before the models were kept says so."""
    out = []
    for robot, p in sorted((doc["arm"].get("profiles") or {}).items()):
        m = p.get("models") or {}
        out.append(f"{robot}: " + (", ".join(f"{layer} `{sha[:12]}`" for layer, sha in sorted(m.items())) if m else "no learned model in the record"))
    return out


def describe(doc: dict) -> str:
    a = doc["arm"]
    return (f"`{doc['id']}`: arm `{(a.get('commit') or '?')[:12]}`{' (tree not clean: ' + str(a.get('changed_count')) + ' changed)' if a.get('dirty') else ''}"
            f", dataset {doc['dataset']['name']} rev {doc['dataset']['rev']}, load {doc['load']['start']:g} at the start{' (limit ' + format(doc['load']['limit'], 'g') + ')' if doc['load'].get('limit') is not None else ''}, {doc['state']}"
            + ("; " + "; ".join(models(doc)) if models(doc) else ""))


def compare(a: dict, b: dict) -> tuple:
    """(the Markdown, whether every item is within its band)."""
    for k in ("name", "rev", "sha256"):
        if a["dataset"][k] != b["dataset"][k]:
            raise Refused(f"the two evaluations are of different datasets: {k} {a['dataset'][k]!r} against {b['dataset'][k]!r}")
    ia, ib = {i["id"]: i for i in a["items"]}, {i["id"]: i for i in b["items"]}
    out = [f"# Evaluation comparison: {a['dataset']['name']} rev {a['dataset']['rev']}", "", f"- A {describe(a)}", f"- B {describe(b)}"]
    if a["load"]["start"] != b["load"]["start"] and abs(a["load"]["start"] - b["load"]["start"]) >= 2:
        out.append(f"- The loads at the start differ by {abs(a['load']['start'] - b['load']['start']):g}: timing-bound items (the duck's) are read with that in mind")
    ok = True
    robots = sorted({i["robot"] for i in [*a["items"], *b["items"]]})
    rows_diff, thin, set_aside, partial = [], [], [], False
    for robot in robots:
        notes: list = []
        out += ["", f"## {robot}", "", "| item | band | passed A | passed B | difference | failed A / B | refused A / B | no verdict A / B | median error m A / B | largest error m A / B | load peak A / B | within band |",
                "| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | --- | --- | --- |"]
        for iid in [i for i in ia if ia[i]["robot"] == robot] + [i for i in ib if ib[i]["robot"] == robot and i not in ia]:
            if iid not in ia or iid not in ib:
                out.append(f"| {iid} | | | | | | | | | | | only in {'A' if iid in ia else 'B'} |")
                ok = False
                continue
            x, y = ia[iid], ib[iid]
            ta, tb = tally(x), tally(y)
            if not same_conditions(x, y):
                what = "seeds" if x["seeds"] != y["seeds"] else "runs per seed" if x.get("runs_per_seed") != y.get("runs_per_seed") else "the sensor's noise"
                out.append(f"| {iid} | {x['band']} | {ta['pass']} of {ta['n']} | {tb['pass']} of {tb['n']} | | | | | | | | {what} differ{'s' if what.endswith('noise') else ''}: no band applies |")
                ok = False
                continue
            sa, sb = by_run(x), by_run(y)
            bd = band(x, y)
            aside, seeds, diff, within = bd["aside"], bd["seeds"], bd["diff"], bd["within"]
            ok = ok and within
            note = "yes" if within else "NO"
            if aside:
                partial = True
                note += (f" (over seeds {', '.join(map(str, seeds))}; seeds {', '.join(map(str, aside))} set aside for load cannot be compared)" if seeds
                         else " (no seed both evaluations have a verdict for: all set aside for load, cannot be compared)")
            if ta["no_verdict"] or tb["no_verdict"] or ta["missing"] or tb["missing"]:
                note += f" (no verdict or missing: {ta['no_verdict'] + ta['missing']} / {tb['no_verdict'] + tb['missing']})"
            out.append(f"| {iid} | {x['band']} | {ta['pass']} of {ta['n']} | {tb['pass']} of {tb['n']} | {diff} | {ta['fail']} / {tb['fail']} | {ta['refused']} / {tb['refused']} | {ta['no_verdict']} / {tb['no_verdict']} | "
                       f"{m(ta['median'])} / {m(tb['median'])} | {m(ta['max'])} / {m(tb['max'])} | {peak(x)} / {peak(y)} | {note} |")
            ra, rb = (sum(len(r.get("redone") or []) for r in i["runs"]) for i in (x, y))
            if ra or rb:
                notes.append(f"- {iid}: played again for a slow simulator: {ra} in A, {rb} in B")
            if x.get("kind") == "goal":
                g = x["goal"]
                notes.append(f"- {iid}: a goal item: to ({g['x']:.1f}, {g['y']:.1f}) in {g['within_s']:g} s from ({x['start'][0]:.1f}, {x['start'][1]:.1f}), {x['map']} map, "
                             f"{len(x['seeds'])} repeats; \"passed\" is reached by the simulator's truth, \"refused\" a placement or goal the referee or the navigator refused")
            rows_diff += [(iid, named(s, ra), ra, rb) for s, ra, rb in bd["differs"]]
            set_aside += [(iid, s, side, r) for side, rs in (("A", sa), ("B", sb)) for (s, _), r in rs.items() if r.get("no_verdict") == "load"]
            for s in x.get("thin", []):
                thin += [(iid, named(s, sa[k]), sa[k], sb.get(k)) for k in sa if k[0] == s]
        if notes:
            out += ["", *notes]
    out += ["", "## Seeds set aside for load", ""]
    if set_aside:
        out += ["Set aside for load: the 1-minute load was at or over the limit before or during these seeds, so they have no verdict and are not compared (the verdict they had under load is for reading).", "",
                "| item | seed | pass | load peak | verdict under load | tag |", "| --- | ---: | --- | ---: | --- | --- |"]
        out += [f"| {i} | {s} | {side} | {r['load_peak']:g} | {r.get('verdict_under_load') or 'not run'} | `{r['tag']}` |" for i, s, side, r in set_aside if r.get("load_peak") is not None]
    else:
        out.append("Set aside for load: none.")
    out += ["", "## Seeds whose verdict differs", ""]
    if rows_diff:
        out += ["| item | seed | A | B | tag A | tag B |", "| --- | ---: | --- | --- | --- | --- |"]
        out += [f"| {i} | {s} | {ra['verdict']} | {rb['verdict']} | `{ra['tag']}` | `{rb['tag']}` |" for i, s, ra, rb in rows_diff]
    else:
        out.append("None.")
    if thin:
        out += ["", "## Thin seeds (an evaluation by a small margin: a start that could go either way)", "", "| item | seed | A | B |", "| --- | ---: | --- | --- |"]
        out += [f"| {i} | {s} | {ra['verdict']}, error {m(ra.get('final_error_m'))} m | {rb['verdict']}, error {m(rb.get('final_error_m'))} m |" for i, s, ra, rb in thin if ra and rb]
    out += ["", f"BAND CHECK: {'every item within its band' if ok else 'an item is outside its band, or cannot be compared'}"
                    f"{'; seeds set aside for load were not compared' if partial else ''}"]
    return "\n".join(out) + "\n", ok


def main() -> int:
    ap = argparse.ArgumentParser(prog="outpost-runner evaluation compare", description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("a", help="evaluation A: its folder or evaluation.json (the before)")
    ap.add_argument("b", help="evaluation B: its folder or evaluation.json (the after)")
    ap.add_argument("--out", type=Path, help="also write the Markdown to this file")
    ap.add_argument("--observatory", metavar="URL", help="an Observatory's address: the last line then names this comparison's page there (RFC-0051)")
    args = ap.parse_args()
    try:
        da, db = load_evaluation(args.a), load_evaluation(args.b)
        text, ok = compare(da, db)
    except Refused as e:
        print(f"evaluation compare: {e}", file=sys.stderr)
        return 2
    print(text, end="")
    if args.out:
        args.out.write_text(text)
    if args.observatory:
        print(f"PAGE: {args.observatory.rstrip('/')}/compare/{quote(str(da['id']), safe='')}/{quote(str(db['id']), safe='')}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
