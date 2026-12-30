"""`observatory serve`: the two pages and the API over the catalog (ADR-0005, ADR-0010), standard library only.

    GET /api/v1/health
    GET /api/v1/scenes                                the scenes with their runs (index.json's shape)
    GET /api/v1/scenes/{id}                           a scene
    GET /api/v1/runs?robot=&scene=&status=&unit=&serial=&role=   the runs, newest first (from the index)
    GET /api/v1/runs/{robot}/{scene}/{run}            the run (run.json's shape, with status and seq, and scene_changed: the
                                                      scene file differs from the one the run was evaluated in; null: not known)
        .../frames?from=&to=                          drawing data for a time window, with only the plans and maps its
                                                      ticks refer to, keyed by index
        .../signals?from=&to=                         a robot's named values over a time window, columnar (ADR-0013)
        .../sensor?t=                                 the raw depth frame at or before t, with the state it was paired with (ADR-0014)
        .../state?t=                                  the moment: belief, truth, distance, depth, signals, semantic map, last event
        .../events?kinds=                             what happened, when
        .../semantic?from=&to=                        the semantic map's snapshots and the camera's sightings, in the map frame (RFC-0016)
        .../clearance                                 the truth's clearance to the nearest obstacle at every tick, with the alert ring and the radius,
                                                      or {"available": false, "why"} (ADR-0030)
        .../tightest                                  the tightest point (`observatory clearance` for the run): where the truth came nearest an
                                                      obstacle, the room split into plan, following and localization, the errors there; kept
        .../anomalies?on=&off=                        what the analysis found in the run (RFC-0019 section 3.2): the default track, with the
                                                      detectors named in `on` added and those in `off` left out; computed on request and kept
                                                      until the run, its layout, a detector or the choice changes
        .../card                                      what the run's tile on the start page shows: its route, what it found, what was asked
        .../debrief                                   the run told in sentences, each from a rule with its evidence (RFC-0050): {headline,
                                                      held, weak, facts, try, ready, how, track}; a finished run only (409 while it is live)
        .../perception                                the camera AI's score of the run (observatory.camera_ai): {available, state: scored|no_score|off|none|pending|damaged,
                                                      reason, score, answered_by, line, note}, read from the run's runner.json; the check sets no threshold, so no
                                                      pass or fail
        .../presence                                  when each stream has data (the timeline's rows)
        .../streams                                   the run's sensor channels: schema (as recorded), count, rate, and the run's `parts`;
                                                      read through the file's indexes
        .../stream?topic=&t=&after=|after_index=      one message of a sensor channel, at or before t (log time, ns), with after=1 the first after
                                                      it, with after_index=N the one at index N+1: the bytes as recorded, application/octet-stream,
                                                      X-Log-Time-Ns, X-Publish-Time-Ns, X-Index; 204 when there is none (ADR-0042 decision 9)
        .../live?since=                               Server-Sent Events, one per record, named by its kind, id = seq;
                                                      then `status`; resumes after `since` or Last-Event-ID
    GET /api/v1/evaluations                           the runner's evaluations under <data>/evaluations, newest first (RFC-0051): {evaluations, unreadable}
    GET /api/v1/evaluations/{id}                      one evaluation's record, as the runner wrote it
    GET /api/v1/compare/{a}/{b}                       two evaluations compared claim by claim, pair by pair (RFC-0051 section 3.5): {a, b, headline, arm_diff,
                                                      verdicts, rules, facts, excluded, only_a, only_b, how}; reads every pair's two runs, kept after the first ask
    GET /api/v1/playbacks                             the sets of played drives under <data>/playbacks, newest first (RFC-0067): {sets: [{id, drives, one_sided, made_ns}]}
    GET /api/v1/playbacks/{set}[/{drive}]             one set, each drive's old and new error and the word for it; one drive, both believed paths and the true one
    GET /api/v1/training                              the imported training runs under <data>/training, newest import first (RFC-0057 step 3): {training: [{job_id,
                                                      damaged, state, late, trainer: {name, kind}, owner, imported_at, model_sha256, robot, layer, model_stored, preview: {name, count, points}} | {job_id, damaged: true,
                                                      code, why}]}; read only: receipt.json, result.json and curves.json, never a .pt or a tfevents file
    GET /api/v1/training/{job id}                     one run: {job_id, receipt, result, recipe, lock_sha256, curves, trainer_metrics, reported_hardware}, the last two
                                                      as {label, by, value} (the trainer's own words); 400 for an id that is not 64 hex, 404 for none, 409 {error, code} for a damaged folder
    GET /api/v1/robots                                the robots with a description, and what each has (RFC-0011 §3.4)
    GET /api/v1/robots/{robot}                        its description: links, visuals (mesh URLs), joints from the root out
        .../meshes/{file}.stl                         a mesh of the description
        .../picture                                   the picture its registration names (a PNG), 404 when there is none
    GET /web/...                                      the page (three.js), the shell
    GET /lib/...                                      the shared web library (libs/web): the design tokens, three.js, the robot body
    GET /watch/{robot}/{scene}/{run|latest}           the watch page (RFC-0013): one run, the robot's eye, live while written
    GET /debrief/{robot}/{scene}/{run}                 the debrief page (RFC-0050): one finished run in sentences, each with its evidence
    GET /evaluations                                   the evaluations page (RFC-0051): the list, newest first, and two of one dataset picked to compare
    GET /compare/{a}/{b}                               the comparison page (RFC-0051): two evaluations claim by claim
    GET /drives                                        the drives page (RFC-0067): the sets of played drives, ?set=&drive= one drive with two versions, ?a=&b= two runs
    GET /training and /training/{job id}               the training runs page (RFC-0057 step 3): the list, and one run with its curves
    GET /api/v1/render                                the render service's engines (OBSERVATORY_RENDER), or {"available": false, "why"}
    POST /api/v1/runs/{robot}/{scene}/{run}/video     a video of the run: {"engine", "from"?, "to"?, "size"?} -> 202 {"id"}
    GET /api/v1/videos/{id}  and  .../file            the job's progress; the finished video (the render service's, passed through)
    ANY /control/...                                  Mission Control, one origin (RFC-0024 step 3): its page at /control/, its API at
                                                      /control/api/v1/..., its event stream at /control/api/v1/events; forwarded as they are
                                                      (the Authorization header too) to OBSERVATORY_CONTROL; none named: 404
    GET, POST /workshop/...                           the Workshop, one origin (RFC-0042 section 3.1): forwarded to OBSERVATORY_WORKSHOP (no
                                                      Authorization, no cookie); none named: 404. Host must be this server's own address
                                                      (127.0.0.1 or localhost on its port, or one of OBSERVATORY_HOSTS), and a POST's Origin too

Errors are JSON ({"error": ...}): 400 bad input, 404, 405, 409 (no ticks yet, a broken run), 500 with an id that is
also in the log. gzip for JSON over 1 KB when accepted; static files carry an ETag.
"""

import base64
import bisect
import gzip
import http.client
import http.server
import json
import logging
import math
import mimetypes
import os
import re
import shutil
import sqlite3
import threading
import time
import types
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from runfile import env, keys, scenefile, sensors, wire
from runfile.profile import checksum as profile_checksum, merge_variant
from observatory import camera_ai, card, compare, playbacks, query, robots, seek, training
from runfile.catalog import Catalog, evaluations_folder

log = logging.getLogger("observatory")


def redact_token(path: str) -> str:
    """A path for a log line, with the value of any `token` query parameter hidden (a `?token=` is a credential)."""
    return re.sub(r"(?i)([?&;]token=)[^&#\s]*", r"\1***", path)


WEB = Path(__file__).resolve().parents[2] / "web"
LIB = Path(__file__).resolve().parents[4] / "libs" / "web"       # the web library both apps serve (RFC-0024): tokens, three.js, the body
HEARTBEAT_S = 15.0
REQUEST_TIMEOUT_S = 30.0
STREAM_TIMEOUT_S = 60.0     # a live stream whose client stops reading is dropped after this long (a write that blocks)
GZIP_OVER = 1024
PER_TICK = ("t", "belief", "truth", "truth_3d", "tilt", "cmd", "depth", "plan_at", "world_at")
ONE_DAY = "public, max-age=86400"
JOB_ID = re.compile(r"^[0-9a-f]{6,32}$")
# what a call to Mission Control carries across, and nothing else (no cookie of this origin goes to another service)
# Origin and Sec-Fetch-Site go as the browser sent them: the approval's cross-site check reads them (RFC-0059 section 6.5)
CONTROL_FORWARD = ("Authorization", "Content-Type", "Accept", "If-None-Match", "Last-Event-ID", "X-Client", "Origin", "Sec-Fetch-Site")
CONTROL_MAX_BODY = 1_000_000        # Mission Control's own limit (MAX_BODY in its api.py)
CONTROL_CONNECT_S = 5.0
# what a call to the Workshop carries across: no Authorization (it has no tokens, and this origin's must not reach it), no cookie
WORKSHOP_FORWARD = ("Content-Type", "Accept", "If-None-Match", "X-Workshop-Token", "X-Client")   # X-Client: a project write names who it is from (RFC-0059 section 5), and the Workshop refuses one without it. The token is the Workshop's own check of a remote POST (ADR-0042's amendment of 2026-12-23), never Mission Control's Authorization
CONTROL_HOP = {"connection", "keep-alive", "transfer-encoding", "content-length", "date", "server"}
# the pages load only from their own origin (the libraries are vendored in libs/web and served at /lib/, the fonts served, no CDN); inline scripts and
# styles are the import map and the shell's own. 'unsafe-eval' was for deck.gl's shaders (removed, ADR-0032); the page tests' string predicates
# (Playwright's wait_for_function) are evaluated under this policy and need it
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline' 'unsafe-eval' 'wasm-unsafe-eval' blob:; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; worker-src 'self' blob:; object-src 'none'; base-uri 'self'; "
       "frame-ancestors 'self'")


