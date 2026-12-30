"""The store's migration to schema version 6 (RFC-0040 section 3.1, step S3; ADR-0034 decision 5): a store as version 5 left it, a fixture
(tests/fixtures/store-v5.sql, the schema of 592b530 and a site with everything a site has), is opened by this build and converts itself:
the `site_maps` table and its one-default index appear, every row that was there is there unchanged, the sites go on working, and a second
open changes nothing.
and, from version 10 (store-v10.sql), the training ledger of RFC-0057 step 4: three tables and two append-only triggers, nothing older changed.
Run: cd apps/mission-control && uv run python tests/test_site_maps_migration.py"""

import base64
import re
import sqlite3
import tempfile
from pathlib import Path

from common import check, finish
from runfile import gridfile

from mission_control.sites import Sites
from mission_control.store import SCHEMA_VERSION, Store

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "store-v5.sql"
V5_TABLES = ("sites", "areas", "objects", "robot_sites", "goals", "goal_runs", "tokens", "decisions", "anomalies")


def dump(path) -> dict:
    """Every row of every version 5 table, as a plain read of the file."""
    db = sqlite3.connect(path)
    try:
        def columns(t):      # what version 5 had: the later migrations' columns (7's `placement`, 9's `scope`, 10's planner hashes) are not a change of a row
            return ", ".join(c[1] for c in db.execute(f"PRAGMA table_info({t})") if c[1] not in ("placement", "scope", "request_sha256", "prompt_sha256"))
        return {t: sorted(db.execute(f"SELECT {columns(t)} FROM {t}").fetchall(), key=repr) for t in V5_TABLES}
    finally:
        db.close()


def sql_of(db_all, name: str) -> str:
    return re.sub(r"\s+", " ", db_all("SELECT sql FROM sqlite_master WHERE name = ?", (name,))[0]["sql"]).strip()


