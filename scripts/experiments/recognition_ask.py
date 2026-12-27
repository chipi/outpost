#!/usr/bin/env python3
"""Ask vision models the questions of a recognition set, on the pictures as they are, as a bad camera gives them, and prepared (RFC-0060 S3). PAID.

    libs/mujoco/.venv/bin/python scripts/experiments/recognition_ask.py check  --set-dir DIR
    libs/mujoco/.venv/bin/python scripts/experiments/recognition_ask.py ask    --set-dir DIR --out DIR2 --env-file FILE --cap-usd 2.50
    libs/mujoco/.venv/bin/python scripts/experiments/recognition_ask.py report --set-dir DIR --out DIR2

`check` makes every request and sends none. `ask` calls the models through outpost_modelgate.Gateway, writes each answer to DIR2/answers.jsonl and each call's record to DIR2/calls.jsonl, and stops for good at the cap,
at a key without enough budget left, or when the cost cannot be read. Asked again, it goes on with what has no line yet. `report` counts, and compares by picture: the same picture, two sides, an exact sign test.
CELLS below was written before the first call. A picture whose call gave no answer counts as not right."""

import argparse
import base64
import json
import math
import random
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).resolve().parent), str(REPO / "libs" / "modelgate" / "src")]

import b2_vision as B  # noqa: E402
import camera_problems as C  # noqa: E402
import recognition as R  # noqa: E402
from outpost_modelgate import Gateway  # noqa: E402
from outpost_modelgate.keyfile import read_key_file  # noqa: E402

# (problem, level, preparation, the share of each family's pictures: its first ones)
CELLS = [("none", 0, "none", 1.0), ("dark", 3, "none", 0.4), ("dark", 3, "both", 0.4), ("noise", 3, "none", 0.4), ("noise", 3, "both", 0.4), ("black", 1, "none", 0.12), ("black", 1, "brighten", 0.12)]
MODELS = tuple(B.MODELS)
GUARD_CALLS = 40


def cell_name(cell):
    return f"{cell[0]}{cell[1] or ''}/{cell[2]}"


def pictures_of(doc, share):
    by = {}
    for p in doc["pictures"]:
        by.setdefault(p["family"], []).append(p)
    return [p for ps in by.values() for p in ps[:round(share * len(ps))]]


def plan(doc):
    """Every (cell, picture, model), in an order that favours no side."""
    todo = [(c, p, m) for c in CELLS for p in pictures_of(doc, c[3]) for m in MODELS]
    random.Random(60).shuffle(todo)
    return todo


def request(set_dir, doc, cell, p, model, tmp):
    f = Path(tmp) / f"{cell[0]}{cell[1]}-{cell[2]}-{p['picture']}.png"
    if not f.exists():
        rgb = C.read(Path(set_dir) / "pictures" / f"{p['picture']}.png")
        part = f.with_suffix(f".{threading.get_ident()}")
        R.write_png(part, C.prepare(C.view(rgb, cell[0], cell[1], f"{doc['set']}/{p['picture']}"), cell[2]))
        part.replace(f)
    return {"contract_version": 1, "segment": "vision.point", "model": model, "mode": "live", "query": {"labels": [f"the {p['asked']}"]},
            "frame": {"id": f"recognition-{p['picture']}", "width": R.WIDTH, "height": R.HEIGHT, "encoding": "png", "data": base64.b64encode(f.read_bytes()).decode(),
                      "captured_at_ns": 1_798_000_000_000_000_000, "origin": "sim"}}


def lines(path):
    return [json.loads(x) for x in path.read_text().splitlines() if x] if path.exists() else []


def cmd_check(a):
    from outpost_modelgate import SealedCache
    doc = R.load(a.set_dir)
    gw, why, n, big = Gateway(B.registry(B.BASE_PLACEHOLDER), SealedCache([])), {}, 0, 0
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for cell, p, m in plan(doc):
        req = {**request(a.set_dir, doc, cell, p, m, out), "mode": "replay"}
        big = max(big, len(req["frame"]["data"]))
        reply, _ = gw.call(req)
        why[reply.get("reason")] = why.get(reply.get("reason"), 0) + 1
        n += 1
    print(f"check {'PASS' if set(why) == {'cache_miss'} else 'FAIL'}: {n} requests made, none sent; an empty cache answered {why}; the largest picture is {big / 1e6:.2f} MB as text")


