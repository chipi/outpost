"""Milestone A's final round, read against LEARNING-ARC-PLAN's criteria 1 to 8 (targets fixed 2026-12-20, criteria 5 and 7 amended 2026-12-24).
Arms: main (b371fb51) and candC (a8278ece, --nav-fix low-reach,arc-room,sweep-guard), interleaved, paired by (scene, repeat).
    python3 analyse.py [ROOT]"""
import collections, glob, json, math, sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/home/marko/.cache/rls/finalround/out")
ARMS = ["main", "candC"]
C1 = ["ch25-s2"] + [f"ch26-s{i}" for i in range(1, 9)] + [f"ch27-s{i}" for i in range(1, 9)]
C2 = [f"ch{c}-s{s}" for c in (29, 30, 31) for s in range(401, 409)]
C3 = [f"ch{c}-s{s}" for c in (1, 2, 3, 4, 14, 15) for s in range(1, 6)]
FLAKY = ["ch25-s2", "ch26-s1", "ch26-s3", "ch26-s6", "ch27-s4", "ch29-s308", "ch30-s301", "ch30-s302", "ch30-s303", "ch30-s305", "ch30-s306", "ch30-s308"]
SETS = {"c1": (C1, range(1, 4), 46), "c2": (C2, range(1, 4), 62), "c3": (C3, range(1, 4), 88)}


def load():
    cells = {}
    for a in ARMS:
        for f in sorted(glob.glob(f"{ROOT}/{a}/rep*/ch*-s*/run-*/result.json")):
            p = Path(f)
            cells[(a, p.parts[-3], int(p.parts[-4][3:]))] = (json.loads(p.read_text()), p.parent)
    return cells


def sound(r):
    tc = r.get("truth_copy") or {}
    c = r.get("contact") or {}
    return r.get("pass") is not None and (r.get("rtf") or 0) >= 0.95 and tc.get("unpaired", 1) == 0 and c.get("checked") is True


def contact(r):
    c = r.get("contact") or {}
    return int((c.get("contact_samples") or 0) > 0 or ((c.get("repose") or {}).get("contact_samples") or 0) > 0)


def fell(r):
    return int(any("fall" in str(x).lower() or "fell" in str(x).lower() for x in (r.get("failed") or [])) or "fell" in str(r.get("status")).lower())


def mcnemar(b, c):
    n = b + c
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n)


def main():
    cells = load()
    print("cells:", {a: sum(1 for k in cells if k[0] == a) for a in ARMS}, "of 270 each")
    unsound = {k for k, v in cells.items() if not sound(v[0])}
    for a in ARMS:
        n = sum(1 for k in cells if k[0] == a)
        u = sum(1 for k in unsound if k[0] == a)
        print(f"criterion 6, {a}: unsound {u} of {n} ({100 * u / max(n, 1):.1f} %, limit 5 %)")
    print("\nCRITERIA 1 TO 3 (sound runs passed / runs; a scene's failures)")
    for name, (scenes, reps, target) in SETS.items():
        for a in ARMS:
            rs = [(s, k, cells[(a, s, k)][0]) for s in scenes for k in reps if (a, s, k) in cells]
            ok = sum(1 for s, k, r in rs if r.get("pass") and (a, s, k) not in unsound)
            fails = collections.Counter(s for s, k, r in rs if not r.get("pass"))
            rule = "no scene failing all three" if name == "c1" else "no scene failing twice" if name == "c3" else ""
            bad = [s for s, n in fails.items() if (name == "c1" and n >= 3) or (name == "c3" and n >= 2)]
            verdict = "MET" if ok >= target and not bad and len(rs) == len(scenes) * 3 else "NOT MET" if len(rs) == len(scenes) * 3 else "INCOMPLETE"
            print(f"  {name} {a:6} {ok}/{len(rs)} (target {target}/{len(scenes) * 3}{', ' + rule if rule else ''}) failed scenes {dict(fails)} -> {verdict}")
    print("\nCRITERION 4 (contacts and falls, every run)")
    for a in ARMS:
        rs = [(k, v[0]) for k, v in cells.items() if k[0] == a]
        ct = [f"{k[1]} rep{k[2]}" for k, r in rs if contact(r)]
        fl = [f"{k[1]} rep{k[2]}" for k, r in rs if fell(r)]
        print(f"  {a:6} contacts {len(ct)} {ct}  falls {len(fl)} {fl}")
    print("\nCRITERION 5 (McNemar exact two-sided, by run, over c1 to c3 plus the flaky set at six repeats; both sides sound)")
    keys = {(s, k) for s in C1 + C2 + C3 for k in range(1, 4)} | {(s, k) for s in FLAKY for k in range(1, 7)}
    b = c = both = missing = 0
    for s, k in sorted(keys):
        m, x = cells.get(("main", s, k)), cells.get(("candC", s, k))
        if not m or not x or ("main", s, k) in unsound or ("candC", s, k) in unsound:
            missing += 1
            continue
        both += 1
        pm, px = bool(m[0].get("pass")), bool(x[0].get("pass"))
        b += pm and not px
        c += px and not pm
    print(f"  pairs {both} of {len(keys)} ({missing} missing or unsound), main-only pass {b}, candC-only pass {c}, p = {mcnemar(b, c):.4f} -> {'MET' if mcnemar(b, c) < 0.05 and c > b else 'NOT MET'}")
    print("\nFLAKY SET at six repeats (passes per scene, main / candC)")
    for s in FLAKY:
        row = [sum(1 for k in range(1, 7) if (a, s, k) in cells and cells[(a, s, k)][0].get("pass")) for a in ARMS]
        n = [sum(1 for k in range(1, 7) if (a, s, k) in cells) for a in ARMS]
        print(f"  {s:10} {row[0]}/{n[0]}  {row[1]}/{n[1]}")
    print("\nCRITERION 7 (the proximity alert, reported per run): alert_m and proximity, per arm")
    for a in ARMS:
        rs = [v[0] for k, v in cells.items() if k[0] == a]
        alerts = collections.Counter(r.get("alert_m") for r in rs)
        prox = [r.get("proximity") for r in rs if r.get("proximity")]
        mins = sorted(r.get("min_clearance_m") for r in rs if r.get("min_clearance_m") is not None)
        print(f"  {a:6} alert_m {dict(alerts)}; runs with a proximity record {len(prox)}; min clearance lowest {mins[:3]}")
    print("\nCRITERION 8 (each failed run, for its cause): arm rep scene: status | why | failed | clearance | contact")
    for (a, s, k), (r, d) in sorted(cells.items(), key=lambda kv: (kv[0][1], kv[0][2], ARMS.index(kv[0][0]))):
        if r.get("pass") and (a, s, k) not in unsound:
            continue
        print(f"  {a:6} rep{k} {s}: {r.get('status')} | {str(r.get('why'))[:100]} | {r.get('failed')} | clr {r.get('min_clearance_m')} | ct {contact(r)} | rtf {r.get('rtf')}{' | UNSOUND' if (a, s, k) in unsound else ''} | {d}")


main()