class HttpError(Exception):
    def __init__(self, code: int, msg: str):
        super().__init__(msg)
        self.code, self.msg = code, msg


def render_open(method: str, path: str, body: dict | None = None, timeout: float = 5.0):
    """The render service's response (OBSERVATORY_RENDER, read at each request) to be used as a context manager. Its own errors come
    back as HttpError with its code and reason; one that does not answer is a 503 saying so."""
    base = env.get("RENDER", "").rstrip("/")
    if not base:
        raise HttpError(503, "no render service configured")
    req = urllib.request.Request(base + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"} if body is not None else {})
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read()).get("error") or e.reason
        except (ValueError, AttributeError):
            msg = e.reason
        raise HttpError(e.code, str(msg)) from None
    except (urllib.error.URLError, OSError) as e:
        raise HttpError(503, f"render service not answering: {getattr(e, 'reason', e)}") from None


def render_json(method: str, path: str, body: dict | None = None, timeout: float = 5.0):
    try:
        with render_open(method, path, body, timeout) as r:
            return json.loads(r.read())
    except (ValueError, OSError) as e:      # an answer that is not JSON, or a connection lost while reading it
        raise HttpError(503, f"render service not answering: {e}") from None


def number(q: dict, k: str) -> float | None:
    """A finite number from the query, None when absent; HttpError 400 for anything else."""
    v = q.get(k)
    if v in (None, ""):
        return None
    try:
        x = float(v)
    except ValueError:
        raise HttpError(400, f"{k}: {v!r} is not a number") from None
    if not math.isfinite(x):
        raise HttpError(400, f"{k}: {v!r} is not a finite number")
    return x


def integer(q: dict, k: str, default: int = 0) -> int:
    v = q.get(k)
    if v in (None, ""):
        return default
    try:
        x = int(v)
    except ValueError:
        raise HttpError(400, f"{k}: {v!r} is not a whole number") from None
    if x < 0:
        raise HttpError(400, f"{k}: {v!r} is negative")
    return x


def window(f: dict, n: int, t_from: float | None, t_to: float | None) -> dict:
    """The ticks of [t_from, t_to] out of the first n, with only the plans and worlds those ticks refer to, by index.
    `f` is the run's live lists; the first n ticks are whole (the caller took n under the run's lock)."""
    ts = f["t"]
    lo = 0 if t_from is None else bisect.bisect_left(ts, t_from, 0, n)
    hi = n if t_to is None else bisect.bisect_right(ts, t_to, 0, n)
    out = {k: f[k][lo:hi] for k in PER_TICK}
    out["plans"] = {str(i): f["plans"][i] for i in sorted({i for i in out["plan_at"] if i >= 0})}
    out["worlds"] = {str(i): f["worlds"][i] for i in sorted({i for i in out["world_at"] if i >= 0})}
    out["i0"], out["ticks"] = lo, n
    return out


def signals_window(sig: dict, n: int, t_from: float | None, t_to: float | None) -> dict:
    """The signals ticks of [t_from, t_to] out of the first n: `i0` is the first one's number in the run, `v` the values per
    signal (null where a tick carried none)."""
    ts = sig["t"]
    lo = 0 if t_from is None else bisect.bisect_left(ts, t_from, 0, n)
    hi = n if t_to is None else bisect.bisect_right(ts, t_to, 0, n)
    return {"i0": lo, "n": n, "t": ts[lo:hi], "v": {k: col[lo:hi] for k, col in sig["v"].items()}}


def semantic_window(sem: dict, t_from: float | None, t_to: float | None) -> dict:
    """The semantic map's snapshots (`objects`) and the camera's sightings (`sightings`) with a time in [t_from, t_to]. The pages ask for
    the whole run once, they are small next to the ticks: a sighting is a few hundred bytes at 2 Hz."""
    def cut(rows):
        ts = [r["t"] for r in rows]
        lo = 0 if t_from is None else bisect.bisect_left(ts, t_from)
        hi = len(rows) if t_to is None else bisect.bisect_right(ts, t_to)
        return rows[lo:hi]
    return {"objects": cut(sem["objects"]), "sightings": cut(sem["sightings"])}


def clearance_line(data: Path, run: dict, ts: list, truths: list) -> dict:
    """The clearance route's answer for a run (`ts` and `truths`: its ticks' times and truth poses): the ground-truth clearance at every
    tick with a truth (observatory.clearance.series), the ring the run alerted at (`alert_m`) and the robot's radius (`radius_m`), and
    where each was read (`source`). The truth is the one `observatory clearance` reads: OBSERVATORY_LAYOUT, else the run's own challenge
    scene file when it is the run's (anomalies.scene_layout). The ring is the one its proximity_alert events name (the runner records the
    one it evaluated by), else the profile the run was evaluated by (`evaluator_profile`: its file, read only if its checksum is still the
    recorded one; a stored version never changes), else the robot's profile file as it is now, which may be newer than the run's; the
    radius is the run record's (`robot.radius`, what the detectors use), else the evaluated-by profile's, else the file's as it is now. Without a layout, or a tick with a truth: {"available": false, "why"}."""
    from observatory import anomalies, clearance

    try:
        paths, layouts, why = truth_layouts(data, run)
        values, _, _ = anomalies.robot_values(run, robots.ROOT)
        truth = anomalies.Truth.from_layouts(layouts, overhead_m=values.get("overhead_m"), ceiling_m=values.get("mapd_ceiling_m")) if layouts else None
        line = None if truth is None else clearance.series(types.SimpleNamespace(t=ts, truth=truths), truth)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:   # a geom short of a field fails in the series, not the load
        return {"available": False, "why": f"the layout: {type(e).__name__}: {e}"}
    if truth is None:
        return {"available": False, "why": why}
    if not line["t"]:
        return {"available": False, "why": line["why"]}
    name = keys.split_key(run["key"])[0]

    def footprint(path, variant=None):
        """(the file's raw profile, its footprint in `variant`, as the runner evaluated a challenge run: robots.profile("sim")); a path
        that is not a plain file under 1 MB (a run record names it; a FIFO or a device would hold the request) is (None, {})."""
        try:
            p = Path(path)
            if not p.is_file() or p.stat().st_size > 1 << 20:
                return None, {}
            raw = json.loads(p.read_text())
            fp = (merge_variant(raw, variant) if variant else raw).get("footprint") or {}
        except (OSError, ValueError, AttributeError, TypeError):
            return None, {}
        return raw, fp if isinstance(fp, dict) else {}

    evaluated = run.get("evaluator_profile") if isinstance(run.get("evaluator_profile"), dict) else {}
    raw, jfp = footprint(evaluated["path"], "sim") if evaluated.get("path") else (None, {})
    try:
        same = raw is not None and bool(evaluated.get("checksum")) and profile_checksum(raw) == evaluated["checksum"]
    except (ValueError, KeyError, TypeError):   # not a valid profile (runfile.profile.FormatError): never a 500 for a file's content
        same = False
    jfp = jfp if same else {}
    jname = f"the run's evaluator_profile ({evaluated.get('path')}, version {evaluated.get('version')})"
    fp = footprint(robots.ROOT / name / "profile.json")[1]
    named = next(((e["anomaly"].get("values") or {}).get("alert_m") for e in run["events"]
                  if (e.get("anomaly") or {}).get("anomaly") == "proximity_alert"), None)
    pick = lambda *ways: next(((v, how) for v, how in ways if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0), (None, None))  # noqa: E731
    alert, alert_from = pick((named, "the run's proximity_alert events"), (jfp.get("alert_m"), jname),
                             (fp.get("alert_m"), f"robots/{name}/profile.json, as it is now"))
    radius, radius_from = pick(((run.get("robot") or {}).get("radius"), "the run's record, robot.radius"), (jfp.get("radius_m"), jname),
                               (fp.get("radius_m"), f"robots/{name}/profile.json, as it is now"))
    return {"available": True, **line, "alert_m": alert, "radius_m": radius,
            "source": {"layout": paths, "alert_m": alert_from, "radius_m": radius_from}}


