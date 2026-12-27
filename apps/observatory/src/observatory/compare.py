"""Before and after (RFC-0051): two evaluations compared claim by claim, pair by pair.

The unit is two evaluations (the runner's `evaluation.json`, read-only under <data>/evaluations/), paired by item and seed as `runfile.evaluation_pairs`
pairs them (the same band `outpost-runner evaluation compare` checks). Each pair's two runs are read by the debrief's rules as they are now (RFC-0050), so a
rule's verdict is compared at one version on both sides and a rule change can never show as a behaviour change. A pair says, per rule: weaker (held to weak),
stronger (weak to held), same, or not comparable (a side that did not apply the rule, with its reason); a fact (no verdict) gives its two numbers and no
change word. Every row is counts, with an exact two-sided sign test over the pairs that changed (RFC-0051 section 7, decision 1); a fact's medians and
ranges only, no threshold (decision 2). Two evaluations of different datasets compare on the items they share, by item id and seed, and the answer names the
items each side has alone (decision 3).

Not here: a gate. The comparison is a tool for the operator (RFC-0051 section 5)."""

import math
import re
import statistics
from pathlib import Path

from runfile import decision, evaluation_pairs as pairs
from runfile.catalog import evaluations_folder

from observatory import debrief

COMPARE_VERSION = 1
ID = re.compile(r"^[A-Za-z0-9_.-]{1,200}$")      # an evaluation's folder name (the contract's grammar): no slash, so no way out of <data>/evaluations
SEED_SUFFIX = re.compile(r"-s\d+$")              # a build id ends with the tof sensor's seed (runfile.build), which differs run to run: not part of what the arm is


def valid_id(eid) -> bool:
    """An evaluation id: the grammar above, and never `.` or anything holding `..`."""
    return isinstance(eid, str) and bool(ID.match(eid)) and eid != "." and ".." not in eid
NON_PASS = ("fail", "refused")                              # a verdict that is a judged "no": pass against these is a change; no_verdict and missing judge nothing


class NotFound(Exception):
    pass


class Unreadable(Exception):
    """A run the comparison cannot read: not in the catalog, live, broken, or a debrief that could not be made."""


def evaluation(data: Path, eid: str) -> dict:
    """The evaluation `eid` under the data folder, read-only. NotFound for an id with no evaluation; pairs.Refused for a record that is not one."""
    if not valid_id(eid):
        raise NotFound(f"no evaluation {eid!r}")
    folder = evaluations_folder(data) / eid
    if not folder.is_dir():
        raise NotFound(f"no evaluation {eid!r}")
    return pairs.read(folder, eid)


def describe(doc: dict) -> dict:
    counts = {k: 0 for k in ("pass", "fail", "no_verdict", "missing", "refused")}
    for it in doc["items"]:
        for r in it.get("runs", []):
            if r.get("verdict") in counts:
                counts[r["verdict"]] += 1
    a, load = doc.get("arm") or {}, doc.get("load") or {}
    return {"id": doc.get("id"), "label": doc.get("label"), "state": doc.get("state"), "started": doc.get("started"),
            "dataset": {k: (doc.get("dataset") or {}).get(k) for k in ("name", "rev", "sha256")},
            "arm": {"commit": a.get("commit"), "branch": a.get("branch"), "dirty": bool(a.get("dirty")), "changed_count": a.get("changed_count")},
            "load": {"start": load.get("start"), "limit": load.get("limit")}, "items": len(doc["items"]), "runs": sum(counts.values()), "counts": counts,
            "robots": sorted({i["robot"] for i in doc["items"] if isinstance(i.get("robot"), str)}),
            "played": [{"item": i["id"], "verdicts": [r.get("verdict") for r in i.get("runs", [])]} for i in doc["items"]]}


