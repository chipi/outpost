"""Mission Control's SQLite store (RFC-0014 §3.4.6, requirement O20): sites, areas, objects, goals, goal
runs, their decisions and their anomalies. One connection shared by the threads, serialised by a lock."""

import json
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

SCHEMA_VERSION = 16

# version -> what takes a store of that version to the next.
MIGRATIONS = {
    # to 2: one goal on several robots (RFC-0014 section 3.4.4): a run may have a parent (the group) and a group says how its
    # robots share the goal
    1: "ALTER TABLE goal_runs ADD COLUMN parent_id INTEGER; ALTER TABLE goal_runs ADD COLUMN share TEXT;",
    # to 3: per-client tokens, and the client a goal run was commanded by (RFC-0014 section 3.9)
    2: "ALTER TABLE goal_runs ADD COLUMN client TEXT;"
       " CREATE TABLE tokens (id INTEGER PRIMARY KEY AUTOINCREMENT, client TEXT NOT NULL, hash TEXT NOT NULL UNIQUE,"
       " created_at REAL NOT NULL, revoked_at REAL);",
    # to 4: a goal run's anomalies, as its navigator raised them (RFC-0019's record; phase 5 item 3 step 3)
    3: "CREATE TABLE anomalies (run_id INTEGER NOT NULL REFERENCES goal_runs(id), n INTEGER NOT NULL, at REAL NOT NULL,"
       " data TEXT NOT NULL, PRIMARY KEY (run_id, n));",
    # to 5: the robot's facts as read when the run started (RFC-0032 section 3.1), so a run says what the robot ran
    4: "ALTER TABLE goal_runs ADD COLUMN facts TEXT;",
    # to 6: a site's maps (RFC-0040 section 3.1, step S3): the record of each; the files are in a folder beside the store. A site that
    # exists has no map, so nothing is converted; one default per site is the unique index
    5: "CREATE TABLE site_maps ("
       " site_id TEXT NOT NULL REFERENCES sites(id), id TEXT NOT NULL, name TEXT NOT NULL, source TEXT NOT NULL,"
       " format TEXT NOT NULL, anchor TEXT NOT NULL, resolution_m REAL NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL,"
       " origin TEXT NOT NULL, sha256 TEXT NOT NULL, original TEXT NOT NULL, provenance TEXT NOT NULL, parent TEXT,"
       " is_default INTEGER NOT NULL DEFAULT 0, retired INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, updated_at REAL NOT NULL,"
       " PRIMARY KEY (site_id, id));"
       " CREATE UNIQUE INDEX site_maps_one_default ON site_maps(site_id) WHERE is_default = 1;",
    # to 7: where the navigator server put the robot before the goal started (ADR-0040 decision 3, amendment 2 change 3): its `placement`, as copied
    6: "ALTER TABLE goal_runs ADD COLUMN placement TEXT;",
    # to 8: the environment the operator chose for a robot (ADR-0040 decision 4), kept across a restart of Mission Control
    7: "CREATE TABLE robot_environments (robot_id TEXT PRIMARY KEY, environment TEXT NOT NULL);",
    # to 9: a token's scope (RFC-0053 part 5, step 0). Null is no limit: every token made before this keeps the rights it had
    8: "ALTER TABLE tokens ADD COLUMN scope TEXT;",
    # to 10: the planner call a goal came from (RFC-0053 part 5, steps 1 and 2): the proxy's request hash and the hash of the system prompt it
    # was made under. Null for a goal that was not planned by the model, and for every run made before
    9: "ALTER TABLE goal_runs ADD COLUMN request_sha256 TEXT; ALTER TABLE goal_runs ADD COLUMN prompt_sha256 TEXT;",
    # to 11: the training-request ledger (RFC-0057 section 4, step 4): a request per job, its states as an append-only list of events, and the confirm of an
    # import the operator ran with the CLI. New tables only: nothing that was there changes. `commit` is quoted: it is a SQL keyword
    10: (
        'CREATE TABLE training_requests ( '
        'id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL UNIQUE, trainer TEXT NOT NULL, kind TEXT NOT NULL, state TEXT NOT NULL, '
        '"commit" TEXT NOT NULL, cap_usd REAL, cap_gpu_h REAL, window_end TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL, client TEXT NOT NULL, note TEXT); '
        'CREATE TABLE training_events ( '
        'request_id INTEGER NOT NULL REFERENCES training_requests(id), n INTEGER NOT NULL, at REAL NOT NULL, from_state TEXT, to_state TEXT NOT NULL, '
        'client TEXT NOT NULL, note TEXT, PRIMARY KEY (request_id, n)); '
        "CREATE TRIGGER training_events_no_update BEFORE UPDATE ON training_events BEGIN SELECT RAISE(ABORT, 'training_events is append-only'); END; "
        "CREATE TRIGGER training_events_no_delete BEFORE DELETE ON training_events BEGIN SELECT RAISE(ABORT, 'training_events is append-only'); END; "
        'CREATE TABLE training_imports ( '
        'request_id INTEGER PRIMARY KEY REFERENCES training_requests(id), bundle_sha256 TEXT NOT NULL, model_sha256 TEXT NOT NULL, at REAL NOT NULL, client TEXT NOT NULL); '
    ),
    # to 12 (RFC-0057 step 5's review, M4): the validated canonical job a request was made from, so the press can show what it approves (repo, entry, arguments, inputs, out_dir) and
    # the go can check it again. Null for a request made before this, which cannot be approved until its job is recorded again
    11: "ALTER TABLE training_requests ADD COLUMN job_json TEXT;",
    # to 13 (RFC-0061 S2): a task, one sentence worked through as goal runs: its plan with every version of it is `doc`, what its first step runs with is `run`
    12: """CREATE TABLE tasks (
  id INTEGER PRIMARY KEY AUTOINCREMENT, robot TEXT NOT NULL, text TEXT NOT NULL, state TEXT NOT NULL, doc TEXT NOT NULL, run TEXT NOT NULL,
  client TEXT, created_at REAL NOT NULL, ended_at REAL);""",
    # to 14 (RFC-0059 step P4, PRD-005 FR6): the record that the operator put a trained model on a simulated robot, and that they went back: append-only, one row each.
    # New table only: nothing that was there changes. `model_sha256` is null for a going back to the rules
    13: """CREATE TABLE promotions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, robot TEXT NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('promote', 'back')),
  version INTEGER NOT NULL, from_version INTEGER NOT NULL, model_sha256 TEXT, client TEXT NOT NULL, reason TEXT NOT NULL,
  project TEXT, attempt TEXT, comparison TEXT);
CREATE TRIGGER promotions_no_update BEFORE UPDATE ON promotions BEGIN SELECT RAISE(ABORT, 'promotions is append-only'); END;
CREATE TRIGGER promotions_no_delete BEFORE DELETE ON promotions BEGIN SELECT RAISE(ABORT, 'promotions is append-only'); END;
""",
    # to 15 (RFC-0063): what was last written into a site for each room of a made world, so a person's own change to an area is seen and left alone. New table only
    14: """CREATE TABLE world_rooms (
  site_id TEXT NOT NULL REFERENCES sites(id), room TEXT NOT NULL, area_id TEXT NOT NULL, name TEXT NOT NULL, outline TEXT NOT NULL, PRIMARY KEY (site_id, room));""",
    # to 16 (RFC-0066 T1): what is noted of a thing of a site, one row a value, and who said it. `objects` keeps what the camera said, which sightings are matched by. New table only
    15: """CREATE TABLE object_notes (
  site_id TEXT NOT NULL, object_id TEXT NOT NULL, field TEXT NOT NULL, value TEXT NOT NULL, by TEXT NOT NULL, at REAL NOT NULL,
  PRIMARY KEY (site_id, object_id, field), FOREIGN KEY (site_id, object_id) REFERENCES objects(site_id, id));""",
}