def truth_layouts(data: Path, run: dict) -> tuple:
    """(paths, layouts, why): the truth the clearance and the found anomalies are read against, as the commands read it:
    OBSERVATORY_LAYOUT, else the run's own challenge scene file when it is the run's (anomalies.scene_layout); `why` when there is none."""
    from observatory import anomalies

    paths = [p for p in (env.get("LAYOUT") or "").split(os.pathsep) if p]
    layouts = [json.loads(Path(p).read_text()) for p in paths]
    if layouts:
        return paths, layouts, None
    return anomalies.scene_layout(data, run)


FOUND_KEEP = 32                 # this many answers of the found anomalies are kept, one per run and choice of detectors; the one asked longest ago goes first
_found: dict = {}               # (run key, the chosen detectors) -> (what it was computed from, the answer)
_found_lock = threading.Lock()


def _stamp(paths) -> tuple:
    """What a file set is now (name, size, mtime): a run's folder grows and is compacted, a scene file is rewritten."""
    out = []
    for p in paths:
        try:
            st = Path(p).stat()
            out.append((str(p), st.st_size, st.st_mtime_ns))
        except OSError:
            out.append((str(p), None, None))
    return tuple(out)


def detector_choice(on: str | None, off: str | None) -> tuple:
    """The detectors a viewer runs: the default track, plus `on`, less `off` (comma lists of detector ids). ValueError for an id that is
    not a detector (the robot's own kinds are events, not detectors)."""
    from observatory import anomalies

    named = {k: [x for x in (v or "").split(",") if x] for k, v in (("on", on), ("off", off))}
    unknown = [x for v in named.values() for x in v if x not in anomalies.DETECTORS]
    if unknown:
        raise ValueError(f"no detector {unknown[0]!r}; the detectors are " + ", ".join(anomalies.DETECTORS))
    return tuple(d.id for d in anomalies.DETECTORS.values() if (d.default or d.id in named["on"]) and d.id not in named["off"])


def found_anomalies(data: Path, run: dict, run_dir: Path, chosen: tuple | None = None, parsed=None) -> dict:
    """The found anomalies' route (RFC-0019 section 3.2; the replay's stage 4): the detectors `chosen` (default: the default track) over
    the run as recorded so far, as `observatory anomalies` runs them, against the truth the clearance is read against. Only what the analysis found: what the
    robot and the harness tagged are the run's own events, drawn from them. Computed on request and kept, keyed by the run's files, the
    layout's files and the detectors' versions, so a run that grows, a rewritten scene file or a new detector version is read again.
    {"available": true, "found", "ran", "not_applied", "failed", "not_run", "chosen", "detectors", "layouts", "why_no_layout"}; a run that
    cannot be read: {"available": false, "why"}. A detector that raises is in `failed`, and the others still ran. `parsed` is the run already read
    (anomalies.Run, as the debrief has it), so the file is not read twice."""
    from observatory import anomalies
    from runfile import mcapio
    from runfile.validate import BrokenRun

    try:
        paths, layouts, why = truth_layouts(data, run)
        files = sorted(Path(run_dir).iterdir())
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:     # a scene file short of a field, or not an object
        return {"available": False, "why": f"the layout: {type(e).__name__}: {e}"}
    # the run's own scene file is stamped whether or not it was taken: one that comes back (or is put right) after an answer without it is read again
    own = Path(data) / "scenes" / str(run.get("scene") or "") / "scene.json"
    versions = tuple((d.id, d.version) for d in anomalies.DETECTORS.values())
    chosen = tuple(chosen) if chosen is not None else tuple(d.id for d in anomalies.DETECTORS.values() if d.default)
    # the robot's values come from its profile: a profile that changed (or one put in place) is read again
    values, profile_path, _ = anomalies.robot_values(run, robots.ROOT)
    made = (_stamp(files), _stamp([*paths, own, *([profile_path] if profile_path else [])]), versions, tuple(sorted(values.items())))
    slot = (run["key"], chosen)        # a switch turned back, or two viewers with different switches, each keep their answer
    with _found_lock:
        kept = _found.pop(slot, None)
        if kept is not None:
            _found[slot] = kept
            if kept[0] == made:
                return kept[1]
    try:
        truth = anomalies.Truth.from_layouts(layouts, overhead_m=values.get("overhead_m"), ceiling_m=values.get("mapd_ceiling_m")) if layouts else None
        if chosen:
            res = anomalies.analyse(parsed or anomalies.Run(mcapio.read(run_dir, keep_raw=True)), truth, list(chosen), cfg=values)
        else:                           # every detector switched off: nothing to read
            res = {"anomalies": [], "ran": [], "not_applied": {}, "failed": {}, "not_run": {}}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, BrokenRun) as e:
        return {"available": False, "why": f"the analysis: {type(e).__name__}: {e}"}
    out = {"available": True, "found": [a for a in res["anomalies"] if a["source"] == "analysis"], "ran": res["ran"],
           "not_applied": {d: f"{r}, and this run has none: {why}" if r == anomalies.NEEDS_LAYOUT else r for d, r in res["not_applied"].items()},
           "failed": res["failed"],
           "not_run": {d.id: "switched off" if d.default else "experimental: off unless switched on" for d in anomalies.DETECTORS.values() if d.id not in chosen},
           "chosen": list(chosen),
           "detectors": {d.id: {"version": d.version, "rule": d.rule, "default": d.default, "note": d.note} for d in anomalies.DETECTORS.values()},
           "layouts": [str(x) for x in paths], "why_no_layout": None if layouts else why}
    with _found_lock:
        _found.pop(slot, None)
        _found[slot] = (made, out)
        while len(_found) > FOUND_KEEP:
            _found.pop(next(iter(_found)))
    return out


DEBRIEF_KEEP = 32               # this many debriefs are kept, one per run; the one asked longest ago goes first
_debriefs: dict = {}            # run key -> (what it was computed from, the answer)
_debriefs_lock = threading.Lock()


def _rules_made() -> tuple:
    """The rules' and detectors' versions, and the hash of the source of the modules that make a reading: an edit without a version bump is read again too."""
    from observatory import anomalies, debrief

    return (tuple((r.id, r.version) for r in debrief.RULES.values()), debrief.TRY_VERSION, tuple((d.id, d.version) for d in anomalies.DETECTORS.values()),
            _source_hash())


_source_hashes: dict = {}


def _source_hash() -> str:
    """sha256 over the source files of observatory.debrief, .anomalies and .compare (read once per process)."""
    if "v" not in _source_hashes:
        import hashlib

        h = hashlib.sha256()
        for m in ("debrief", "anomalies", "compare"):
            h.update((Path(__file__).parent / f"{m}.py").read_bytes())
        _source_hashes["v"] = h.hexdigest()
    return _source_hashes["v"]


def _debrief_made(data: Path, run_dir: Path, run: dict | None):
    """What a run's debrief is computed from (the key of its kept answer): its files, its scene file, the judging profile's file and the rules' and detectors'
    versions; None when `run` (the catalog's record) gives no key or a file cannot be looked at."""
    from observatory import anomalies

    if run is None or not run.get("key"):
        return None
    try:
        judged_path = anomalies.judged_profile(run, robots.ROOT).get("path")
        own = Path(data) / "scenes" / str(run.get("scene") or "") / "scene.json"
        # the files judged_profile may fall back to are stamped whether or not it took them, so a fast path that only looks at the named files sees them change
        ev = run.get("evaluator_profile") if isinstance(run.get("evaluator_profile"), dict) else {}
        candidates = [ev["path"]] if ev.get("path") else []
        candidates.append(Path(robots.ROOT) / keys.split_key(run["key"])[0] / "profile.json")
        return (_stamp(sorted(Path(run_dir).iterdir())), _stamp([own, *([judged_path] if judged_path else []), *candidates]), *_rules_made())
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def run_debrief(data: Path, run_dir: Path, run: dict | None = None) -> dict:
    """The debrief's route (RFC-0050 section 3.4): the rules of observatory.debrief over the finished run, read whole, with the data folder's
    scene file for the run's scene (its basis "recorded" only when it is the one the run recorded, scenefile.changed_since) and the profile
    the run was judged by (anomalies.judged_profile: the copy the run keeps first). Computed on request and kept, as the found anomalies are
    (`run`, the catalog's record, gives the key): keyed by the run's files, its scene file, the judging profile's file and the rules' and
    detectors' versions, so a run that grows, a rewritten scene or profile, or a new rule version is read again. A run that cannot be read:
    {"available": false, "why"}."""
    made = _debrief_made(data, run_dir, run)
    slot = run["key"] if made is not None else None
    if slot is not None:
        with _debriefs_lock:
            kept = _debriefs.pop(slot, None)
            if kept is not None:
                _debriefs[slot] = kept
                if kept[0] == made:
                    return kept[1]
    out = _debrief_now(data, run_dir)
    if slot is not None and out.get("available"):
        with _debriefs_lock:
            _debriefs[slot] = (made, out)
            while len(_debriefs) > DEBRIEF_KEEP:
                _debriefs.pop(next(iter(_debriefs)))
    return out