def listing(data: Path) -> dict:
    """{evaluations: newest first, unreadable: [{id, why}]} of everything under <data>/evaluations."""
    out, bad = [], []
    root = evaluations_folder(data)
    for p in sorted(root.iterdir()) if root.is_dir() else []:
        if not p.is_dir() or not valid_id(p.name):
            continue
        try:
            out.append(describe(pairs.read(p, p.name)) | {"id": p.name})
        except (pairs.Refused, KeyError, TypeError, AttributeError) as e:
            bad.append({"id": p.name, "why": str(e)})
    out.sort(key=lambda e: (e["started"] or "", e["id"]), reverse=True)
    return {"evaluations": out, "unreadable": bad}


def sign_test(weaker: int, stronger: int) -> dict:
    """The exact two-sided sign test over the pairs that changed: under no change, each is as likely to be weaker as stronger. {changed, p}; p None when none changed."""
    n = weaker + stronger
    if n == 0:
        return {"changed": 0, "p": None}
    k = min(weaker, stronger)
    return {"changed": n, "p": min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)}


def filled(c: dict) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: str((c["numbers"].get(m.group(1)) or {}).get("v", m.group(0))), c["words"])


def reading(answer: dict) -> dict:
    """What the comparison keeps of one run's debrief answer: {claims: {rule: {version, verdict, text, numbers: {name: value}}}, not_applied, failed, comparison:
    {state, missing}}. Raises Unreadable when the run has no debrief."""
    if not answer.get("available"):
        raise Unreadable(answer.get("why") or "the run has no debrief")
    claims = {}
    for c in answer["held"] + answer["weak"] + answer["facts"]:
        claims[c["rule"]] = {"version": c["version"], "verdict": c["verdict"], "text": filled(c),
                             "numbers": {k: v["v"] for k, v in c["numbers"].items() if isinstance(v.get("v"), (int, float)) and not isinstance(v.get("v"), bool)}}
    how = answer["how"]
    return {"claims": claims, "not_applied": dict(how["not_applied"]), "failed": dict(how["failed"]), "comparison": answer["ready"]["comparison"]}


def change(item: str, seed: int, word: str, a: dict, b: dict) -> dict:
    return {"item": item, "seed": seed, "change": word, "a": a, "b": b}


def arm_diff(a: dict, b: dict) -> list:
    """What differs between the two arms, as the records say: [{what, a, b}]. The commit, the branch and the tree's state, the runner's commit, each robot's
    profile (checksum, stored version) and the builds the runs report."""
    aa, ab = a.get("arm") or {}, b.get("arm") or {}
    rows = []

    def add(what, x, y):
        if x != y:
            rows.append({"what": what, "a": x, "b": y})

    add("commit", aa.get("commit"), ab.get("commit"))
    add("branch", aa.get("branch"), ab.get("branch"))
    add("tree not clean", bool(aa.get("dirty")), bool(ab.get("dirty")))
    add("changed files", aa.get("changed_count"), ab.get("changed_count"))
    add("runner commit", (aa.get("runner") or {}).get("commit"), (ab.get("runner") or {}).get("commit"))
    pa, pb = aa.get("profiles") or {}, ab.get("profiles") or {}
    for robot in sorted({*pa, *pb}):
        for k in ("checksum", "version", "profile_version"):
            add(f"{robot} profile {k.replace('_', ' ')}", (pa.get(robot) or {}).get(k), (pb.get(robot) or {}).get(k))
        ma, mb = (pa.get(robot) or {}).get("models") or {}, (pb.get(robot) or {}).get("models") or {}
        for layer in sorted({*ma, *mb}):
            add(f"{robot} learned model, {layer}", ma.get(layer), mb.get(layer))

    def builds(doc):
        return sorted({SEED_SUFFIX.sub("", r["build"]) for it in doc["items"] for r in it.get("runs", []) if r.get("build")})

    add("builds the runs report", builds(a), builds(b))
    add("load at the start", (a.get("load") or {}).get("start"), (b.get("load") or {}).get("start"))
    return rows


def plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def headline(n: int, verdicts: dict, rules: list) -> dict:
    """The comparison's one sentence, from the counts (never freehand): the pairs, the evaluator's verdicts that changed, the claims that got weaker or stronger."""
    if not n:
        return {"words": "No pair could be compared.", "numbers": {}, "version": COMPARE_VERSION}
    w, s = verdicts["weaker"], verdicts["stronger"]
    cw, cs = sum(r["weaker"] for r in rules), sum(r["stronger"] for r in rules)
    words = (f"Over {plural(n, 'paired run', 'paired runs')}, {w or 'none'} no longer passed and {s or 'none'} newly passed; "
             f"{plural(cw, 'claim', 'claims') if cw else 'no claim'} got weaker over the pairs, {cs or 'none'} stronger.")
    return {"words": words, "numbers": {"pairs": n, "stopped_passing": w, "newly_passing": s, "claims_weaker": cw, "claims_stronger": cs}, "version": COMPARE_VERSION}


def decided(a: dict, b: dict) -> dict:
    """The decision rule (RFC-0059 section 4.2, runfile.decision) with A as the baseline and B as the candidate, and its sentence. A set decides once and only when it was kept for
    deciding, which no record says: `kept_for_deciding` is None here, and the page says what that means."""
    d = decision.decide(a, b)
    if d["verdict"] is None:
        words = f"No verdict: {d['why']}.".replace("the baseline", "A").replace("the candidate", "B")
    else:
        of, ps = d["passes"]["of"], d["passes"]
        what = {"better": "B is better than A", "worse": "B is worse than A", "not_shown": "No difference is shown, which is not the same as equal"}[d["verdict"]]
        words = (f"{what}: B passed {ps['candidate']} of {of} and A {ps['baseline']}; B did better in {plural(d['up'], 'scene', 'scenes')}, worse in {d['down']}, "
                 f"the same in {d['level_scenes']}.")
        if old := sum(d["rtf_not_recorded"].values()):
            words += f" Whether {plural(old, 'run was', 'runs were')} played at full speed is not recorded."
    return {**d, "words": words, "kept_for_deciding": None}


def span(values: list) -> dict | None:
    return {"n": len(values), "median": statistics.median(values), "min": min(values), "max": max(values)} if values else None