with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "mission-control.sqlite"
    db = sqlite3.connect(path)
    db.executescript(FIXTURE.read_text())
    db.commit()
    check("the fixture is a version 5 store with three sites (one retired), areas, an object, a robot at a site, a run and a token",
          db.execute("PRAGMA user_version").fetchone()[0] == 5 and db.execute("SELECT COUNT(*) FROM sites").fetchone()[0] == 3
          and db.execute("SELECT COUNT(*) FROM goal_runs").fetchone()[0] == 1 and "site_maps" not in
          {r[0] for r in db.execute("SELECT name FROM sqlite_master")})
    db.close()
    before = dump(path)

    store = Store(path)
    check("opened by this build the store is at the current version, 16", store.one("PRAGMA user_version")["user_version"] == SCHEMA_VERSION == 16)
    check("the site_maps table is there and empty", store.all("SELECT * FROM site_maps") == [])
    check("every row of every older table is as it was: no site, area, object, run or token dropped or changed", dump(path) == before,
          [t for t in V5_TABLES if dump(path)[t] != before[t]])
    check("... three sites, one of them retired", before["sites"] and len(before["sites"]) == 3 and sum(r[6] for r in before["sites"]) == 1)

    sites = Sites(store)
    check("the sites work on the converted store: the library lists the two that are not retired, in the order they were made",
          [s["id"] for s in sites.list()] == ["home", "garden"])
    home = sites.get("home")
    check("... with what they had: dock, areas, objects", home["dock_pose"]["robot"] == "fake-1" and home["counts"]["areas"] == 2 and home["counts"]["objects"] == 1, home)
    check("... and no map: a site that existed has none, so nothing was made up for it; the library's summary says so",
          home["maps"] == 0 and home["default_map"] is None and sites.maps("home") == [] and sites.maps("garden") == []
          and [(s["maps"], s["default_map"]) for s in sites.list()] == [(0, None), (0, None)])
    check("a guardrail of the old store still names its area", sites.guardrails("home") == [{"name": "no_go_area", "area": "hall"}])

    # a site of the old store takes a map as a new one does
    yaml = gridfile.write(Path(tmp) / "src", "flat", "#...#.?..#.?", 4, 3, 0.05, (0.0, 0.0))
    body = {"name": "Plan", "yaml": yaml.read_text(), "pgm": base64.b64encode((yaml.parent / "flat.pgm").read_bytes()).decode()}
    kept = Sites(store, maps_dir=Path(tmp) / "site-maps")
    made = kept.import_map("home", body)
    kept.update_map("home", made["id"], {"default": True})
    check("a site that came from the old store takes a map and makes it the default, and the others have none",
          kept.get("home")["default_map"] == "plan" and kept.get("garden")["default_map"] is None and kept.get("home")["counts"]["areas"] == 2)
    store.execute("DELETE FROM site_maps")

    # the new table's guard: a site has at most one default map, in the store itself
    row = ("home", "a", "A", "grid_file", "pgm+yaml", "{}", 0.05, 4, 4, "[0,0]", "0" * 64, "{}", "{}", None, 1, 0, 1.0, 1.0)
    insert = ("INSERT INTO site_maps (site_id, id, name, source, format, anchor, resolution_m, width, height, origin, sha256, original, provenance,"
              " parent, is_default, retired, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)")
    store.execute(insert, row)
    try:
        store.execute(insert, ("home", "b", "B") + row[3:])
        two = True
    except sqlite3.IntegrityError:
        two = False
    check("the store itself refuses a second default map of one site", not two)
    store.execute(insert, ("garden", "a", "A") + row[3:])
    store.execute(insert, ("home", "c", "C") + row[3:14] + (0,) + row[15:])
    check("... another site has its own default, and a map that is not the default is any number", store.one("SELECT COUNT(*) AS n FROM site_maps")["n"] == 3)
    try:
        store.execute(insert, ("nowhere", "a", "A") + row[3:14] + (0,) + row[15:])
        orphan = True
    except sqlite3.IntegrityError:
        orphan = False
    check("a map of a site that does not exist is refused (the foreign key)", not orphan)
    store.execute("DELETE FROM site_maps")
    fresh_sql = {n: sql_of(Store(None).all, n) for n in ("site_maps", "site_maps_one_default")}
    migrated_sql = {n: sql_of(store.all, n) for n in ("site_maps", "site_maps_one_default")}
    check("the table and the index a store made at version 6 has are exactly the ones the migration makes (the schema and the migration say the same)",
          fresh_sql == migrated_sql and "UNIQUE INDEX" in migrated_sql["site_maps_one_default"], (fresh_sql, migrated_sql))
    store.close()

    again = Store(path)
    check("a second open converts nothing: the same version and the same rows", again.one("PRAGMA user_version")["user_version"] == SCHEMA_VERSION and dump(path) == before)
    again.close()

    db = sqlite3.connect(path)
    db.execute("PRAGMA user_version = 99")
    db.commit()
    db.close()
    try:
        Store(path)
        said = ""
    except RuntimeError as exc:
        said = str(exc)
    check("a store of a newer version is still refused, naming it", "schema version 99" in said, said)

# --- version 10 to 11 (RFC-0057 step 4): a store as version 10 left it gains the training ledger and keeps everything it had ----------------
FIXTURE10 = Path(__file__).resolve().parent / "fixtures" / "store-v10.sql"
V10_TABLES = ("sites", "areas", "objects", "site_maps", "robot_sites", "robot_environments", "goals", "goal_runs", "tokens", "decisions", "anomalies")
NEW = ("training_requests", "training_events", "training_imports")


def dump10(path) -> dict:
    db = sqlite3.connect(path)
    try:
        return {t: db.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall() for t in V10_TABLES}
    finally:
        db.close()


