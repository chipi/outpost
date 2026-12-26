-- A Mission Control store as schema version 10 left it (store.py at 71ff214d, with the planner's provenance, before the training-request ledger of RFC-0057 step 4), made by that code:
-- a site, a goal and a run that carries both planner hashes, two tokens (phone, no scope; planner, scope no-real) and a robot's environment.
-- tests/test_site_maps_migration.py loads this into a SQLite file and opens it with the current Store.
BEGIN TRANSACTION;
CREATE TABLE anomalies (
  run_id INTEGER NOT NULL REFERENCES goal_runs(id), n INTEGER NOT NULL, at REAL NOT NULL,
  data TEXT NOT NULL, PRIMARY KEY (run_id, n));
CREATE TABLE areas (
  site_id TEXT NOT NULL REFERENCES sites(id), id TEXT NOT NULL, name TEXT NOT NULL, type TEXT,
  outline TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL,
  PRIMARY KEY (site_id, id));
CREATE TABLE decisions (
  run_id INTEGER NOT NULL REFERENCES goal_runs(id), n INTEGER NOT NULL, at REAL NOT NULL,
  text TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (run_id, n));
CREATE TABLE goal_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, goal_id INTEGER REFERENCES goals(id), goal TEXT NOT NULL,
  robot TEXT NOT NULL, site_id TEXT, target TEXT NOT NULL, state TEXT NOT NULL, reason TEXT,
  progress TEXT, result TEXT, broken TEXT, guardrails TEXT NOT NULL, conditions TEXT NOT NULL,
  run_key TEXT, as_expected INTEGER, created_at REAL NOT NULL, started_at REAL, ended_at REAL,
  parent_id INTEGER, share TEXT, client TEXT, facts TEXT, placement TEXT, request_sha256 TEXT, prompt_sha256 TEXT);
INSERT INTO "goal_runs" VALUES(1,1,'{"name":"to the desk"}','fake-1','home','sim','reached',NULL,NULL,NULL,NULL,'[]','{}',NULL,NULL,3.0,NULL,NULL,NULL,NULL,'operator',NULL,NULL,'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa','bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb');
CREATE TABLE goals (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, folder TEXT NOT NULL, spec TEXT NOT NULL,
  retired INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, updated_at REAL NOT NULL);
INSERT INTO "goals" VALUES(1,'to the desk','','{"kind":"point"}',0,2.0,2.0);
CREATE TABLE objects (
  site_id TEXT NOT NULL REFERENCES sites(id), id TEXT NOT NULL, kind TEXT NOT NULL, label TEXT,
  x REAL NOT NULL, y REAL NOT NULL, parts TEXT NOT NULL, confirmed INTEGER NOT NULL,
  landmark REAL NOT NULL, permanence REAL, confidence REAL NOT NULL, n INTEGER NOT NULL,
  unique_kind INTEGER NOT NULL, first_seen REAL NOT NULL, last_seen REAL NOT NULL,
  seen_by TEXT NOT NULL, evidence TEXT NOT NULL, PRIMARY KEY (site_id, id));
CREATE TABLE robot_environments (robot_id TEXT PRIMARY KEY, environment TEXT NOT NULL);
INSERT INTO "robot_environments" VALUES('duck-1','mujoco');
CREATE TABLE robot_sites (robot_id TEXT PRIMARY KEY, site_id TEXT NOT NULL REFERENCES sites(id));
CREATE TABLE site_maps (
  site_id TEXT NOT NULL REFERENCES sites(id), id TEXT NOT NULL, name TEXT NOT NULL, source TEXT NOT NULL,
  format TEXT NOT NULL, anchor TEXT NOT NULL, resolution_m REAL NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL,
  origin TEXT NOT NULL, sha256 TEXT NOT NULL, original TEXT NOT NULL, provenance TEXT NOT NULL, parent TEXT,
  is_default INTEGER NOT NULL DEFAULT 0, retired INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, updated_at REAL NOT NULL,
  PRIMARY KEY (site_id, id));
CREATE TABLE sites (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, frame TEXT NOT NULL DEFAULT 'site',
  dock_pose TEXT, guardrails TEXT NOT NULL DEFAULT '[]', retired INTEGER NOT NULL DEFAULT 0,
  created_at REAL NOT NULL, updated_at REAL NOT NULL);
INSERT INTO "sites" VALUES('home','Home','home','site',NULL,'[]',0,1.0,1.0);
CREATE TABLE tokens (
  id INTEGER PRIMARY KEY AUTOINCREMENT, client TEXT NOT NULL, hash TEXT NOT NULL UNIQUE,
  created_at REAL NOT NULL, revoked_at REAL, scope TEXT);
INSERT INTO "tokens" VALUES(1,'phone','cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc',4.0,NULL,NULL);
INSERT INTO "tokens" VALUES(2,'planner','dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd',5.0,NULL,'no-real');
CREATE UNIQUE INDEX site_maps_one_default ON site_maps(site_id) WHERE is_default = 1;
DELETE FROM "sqlite_sequence";
INSERT INTO "sqlite_sequence" VALUES('goals',1);
INSERT INTO "sqlite_sequence" VALUES('goal_runs',1);
INSERT INTO "sqlite_sequence" VALUES('tokens',2);
COMMIT;
PRAGMA user_version = 10;
