"""The played drives' API (RFC-0067): the sets, one set with a word for each drive in whole centimetres, one drive with both believed paths. A drive with one side is listed apart, a damaged file
is named and does not hide the others, and no name reaches outside <data>/playbacks. Nothing under the data folder changes.
Run: cd apps/observatory && uv run python tests/test_drives.py"""

import tempfile
import urllib.error
from pathlib import Path

import drives_fixtures as F
from helpers import Checks, catalog, get, serve

check = Checks("DRIVES")


def status(base, path):
    try:
        return get(base, path)[0]
    except urllib.error.HTTPError as e:
        return e.code


with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    data.mkdir()
    httpd, base = serve(catalog(data), follow=False)
    try:
        check("no folder: no sets", get(base, "/api/v1/playbacks")[1] == {"sets": []})
        for run, a, b in (("bot/room/r1", 0.30, 0.05), ("bot/room/r2", 0.05, 0.12), ("bot/room/r3", 0.051, 0.054)):
            F.kept(data, "finer-map", "old", run, a)
            F.kept(data, "finer-map", "new", run, b, code="def456")
        F.kept(data, "finer-map", "old", "bot/room/r4", 0.1)
        for side in ("old", "new"):
            F.kept(data, "finer-map", side, "bot/room/r5", 0.1, **({"points": []} if side == "new" else {}))
        (data / "outside.json").write_text("{}")
        (data / "playbacks" / "linked").symlink_to(data / "playbacks" / "finer-map")
        before = {str(p): p.stat().st_mtime_ns for p in data.rglob("*")}
        sets = get(base, "/api/v1/playbacks")[1]["sets"]
        check("the set, its drives with both sides counted, a link not followed", [(s["id"], s["drives"], s["one_sided"]) for s in sets] == [("finer-map", 4, 1)], sets)
        one = get(base, "/api/v1/playbacks/finer-map")[1]
        check("the words are of whole centimetres: equal ones are the same", [d["word"] for d in one["drives"]] == ["better", "worse", "same"] and one["counts"] == {"better": 1, "worse": 1, "same": 1}, one)
        check("both codes are named", one["codes"] == {"old": ["abc123"], "new": ["def456"]}, one["codes"])
        check("a drive with one side is apart; a damaged one is named and hides nothing", one["one_sided"] == ["bot~room~r4"] and len(one["unreadable"]) == 1 and "r5" in one["unreadable"][0], one)
        d = get(base, "/api/v1/playbacks/finer-map/bot~room~r1")[1]
        check("one drive: its run, the truth and both paths", d["run"] == "bot/room/r1" and len(d["truth"]) == 50 and d["old"]["points"][0][4] == 0.30 and d["new"]["error_m"]["median"] == 0.05, str(d)[:200])
        codes = {p: status(base, f"/api/v1/playbacks/{p}") for p in ("nope", "..", "%2e%2e", "linked", "finer-map/bot~room~r4", "finer-map/bot~room~r5", "finer-map/..%2f..%2foutside", "finer-map/a/b")}
        check("unknown, one-sided and escaping names are 404, a damaged one 409", codes.pop("finer-map/bot~room~r5") == 409 and set(codes.values()) == {404}, codes)
        check("nothing was written", before == {str(p): p.stat().st_mtime_ns for p in data.rglob("*")})
        check("the page answers, and with a slash at its end it goes to the one address", status(base, "/drives") == 200 and status(base, "/drives/?set=finer-map") == 200)
    finally:
        httpd.shutdown()
check.done()
