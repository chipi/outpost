"""The index's unit, serial and role columns (RFC-0042's amendment of 2026-12-22, A4): a bench run's session, NULL for any other kind; GET /api/v1/runs filters on them,
AND-ed with robot, scene and status; an index from before the columns gains them in place.
Run: cd apps/observatory && uv run python tests/test_index_bench.py"""

import gc
import sqlite3
import tempfile
from pathlib import Path

from helpers import T0_NS, Checks, catalog, get, make_run, scene, serve, tick
from make_stand_fixture import PART, SESSION, records
from runfile import keys, mcapio, sensors
from runfile.catalog import bench_columns

check = Checks("INDEX BENCH")
HEAD = [(0.0, "epoch", {"map_to_world": [1.0, 0.0, 0.0]})]
X, Y, SNAP, ROBOT = "stand/unmapped/x-1", "stand/unmapped/y-1", "stand/unmapped/x-1-snap", "duck/empty-floor/a"
SERIAL = {"x": "14442C10D13EABCD00", "y": "14442C10D13EFFFF11"}


def bench(data: Path, key: str, label: str, serial: str, role: str = "explore") -> None:
    session = dict(SESSION, role=role, units=[{"label": label, "sensor": "oak"}], device=dict(SESSION["device"], serial=serial))
    rec = mcapio.Recorder(keys.run_dir(data, key), mcapio.new_run(key, {"name": sensors.STAND}, "unmapped", "bench", T0_NS, "writer", None, None,
                                                                   writer={"program": "outpost-sensor", "version": "0.1.0"}, parts=[PART], session=session))
    for r in records(phone=False):
        rec.add(*r)
    rec.add(2.0, "end", {"verdict": "ended", "reason": "stop"})
    rec.close()


def listed(base: str, query: str) -> list:
    code, body, _ = get(base, "/api/v1/runs" + query)
    return sorted(r["key"] for r in body) if code == 200 else [f"HTTP {code}"]


with tempfile.TemporaryDirectory() as tmp:
    data, idx = Path(tmp) / "data", Path(tmp) / "state" / "index.sqlite"
    cat = catalog(data, index=idx)
    cat.put_scene(scene())
    make_run(data, ROBOT, HEAD + [tick(1.0, 0.0), (4.0, "end", {"verdict": "ended"})])
    bench(data, X, "x", SERIAL["x"])
    bench(data, Y, "y", SERIAL["y"])
    bench(data, SNAP, "x", SERIAL["x"], role="snapshot")
    cat.scan()
    httpd, base = serve(cat, follow=False)

    row = cat.index.row(ROBOT)
    check("a robot run has NULL unit, serial and role in the index", (row["unit"], row["serial"], row["role"]) == (None, None, None), row)
    check("a bench run's row holds its unit's label, the device's serial and the role",
          (lambda r: (r["unit"], r["serial"], r["role"]))(cat.index.row(Y)) == ("y", SERIAL["y"], "explore"))
    by = {r["key"]: r for r in cat.list_runs()}
    check("the list's items carry unit, serial and role, null for the robot run",
          (by[X]["unit"], by[X]["serial"], by[X]["role"]) == ("x", SERIAL["x"], "explore") and (by[SNAP]["role"], by[ROBOT]["unit"]) == ("snapshot", None), by[X])
    check("GET /api/v1/runs lists all four with no filter", listed(base, "") == sorted([ROBOT, X, Y, SNAP]), listed(base, ""))
    check("?robot=stand&unit=x returns only unit x's runs", listed(base, "?robot=stand&unit=x") == sorted([X, SNAP]), listed(base, "?robot=stand&unit=x"))
    check("?role=snapshot returns only the snapshot", listed(base, "?role=snapshot") == [SNAP], listed(base, "?role=snapshot"))
    check("?role=explore&unit=x: the filters are AND-ed", listed(base, "?role=explore&unit=x") == [X], listed(base, "?role=explore&unit=x"))
    check("?serial= finds that device's runs", listed(base, "?serial=" + SERIAL["y"]) == [Y], listed(base, "?serial=" + SERIAL["y"]))
    check("a bench filter with a robot that is not stand returns nothing", listed(base, "?robot=duck&unit=x") == [])
    check("the robot run is returned by none of unit, serial and role",
          all(ROBOT not in listed(base, q) for q in ("?unit=x", "?unit=y", "?serial=" + SERIAL["x"], "?role=explore", "?role=snapshot")))
    check("?status=ended&role=explore combines with status", listed(base, "?status=ended&role=explore") == sorted([X, Y]), listed(base, "?status=ended&role=explore"))
    httpd.shutdown()

    # an index written before the columns: the rows have none, and the runs are final, so only the forgotten signature makes a scan read them again
    del cat, httpd
    gc.collect()
    db = sqlite3.connect(idx)
    db.executescript("alter table runs drop column unit; alter table runs drop column serial; alter table runs drop column role;")
    db.commit()
    db.close()
    cat2 = catalog(data, index=idx)
    have = {r[1] for r in cat2.index.db.execute("pragma table_info(runs)")}
    check("an index from before the columns gains them on opening", {"unit", "serial", "role"} <= have, sorted(have))
    cat2.scan()
    got = {r["key"]: (r["unit"], r["serial"], r["role"]) for r in cat2.list_runs()}
    check("and its runs are read again: the bench runs have them, the robot run still NULL",
          got == {ROBOT: (None, None, None), X: ("x", SERIAL["x"], "explore"), Y: ("y", SERIAL["y"], "explore"), SNAP: ("x", SERIAL["x"], "snapshot")}, got)

for bad in ({"units": ["x"]}, {"units": "oak"}, {"device": []}, {"units": [{"label": "x"}], "device": "oak"}):
    got = bench_columns({"kind": "bench", "session": dict(SESSION, **bad)})
    check(f"a session with {bad} indexes without raising: the bad part is None", (got["unit"] is None if "units" in bad and bad["units"] != [{"label": "x"}] else True) and (got["serial"] is None if "device" in bad else True), got)
check("a session that is not an object indexes as three Nones", bench_columns({"kind": "bench", "session": "oak"}) == {"unit": None, "serial": None, "role": None})

check.done()