SCHEMA = """
CREATE TABLE sites (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, frame TEXT NOT NULL DEFAULT 'site',
  dock_pose TEXT, guardrails TEXT NOT NULL DEFAULT '[]', retired INTEGER NOT NULL DEFAULT 0,
  created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE areas (
  site_id TEXT NOT NULL REFERENCES sites(id), id TEXT NOT NULL, name TEXT NOT NULL, type TEXT,
  outline TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL,
  PRIMARY KEY (site_id, id));
CREATE TABLE objects (
  site_id TEXT NOT NULL REFERENCES sites(id), id TEXT NOT NULL, kind TEXT NOT NULL, label TEXT,
  x REAL NOT NULL, y REAL NOT NULL, parts TEXT NOT NULL, confirmed INTEGER NOT NULL,
  landmark REAL NOT NULL, permanence REAL, confidence REAL NOT NULL, n INTEGER NOT NULL,
  unique_kind INTEGER NOT NULL, first_seen REAL NOT NULL, last_seen REAL NOT NULL,
  seen_by TEXT NOT NULL, evidence TEXT NOT NULL, PRIMARY KEY (site_id, id));
CREATE TABLE site_maps (
  site_id TEXT NOT NULL REFERENCES sites(id), id TEXT NOT NULL, name TEXT NOT NULL, source TEXT NOT NULL,
  format TEXT NOT NULL, anchor TEXT NOT NULL, resolution_m REAL NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL,
  origin TEXT NOT NULL, sha256 TEXT NOT NULL, original TEXT NOT NULL, provenance TEXT NOT NULL, parent TEXT,
  is_default INTEGER NOT NULL DEFAULT 0, retired INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, updated_at REAL NOT NULL,
  PRIMARY KEY (site_id, id));
CREATE UNIQUE INDEX site_maps_one_default ON site_maps(site_id) WHERE is_default = 1;
CREATE TABLE robot_sites (robot_id TEXT PRIMARY KEY, site_id TEXT NOT NULL REFERENCES sites(id));
CREATE TABLE robot_environments (robot_id TEXT PRIMARY KEY, environment TEXT NOT NULL);
CREATE TABLE goals (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, folder TEXT NOT NULL, spec TEXT NOT NULL,
  retired INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE goal_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, goal_id INTEGER REFERENCES goals(id), goal TEXT NOT NULL,
  robot TEXT NOT NULL, site_id TEXT, target TEXT NOT NULL, state TEXT NOT NULL, reason TEXT,
  progress TEXT, result TEXT, broken TEXT, guardrails TEXT NOT NULL, conditions TEXT NOT NULL,
  run_key TEXT, as_expected INTEGER, created_at REAL NOT NULL, started_at REAL, ended_at REAL,
  parent_id INTEGER, share TEXT, client TEXT, facts TEXT, placement TEXT, request_sha256 TEXT, prompt_sha256 TEXT);
CREATE TABLE tokens (
  id INTEGER PRIMARY KEY AUTOINCREMENT, client TEXT NOT NULL, hash TEXT NOT NULL UNIQUE,
  created_at REAL NOT NULL, revoked_at REAL, scope TEXT);
CREATE TABLE tasks (
  id INTEGER PRIMARY KEY AUTOINCREMENT, robot TEXT NOT NULL, text TEXT NOT NULL, state TEXT NOT NULL, doc TEXT NOT NULL, run TEXT NOT NULL,
  client TEXT, created_at REAL NOT NULL, ended_at REAL);
CREATE TABLE world_rooms (
  site_id TEXT NOT NULL REFERENCES sites(id), room TEXT NOT NULL, area_id TEXT NOT NULL, name TEXT NOT NULL, outline TEXT NOT NULL,
  PRIMARY KEY (site_id, room));
CREATE TABLE object_notes (
  site_id TEXT NOT NULL, object_id TEXT NOT NULL, field TEXT NOT NULL, value TEXT NOT NULL, by TEXT NOT NULL, at REAL NOT NULL,
  PRIMARY KEY (site_id, object_id, field), FOREIGN KEY (site_id, object_id) REFERENCES objects(site_id, id));
CREATE TABLE decisions (
  run_id INTEGER NOT NULL REFERENCES goal_runs(id), n INTEGER NOT NULL, at REAL NOT NULL,
  text TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (run_id, n));
CREATE TABLE anomalies (
  run_id INTEGER NOT NULL REFERENCES goal_runs(id), n INTEGER NOT NULL, at REAL NOT NULL,
  data TEXT NOT NULL, PRIMARY KEY (run_id, n));
CREATE TABLE training_requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL UNIQUE, trainer TEXT NOT NULL, kind TEXT NOT NULL, state TEXT NOT NULL,
  "commit" TEXT NOT NULL, cap_usd REAL, cap_gpu_h REAL, window_end TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL, client TEXT NOT NULL, note TEXT, job_json TEXT);
CREATE TABLE training_events (
  request_id INTEGER NOT NULL REFERENCES training_requests(id), n INTEGER NOT NULL, at REAL NOT NULL, from_state TEXT, to_state TEXT NOT NULL,
  client TEXT NOT NULL, note TEXT, PRIMARY KEY (request_id, n));
CREATE TRIGGER training_events_no_update BEFORE UPDATE ON training_events BEGIN SELECT RAISE(ABORT, 'training_events is append-only'); END;
CREATE TRIGGER training_events_no_delete BEFORE DELETE ON training_events BEGIN SELECT RAISE(ABORT, 'training_events is append-only'); END;
CREATE TABLE training_imports (
  request_id INTEGER PRIMARY KEY REFERENCES training_requests(id), bundle_sha256 TEXT NOT NULL, model_sha256 TEXT NOT NULL, at REAL NOT NULL, client TEXT NOT NULL);
CREATE TABLE promotions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, robot TEXT NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('promote', 'back')),
  version INTEGER NOT NULL, from_version INTEGER NOT NULL, model_sha256 TEXT, client TEXT NOT NULL, reason TEXT NOT NULL,
  project TEXT, attempt TEXT, comparison TEXT);
CREATE TRIGGER promotions_no_update BEFORE UPDATE ON promotions BEGIN SELECT RAISE(ABORT, 'promotions is append-only'); END;
CREATE TRIGGER promotions_no_delete BEFORE DELETE ON promotions BEGIN SELECT RAISE(ABORT, 'promotions is append-only'); END;
"""