def _debrief_now(data: Path, run_dir: Path) -> dict:
    from observatory import anomalies, debrief
    from runfile import mcapio
    from runfile.validate import BrokenRun

    try:
        run = anomalies.Run(mcapio.read(run_dir, keep_raw=True))
        path = Path(data) / "scenes" / str(run.run.get("scene") or "") / "scene.json"
        try:
            scene = json.loads(path.read_text()) if path.is_file() else None
        except (OSError, ValueError):
            scene = None
        basis = "recorded" if scene is not None and scenefile.changed_since(run.run.get("evaluator_scene"), path) is False else "scene-unrecorded"
        judged = anomalies.judged_profile(run.run, robots.ROOT)
        found = found_anomalies(data, run.run, run_dir, parsed=run)               # the found anomalies' own answer, kept by their cache
        return {"available": True, **debrief.debrief(run, scene=scene if isinstance(scene, dict) else None, scene_basis=basis, judged=judged,
                                                    findings=found), "track": truth_track(run), "belief_track": belief_track(run)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, BrokenRun) as e:
        return {"available": False, "why": f"the run: {type(e).__name__}: {e}"}


TRACK_MAX = 800                 # the debrief map's truth track: at most this many points, the first and the last always kept


def truth_track(run) -> dict | None:
    """The truth's path for the debrief's map, in the world frame: {points: [[t, x, y]], ticks} thinned to TRACK_MAX, or None with no truth
    (a real run). The evaluator's, like the debrief: the page is the Observatory's, never the navigator's."""
    return _thinned([(run.t[i], p[0], p[1]) for i, p in enumerate(run.truth) if p is not None and i < len(run.t)])


def belief_track(run) -> dict | None:
    """Where the robot believed it was, in the world frame (each tick's belief moved by the map-to-world in force then), thinned as the truth's;
    None with no belief. Beside the truth's it shows the drift that belief_drift measures."""
    return _thinned([(run.t[i], *run.belief_world(i)[:2]) for i, p in enumerate(run.belief) if p is not None and i < len(run.t)])