def compare(data: Path, a_id: str, b_id: str, read_run) -> dict:
    """The comparison of evaluations `a_id` and `b_id` (RFC-0051 section 3.5): {a, b, dataset, headline, arm_diff, verdicts, decision, rules, facts, excluded, only_a, only_b,
    how}. `read_run(key)` is the reading of a run (`reading` of its debrief) or raises Unreadable; the server gives it, with its own cache."""
    a, b = evaluation(data, a_id), evaluation(data, b_id)
    both, only_a, only_b = pairs.shared_items(a, b)
    ia, ib = {i["id"]: i for i in a["items"]}, {i["id"]: i for i in b["items"]}
    excluded, rows, items_out = [], {}, []
    vcount = {"weaker": 0, "stronger": 0, "same": 0, "not_comparable": 0}
    vchanged, vnot, vwhy, facts, readings, ready_of = [], [], {}, {}, {}, {}
    band_ok = not only_a and not only_b

    def read(key):
        if key not in readings:
            try:
                readings[key] = read_run(key)
            except Unreadable as e:
                readings[key] = e
        return readings[key]

    for iid in both:
        x, y = ia[iid], ib[iid]
        if x.get("robot") != y.get("robot"):
            excluded.append({"item": iid, "seed": None, "why": f"the item is of {x.get('robot')} in A and of {y.get('robot')} in B"})
            band_ok = False
            continue
        bd = pairs.band(x, y)
        ta, tb = pairs.tally(x), pairs.tally(y)
        items_out.append({"item": iid, "robot": x["robot"], "band": x["band"], "passed_a": ta["pass"], "n_a": ta["n"], "passed_b": tb["pass"], "n_b": tb["n"],
                          "median_error_a": ta["median"], "median_error_b": tb["median"], "same_seeds": bd["same_seeds"], "set_aside": bd["aside"],
                          "compared": len(bd["pairs"]), "diff": bd["diff"], "within": bd["within"]})
        band_ok = band_ok and bd["within"]
        sa, sb = pairs.by_run(x), pairs.by_run(y)
        keys = [k for k in sa if k in sb]
        for side, mine, theirs in (("A", sa, sb), ("B", sb, sa)):
            excluded += [{"item": iid, "seed": k[0], "why": f"only {side} has seed {pairs.named(k[0], r)}: not paired"} for k, r in mine.items() if k not in theirs]
        aside = {*pairs.load_aside(x), *pairs.load_aside(y)}
        for key in keys:
            ra, rb = sa[key], sb[key]
            seed = key[0] if not ra.get("repeat") else pairs.named(key[0], ra)      # what the page prints: the seed, and which run of it when there are several
            why_not = [f"{n} has no run recorded ({r.get('verdict')})" for n, r in (("A", ra), ("B", rb)) if not r.get("run")]
            if key[0] in aside:
                sides = [n for n, r in (("A", ra), ("B", rb)) if r.get("no_verdict") == "load"]
                excluded.append({"item": iid, "seed": seed, "why": f"set aside for load in {' and '.join(sides)}: not judged, so not compared"})
                continue
            if why_not:
                excluded.append({"item": iid, "seed": seed, "why": "; ".join(why_not)})
                vcount["not_comparable"] += 1
                continue
            va, vb = ra["verdict"], rb["verdict"]
            if va in ("no_verdict", "missing") or vb in ("no_verdict", "missing"):
                vcount["not_comparable"] += 1
                why = "; ".join(f"{n} {r['verdict']}" + (f" ({r['no_verdict']})" if r.get("no_verdict") else "") for n, r in (("A", ra), ("B", rb))
                                if r["verdict"] in ("no_verdict", "missing"))
                vwhy[why] = vwhy.get(why, 0) + 1
                vnot.append({"item": iid, "seed": seed, "why": why, "a": {"run": ra["run"], "verdict": va}, "b": {"run": rb["run"], "verdict": vb}})
            elif (va == "pass") != (vb == "pass"):
                word = "weaker" if va == "pass" else "stronger"
                vcount[word] += 1
                vchanged.append(change(iid, seed, word, {"run": ra["run"], "verdict": va}, {"run": rb["run"], "verdict": vb}))
            else:
                vcount["same"] += 1
            pa, pb = read(ra["run"]), read(rb["run"])
            bad = [f"{n} cannot be read: {p}" for n, p in (("A", pa), ("B", pb)) if isinstance(p, Unreadable)]
            if bad:
                excluded.append({"item": iid, "seed": seed, "why": "; ".join(bad)})
                continue
            lacks = [(n, p["comparison"]) for n, p in (("A", pa), ("B", pb)) if p["comparison"]["state"] == "no"]
            ready_of[ra["run"]], ready_of[rb["run"]] = pa["comparison"]["state"], pb["comparison"]["state"]
            if lacks:
                excluded.append({"item": iid, "seed": seed, "why": "not ready for a comparison: " + "; ".join(f"{n} lacks {', '.join(c['missing'])}" for n, c in lacks),
                                 "missing": {n: c["missing"] for n, c in lacks}})
                continue
            for rule in debrief.RULES:
                ca, cb = pa["claims"].get(rule), pb["claims"].get(rule)
                row = rows.setdefault(rule, {"rule": rule, "version": debrief.RULES[rule].version, "weaker": 0, "stronger": 0, "same": 0, "not_comparable": 0,
                                             "why_not_comparable": {}, "changed_pairs": []})
                if ca is None or cb is None:
                    if ca is None and cb is None and not pa["failed"].get(rule) and not pb["failed"].get(rule) and rule not in pa["not_applied"] and rule not in pb["not_applied"]:
                        continue
                    reasons = [f"{n}: {r['failed'][rule] if rule in r['failed'] else r['not_applied'].get(rule, 'no claim')}" for n, r, c in (("A", pa, ca), ("B", pb, cb)) if c is None]
                    row["not_comparable"] += 1
                    k = "not applied: " + "; ".join(reasons)
                    row["why_not_comparable"][k] = row["why_not_comparable"].get(k, 0) + 1
                elif ca["version"] != cb["version"]:
                    row["not_comparable"] += 1
                    row["why_not_comparable"]["the rule's version differs"] = row["why_not_comparable"].get("the rule's version differs", 0) + 1
                elif (ca["verdict"] is None) != (cb["verdict"] is None):
                    row["not_comparable"] += 1
                    k = "judged on one side only (the judging profile is not exact on the other)"
                    row["why_not_comparable"][k] = row["why_not_comparable"].get(k, 0) + 1
                elif ca["verdict"] is None:
                    for name in ca["numbers"].keys() & cb["numbers"].keys():
                        f = facts.setdefault((rule, name), {"rule": rule, "version": ca["version"], "number": name, "a": [], "b": []})
                        f["a"].append(ca["numbers"][name])
                        f["b"].append(cb["numbers"][name])
                elif ca["verdict"] == cb["verdict"]:
                    row["same"] += 1
                else:
                    word = "weaker" if ca["verdict"] == "held" else "stronger"
                    row[word] += 1
                    row["changed_pairs"].append(change(iid, seed, word, {"run": ra["run"], "verdict": ca["verdict"], "text": ca["text"]},
                                                      {"run": rb["run"], "verdict": cb["verdict"], "text": cb["text"]}))
    repeated = any(ia[i].get("runs_per_seed", 1) > 1 or ib[i].get("runs_per_seed", 1) > 1 for i in both)

    def test(weaker: int, stronger: int) -> dict:
        """The sign test takes every pair as independent, and several runs of one scene are not: then the counts stand and no p-value is given."""
        return {**sign_test(weaker, stronger), **({"p": None} if repeated else {})}
    rule_rows = []
    for rule, row in rows.items():
        if row["weaker"] + row["stronger"] + row["same"]:
            rule_rows.append({**row, "pairs": row["weaker"] + row["stronger"] + row["same"], **test(row["weaker"], row["stronger"])})
    not_compared = {r["rule"]: r["why_not_comparable"] for r in rows.values() if not (r["weaker"] + r["stronger"] + r["same"]) and r["rule"] not in {k[0] for k in facts}
                    and r["why_not_comparable"]}
    fact_rows = [{"rule": f["rule"], "version": f["version"], "number": f["number"], "pairs": len(f["a"]), "a": span(f["a"]), "b": span(f["b"])} for f in facts.values()]
    n_pairs = vcount["weaker"] + vcount["stronger"] + vcount["same"]
    verdicts = {**vcount, "pairs": n_pairs, **test(vcount["weaker"], vcount["stronger"]), "changed_pairs": vchanged, "not_comparable_pairs": vnot,
                "why_not_comparable": vwhy, "items": items_out, "within_band": band_ok}
    return {"a": describe(a), "b": describe(b), "same_dataset": pairs.same_dataset(a, b), "headline": headline(n_pairs, verdicts, rule_rows), "arm_diff": arm_diff(a, b),
            "verdicts": verdicts, "decision": decided(a, b), "rules": rule_rows, "facts": fact_rows, "excluded": excluded, "only_a": only_a, "only_b": only_b,
            "how": {"version": COMPARE_VERSION, "rules": {r.id: r.version for r in debrief.RULES.values()},
                    "ready": {k: sum(v == k for v in ready_of.values()) for k in ("yes", "partly", "no")}, "rules_not_compared": not_compared,
                    "repeated": repeated,
                    "test": "none: scenes were played several times, and runs of one scene are not independent of each other" if repeated else "exact two-sided sign test over the pairs that changed (each equally likely weaker or stronger if nothing changed); it cannot see a small change in few pairs",
                    "pairing": "by item id and seed; the evaluator's pass against fail or refused is a change, no verdict and missing judge nothing; claims are read by the rules as they are now",
                    "not_read": "the evaluations' arm.json (the arm in evaluation.json is read), the model's checksum (the record keeps the build string)"}}