def cmd_ask(a):
    doc, out = R.load(a.set_dir), Path(a.out)
    if doc["set"] == "decide":
        raise SystemExit("the deciding set is not asked here: it is spent once it is read")
    out.mkdir(parents=True, exist_ok=True)
    done = {(x["cell"], x["picture"], x["model"]) for x in lines(out / "answers.jsonl")}
    todo = [t for t in plan(doc) if (cell_name(t[0]), t[1]["picture"], t[2]) not in done]
    spent = sum(x.get("cost_usd") or 0 for x in lines(out / "calls.jsonl"))
    key, base = read_key_file(a.env_file, var="LITELLM_API_KEY"), read_key_file(a.env_file, var="LITELLM_API_BASE")
    gw, lock, spend, stop, made = Gateway(B.registry(base)), threading.Lock(), B.Spend(), [], [0]
    t0 = time.monotonic()
    with (out / "answers.jsonl").open("a") as answers, (out / "calls.jsonl").open("a") as calls:
        def one(item):
            if stop:
                return
            cell, p, m = item
            meta = {}
            reply, rec = gw.call(request(a.set_dir, doc, cell, p, m, out), key=key, meta=meta)
            with lock:
                calls.write(json.dumps(rec) + "\n")
                calls.flush()
                spend.add(rec, meta)
                made[0] += 1
                if reply["status"] == "no_answer" and reply["reason"] == "over_budget":
                    return stop.append("the key says over budget")
                answers.write(json.dumps({"cell": cell_name(cell), "picture": p["picture"], "model": m, "points": [[i["x"], i["y"]] for i in reply["items"]] if reply["status"] == "answer" else None,
                                          "reason": reply.get("reason"), "latency_ms": rec.get("latency_ms")}) + "\n")
                answers.flush()
                if made[0] == 1:
                    print("budget:", {k: meta.get(k) for k in ("key_spend_usd", "key_max_budget_usd")}, flush=True)
                left = (meta["key_max_budget_usd"] - meta["key_spend_usd"]) if meta.get("key_max_budget_usd") is not None and meta.get("key_spend_usd") is not None else None
                if left is not None and left < a.keep_usd:
                    stop.append(f"the key has ${left:.2f} left, under the ${a.keep_usd:.2f} kept for others")
                if spent + spend.usd >= a.cap_usd - 0.05:
                    stop.append(f"${spent + spend.usd:.3f} spent, at the ${a.cap_usd:.2f} cap")
                if made[0] == GUARD_CALLS:
                    if spend.missing > GUARD_CALLS // 4 and spend.key_delta is None:
                        stop.append("the cost cannot be read")
                    est = spent + spend.usd / made[0] * len(todo)
                    print(f"after {made[0]} calls ${spend.usd:.4f}: all {len(todo)} would cost ${est:.2f}", flush=True)
                    if est > a.cap_usd:
                        stop.append(f"the whole would cost ${est:.2f}, over the cap")
                if made[0] % 200 == 0:
                    print(f"  {made[0]} of {len(todo)} calls, ${spent + spend.usd:.3f}, {time.monotonic() - t0:.0f} s", flush=True)
        # a few in flight: at a stop at most this many more finish
        with ThreadPoolExecutor(4) as ex:
            list(ex.map(one, todo))
    print(f"ask {'STOPPED: ' + stop[0] if stop else 'PASS'}: {made[0]} calls, ${spent + spend.usd:.4f} in all, {time.monotonic() - t0:.0f} s")
    return 1 if stop else 0


def sign_p(n10, n01):
    n = n10 + n01
    return 1.0 if not n else min(1.0, 2 * sum(math.comb(n, k) for k in range(min(n10, n01) + 1)) / 2 ** n)