with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "mission-control.sqlite"
    db = sqlite3.connect(path)
    db.executescript(FIXTURE10.read_text())
    db.commit()
    names = {r[0] for r in db.execute("SELECT name FROM sqlite_master")}
    check("the version 10 fixture has a site, a run with both planner hashes, two tokens and a robot's environment, and none of the training tables",
          db.execute("PRAGMA user_version").fetchone()[0] == 10 and db.execute("SELECT COUNT(*) FROM goal_runs WHERE request_sha256 IS NOT NULL AND prompt_sha256 IS NOT NULL").fetchone()[0] == 1
          and db.execute("SELECT COUNT(*) FROM tokens").fetchone()[0] == 2 and db.execute("SELECT COUNT(*) FROM robot_environments").fetchone()[0] == 1 and not names & set(NEW))
    db.close()
    before = dump10(path)
    store = Store(path)
    check("a version 10 store opened by this build goes straight to version 16", store.one("PRAGMA user_version")["user_version"] == SCHEMA_VERSION == 16)
    check("every row of every older table is as it was: the site, the run, the tokens and their scopes, the robot's environment", dump10(path) == before and before["tokens"][1][3:] == (5.0, None, "no-real"), [t for t in V10_TABLES if dump10(path)[t] != before[t]])
    check("the three training tables are there and empty", all(store.all(f"SELECT * FROM {t}") == [] for t in NEW))
    fresh = {n: sql_of(Store(None).all, n) for n in (*NEW, "training_events_no_update", "training_events_no_delete")}
    migrated = {n: sql_of(store.all, n) for n in fresh}
    check("what the migrations make are exactly what a store made at version 13 has: the tables and the two append-only triggers, with the stored job (the schema and the migrations say the same)", fresh == migrated and len(migrated) == 5, (fresh, migrated))
    store.execute('INSERT INTO training_requests (job_id, trainer, kind, state, "commit", created_at, updated_at, client) VALUES (?,?,?,?,?,?,?,?)', ("f" * 64, "colab", "manual", "requested", "a" * 40, 1.0, 1.0, "marko"))
    store.execute("INSERT INTO training_events (request_id, n, at, from_state, to_state, client) VALUES (1, 1, 1.0, NULL, 'requested', 'marko')")
    try:
        store.execute('INSERT INTO training_requests (job_id, trainer, kind, state, "commit", created_at, updated_at, client) VALUES (?,?,?,?,?,?,?,?)', ("f" * 64, "colab", "manual", "requested", "a" * 40, 1.0, 1.0, "marko"))
        twice = True
    except sqlite3.IntegrityError:
        twice = False
    check("a job id is in the ledger once, in the store itself", not twice)
    try:
        store.execute("INSERT INTO training_events (request_id, n, at, from_state, to_state, client) VALUES (99, 1, 1.0, NULL, 'requested', 'marko')")
        orphan = True
    except sqlite3.IntegrityError:
        orphan = False
    check("an event of a request that does not exist is refused (the foreign key)", not orphan)
    store.close()
    again = Store(path)
    check("a second open converts nothing: the same version, the older rows, and the request that was added", again.one("PRAGMA user_version")["user_version"] == 16 and dump10(path) == before
          and again.one("SELECT COUNT(*) AS n FROM training_requests")["n"] == 1)
    again.close()

# --- version 11 to 12 (RFC-0057 step 5's review, M4): a store as version 11 left it keeps every request and gains a nullable job_json -------------------
FIXTURE11 = Path(__file__).resolve().parent / "fixtures" / "store-v11.sql"
TRAINING = ("training_requests", "training_events", "training_imports")


def dump_training(path) -> dict:
    db = sqlite3.connect(path)
    try:
        return {t: db.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall() for t in TRAINING}
    finally:
        db.close()


with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "mission-control.sqlite"
    db = sqlite3.connect(path)
    db.executescript(FIXTURE11.read_text())
    db.commit()
    cols = [r[1] for r in db.execute("PRAGMA table_info(training_requests)")]
    check("the version 11 fixture (made by the code before this change) has two requests, four events, an import, and no job_json",
          db.execute("PRAGMA user_version").fetchone()[0] == 11 and "job_json" not in cols and db.execute("SELECT COUNT(*) FROM training_requests").fetchone()[0] == 2
          and db.execute("SELECT COUNT(*) FROM training_events").fetchone()[0] == 4 and db.execute("SELECT COUNT(*) FROM training_imports").fetchone()[0] == 1)
    db.close()
    before = dump_training(path)
    store = Store(path)
    check("opened by this build it is at version 16", store.one("PRAGMA user_version")["user_version"] == SCHEMA_VERSION == 16)
    after = dump_training(path)
    check("every request, event and import is as it was, with job_json NULL on the requests (a request from before has no stored job)",
          [r[:13] for r in after["training_requests"]] == [r[:13] for r in before["training_requests"]] and all(r[13] is None for r in after["training_requests"])
          and after["training_events"] == before["training_events"] and after["training_imports"] == before["training_imports"], after["training_requests"])
    check("the append-only triggers are still there", all(store.one("SELECT name FROM sqlite_master WHERE name = ?", (n,)) for n in ("training_events_no_update", "training_events_no_delete")))
    fresh = sql_of(Store(None).all, "training_requests")
    check("the migration and the schema say the same of training_requests (the column list)", [c["name"] for c in store.all("PRAGMA table_info(training_requests)")]
          == [c["name"] for c in Store(None).all("PRAGMA table_info(training_requests)")] and "job_json" in fresh, fresh)
    store.close()
    again = Store(path)
    check("a second open converts nothing", again.one("PRAGMA user_version")["user_version"] == 16 and dump_training(path) == after)
    again.close()