def _thinned(pts: list) -> dict | None:
    if not pts:
        return None
    step = max(1, -(-len(pts) // TRACK_MAX))
    kept = pts[::step]
    if kept[-1] is not pts[-1]:
        kept.append(pts[-1])
    return {"points": [[round(t, 3), round(x, 3), round(y, 3)] for t, x, y in kept], "ticks": len(pts)}


READINGS_KEEP = 4000            # a comparison reads two runs a pair, 50 pairs an item: their readings (a few KB each) are kept (here and in the index) so the next one is quick
_readings: dict = {}            # run key -> (what its debrief was computed from, its reading)
_readings_lock = threading.Lock()


def _kept_reading(cat, key: str) -> dict | None:
    """The index's reading of a finished run, when what it was made from is as it was, without loading the run (loading reads the whole file: a comparison of
    50 pairs held 1.5 GB). What it was made from is the text the reading was kept under: the files it names (the run's folder, the scene file, the judging
    profile), looked at again, and the rules' and detectors' versions as they are now. None when the run is not known, is live or broken, or has no reading
    kept at these files and versions."""
    with cat.lock:
        k = cat.resolve(key)
        run_dir = cat.paths.get(k) if k else None
    if run_dir is None:
        return None
    try:
        row = cat.index.row(k)
        kept = cat.index.reading(k)
        if row is None or kept is None or row["status"] not in ("ended", "stopped") or row["error"]:
            return None
        stored_made = json.loads(kept[0])
        if not (isinstance(stored_made, list) and len(stored_made) == 2 and isinstance(stored_made[0], list) and len(stored_made[0]) == 6):
            return None
        deps = [p for p, _, _ in stored_made[0][1]]
        now = [_stamp(sorted(Path(run_dir).iterdir())), _stamp(deps), *_rules_made()]
        if json.dumps([tuple(now), compare.COMPARE_VERSION], default=str) != kept[0]:
            return None
    except (sqlite3.Error, OSError, ValueError, TypeError):      # the index is a cache of what the files say: a reading it cannot give is made again
        return None
    return kept[1]


def run_card(cat, key: str) -> dict:
    """What the run's tile shows (observatory.card). A finished run's is kept in the index with the files it was made from, so a list of tiles reads each run
    once and not again after a restart; a live run's is made each time it is asked."""
    with cat.lock:
        k = cat.resolve(key)
        run_dir = cat.paths.get(k) if k else None
    made = None
    if run_dir is not None:
        try:
            made = json.dumps([_stamp(sorted(Path(run_dir).iterdir())), card.VERSION], default=str)
            kept = cat.index.card(k)
            if kept is not None and kept[0] == made:
                return kept[1]
        except (sqlite3.Error, OSError, ValueError):            # the index is a cache of what the files say
            made = None
    ld = cat.get(key)
    if ld is None:
        raise HttpError(404, f"no run {key!r}")
    if ld.error:
        raise HttpError(409, f"the run is broken: {ld.error}")
    d = ld.data
    with d.changed:
        run = dict(d.run, epochs=list(d.run["epochs"]), events=list(d.run["events"]))
        n, frames, sem = len(d.frames["t"]), {q: list(d.frames[q]) for q in ("t", "truth", "belief")}, {q: list(v) for q, v in d.sem.items()}
    out = card.card(run, frames, n, sem)
    if made is not None and cat.status(ld) in ("ended", "stopped"):
        try:
            cat.index.put_card(k, made, out)
        except sqlite3.Error:
            pass
    return out


def run_reading(cat, key: str) -> dict:
    """compare.reading of the run `key`, from its debrief computed now by the rules as they are (never from a kept debrief of an older version: the key holds the
    rules' versions). compare.Unreadable for a run the catalog does not have, one that is live or broken, or whose debrief cannot be made.
    It keeps its own cache and not `_debriefs` (32 whole answers, each with the map's tracks): one comparison reads a hundred runs and would push out every debrief
    a viewer has open, and it needs only the compact reading. The reading is also kept in the index (`readings`, with what the debrief is made from and the comparison's version),
    and asked of it first (`_kept_reading`): a restart reads no run again, and a finished run is not even loaded."""
    kept = _kept_reading(cat, key)
    if kept is not None:
        return kept
    ld = cat.get(key)
    if ld is None:
        raise compare.Unreadable("the run is not in the Observatory")
    if ld.error:
        raise compare.Unreadable(f"the run is broken: {ld.error}")
    if cat.status(ld) == "live":
        raise compare.Unreadable("the run is live")
    with ld.data.changed:
        run = dict(ld.data.run)
    run["key"] = key
    made = _debrief_made(cat.data, ld.dir, run)
    if made is not None:
        with _readings_lock:
            kept = _readings.pop(key, None)
            if kept is not None:
                _readings[key] = kept
                if kept[0] == made:
                    return kept[1]
        stored_as = json.dumps([made, compare.COMPARE_VERSION], default=str)
    out = compare.reading(run_debrief(cat.data, ld.dir))
    if made is not None:
        try:
            cat.index.put_reading(key, stored_as, out)
        except sqlite3.Error:
            pass
        with _readings_lock:
            _readings[key] = (made, out)
            while len(_readings) > READINGS_KEEP:
                _readings.pop(next(iter(_readings)))
    return out


_comparing: dict = {}           # (a, b) -> [done event, answer or the error] of the comparison being computed now
_comparing_lock = threading.Lock()


def evaluation_comparison(cat, a: str, b: str) -> dict:
    """The comparison page's and the API's answer (compare.compare over the data folder's two evaluations); HttpError 404 for an id with no evaluation, 409 for
    a record that is not one. A first ask reads every pair's two runs and takes a while: while one caller computes a pair, the others asking for it wait and get
    that answer (or that error), so a page reloaded or an agent asking twice does not read every run again beside it."""
    slot = (a, b)
    with _comparing_lock:
        flight = _comparing.get(slot)
        mine = flight is None
        if mine:
            flight = _comparing[slot] = [threading.Event(), None]
    if not mine:
        flight[0].wait()
        if isinstance(flight[1], Exception):
            raise flight[1]
        return flight[1]
    try:
        flight[1] = compare.compare(cat.data, a, b, lambda key: run_reading(cat, key))
    except compare.NotFound as e:
        flight[1] = HttpError(404, str(e))
    except compare.pairs.Refused as e:
        flight[1] = HttpError(409, str(e))
    except BaseException as e:          # the waiters get it too, each a 500 of its own
        flight[1] = e
        raise
    finally:
        with _comparing_lock:
            _comparing.pop(slot, None)
        flight[0].set()
    if isinstance(flight[1], Exception):
        raise flight[1]
    return flight[1]


_tight: dict = {}               # run key -> (what it was computed from, the answer): the last FOUND_KEEP runs asked
_tight_lock = threading.Lock()


def tightest_point(data: Path, run: dict, run_dir: Path) -> dict:
    """The tightest point's route (the replay's stage 5): `observatory clearance` for one run, against the truth the clearance line reads:
    where the ground truth came nearest an obstacle, the room there split into the plan's clearance, the following and the localization
    error, the errors there, and their 95th percentiles over the ticks near obstacles (observatory.clearance.measure). It reads the whole
    run, so it is kept, keyed by the run's files and the layout's, as the found anomalies are. {"available": true, "tightest", "near",
    "layouts"}, or {"available": false, "why"}."""
    from observatory import anomalies, clearance
    from runfile import mcapio
    from runfile.validate import BrokenRun

    try:
        paths, layouts, why = truth_layouts(data, run)
        files = sorted(Path(run_dir).iterdir())
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        return {"available": False, "why": f"the layout: {type(e).__name__}: {e}"}
    own = Path(data) / "scenes" / str(run.get("scene") or "") / "scene.json"
    made = (_stamp(files), _stamp([*paths, own]))
    with _tight_lock:
        kept = _tight.pop(run["key"], None)
        if kept is not None:
            _tight[run["key"]] = kept
            if kept[0] == made:
                return kept[1]
    if not layouts:
        out = {"available": False, "why": why}
    else:
        try:
            values, _, _ = anomalies.robot_values(run, robots.ROOT)
            truth = anomalies.Truth.from_layouts(layouts, overhead_m=values.get("overhead_m"), ceiling_m=values.get("mapd_ceiling_m"))
            res = clearance.measure(anomalies.Run(mcapio.read(run_dir, keep_raw=True)), truth)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, BrokenRun) as e:
            return {"available": False, "why": f"the measure: {type(e).__name__}: {e}"}
        out = ({"available": False, "why": res["why"]} if res["tightest"] is None
               else {"available": True, "tightest": res["tightest"], "near": res["near"], "layouts": [str(x) for x in paths]})
    with _tight_lock:
        _tight.pop(run["key"], None)
        _tight[run["key"]] = (made, out)
        while len(_tight) > FOUND_KEEP:
            _tight.pop(next(iter(_tight)))
    return out


def presence(run: dict, frames: dict, sig: dict | None = None, raw: list | None = None, sem: dict | None = None) -> dict:
    """Per stream: the spans where it has data (gaps longer than 3 ticks split them) or the times of
    its records, for the timeline's data rows."""
    ts = frames["t"]

    def spans(times, ts=ts):
        dts = sorted(b - a for a, b in zip(ts, ts[1:]))
        gap = 3 * (dts[len(dts) // 2] if dts else 0.1)
        out = []
        for t in times:
            if out and t - out[-1][1] <= gap:
                out[-1][1] = t
            else:
                out.append([t, t])
        return out

    def depth_kind(k):
        return [t for t, d in zip(ts, frames["depth"]) if d and any(p[3] == k for p in d)]

    sigs = {}
    if sig:
        for name, col in sig["v"].items():
            sigs[f"signals.{name}"] = {"spans": spans([t for t, x in zip(sig["t"], col) if x is not None], sig["t"])}
    return {"t0": run["t0"], "t1": run["t1"], "streams": {
        **sigs,
        "belief.pose": {"spans": spans(ts)},
        "truth.pose": {"spans": spans([t for t, x in zip(ts, frames["truth"]) if x])},
        "sensors.depth.floor": {"spans": spans(depth_kind("f"))},
        "sensors.depth.obstacle": {"spans": spans(depth_kind("o"))},
        "sensors.depth.overhead": {"spans": spans(depth_kind("v"))},
        "sensors.depth.below": {"times": depth_kind("b")},
        "sensors.tilt": {"spans": spans([t for t, x in zip(ts, frames["tilt"]) if x])},
        "sensors.raw": {"spans": spans([f["t"] for f in raw or ()], [f["t"] for f in raw or ()])},
        "world.grid": {"times": [w["t"] for w in frames["worlds"]]},
        "plan.path": {"times": [p["t"] for p in frames["plans"]]},
        "semantic.objects": {"times": [o["t"] for o in (sem or {}).get("objects", ())]},
        "semantic.sighting": {"spans": spans([x["t"] for x in (sem or {}).get("sightings", ())], [x["t"] for x in (sem or {}).get("sightings", ())])},
        "events": {"times": [e["t"] for e in run["events"]]},
    }}


class Handler(http.server.BaseHTTPRequestHandler):
    catalog: Catalog = None
    protocol_version = "HTTP/1.1"
    timeout = REQUEST_TIMEOUT_S
    # one thread per connection, unbounded: a non-goal on a loopback service for one operator (ADR-0010)

    def log_message(self, *a):
        pass

    def version_string(self):
        return "observatory"

    # ---- plumbing --------------------------------------------------------------------------------
    def _send(self, code: int, body: bytes, ctype: str, extra=None, cache: str = "no-store", gz: bool = False) -> None:
        headers = dict(extra or {})
        if gz and len(body) > GZIP_OVER and "gzip" in self.headers.get("Accept-Encoding", ""):
            body = gzip.compress(body, compresslevel=5)
            headers["Content-Encoding"] = "gzip"
        if gz:
            headers["Vary"] = "Accept-Encoding"
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        if self.close_connection:
            self.send_header("Connection", "close")                 # a body left unread: the client must not reuse this connection
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, obj, code: int = 200, extra=None) -> None:
        self._send(code, json.dumps(obj, separators=(",", ":"), allow_nan=False).encode(), "application/json", extra, gz=True)

    def _error(self, code: int, msg: str, **more) -> None:
        self._json(dict(more, error=msg), code)

    def _not_allowed(self):
        self._json({"error": f"{self.command} is not allowed here", "allow": "GET, HEAD"}, 405, {"Connection": "close", "Allow": "GET, HEAD"})
        self.close_connection = True       # the body of the request, if any, was not read

    do_PATCH = do_OPTIONS = _not_allowed

    def _for_control(self) -> bool:
        path = urllib.parse.urlsplit(self.path).path
        return path == "/control" or path.startswith("/control/")

    def _for_workshop(self) -> bool:
        path = urllib.parse.urlsplit(self.path).path
        return path == "/workshop" or path.startswith("/workshop/")

    def _own_addresses(self) -> set:
        """This server's own host:port names: 127.0.0.1 and localhost on its port, and OBSERVATORY_HOSTS (comma-separated host:port, the addresses a
        deploy reaches it at). A rebound DNS name pointing at this port is none of them."""
        port = self.server.server_address[1]
        return {f"127.0.0.1:{port}", f"localhost:{port}"} | {h.strip() for h in (env.get("HOSTS") or "").split(",") if h.strip()}

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        self._guarded(self._control if self._for_control() else self._workshop if self._for_workshop() else self._route)

    def do_PUT(self):
        if self._for_control():
            self._guarded(self._control)
        else:
            self._not_allowed()

    do_DELETE = do_PUT

    def do_POST(self):
        parts = [p for p in urllib.parse.urlsplit(self.path).path.split("/") if p]
        if self._for_control():
            self._guarded(self._control)
        elif self._for_workshop():
            self._guarded(self._workshop)
        elif len(parts) == 7 and parts[:3] == ["api", "v1", "runs"] and parts[6] == "video":     # the only other POST there is
            self._guarded(self._start_video)
        else:
            self._not_allowed()

    def _route(self) -> None:
        url = urllib.parse.urlsplit(self.path)
        q = {k: v[-1] for k, v in urllib.parse.parse_qs(url.query, errors="strict").items()}
        parts = [urllib.parse.unquote(p, errors="strict") for p in url.path.split("/") if p]
        if not parts:
            self._send(302, b"", "text/plain", {"Location": "web/three/"})        # relative: where this server is mounted is not its to know
        elif parts[0] == "web":
            self._static(parts[1:])
        elif parts[0] == "lib":
            self._static(parts[1:], LIB)
        elif parts[0] == "watch":
            self._watch(parts[1:])
        elif parts[0] == "debrief":
            self._debrief_page(parts[1:])
        elif parts == ["evaluations"]:
            self._evaluations_page()
        elif parts[0] == "compare":
            self._compare_page(parts[1:])
        elif parts == ["drives"]:
            self._drives_page()
        elif parts[0] == "training":
            self._training_page(parts[1:])
        elif parts[:2] == ["api", "v1"]:
            self._api(parts[2:], q)
        else:
            raise HttpError(404, "not found")

    def _guarded(self, fn) -> None:
        try:
            fn()
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except HttpError as e:
            self._error(e.code, e.msg)
        except UnicodeDecodeError:
            self._error(400, "the URL is not valid UTF-8")
        except Exception:
            eid = uuid.uuid4().hex[:10]
            log.exception("request %s failed (error id %s)", redact_token(self.path), eid)
            try:
                self._error(500, f"internal error (id {eid})", id=eid)
            except OSError:
                self.close_connection = True

    def _watch(self, rest: list) -> None:
        """/watch/<robot>/<scene>/<run> and .../latest (RFC-0013): the watch page for one run. `latest` is the scene's newest run; the page
        resolves it itself (and goes on to a newer one), here it only has to exist."""
        if len(rest) != 3:
            raise HttpError(404, "not found")
        robot, scene, run = rest
        if self.path.split("?")[0].endswith("/"):      # the page finds its files from its own address (its <base>), which has this depth
            return self._send(301, b"", "text/plain", {"Location": "../" + urllib.parse.quote(run)})
        try:
            key = keys.make_key(robot, scene, run)
        except ValueError as e:
            raise HttpError(400, str(e)) from None
        if run == "latest":
            if not self.catalog.list_runs(robot, scene):
                raise HttpError(404, f"no run of {robot}/{scene} yet")
        elif self.catalog.get(key) is None:
            raise HttpError(404, f"no run {key!r}")
        self._file(WEB / "three" / "watch.html", "text/html", "no-cache", {"Content-Security-Policy": CSP})

    def _debrief_page(self, rest: list) -> None:
        """/debrief/<robot>/<scene>/<run> (RFC-0050 section 2): the debrief page for one finished run; the page reads the debrief from the API
        and says so itself when the run is live or cannot be read."""
        if len(rest) != 3:
            raise HttpError(404, "not found")
        robot, scene, run = rest
        try:
            key = keys.make_key(robot, scene, run)
        except ValueError as e:
            raise HttpError(400, str(e)) from None
        if self.catalog.get(key) is None:
            raise HttpError(404, f"no run {key!r}")
        self._file(WEB / "debrief" / "index.html", "text/html", "no-cache", {"Content-Security-Policy": CSP})

    def _evaluations_page(self) -> None:
        """/evaluations (RFC-0051 section 3.6): the evaluations list; the page reads GET /api/v1/evaluations. A trailing slash goes to the address the page's <base>
        expects."""
        if self.path.split("?")[0].endswith("/"):
            return self._send(301, b"", "text/plain", {"Location": "../evaluations"})
        self._file(WEB / "evaluations" / "index.html", "text/html", "no-cache", {"Content-Security-Policy": CSP})

    def _compare_page(self, rest: list) -> None:
        """/compare/<a>/<b> (RFC-0051 section 2): two evaluations compared; the page reads GET /api/v1/compare/<a>/<b> and says so itself when a run cannot be read."""
        if len(rest) != 2:
            raise HttpError(404, "not found")
        if self.path.split("?")[0].endswith("/"):
            return self._send(301, b"", "text/plain", {"Location": "../" + urllib.parse.quote(rest[1])})
        for eid in rest:
            if not compare.valid_id(eid):
                raise HttpError(400, f"{eid!r} is not an evaluation id")
            if not (evaluations_folder(self.catalog.data) / eid).is_dir():
                raise HttpError(404, f"no evaluation {eid!r}")
        self._file(WEB / "compare" / "index.html", "text/html", "no-cache", {"Content-Security-Policy": CSP})

    def _drives_page(self) -> None:
        """/drives (RFC-0067): the sets of played drives; `?set=&drive=` one drive with two versions of the position code, `?a=&b=` two drives side by side. The page reads the API and says
        itself what is not there."""
        if self.path.split("?")[0].endswith("/"):
            query_ = self.path.partition("?")[2]
            return self._send(301, b"", "text/plain", {"Location": "../drives" + (f"?{query_}" if query_ else "")})
        self._file(WEB / "drives" / "index.html", "text/html", "no-cache", {"Content-Security-Policy": CSP})

    def _training_page(self, rest: list) -> None:
        """/training (the list) and /training/<job id> (one run), RFC-0057 step 3: the pages read GET /api/v1/training[/<id>] and say themselves when a folder is damaged. A
        trailing slash goes to the address each page's <base> expects."""
        if len(rest) > 1:
            raise HttpError(404, "not found")
        slash = self.path.split("?")[0].endswith("/")
        if not rest:
            if slash:
                return self._send(301, b"", "text/plain", {"Location": "../training"})
            return self._file(WEB / "training" / "index.html", "text/html", "no-cache", {"Content-Security-Policy": CSP})
        if slash:
            return self._send(301, b"", "text/plain", {"Location": "../" + urllib.parse.quote(rest[0])})
        if not training.valid_id(rest[0]):
            raise HttpError(400, f"{rest[0]!r} is not a job id (64 hex digits)")
        if not (training.training_folder(self.catalog.data) / rest[0]).is_dir():
            raise HttpError(404, f"no training run {rest[0]!r}")
        self._file(WEB / "training" / "run.html", "text/html", "no-cache", {"Content-Security-Policy": CSP})

    def _static(self, rest: list, root: Path = WEB) -> None:
        p = (root / "/".join(rest)).resolve()
        if p != root and root not in p.parents:             # before anything that says what is there
            raise HttpError(404, "not found")
        if p.is_dir():
            if not self.path.split("?")[0].endswith("/"):
                return self._send(301, b"", "text/plain", {"Location": self.path.split("?")[0].rsplit("/", 1)[1] + "/"})
            p = p / "index.html"
        if not p.is_file():
            raise HttpError(404, "not found")
        cache = ONE_DAY if ("vendor" in p.relative_to(root).parts or p.relative_to(root).parts[0] == "fonts") else "no-cache"
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        if p.suffix == ".js" or p.name == "+esm":         # +esm: a vendored package's bundle as jsDelivr names it (libs/web/vendor/npm), which the sensor viewer imports
            ctype = "text/javascript"
        elif p.suffix == ".woff2":
            ctype = "font/woff2"
        self._file(p, ctype, cache, {"Content-Security-Policy": CSP} if p.suffix == ".html" else {})

    def _file(self, p: Path, ctype: str, cache: str = "no-cache", extra: dict | None = None) -> None:
        """A file with an ETag (304 when the client has it)."""
        st = p.stat()
        etag = f'"{st.st_size:x}-{st.st_mtime_ns:x}"'
        if self.headers.get("If-None-Match") == etag:
            return self._send(304, b"", "text/plain", {"ETag": etag}, cache)
        self._send(200, p.read_bytes(), ctype, {"ETag": etag, **(extra or {})}, cache)

    # ---- the API ---------------------------------------------------------------------------------
    def _api(self, parts: list, q: dict) -> None:
        cat = self.catalog
        if parts == ["health"]:
            return self._json({"ok": True, "runs": len(cat.paths), "data": str(cat.data), "cache_mb": round(cat.cache_used() / 1048576, 1),
                               "record_kinds": sorted(wire.KINDS), "control": bool(env.get("CONTROL", ""))})
        if parts == ["scenes"]:
            out = cat.scenes_with_runs()
            ids = sorted({r["robot"] for s in out["scenes"] for r in s["runs"] if r["robot"]})
            return self._json({**out, "pictures": [r for r in ids if robots.picture(r) is not None]})
        if len(parts) == 2 and parts[0] == "scenes":
            sc = cat.scene(parts[1]) if keys.PART.match(parts[1]) else None
            if sc is None:
                raise HttpError(404, f"no scene {parts[1]!r}")
            return self._json(sc)
        if parts == ["runs"]:
            runs = cat.list_runs(q.get("robot"), q.get("scene"), q.get("status"), q.get("unit"), q.get("serial"), q.get("role"))
            if q.get("limit"):          # the newest n, for a page that shows a few (Mission Control's runs of a robot)
                try:
                    n = int(q["limit"])
                except ValueError:
                    raise HttpError(400, f"limit is a whole number, not {q['limit']!r}") from None
                if n < 1:
                    raise HttpError(400, "limit is 1 or more")
                runs = sorted(runs, key=lambda r: r["started_at_ns"] or 0, reverse=True)[:n]
            return self._json(runs)
        if len(parts) >= 4 and parts[0] == "runs":
            try:
                key = keys.make_key(*parts[1:4])
            except ValueError as e:
                raise HttpError(400, str(e)) from None
            what = parts[4] if len(parts) > 4 else ""
            if what == "card" and len(parts) == 5:
                return self._json(run_card(cat, key))
            if len(parts) > 5 or what not in ("", "frames", "signals", "sensor", "state", "events", "semantic", "clearance", "tightest", "anomalies", "debrief", "perception", "presence", "live", "streams", "stream"):
                raise HttpError(404, "not found")
            ld = cat.get(key)
            if ld is None:
                raise HttpError(404, f"no run {key!r}")
            if ld.error and what:
                raise HttpError(409, f"the run is broken: {ld.error}")
            if what == "live":
                return self._live(ld, q)
            if what in ("streams", "stream"):
                return self._streams(ld, what, q)
            return self._run_answer(ld, what, q)
        if parts == ["evaluations"]:
            return self._json(compare.listing(cat.data))
        if len(parts) == 2 and parts[0] == "evaluations":
            try:
                return self._json(compare.evaluation(cat.data, parts[1]))
            except compare.NotFound as e:
                raise HttpError(404, str(e)) from None
            except compare.pairs.Refused as e:
                raise HttpError(409, str(e)) from None
        if len(parts) == 3 and parts[0] == "compare":
            return self._json(evaluation_comparison(cat, parts[1], parts[2]))
        if parts[:1] == ["playbacks"] and len(parts) <= 3:
            try:
                return self._json((playbacks.listing, playbacks.one_set, playbacks.one_drive)[len(parts) - 1](cat.data, *parts[1:]))
            except playbacks.NotFound as e:
                raise HttpError(404, str(e)) from None
            except playbacks.Damaged as e:
                raise HttpError(409, str(e)) from None
        if parts == ["training"]:
            return self._json(training.listing(cat.data))
        if len(parts) == 2 and parts[0] == "training":
            if not training.valid_id(parts[1]):
                raise HttpError(400, f"{parts[1]!r} is not a job id (64 hex digits)")
            try:
                return self._json(training.detail(cat.data, parts[1]))
            except training.NotFound as e:
                raise HttpError(404, str(e)) from None
            except training.Damaged as e:
                return self._json({"error": f"the training folder {parts[1]} is damaged: {e}", "code": e.code}, 409)
        if parts == ["robots"]:
            return self._json(robots.listing())
        if len(parts) == 2 and parts[0] == "robots":
            desc = robots.description(parts[1])
            if desc is None:
                raise HttpError(404, f"no robot {parts[1]!r}")
            return self._json(desc)
        if len(parts) == 3 and parts[0] == "robots" and parts[2] == "picture":
            p = robots.picture(parts[1])
            if p is None:
                raise HttpError(404, f"no picture of a robot {parts[1]!r}")
            return self._file(p, "image/png")
        if len(parts) > 2 and parts[0] == "robots":
            p = robots.mesh(parts[1], parts[2:], detail=q.get("detail", "display"))
            if p is None:
                raise HttpError(404, "no such mesh")
            return self._file(p, "model/stl")
        if parts == ["render"]:
            return self._render()
        if parts[:1] == ["videos"] and len(parts) in (2, 3) and (len(parts) == 2 or parts[2] == "file"):
            if not JOB_ID.match(parts[1]):
                raise HttpError(404, f"no video {parts[1]!r}")
            return self._video_file(parts[1]) if len(parts) == 3 else self._json(render_json("GET", f"/jobs/{parts[1]}"))
        raise HttpError(404, "not found")

    # ---- the render service (ADR-0017): Observatory passes through, writes nothing -------------------------------
    def _render(self) -> None:
        try:
            return self._json(render_json("GET", "/engines", timeout=3))
        except HttpError as e:
            self._json({"available": False, "why": e.msg if e.code == 503 else f"render service not answering: {e.msg}"})

    def _start_video(self) -> None:
        parts = [urllib.parse.unquote(p, errors="strict") for p in urllib.parse.urlsplit(self.path).path.split("/") if p]
        try:
            key = keys.make_key(*parts[3:6])
        except ValueError as e:
            raise HttpError(400, str(e)) from None
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if not 0 <= n <= 65536:
            self.close_connection = True
            raise HttpError(400, "the request body is missing or too large")
        try:
            req = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            raise HttpError(400, "the body is not JSON") from None
        if not isinstance(req, dict):
            raise HttpError(400, "the body is not a JSON object")
        self._json(render_json("POST", "/jobs", dict(req, run=key)), 202)

    def _video_file(self, jid: str) -> None:
        with render_open("GET", f"/jobs/{jid}/file", timeout=30) as r:
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", r.headers["Content-Length"])
            self.send_header("Content-Disposition", r.headers.get("Content-Disposition", "inline"))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if self.command != "HEAD":
                shutil.copyfileobj(r, self.wfile)

    # ---- Mission Control behind this origin (RFC-0024 step 3, the operator's answer to question 3) ----------------
    def _control(self) -> None:
        """/control/<path> goes to OBSERVATORY_CONTROL/<path>, whatever the method, and the answer comes back as it is, a stream a chunk at a time.
        This holds no token, makes no decision (Mission Control's tokens, STOP and lock are its own) and reads no run. A Mission Control that
        does not answer is a 502 in its own error shape, so its page can say so.
        The browser's own Host goes as X-Forwarded-Host, set here and never the client's word (it is not forwarded), so that Mission Control's cross-site check of
        the approval can compare it with the Origin. It is vouched for only when it is one of this server's own addresses: a rebound DNS name's page then has a
        matching Origin and Host but no X-Forwarded-Host, and Mission Control compares its own Host and refuses. Every other call is passed as it was."""
        host = self.headers.get("Host", "")
        self._forward("/control", env.get("CONTROL", ""), CONTROL_FORWARD,
                      "no Mission Control behind this Observatory (OBSERVATORY_CONTROL names none)", "control_unreachable", "Mission Control",
                      {"X-Forwarded-Host": host} if host in self._own_addresses() else None)

    # ---- the Workshop behind this origin (RFC-0042 section 3.1, ADR-0038 rule 5; integration step b) -------------------------------------
    def _workshop(self) -> None:
        """/workshop/<path> goes to OBSERVATORY_WORKSHOP/<path> (GET and POST, the Workshop's only methods). The Workshop's own Host and Origin checks see
        this forwarder, not the browser, so they are made here: every request's Host must be one of this server's own addresses (a DNS-rebinding page
        reads device state with a GET), and a POST's Origin, when it has one, too (its POSTs drive a device: settings, recording). Mission Control's
        /control/ is token-gated and needs neither. No stream of a reader comes through here: the page opens those itself (ADR-0042 decision 5)."""
        own = self._own_addresses()
        if self.headers.get("Host") not in own:
            raise HttpError(403, "the Workshop answers only at this Observatory's own address (OBSERVATORY_HOSTS names more)")
        origin = self.headers.get("Origin")
        if self.command == "POST" and origin is not None and urllib.parse.urlsplit(origin).netloc not in own:
            raise HttpError(403, "the Origin of a POST to the Workshop must be this Observatory's own")
        # the Workshop's request from here is always from loopback; it is told the Host the browser used, from the request and never the client's word for it, so that it can ask a
        # token of a POST that did not come from a loopback Host (ADR-0042's amendment of 2026-12-23). This decides nothing: the check is the Workshop's.
        self._forward("/workshop", env.get("WORKSHOP", ""), WORKSHOP_FORWARD,
                      "no Workshop behind this Observatory (OBSERVATORY_WORKSHOP names none)", "workshop_unreachable", "the Workshop", {"X-Forwarded-Host": self.headers.get("Host", "")})

    def _forward(self, prefix: str, base: str, forward: tuple, none: str, code: str, name: str, add: dict | None = None) -> None:
        base = base.rstrip("/")
        if not base:
            raise HttpError(404, none)
        url = urllib.parse.urlsplit(self.path)
        if url.path == prefix:
            return self._send(301, b"", "text/plain", {"Location": prefix[1:] + "/" + ("?" + url.query if url.query else "")})
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if not 0 <= n <= CONTROL_MAX_BODY:
            self.close_connection = True
            raise HttpError(413 if n > 0 else 400, "the request body is missing or too large")
        body = self.rfile.read(n) if n else None
        headers = {**{k: self.headers[k] for k in forward if self.headers.get(k)}, **(add or {})}
        up = urllib.parse.urlsplit(base)
        conn = http.client.HTTPConnection(up.hostname, up.port or 80, timeout=CONTROL_CONNECT_S)
        try:
            try:
                conn.request("GET" if self.command == "HEAD" else self.command,
                             url.path[len(prefix):] + ("?" + url.query if url.query else ""), body, headers)
                resp = conn.getresponse()
            except (OSError, http.client.HTTPException) as e:
                return self._json({"ok": False, "error": {"code": code, "message": f"{name} is not answering: {e}"}}, 502)
            if conn.sock is not None:
                conn.sock.settimeout(STREAM_TIMEOUT_S)      # its keepalive comes every 15 s: a silence this long is a dead stream
            length = resp.getheader("Content-Length")
            self.send_response(resp.status, resp.reason)
            for k, v in resp.getheaders():
                if k.lower() not in CONTROL_HOP:
                    self.send_header(k, v)
            self.send_header("X-Content-Type-Options", "nosniff")
            if length is not None:
                self.send_header("Content-Length", length)
            else:
                self.send_header("Connection", "close")      # a stream, or an answer with no length: its end is the close
                self.close_connection = True
            self.end_headers()
            if self.command == "HEAD" or resp.status in (204, 304):
                return
            while True:
                chunk = resp.read1(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
        finally:
            conn.close()

    def _streams(self, ld, what: str, q: dict) -> None:
        """The viewer's recorded source (ADR-0042 decision 9): a run's sensor channels, and one message of one by time, as recorded (observatory.seek).
        Neither touches the run's loaded records."""
        try:
            if what == "streams":
                s = self.seeker.streams(ld.dir)
                live = s["live"] and self.catalog.status(ld) == "live"
                streams = [{k: v for k, v in x.items() if k != "schema_data"} | {"schema_data_b64": base64.b64encode(x["schema_data"]).decode()}
                           for x in s["streams"]]
                with ld.data.changed:
                    parts = list(ld.data.run.get("parts") or [])
                return self._json({"run": ld.key, "live": live, "start_ns": s["start_ns"], "end_ns": s["end_ns"], "streams": streams, "parts": parts})
            topic, t, after, after_index = q.get("topic"), q.get("t"), q.get("after") or "0", q.get("after_index")
            if not topic:
                raise HttpError(400, "topic: a sensor channel's topic is required")
            if not sensors.channel(topic):
                raise HttpError(400, f"topic: {topic!r} is not a sensor channel (/<sensor>/<stream>)")
            if after_index is None and t is None or t is not None and not re.fullmatch(r"[0-9]{1,19}", t):
                raise HttpError(400, f"t: {t!r} is not a log time in whole nanoseconds")
            if after not in ("0", "1"):
                raise HttpError(400, f"after: {after!r} is not 0 or 1")
            if after_index is not None and not re.fullmatch(r"[0-9]{1,15}", after_index):
                raise HttpError(400, f"after_index: {after_index!r} is not a message index (a whole number from 0)")
            if after_index is not None and after == "1":
                raise HttpError(400, "after and after_index are two ways to say the same thing: give one")
            m = self.seeker.find(ld.dir, topic, None if t is None else int(t), after == "1", None if after_index is None else int(after_index))
        except seek.NotSensor:
            raise HttpError(400, f"topic: {q.get('topic')!r} is not a sensor channel of this run") from None
        except seek.NoFile:
            raise HttpError(404, f"no file for run {ld.key!r}") from None
        except seek.Unreadable as e:
            raise HttpError(409, f"the run's file cannot be sought: {e}") from None
        cache = "no-store" if self.catalog.status(ld) == "live" else "private, max-age=3600"
        expose = {"Access-Control-Expose-Headers": "X-Log-Time-Ns, X-Publish-Time-Ns, X-Index"}
        if m is None:                                          # nothing there: not an error (a 404 is logged by the browser's console)
            self.send_response(204)
            for k, v in {"Cache-Control": cache, "X-Content-Type-Options": "nosniff", **expose}.items():
                self.send_header(k, v)
            return self.end_headers()
        self._send(200, m.data, "application/octet-stream",
                   {"X-Log-Time-Ns": str(m.log_time), "X-Publish-Time-Ns": str(m.publish_time), "X-Index": str(m.index), **expose}, cache=cache)

    def _snapshot(self, ld):
        """(run copy, n ticks, seq) taken under the run's lock; what is served is built after it is released."""
        d = ld.data
        with d.changed:
            run = dict(d.run, epochs=list(d.run["epochs"]), events=list(d.run["events"]),
                       segments=list(d.run["segments"]))
            return run, len(d.frames["t"]), d.seq

    def _run_answer(self, ld, what: str, q: dict) -> None:
        cat, f = self.catalog, ld.data.frames
        run, n, seq = self._snapshot(ld)
        if what == "":
            changed = scenefile.changed_since(run.get("evaluator_scene"), cat.data / "scenes" / run["scene"] / "scene.json")
            # the profile copy the run keeps (up to tens of KB) is the debrief's and the analysis's to read, not every page's: left out here
            return self._json({**{k: v for k, v in run.items() if k != "evaluator_profile_copy"}, "status": cat.status(ld), "seq": seq, "scene_changed": changed})
        if what == "frames":
            t_from, t_to = number(q, "from"), number(q, "to")
            if t_from is not None and t_to is not None and t_from > t_to:
                raise HttpError(400, f"from {t_from} is after to {t_to}")
            return self._json(window(f, n, t_from, t_to))
        if what == "signals":
            t_from, t_to = number(q, "from"), number(q, "to")
            if t_from is not None and t_to is not None and t_from > t_to:
                raise HttpError(400, f"from {t_from} is after to {t_to}")
            return self._json(signals_window(ld.data.sig, run["samples"], t_from, t_to))
        if what == "sensor":
            t = number(q, "t")
            with ld.data.changed:
                raw = ld.data.raw
                fr = query.sensor_at(raw, run["t1"] if t is None else t)
            if fr is None:
                raise HttpError(404, "the run has no raw depth frames")
            return self._json(fr)
        if what == "events":
            return self._json(query.events(run, set(q["kinds"].split(",")) if q.get("kinds") else None))
        if what == "semantic":
            t_from, t_to = number(q, "from"), number(q, "to")
            if t_from is not None and t_to is not None and t_from > t_to:
                raise HttpError(400, f"from {t_from} is after to {t_to}")
            with ld.data.changed:
                sem = {k: list(v) for k, v in ld.data.sem.items()}
            return self._json(semantic_window(sem, t_from, t_to))
        if what == "tightest":
            if n == 0:
                return self._json({"available": False, "why": "the run has no ticks yet"})
            return self._json(tightest_point(cat.data, run, ld.dir))
        if what == "anomalies":
            try:
                chosen = detector_choice(q.get("on"), q.get("off"))
            except ValueError as e:
                raise HttpError(400, str(e)) from None
            return self._json(found_anomalies(cat.data, run, ld.dir, chosen))
        if what == "debrief":
            if run.get("status") == "live":
                raise HttpError(409, "the run is live: a debrief is of a finished run")
            return self._json(run_debrief(cat.data, ld.dir, run))
        if what == "perception":
            return self._json(camera_ai.reading(run, ld.dir, robots.ROOT, live=cat.status(ld) == "live"))
        if what == "clearance":
            if n == 0:
                return self._json({"available": False, "why": "the run has no ticks yet"})
            return self._json(clearance_line(cat.data, run, f["t"][:n], f["truth"][:n]))
        if n == 0 and run["samples"] == 0 and what != "presence":       # presence of a run with no ticks is empty, not an error: a bench run has only sensor records
            raise HttpError(409, "the run has no ticks yet")
        frames = {k: (v[:n] if k in PER_TICK else list(v)) for k, v in f.items()}
        sig = {"t": ld.data.sig["t"][:run["samples"]], "v": {k: c[:run["samples"]] for k, c in ld.data.sig["v"].items()}}
        if what == "state":
            t = number(q, "t")
            with ld.data.changed:
                sem = {k: list(v) for k, v in ld.data.sem.items()}
            return self._json(query.state(run, frames, run["t1"] if t is None else t, sig, sem))
        with ld.data.changed:
            raw = list(ld.data.raw)
            sem = {k: list(v) for k, v in ld.data.sem.items()}
        return self._json(presence(run, frames, sig, raw, sem))

    @staticmethod
    def _ev(name: str, data, eid=None) -> bytes:
        head = f"id: {eid}\n" if eid is not None else ""
        return f"{head}event: {name}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n".encode()

    def _live(self, ld, q: dict) -> None:
        last_id = self.headers.get("Last-Event-ID")
        try:
            if last_id not in (None, ""):                # a reconnect: the id the client last saw is current, `since` is its first URL's
                seq = int(last_id)
                if seq < 0:
                    raise ValueError
            else:
                seq = integer(q, "since", 0)
        except ValueError:
            raise HttpError(400, f"Last-Event-ID: {last_id!r} is not a whole number") from None
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        if self.command == "HEAD":
            return
        self.connection.settimeout(STREAM_TIMEOUT_S)       # a client that stops reading is dropped, not waited for
        data, cat, beat = ld.data, self.catalog, time.monotonic()
        gen = data.generation
        with cat.lock:
            ld.pins += 1                                 # an open stream keeps its run in memory
        try:
            while True:
                with data.changed:                       # look and wait under one lock: a notify cannot slip between
                    if data.generation != gen or seq > data.seq:
                        items, reset = [], True
                    else:
                        items, reset = data.since(seq), False
                        if not items and cat.status(ld) == "live" and not ld.error:
                            data.changed.wait(timeout=1.0)
                            if data.generation != gen:
                                continue
                            items = data.since(seq)
                    t1, generation = data.run["t1"], data.generation
                if reset:                                # the file was rewritten: the client starts over
                    self.wfile.write(self._ev("rewritten", {"seq": data.seq, "generation": data.generation}))
                    self.wfile.flush()
                    return
                out = [self._ev(kind, dict(p, t=t), s_) for s_, t, kind, p in items]    # one write for what this wake-up found
                if items:
                    seq = items[-1][0]
                status = cat.status(ld)
                if items:
                    out.append(self._ev("status", {"status": status, "seq": seq, "t1": t1, "generation": generation}))
                    beat = time.monotonic()
                if status != "live" and not data.since(seq):
                    out.append(self._ev("status", {"status": status, "seq": seq, "t1": t1, "generation": generation, "done": True,
                                                   **({"error": ld.error} if ld.error else {})}))
                    self.wfile.write(b"".join(out))
                    self.wfile.flush()
                    return
                if time.monotonic() - beat > HEARTBEAT_S:
                    out.append(b": heartbeat\n\n")
                    beat = time.monotonic()
                if out:
                    self.wfile.write(b"".join(out))
                    self.wfile.flush()
        finally:
            with cat.lock:
                ld.pins -= 1


def make_server(catalog: Catalog, host: str = "127.0.0.1", port: int = 8070, follow: bool = True):
    if follow:
        catalog.index.hold()
    catalog.scan()
    handler = type("BoundHandler", (Handler,), {"catalog": catalog, "seeker": seek.Seeker(catalog.cache_bytes)})
    httpd = http.server.ThreadingHTTPServer((host, port), handler)
    httpd.daemon_threads = True
    if follow:
        threading.Thread(target=catalog.follow_forever, daemon=True).start()
    return httpd