def cmd_report(a):
    doc = R.load(a.set_dir)
    got = {(x["cell"], x["model"], x["picture"]): x for x in lines(Path(a.out) / "answers.jsonl")}
    rows = {p["picture"]: R.read_png(Path(a.set_dir) / "masks" / f"{p['picture']}.png")[3] for p in doc["pictures"]}
    kinds, res = ("right", "wrong_object", "nowhere", "missed", "made_up", "no_answer"), {}
    for c in CELLS:
        for m in MODELS:
            for p in pictures_of(doc, c[3]):
                x = got.get((cell_name(c), m, p["picture"]))
                if x is None:
                    raise SystemExit(f"not finished: {cell_name(c)} {m} {p['picture']} has no answer line")
                res[cell_name(c), m, p["picture"]] = (p["family"], R.judge(p, x["points"], rows[p["picture"]], unseeable=c[0] == "black"))
    print("| pictures | model | " + " | ".join(k.replace("_", " ") for k in kinds) + " | of |\n| --- | --- |" + " ---: |" * (len(kinds) + 1))
    for c in CELLS:
        for m in MODELS:
            o = [v[1] for k, v in res.items() if k[:2] == (cell_name(c), m)]
            print(f"| {cell_name(c)} | {m} | " + " | ".join(str(o.count(k)) for k in kinds) + f" | {len(o)} |")
    print("\n| clean, by family | " + " | ".join(MODELS) + " | of |\n| --- |" + " ---: |" * (len(MODELS) + 1))
    for f in R.FAMILIES:
        n = [sum(v == (f, "right") for k, v in res.items() if k[:2] == ("none/none", m)) for m in MODELS]
        print(f"| {f} | " + " | ".join(map(str, n)) + f" | {R.FAMILIES[f]} |")

    def pair(name, x, y):
        ids = [k[2] for k in res if k[:2] == x and (*y, k[2]) in res]
        r = [(res[(*x, i)][1] == "right", res[(*y, i)][1] == "right") for i in ids]
        a10, a01 = r.count((True, False)), r.count((False, True))
        print(f"- {name}: {sum(q[0] for q in r)} against {sum(q[1] for q in r)} of {len(r)}; only the first right {a10}, only the second right {a01}, p = {sign_p(a10, a01):.3g}")
    print()
    pair(f"clean, {MODELS[0]} against {MODELS[1]}", ("none/none", MODELS[0]), ("none/none", MODELS[1]))
    for m in MODELS:
        for one, two in (("none/none", "dark3/none"), ("none/none", "noise3/none"), ("dark3/none", "dark3/both"), ("noise3/none", "noise3/both"), ("black1/none", "black1/brighten")):
            pair(f"{m}, {one} against {two}", (one, m), (two, m))
    for m in MODELS:
        lat = sorted(x["latency_ms"] for k, x in got.items() if k[1] == m and x["points"] is not None and x["latency_ms"])
        why = {}
        for k, x in got.items():
            if k[1] == m and x["reason"]:
                why[x["reason"]] = why.get(x["reason"], 0) + 1
        print(f"- {m}: median answer {B.pct(lat, 0.5):.0f} ms, slowest tenth over {B.pct(lat, 0.9):.0f} ms; calls without an answer {why or 'none'}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, f in (("check", cmd_check), ("ask", cmd_ask), ("report", cmd_report)):
        s = sub.add_parser(name)
        s.set_defaults(run=f)
        s.add_argument("--set-dir", required=True)
        s.add_argument("--out", required=True)
        if name == "ask":
            s.add_argument("--env-file", required=True, help="the file holding the gateway's key and address; read here, never printed")
            s.add_argument("--cap-usd", type=float, required=True)
            s.add_argument("--keep-usd", type=float, default=0.50, help="stop when the key has less than this left")
    a = ap.parse_args(argv)
    return a.run(a) or 0


if __name__ == "__main__":
    sys.exit(main())
