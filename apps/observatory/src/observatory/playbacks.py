"""The played drives (RFC-0067): `<data>/playbacks/<set>/old|new/<robot~scene~run>.json`, read only.

`outpost-runner playback RUN --position --set NAME --as old|new` writes each file: a recorded drive's position found again by one checkout's code. A drive that both codes played is
compared; one with a single side is listed apart. The words are of whole centimetres, as the page shows them: two medians that read the same are "about the same". Nothing here says that a
version is good: how the robot would have driven with it is not in a recording."""

import json
import re
from pathlib import Path

SIDES = ("old", "new")
SET = re.compile(r"(?!\.+$)(?!.*\.\.)[A-Za-z0-9_.-]+")
DRIVE = re.compile(r"(?!.*\.\.)[A-Za-z0-9_.-]+(~[A-Za-z0-9_.-]+){2}")
MAX_BYTES = 4 * 1024 * 1024         # a kept drive is under 100 KB


class NotFound(Exception):
    pass


class Damaged(Exception):
    pass


def folder(data: Path) -> Path:
    return Path(data) / "playbacks"


def _rows(v, n: int) -> bool:
    return isinstance(v, list) and bool(v) and all(isinstance(r, list) and len(r) == n and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in r[:4]) and
                                                   (n < 5 or r[4] is None or isinstance(r[4], (int, float))) for r in v)


def _nothing(name: str):
    raise ValueError(f"{name} is not a JSON number")


def _read(p: Path) -> dict:
    try:
        if p.is_symlink() or not p.is_file() or p.stat().st_size > MAX_BYTES:
            raise Damaged(f"{p.parent.name}/{p.name} is not a kept drive")
        doc = json.loads(p.read_text(encoding="utf-8"), parse_constant=_nothing)
    except (OSError, ValueError, RecursionError) as e:
        raise Damaged(f"{p.parent.name}/{p.name} cannot be read: {type(e).__name__}") from None
    e = doc.get("error_m") if isinstance(doc, dict) else None
    if not isinstance(e, dict) or not all(isinstance(e.get(k), (int, float)) for k in ("median", "worst")) or doc.get("playback") != 1 or not isinstance(doc.get("code"), str) \
            or doc.get("run") != p.stem.replace("~", "/") or not _rows(doc.get("points"), 5) or not _rows(doc.get("truth"), 4):
        raise Damaged(f"{p.parent.name}/{p.name} does not have a kept drive's shape")
    return doc


def _names(root: Path, side: str) -> set:
    d = root / side
    return {p.stem for p in d.glob("*.json") if DRIVE.fullmatch(p.stem)} if d.is_dir() and not d.is_symlink() else set()


def _root(data: Path, name: str) -> Path:
    root = folder(data) / name
    if not SET.fullmatch(name) or root.is_symlink() or not root.is_dir():
        raise NotFound(f"no set of played drives {name!r}")
    return root


def word(old_m: float, new_m: float) -> str:
    a, b = round(100 * old_m), round(100 * new_m)
    return "same" if a == b else "better" if b < a else "worse"


def listing(data: Path) -> dict:
    """The sets, the newest first: {sets: [{id, drives, one_sided, made_ns}]}."""
    out = []
    for root in folder(data).iterdir() if folder(data).is_dir() else ():
        if SET.fullmatch(root.name) and root.is_dir() and not root.is_symlink():
            old, new = _names(root, "old"), _names(root, "new")
            if old | new:
                out.append({"id": root.name, "drives": len(old & new), "one_sided": len(old ^ new), "made_ns": max(p.stat().st_mtime_ns for s in SIDES for p in (root / s).glob("*.json"))})
    return {"sets": sorted(out, key=lambda s: -s["made_ns"])}


def one_set(data: Path, name: str) -> dict:
    """{id, codes: {old: [code], new: [code]}, drives: [{id, run, from, to, seconds, old, new, word}], counts, one_sided: [id], unreadable: [why]}."""
    root = _root(data, name)
    old, new = _names(root, "old"), _names(root, "new")
    drives, bad, codes = [], [], {s: set() for s in SIDES}
    for d in sorted(old & new):
        try:
            a, b = (_read(root / s / f"{d}.json") for s in SIDES)
        except Damaged as e:
            bad.append(str(e))
            continue
        codes["old"].add(a["code"])
        codes["new"].add(b["code"])
        t = a["truth"]
        drives.append({"id": d, "run": a["run"], "from": t[0][1:3], "to": t[-1][1:3], "seconds": round(t[-1][0] - t[0][0], 1), "old": a["error_m"], "new": b["error_m"],
                       "word": word(a["error_m"]["median"], b["error_m"]["median"])})
    return {"id": name, "codes": {s: sorted(c) for s, c in codes.items()}, "drives": drives, "counts": {w: sum(d["word"] == w for d in drives) for w in ("better", "worse", "same")},
            "one_sided": sorted(old ^ new), "unreadable": bad}


def one_drive(data: Path, name: str, drive: str) -> dict:
    """{id, run, truth, old: {code, error_m, points}, new: the same}: the points `[t, x, y, yaw, metres off or null]`, the truth `[t, x, y, yaw]`, t in seconds from the recording's start."""
    root = _root(data, name)
    if not DRIVE.fullmatch(drive) or any(drive not in _names(root, s) for s in SIDES):
        raise NotFound(f"no drive {drive!r} with both versions in {name!r}")
    a, b = (_read(root / s / f"{drive}.json") for s in SIDES)
    return {"id": drive, "run": a["run"], "truth": a["truth"], **{s: {k: d[k] for k in ("code", "error_m", "points")} for s, d in (("old", a), ("new", b))}}
