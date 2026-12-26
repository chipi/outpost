"""Tables for the odometry-correction navigation lab: per arm and per scene, and McNemar (exact, two-sided) for odo and odo14 against main, paired by (scene, repeat).
    python3 analyse.py [ROOT]"""
import glob, json, math, sys, collections
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/home/marko/.cache/rls/contactlab/out")
ARMS = ["odo14", "candC", "candCpair"]


def load():
    cells = {}
    for a in ARMS:
        for f in sorted(glob.glob(f"{ROOT}/{a}/rep*/ch*-s*/run-*/result.json")):
            p = Path(f)
            rep = int(p.parts[-4][3:])
            scene = p.parts[-3]
            r = json.loads(p.read_text())
            cells[(a, scene, rep)] = (r, p.parent)
    return cells


def noverdict(r):
    st = str(r.get("status") or "")
    return st.startswith("stopped_by_guardrail") or r.get("pass") is None


def klass(r):
    if r.get("pass"):
        return "pass"
    st = str(r.get("status") or "")
    return st or "fail"


def falls(r):
    return int(any("fell" in str(x).lower() or "fall" in str(x).lower() for x in (r.get("failed") or [])) or "fell" in str(r.get("status")).lower())


def contacts(r):
    c = r.get("contact") or {}
    return int((c.get("contact_samples") or 0) > 0)


def mcnemar(b, c):
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * p)


def main():
    cells = load()
    scenes = sorted({s for (_, s, _) in cells}, key=lambda s: (int(s[2:].split("-")[0]), int(s.split("-s")[1])))
    reps = sorted({k for (_, _, k) in cells})
    nv = {k: v for k, v in cells.items() if noverdict(v[0])}
    print("cells:", {a: sum(1 for k in cells if k[0] == a) for a in ARMS}, " no-verdict:", {a: sum(1 for k in nv if k[0] == a) for a in ARMS})
    print("\nPER ARM (verdict runs only)")
    print(f"{'arm':9} {'runs':>4} {'pass':>4} {'stall':>5} {'refus':>5} {'timeout':>7} {'other':>5} {'contact':>7} {'falls':>5} {'rtf med':>7} {'rtf min':>7} {'lag max s':>9}")
    for a in ARMS:
        rs = [v[0] for k, v in cells.items() if k[0] == a and k not in nv]
        kl = collections.Counter(klass(r) for r in rs)
        other = len(rs) - kl["pass"] - kl["stalled"] - kl["refused"] - kl["timeout"]
        rtf = sorted(r.get("rtf") or 0 for r in rs)
        lag = max((r.get("lag") or {}).get("state_age_max_s") or 0 for r in rs) if rs else 0
        print(f"{a:9} {len(rs):4d} {kl['pass']:4d} {kl['stalled']:5d} {kl['refused']:5d} {kl['timeout']:7d} {other:5d} {sum(contacts(r) for r in rs):7d} {sum(falls(r) for r in rs):5d} "
              f"{rtf[len(rtf) // 2] if rtf else 0:7.2f} {rtf[0] if rtf else 0:7.2f} {lag:9.2f}")
    print("\nPER SCENE: passes of reps (stalled/refused/other/contact runs) per arm")
    print(f"{'scene':10} " + " ".join(f"{a:>26}" for a in ARMS))
    for s in scenes:
        row = []
        for a in ARMS:
            rs = [cells[(a, s, k)][0] for k in reps if (a, s, k) in cells and (a, s, k) not in nv]
            kl = collections.Counter(klass(r) for r in rs)
            oth = len(rs) - kl["pass"] - kl["stalled"] - kl["refused"]
            row.append(f"{kl['pass']}/{len(rs)} (st {kl['stalled']} rf {kl['refused']} ot {oth} ct {sum(contacts(r) for r in rs)})")
        print(f"{s:10} " + " ".join(f"{x:>26}" for x in row))
    print("\nMcNemar exact two-sided, paired by (scene, repeat), both with a verdict")
    for a in ("candC", "candCpair"):
        b = c = both = 0
        for s in scenes:
            for k in reps:
                m, x = cells.get(("odo14", s, k)), cells.get((a, s, k))
                if not m or not x or ("odo14", s, k) in nv or (a, s, k) in nv:
                    continue
                both += 1
                pm, px = bool(m[0].get("pass")), bool(x[0].get("pass"))
                b += pm and not px
                c += px and not pm
        print(f"{a} vs odo14: pairs {both}, odo14-only pass {b}, {a}-only pass {c}, p = {mcnemar(b, c):.3f}")
    print("\nFAILURES (arm rep scene: status | why | failed | min clearance | contact | last events)")
    for (a, s, k), (r, d) in sorted(cells.items(), key=lambda kv: (kv[0][1], kv[0][2], ARMS.index(kv[0][0]))):
        if r.get("pass") or (a, s, k) in nv:
            continue
        ev = []
        try:
            for line in (d / "ticks.jsonl").read_text().splitlines()[-400:]:
                e = json.loads(line).get("event")
                if e and e not in ("world", "memory_moved", "plan_kept", "pace"):
                    ev.append(e)
        except Exception:
            pass
        print(f"{a:5} rep{k} {s}: {r.get('status')} | {str(r.get('why'))[:90]} | {r.get('failed')} | clr {r.get('min_clearance_m')} | contact {contacts(r)} | {ev[-5:]}")
    print("\nNO-VERDICT")
    for (a, s, k), (r, d) in sorted(nv.items()):
        print(a, k, s, r.get("status"), str(r.get("why"))[:100])


main()


def contact_pairs():
    """Contacts, the primary measure of this lab: per arm the runs with a contact, and McNemar on contact paired by (scene, repeat)."""
    cells = load()
    nv = {k for k, v in cells.items() if noverdict(v[0])}
    scenes = sorted({s for (_, s, _) in cells}); reps = sorted({k for (_, _, k) in cells})
    print("\nCONTACT (primary): runs with any contact sample / runs with a verdict")
    for a in ARMS:
        rs = [v[0] for k, v in cells.items() if k[0] == a and k not in nv]
        print(f"  {a:9} {sum(contacts(r) for r in rs)}/{len(rs)}")
    for a in ("candC", "candCpair"):
        b = c = both = 0
        for s in scenes:
            for k in reps:
                m, x = cells.get(("odo14", s, k)), cells.get((a, s, k))
                if not m or not x or ("odo14", s, k) in nv or (a, s, k) in nv:
                    continue
                both += 1
                cm, cx = contacts(m[0]), contacts(x[0])
                b += cm and not cx
                c += cx and not cm
        print(f"  {a} vs odo14: pairs {both}, contact only in odo14 {b}, only in {a} {c}, p = {mcnemar(b, c):.3f}")


contact_pairs()