def dumps(value) -> str:
    return json.dumps(value, separators=(",", ":"))


def loads(text):
    return None if text is None else json.loads(text)


class Store:
    def __init__(self, path):
        """`path` is a file, or None for a database in memory (the tests)."""
        if path is not None:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path) if path is not None else ":memory:", check_same_thread=False,
                                   isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        self.lock = threading.RLock()
        with self.lock:
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                self._apply(SCHEMA, SCHEMA_VERSION)
            elif version > SCHEMA_VERSION:
                raise RuntimeError(f"{path}: schema version {version}, this build knows {SCHEMA_VERSION}")
            else:
                for v in range(version, SCHEMA_VERSION):       # an older store is brought up, one version at a time
                    self._apply(MIGRATIONS[v], v + 1)

    def _apply(self, script: str, version: int) -> None:
        """A script and the version it brings the store to, in one transaction: a failure midway leaves the store as it was. (executescript
        commits first and runs outside any transaction, so the statements are run one by one.)"""
        with self.transaction():
            buf = ""
            for part in script.split(";"):
                buf += part + ";"
                if sqlite3.complete_statement(buf):
                    if buf.strip(" \n;"):
                        self._db.execute(buf)
                    buf = ""
            self._db.execute(f"PRAGMA user_version = {version}")

    def execute(self, sql: str, args=()) -> int:
        with self.lock:
            return self._db.execute(sql, args).lastrowid

    def one(self, sql: str, args=()):
        with self.lock:
            row = self._db.execute(sql, args).fetchone()
            return dict(row) if row else None

    def all(self, sql: str, args=()) -> list:
        with self.lock:
            return [dict(r) for r in self._db.execute(sql, args).fetchall()]

    @contextmanager
    def transaction(self):
        """Nested uses join the outer one; an error rolls the whole of it back."""
        with self.lock:
            outer = not self._db.in_transaction
            if outer:
                self._db.execute("BEGIN")
            try:
                yield
            except BaseException:
                if outer:
                    self._db.execute("ROLLBACK")
                raise
            if outer:
                self._db.execute("COMMIT")

    def close(self) -> None:
        with self.lock:
            self._db.close()