# --- version 13 to 14 (RFC-0059 step P4): the promotions table and its two append-only triggers; nothing that was there changes ------------------------------
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "mission-control.sqlite"
    seed = Store(path)
    seed.execute("INSERT INTO tokens (client, hash, created_at, scope) VALUES ('operator', 'h1', 1.0, 'approver')")
    seed.execute("INSERT INTO tasks (robot, text, state, doc, run, created_at) VALUES ('duck', 'go to the kitchen', 'done', '{}', '{}', 2.0)")
    want = {t: sql_of(seed.all, t) for t in ("promotions", "promotions_no_update", "promotions_no_delete")}
    seed.close()
    db = sqlite3.connect(path)
    db.executescript("DROP TRIGGER promotions_no_update; DROP TRIGGER promotions_no_delete; DROP TABLE promotions; DROP TABLE world_rooms; DROP TABLE object_notes; PRAGMA user_version = 13;")
    db.commit()
    old_rows = {t: db.execute(f"SELECT * FROM {t}").fetchall() for t in ("tokens", "tasks")}
    check("the version 13 store (this build's schema without the promotions table) has a token and a task and no promotions",
          db.execute("PRAGMA user_version").fetchone()[0] == 13 and len(old_rows["tokens"]) == len(old_rows["tasks"]) == 1
          and not db.execute("SELECT name FROM sqlite_master WHERE name LIKE 'promotions%'").fetchall())
    db.close()
    store = Store(path)
    check("opened by this build it is at version 16", store.one("PRAGMA user_version")["user_version"] == SCHEMA_VERSION == 16)
    check("the promotions table is there and empty, and the migration and the schema say the same of it and of its two triggers",
          store.all("SELECT * FROM promotions") == [] and {t: sql_of(store.all, t) for t in want} == want, {t: sql_of(store.all, t) for t in want})
    check("every row of the older tables is as it was", {t: [tuple(r.values()) for r in store.all(f"SELECT * FROM {t}")] for t in old_rows} == old_rows)
    store.execute("INSERT INTO promotions (at, robot, kind, version, from_version, model_sha256, client, reason) VALUES (1.0, 'duck', 'promote', 3, 2, ?, 'operator', 'why')", ("a" * 64,))
    for sql in ("UPDATE promotions SET reason = 'x'", "DELETE FROM promotions"):
        try:
            store.execute(sql)
            refused = False
        except sqlite3.DatabaseError as exc:
            refused = "append-only" in str(exc)
        check(f"must fail: {sql.split()[0]} on a migrated store's promotions is refused", refused)
    try:
        store.execute("INSERT INTO promotions (at, robot, kind, version, from_version, client, reason) VALUES (1.0, 'duck', 'sideways', 3, 2, 'operator', 'why')")
        refused = False
    except sqlite3.DatabaseError:
        refused = True
    check("must fail: a kind other than promote or back is refused", refused and len(store.all("SELECT * FROM promotions")) == 1)
    store.close()
    again = Store(path)
    check("a second open converts nothing: version 16, the one row", again.one("PRAGMA user_version")["user_version"] == 16 and len(again.all("SELECT * FROM promotions")) == 1)
    again.close()

finish("SITE MAPS MIGRATION")
