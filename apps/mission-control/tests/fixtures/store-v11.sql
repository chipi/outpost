-- A Mission Control store as schema version 11 left it (store.py at d11146ce..2262e097, the training-request ledger of RFC-0057 step 4, before the stored job of step 5's review), made by that code:
-- two requests (a manual one that stopped with a checkpoint and has its import confirmed, a local one still requested) and their events.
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
CREATE TABLE goals (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, folder TEXT NOT NULL, spec TEXT NOT NULL,
  retired INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE objects (
  site_id TEXT NOT NULL REFERENCES sites(id), id TEXT NOT NULL, kind TEXT NOT NULL, label TEXT,
  x REAL NOT NULL, y REAL NOT NULL, parts TEXT NOT NULL, confirmed INTEGER NOT NULL,
  landmark REAL NOT NULL, permanence REAL, confidence REAL NOT NULL, n INTEGER NOT NULL,
  unique_kind INTEGER NOT NULL, first_seen REAL NOT NULL, last_seen REAL NOT NULL,
  seen_by TEXT NOT NULL, evidence TEXT NOT NULL, PRIMARY KEY (site_id, id));
CREATE TABLE robot_environments (robot_id TEXT PRIMARY KEY, environment TEXT NOT NULL);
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
CREATE TABLE tokens (
  id INTEGER PRIMARY KEY AUTOINCREMENT, client TEXT NOT NULL, hash TEXT NOT NULL UNIQUE,
  created_at REAL NOT NULL, revoked_at REAL, scope TEXT);
CREATE TABLE training_events (
  request_id INTEGER NOT NULL REFERENCES training_requests(id), n INTEGER NOT NULL, at REAL NOT NULL, from_state TEXT, to_state TEXT NOT NULL,
  client TEXT NOT NULL, note TEXT, PRIMARY KEY (request_id, n));
INSERT INTO "training_events" VALUES(1,1,101.0,NULL,'requested','marko','the Colab run');
INSERT INTO "training_events" VALUES(1,2,102.0,'requested','window_given','marko',NULL);
INSERT INTO "training_events" VALUES(1,3,103.0,'window_given','stopped_with_checkpoint','marko','timeout');
INSERT INTO "training_events" VALUES(2,1,101.0,NULL,'requested','marko',NULL);
CREATE TABLE training_imports (
  request_id INTEGER PRIMARY KEY REFERENCES training_requests(id), bundle_sha256 TEXT NOT NULL, model_sha256 TEXT NOT NULL, at REAL NOT NULL, client TEXT NOT NULL);
INSERT INTO "training_imports" VALUES(1,'1111111111111111111111111111111111111111111111111111111111111111','2222222222222222222222222222222222222222222222222222222222222222',250.0,'marko');
CREATE TABLE training_requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL UNIQUE, trainer TEXT NOT NULL, kind TEXT NOT NULL, state TEXT NOT NULL,
  "commit" TEXT NOT NULL, cap_usd REAL, cap_gpu_h REAL, window_end TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL, client TEXT NOT NULL, note TEXT);
INSERT INTO "training_requests" VALUES(1,'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa','colab','manual','stopped_with_checkpoint','aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',NULL,3.0,'2026-12-27T23:20:00Z',100.0,200.0,'marko','the Colab run');
INSERT INTO "training_requests" VALUES(2,'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb','laptop','local','requested','bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb',5.0,3.0,'2026-12-27T23:20:00Z',300.0,300.0,'marko',NULL);
CREATE UNIQUE INDEX site_maps_one_default ON site_maps(site_id) WHERE is_default = 1;
CREATE TRIGGER training_events_no_update BEFORE UPDATE ON training_events BEGIN SELECT RAISE(ABORT, 'training_events is append-only'); END;
CREATE TRIGGER training_events_no_delete BEFORE DELETE ON training_events BEGIN SELECT RAISE(ABORT, 'training_events is append-only'); END;
DELETE FROM "sqlite_sequence";
INSERT INTO "sqlite_sequence" VALUES('training_requests',2);
COMMIT;
PRAGMA user_version = 11;
