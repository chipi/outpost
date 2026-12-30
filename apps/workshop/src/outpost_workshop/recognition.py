"""What a camera's picture lets a model recognise (`GET /sensors/{id}/recognition`): the newest recognition set kept beside the shared pages, and how big each of its things looks from a distance.

A set is `sensors/benches/recognition/<name>/result.json` and its pictures, written by `scripts/experiments/turntable.py page`. It says where it was made (the simulator, today) and with which sensor's view;
its results are shown on that sensor's page only. The size is the pinhole's, from the page's own fact `colour_hfov_deg`: a page without it gets none, and a different camera's angle never stands in for it."""
import json
import math
import re
from pathlib import Path

from worlds.catalogue import THINGS

ANGLE_FACT = "colour_hfov_deg"
FILE = re.compile(r"[a-z0-9_-]{1,60}\.png")
DISTANCES_M = [round(0.5 + 0.1 * k, 1) for k in range(76)]


def newest(root: Path) -> tuple:
    """(the newest set, its folder), or (None, None). A set that does not read is a set that is not there."""
    best = (None, None)
    for f in sorted((root / "benches" / "recognition").glob("*/result.json")):
        try:
            doc = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if isinstance(doc, dict) and doc.get("recognition_version") == 1 and (best[0] is None or doc["date"] >= best[0]["date"]):
            best = (doc, f.parent)
    return best


def of(root: Path, page: dict, url) -> dict:
    doc, _ = newest(root)
    fact = page["facts"].get(ANGLE_FACT)
    if doc is None:
        return {"sensor": page["id"], "tested": None, "seen": None}
    tested = seen = None
    if doc["sensor"] == page["id"]:
        tested = {k: doc[k] for k in ("date", "where", "models", "not_there")}
        tested["things"] = [{**{k: t[k] for k in ("id", "name", "asked", "found")}, "picture": url(t["picture"]), "looks": t.get("looks", []), "missed": [{**m, "picture": url(m["picture"])} for m in t["missed"]]} for t in doc["things"]]
    if fact is not None:
        focal = doc["width_px"] / 2 / math.tan(math.radians(fact["value"]) / 2)
        seen = {"angle_deg": fact["value"], "source": fact["source"], "width_px": doc["width_px"], "distances_m": DISTANCES_M,
                "things": [{"id": t["id"], "name": t["name"], "wide_m": t["wide_m"], "tall_m": t["tall_m"], "picture": url(t["picture"]), "narrowest_px": t["narrowest_px"],
                            "always": t["found"][doc["models"][0]["id"]] == t["asked"], "wide_px": [round(focal * t["wide_m"] / d, 1) for d in DISTANCES_M]} for t in doc["things"]]}
    return {"sensor": page["id"], "tested": tested, "seen": seen}


def things(root: Path, url) -> dict:
    """The tested things a person can put in a world, by the name the world's builder has for each (`GET /worlds/things`): its picture, one for each colour it was tested in, and how often each model found it."""
    doc, _ = newest(root)
    if doc is None:
        return {"where": None, "models": [], "things": []}
    out = []
    for t in doc["things"]:
        if (thing := t["id"].replace("_", " ")) in THINGS:
            colours = {c: url(p) for c, p in sorted(t.get("colours", {}).items(), reverse=True)}         # the first is the one it is put in with, so it is the one on its tile
            out.append({**{k: t[k] for k in ("name", "asked", "found", "wide_m", "tall_m")}, "thing": thing, "picture": next(iter(colours.values()), url(t["picture"])), "colours": colours})
    return {"where": doc["where"], "models": doc["models"], "things": out}


def picture(root: Path, name: str) -> Path | None:
    """The file of a picture the newest set names; None for any other name."""
    doc, folder = newest(root)
    if doc is None or not FILE.fullmatch(name) or name not in {p for t in doc["things"] for p in (t["picture"], *t.get("colours", {}).values(), *(m["picture"] for m in t["missed"]))}:
        return None
    f = (folder / name).resolve()
    return f if f.parent == folder.resolve() and f.is_file() else None
