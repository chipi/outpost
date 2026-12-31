"""What the Workshop's API answers (contract 1, apps/workshop/CONTRACT.md): plain functions from the sensors folder, the units file and the
configured readers to JSON-ready values. Everything is read at the request, so a page added to the folder shows without a restart; nothing
here is stored, and a page never recomputes any of it (ADR-0005)."""
import base64
import copy
import datetime
import json
import logging
import math
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from runfile import keys, provenance

from . import cameraview, catalogs as catalogs_mod, depthview, desk, detectionsview, lesson as lesson_mod, lessonview, measured as measured_mod, promote as promote_mod, imuview, runheader, scanview, seam, sensorpage, tofview, units
from . import launch as launch_mod, legoview, madeworlds, modelask, projects as projects_mod, recognition, worldasks
from .desk import draft_unit, model_matches, stale_check, today

CONTRACT = 1
log = logging.getLogger("outpost_workshop")
# RFC-0042 section 3.4: the eight onboarding stages. Only the first can be reached today: the rest need sessions, adapters and benches.
STAGES = ("listed", "modelled", "sensitivity", "live baseline", "fitted", "confirmed", "settings", "in use")
STATUS_BADGE = {"ok": "ok", "unsure": "warn", "broken": "error"}  # a unit's status as the shared status vocabulary (libs/web/status.js)
# a model page's status as the shared status vocabulary (RFC-0046 amendment A4): only a verified page is `ok`; a draft is `unknown`, never `ok`, so no page of the
# Workshop shows a model nobody has run as known to work
PAGE_BADGE = {"draft": "unknown", "verified": "ok", "retired": "neutral"}
# where a person making a sensor page looks (the Workshop serves none of these): the repository's own files on GitHub and the docs site, whose anchor is the one
# mkdocs makes for "3.2 The sensor page: `sensor.json`" (checked in the built site, 2026-12-16)
REPO_URL = "https://github.com/chipi/outpost/blob/main"
NEW_MODEL_LINKS = [
    {"label": "sensors/README.md: what a sensor page is and how it is added", "url": f"{REPO_URL}/sensors/README.md"},
    {"label": "sensors/oak/sensor.json: a page to copy", "url": f"{REPO_URL}/sensors/oak/sensor.json"},
    {"label": "RFC-0043 section 3.2: the sensor page", "url": "https://chipi.github.io/outpost/rfc/RFC-0043-sensor-profiles-and-units/#32-the-sensor-page-sensorjson"},
]


RUN_METHODS = ("record.start", "snapshot")    # the controls that open a run: the Workshop gives the reader the header
WIDTH_FACT = re.compile(r"(^|_)(beam|[hvd]?fov)(_|$)")      # a fact that is a width; an angle may also be how a part is turned (the EV3 infrared's emitter)
WIDTH_RUNS = 20      # how many of a unit's newest runs are looked through for its last width bench
RUN_ROLES = ("explore", "snapshot", depthview.BENCH_ROLE)  # `bench`: a session of the depth bench against the maker (none exists yet)


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def stage_of(page: dict) -> dict:
    """The furthest stage of a model, computed. A page that validated is stage 1, listed; stages 2 to 8 come from conformance files, bench
    sessions and proposals (RFC-0042 section 3.4), none of which exist yet."""
    return {"n": 1, "name": STAGES[0], "of": len(STAGES)}


def kinds_of(page: dict) -> list:
    return list(dict.fromkeys(p["kind"] for p in page["provides"]))


def load_pages(root: Path):
    """({id: page}, [{folder, reason}]): every folder under `root` is one model; a folder that is not a valid page is reported, never dropped
    silently. `benches` is where the benches go (RFC-0042 section 3.2), not a model."""
    pages, problems = {}, []
    for folder in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith((".", "_")) and p.name != "benches"):
        try:
            page = sensorpage.load_sensor(folder / "sensor.json") if (folder / "sensor.json").is_file() else None
            if page is None:
                raise ValueError(f"{folder}: no sensor.json (a folder under {root} is one sensor model)")
            if page["id"] != folder.name:
                raise ValueError(f"{folder / 'sensor.json'}: id {page['id']!r} differs from the folder name {folder.name!r}")
        except (ValueError, OSError) as e:
            problems.append({"folder": folder.name, "reason": str(e)})
            continue
        pages[page["id"]] = page
    return pages, problems


def where_of(v):
    """(kind, text) of a unit's `where`: the facet and the words the list shows."""
    if v == "on_order":
        return "on_order", "on order"
    if isinstance(v, dict) and set(v) == {"robot", "port"}:
        return "robot", f"{v['robot']}, port {v['port']}"
    if isinstance(v, dict) and set(v) == {"shelf"}:
        return "shelf", f"shelf: {v['shelf']}"
    if isinstance(v, dict) and set(v) == {"desk"}:
        return "desk", f"desk: {v['desk']}"
    return "unknown", "not understood"


# the columns `sort` takes, each the value a row is ordered by: a row with none is last in either direction. Kinds sort by the short word the list shows
UNIT_SORTS = {
    "label": lambda r: r["label"].lower(),
    "sensor": lambda r: r["sensor_name"] and r["sensor_name"].lower(),
    "maker": lambda r: r["maker"] and r["maker"].lower(),
    "kind": lambda r: ", ".join(sensorpage.KIND_TABLE[k]["short"] for k in r["kinds"]) or None,
    "where": lambda r: r["where"].lower(),
    "since": lambda r: r["since"],
    "status": lambda r: 3 if r["problems"] else {"ok": 0, "unsure": 1, "broken": 2}.get(r["status"]),
    "live": lambda r: LIVE_ORDER.get(r["live"], len(LIVE_ORDER)),
}
LIVE_ORDER = {"live": 0, "stale": 1, "no_reader": 2, "offline": 3}


# the columns `GET /sensors` `sort` takes, the same way; a model with no driver is last
SENSOR_SORTS = {
    "name": lambda r: r["name"].lower(),
    "maker": lambda r: r["maker"].lower(),
    "kind": lambda r: ", ".join(sensorpage.KIND_TABLE[k]["short"] for k in r["kinds"]) or None,
    "status": lambda r: PAGE_STATUS_ORDER.get(r["status"]),
    "catalog": lambda r: r["catalog"],
    "units": lambda r: r["units"],
    "driver": lambda r: r["driver"] or None,
    "stage": lambda r: r["stage"]["n"],
}
PAGE_STATUS_ORDER = {"verified": 0, "draft": 1, "retired": 2}


def _ordered(rows: list, key, reverse: bool, tie: str = "label") -> list:
    """The rows by `key`, equal ones in the `tie` field's order, and those with no value (None) last whichever way it runs."""
    rows = sorted(rows, key=lambda r: r[tie])
    have = [r for r in rows if key(r) is not None]
    return sorted(have, key=key, reverse=reverse) + [r for r in rows if key(r) is None]


def _choice(q: dict, name: str, default: int, allowed: tuple) -> int:
    if name not in q:
        return default
    try:
        v = int(q[name])
    except ValueError:
        v = None
    if v not in allowed:
        raise ApiError(400, "bad_request", f"{name} is one of {', '.join(map(str, allowed))}, not {q[name]!r}")
    return v


def _whole(q: dict, name: str) -> int:
    try:
        v = int(q.get(name, 0))
    except ValueError:
        v = -1
    if v < 0:
        raise ApiError(400, "bad_request", f"{name} is a whole number, 0 or more, not {q[name]!r}")
    return v


def found_by_kind(text: str) -> str:
    """The one word for a reader's own sentence on how it found a device (`devices.list`'s `found_by`): `usb` (a candidate by its USB ids), `named` (the operator
    named its port or address), `other` for any wording this does not know, so a page never claims more than the reader said."""
    t = text.lstrip().lower()
    if t.startswith("found as a candidate") and "usb" in t:
        return "usb"
    return "named" if t.startswith(("named", "its port was named")) else "other"


class Workshop:
    def __init__(self, sensors: Path, units_file: Path, readers: dict | None = None, state: Path | None = None, ws_ports: dict | None = None,
                 recordings_ports: dict | None = None, catalogs: "catalogs_mod.Catalogs | None" = None,
                 observatory: str | None = None, lessons: Path | None = None, live_every: float | None = None, ws_public: dict | None = None, recordings_public: dict | None = None,
                 models: "modelask.ModelDesk | None" = None, robot_pictures: dict | None = None,
                 trainers=None, carried=None):
        # without `catalogs` only the shared one is read: a test or a caller that names none never touches a person's documents folder
        self.catalogs = catalogs or catalogs_mod.Catalogs(sensors)
        self.sensors, self.units_file, self.readers = Path(sensors), Path(units_file), dict(readers or {})
        self.lessons = Path(lessons) if lessons is not None else None  # RFC-0049: read at the request by the lesson routes and by a sensor's answer
        self.state = Path(state) if state is not None else None  # presets only; the units file is --units
        self.ws_ports = dict(ws_ports or {})  # the readers' browser faces, from the installation file's `readers`
        self.recordings_ports = dict(recordings_ports or {})  # the readers' own recordings servers: a page opens them, the Workshop forwards nothing
        self.ws_public = dict(ws_public or {})  # the readers' public `wss://` bases (ADR-0042's amendment of 2026-12-23): where a page on another machine opens the browser face, behind a TLS terminator
        self.recordings_public = dict(recordings_public or {})  # and the public `https://` bases of their recordings servers
        self.observatory = observatory.rstrip("/") if observatory else None  # the installation's `observatory` URL: the unit's runs are read through its API (RFC-0042 A4)
        self._links = {name: seam.ReaderLink(addr) for name, addr in self.readers.items()}
        self.models = models  # RFC-0055: the model tools (modelask.ModelDesk); None when the machine is not configured for them, and then no route of them exists
        self._write_lock = threading.Lock()
        self.robot_pictures = dict(robot_pictures or {})  # a registered robot's name -> its picture (the registration's `image`): what a project about that robot shows
        self._carried = carried  # a callable giving carried.of(installation), read at each call; None: no robots are known here
        self._trainers = trainers  # RFC-0059 section 6: a callable giving the installation's trainer entries, read at each call; None: no installation, and nothing can be launched
        self._made_worlds = self._asks = None
        self.designer = (None, "no model is set up for making worlds: start from an example")      # (the model, why there is none); the program sets it
        self.project_clock = None  # a test's clock for the projects' times and ids; None is the machine's
        # the Live column: the readers' last answer, kept by one background thread (start_live) so that a request never waits for a reader
        self.live_every = live_every  # seconds between two checks; None: none is made (a Workshop built by a test that counts the reader's calls)
        self._live = None
        self._live_lock = threading.Lock()
        self._live_stop = threading.Event()
        self._live_thread = None

    # ---- the catalog ----
    def _read(self):
        """({id: page}, problems, {id: catalog label}) of every catalog, at the request (a page added to any of them shows without a restart)."""
        return self.catalogs.read(load_pages)

    def _pages(self):
        pages, problems, _ = self._read()
        return pages, problems

    def catalogs_list(self) -> dict:
        """The catalogs in use and where each is (GET /api/v1/catalogs): the path the person keeps their private pages in, and why a catalog cannot be read."""
        pages, problems, labels = self._read()
        counts = {}
        for label in labels.values():
            counts[label] = counts.get(label, 0) + 1
        return {"catalogs": self.catalogs.listing(counts), "problems": problems}

    def _summary(self, page: dict, label: str) -> dict:
        return {"catalog": label, "id": page["id"], "name": page["name"], "maker": page["maker"], "kinds": kinds_of(page), "driver": page.get("driver"),
                "match": page.get("match"), "stage": stage_of(page), "revision": page["revision"], "facts": len(page["facts"]),
                "status": page["status"], "badge": PAGE_BADGE[page["status"]],
                "pictures": self._picture_urls(page), "picture_ground": self._picture_ground(page)}

    def _unit_counts(self) -> dict | None:
        """{sensor id: units} of the units file, or None when it cannot be read: the list of models does not depend on the units file being sound."""
        try:
            raw = self._read_units()
        except ApiError:
            return None
        counts: dict = {}
        for u in raw.values():
            sid = u.get("sensor") if isinstance(u, dict) else None
            if isinstance(sid, str):
                counts[sid] = counts.get(sid, 0) + 1
        return counts

    def sensors_list(self, query: dict | None = None) -> dict:
        """The models, filtered by `q` (every word in the name, id, maker, driver, catalog or a kind's id or short word) and the facets `kind`, `status`, `catalog` and `maker`; ordered by
        `sort` and `dir`; paged by `limit` (20, 50 or 100) and `offset` when either is given, else all of them. `facets` count every model; `facets_matching` count each facet
        with the OTHER filters applied, as `/units` does."""
        q = query or {}
        sort, direction = q.get("sort"), q.get("dir") or "asc"
        if sort is not None and sort not in SENSOR_SORTS:
            raise ApiError(400, "bad_request", f"sort is one of {', '.join(SENSOR_SORTS)}, not {sort!r}")
        if direction not in ("asc", "desc"):
            raise ApiError(400, "bad_request", f"dir is asc or desc, not {direction!r}")
        paged = "limit" in q or "offset" in q
        limit = _choice(q, "limit", 20, (20, 50, 100)) if paged else None
        offset = _whole(q, "offset")
        pages, problems, labels = self._read()
        counts = self._unit_counts()
        rows = [{**self._summary(p, labels[p["id"]]), "units": None if counts is None else counts.get(p["id"], 0)} for p in pages.values()]
        facets = {"kind": {}, "status": {}, "catalog": {}, "maker": {}}
        for r in rows:
            for f, values in (("kind", r["kinds"]), ("status", [r["status"]]), ("catalog", [r["catalog"]]), ("maker", [r["maker"]])):
                for v in values:
                    facets[f][v] = facets[f].get(v, 0) + 1
        words = (q.get("q") or "").lower().split()
        tests = {
            "q": lambda r: all(w in " ".join([r["id"], r["name"], r["maker"], r["driver"] or "", r["catalog"], *r["kinds"],
                                              *(sensorpage.KIND_TABLE[k]["short"] for k in r["kinds"])]).lower() for w in words),
            "kind": lambda r: not q.get("kind") or q["kind"] in r["kinds"],
            "status": lambda r: not q.get("status") or q["status"] == r["status"],
            "catalog": lambda r: not q.get("catalog") or q["catalog"] == r["catalog"],
            "maker": lambda r: not q.get("maker") or q["maker"] == r["maker"],
        }
        keep = lambda r, skip=None: all(t(r) for n, t in tests.items() if n != skip)  # noqa: E731
        matching = {k: {v: 0 for v in vs} for k, vs in facets.items()}
        for r in rows:
            for f, values in (("kind", r["kinds"]), ("status", [r["status"]]), ("catalog", [r["catalog"]]), ("maker", [r["maker"]])):
                if keep(r, f):
                    for v in values:
                        matching[f][v] += 1
        found = [r for r in rows if keep(r)]
        if sort is not None:
            found = _ordered(found, SENSOR_SORTS[sort], direction == "desc", tie="id")
        shown = found if limit is None else found[offset:offset + limit]
        return {"sensors": shown, "problems": problems, "total": len(rows), "matched": len(found), "limit": limit, "offset": offset,
                "page": 1 if limit is None else offset // limit + 1, "pages": 1 if limit is None else max(1, -(-len(found) // limit)),
                "facets": {k: dict(sorted(v.items())) for k, v in facets.items()}, "facets_matching": {k: dict(sorted(v.items())) for k, v in matching.items()},
                "kind_words": {k: {"short": v["short"], "icon": v["icon"]} for k, v in sensorpage.KIND_TABLE.items()}}

    def sensor(self, sid: str) -> dict:
        pages, problems, labels = self._read()
        if sid not in pages:
            why = next((p["reason"] for p in problems if p["folder"] == sid), None)
            raise ApiError(404, "not_found", f"no sensor page {sid!r}" + (f": its page is refused: {why}" if why else f" (the pages are {sorted(pages)})"))
        rows = [u["label"] for u in self._unit_rows(pages) if u["sensor"] == sid]
        lessons, checks = self._lessons_of(pages[sid])
        page = pages[sid]
        settings = [s for block in page["settings"].values() for s in block.values()]
        # what a tab's label says: a fact with a `term` is one the device can be checked on (Promote compares it), a setting with a value is set
        counts = {"facts": len(page["facts"]), "facts_checkable": sum(1 for f in page["facts"].values() if "term" in f), "documents": len(page["documents"]),
                  "settings": len(settings), "settings_set": sum(1 for s in settings if s["value"] is not None)}
        words = {k: {"short": sensorpage.KIND_TABLE[k]["short"], "icon": sensorpage.KIND_TABLE[k]["icon"]} for k in kinds_of(page)}
        return {"catalog": labels[sid], "counts": counts, "kind_words": words, "sensor": pages[sid], "stage": stage_of(pages[sid]), "kinds": kinds_of(pages[sid]), "status": pages[sid]["status"], "badge": PAGE_BADGE[pages[sid]["status"]], "picture_ground": self._picture_ground(page), "pictures": self._picture_urls(pages[sid]), "units": rows,
                "lessons": lessons, "checks": checks, "carried": self._carried_rows(page)}

    def _carried_rows(self, page: dict) -> dict | None:
        """The angle of a one-distance sensor as the maker gives it and as each robot that carries it assumes it: two different quantities, side by side. None for any other sensor."""
        if "range" not in kinds_of(page):
            return None
        maker = [{"key": k, "angle_deg": f["value"], "quote": f["quote"], "source": f["source"]} for k, f in page["facts"].items()
                 if f["unit"] == "deg" and isinstance(f["value"], (int, float)) and WIDTH_FACT.search(k)]
        return {"maker": maker, "robots": (self._carried() if self._carried is not None else {}).get(page["id"], [])}

    # ---- lessons (RFC-0049 section 3.4) ----
    def _lessons(self):
        """(lessons, problems, constants) of the lessons folder; 503 when the Workshop was started with none (a library use: the command always has one)."""
        if self.lessons is None or not self.lessons.is_dir():
            raise ApiError(503, "no_lessons_folder", "the Workshop has no lessons folder (--lessons)")
        return lessonview.read(self.lessons)

    def _lessons_of(self, page: dict) -> tuple:
        """([{id, title, levels}], checks) of the lessons that cover this page: its "How it works", and the physics checks of its facts. A lesson that cannot be read
        is in `/lessons`' problems and leaves the page whole."""
        try:
            lessons, _, constants = self._lessons()
        except (ApiError, OSError):
            return [], []
        covering = [x for x in lessons.values() if page["id"] in x["sensors"]]
        return ([{"id": x["id"], "title": x["title"], "levels": [{"id": lv["id"], "title": lv["title"]} for lv in x["levels"]]} for x in covering],
                [c for x in covering for c in lessonview.checks(x, page, constants)])

    def lessons_list(self) -> dict:
        """GET /api/v1/lessons: every lesson, in the RFC's order, with its levels and the sensors it covers (each with its page, to link back)."""
        lessons, problems, _ = self._lessons()
        pages, _ = self._pages()
        return {"lessons": lessonview.listing(lessons, pages), "problems": problems}

    def lesson(self, lid: str, sensor: str | None = None) -> dict:
        """GET /api/v1/lessons/{id}?sensor=ID: the lesson with every slot filled from that sensor's page (default: the first it covers), nominal values only."""
        lessons, _, constants = self._lessons()
        if lid not in lessons:
            raise ApiError(404, "not_found", f"no lesson {lid!r} (the lessons are {list(lessons)})")
        x = lessons[lid]
        if sensor is not None and sensor not in x["sensors"]:
            raise ApiError(400, "bad_request", f"the lesson {lid!r} does not cover the sensor {sensor!r} (it covers {x['sensors']})")
        sid = sensor or x["sensors"][0]
        pages, _ = self._pages()
        if sid not in pages:
            raise ApiError(422, "lesson_unresolved", f"the sensor {sid!r} of lesson {lid!r} has no page")
        try:
            return lessonview.render(self.lessons / lid, x, pages[sid], constants, pages)
        except (lesson_mod.LessonError, OSError) as e:
            raise ApiError(422, "lesson_unresolved", str(e)) from None

    def lesson_compare(self, lid: str, query: dict) -> dict:
        """GET /api/v1/lessons/{id}/compare?sensors=a,b&z=1,2,4&dd=PX&d=PX: the lesson's formulas for several sensors side by side (RFC-0049 section 3.4).
        `z` is in metres; every sensor named must be one the lesson covers (default: all of them)."""
        lessons, _, constants = self._lessons()
        if lid not in lessons:
            raise ApiError(404, "not_found", f"no lesson {lid!r} (the lessons are {list(lessons)})")
        x = lessons[lid]
        if "compare" not in x:
            raise ApiError(404, "no_comparison", f"the lesson {lid!r} has no comparison")
        sensors = [i.strip() for i in query["sensors"].split(",")] if "sensors" in query else list(x["sensors"])
        if not sensors or len(set(sensors)) != len(sensors) or not all(i in x["sensors"] for i in sensors):
            raise ApiError(400, "bad_request", f"sensors must name each sensor once, of the ones the lesson covers ({x['sensors']}), not {query.get('sensors')!r}")
        cmp, inputs = x["compare"], x["inputs"]

        def numbers(name, raw, default, limit=1):
            try:
                got = [float(v) for v in raw.split(",")] if raw is not None else default
            except ValueError:
                got = []
            if not (limit >= len(got) >= 1 and all(math.isfinite(v) and v > 0 for v in got)):
                raise ApiError(400, "bad_request", f"{name} must be {'a number' if limit == 1 else 'up to ' + str(limit) + ' numbers, comma-separated'}, above 0, not {raw!r}")
            return got

        z = numbers("z", query.get("z"), [1.0, 2.0, 4.0], 12)
        dd = numbers("dd", query.get("dd"), [inputs[cmp["disparity_error"]]["value"]])[0]
        d = numbers("d", query.get("d"), [inputs[cmp["reading"]]["value"]])[0]
        pages, _ = self._pages()
        try:
            return lessonview.compare(x, pages, constants, sensors, z, dd, d)
        except (lesson_mod.LessonError, OSError) as e:
            raise ApiError(422, "lesson_unresolved", str(e)) from None

    # ---- promote: a draft page compared with a unit's report, then made verified (RFC-0046 A4, A5 step 3) ----
    def _promotion(self, sid: str, body, keys: set):
        """(page, catalog, report, rows) for a draft page and the report file named in the body; ApiError when the page or the report is not fit."""
        if not (isinstance(body, dict) and set(body) <= keys and isinstance(body.get("report"), str)):
            raise ApiError(400, "bad_request", "the body is {report, by?, accept_differences?}: report is the path of the file `outpost-sensor check --report` wrote, on the Workshop's machine")
        pages, problems, labels = self._read()
        if sid not in pages:
            raise ApiError(404, "not_found", f"no sensor page {sid!r}" + (f": its page is refused: {why}" if (why := next((p["reason"] for p in problems if p["folder"] == sid), None)) else ""))
        try:
            report = promote_mod.read_report(body["report"])
            rows = promote_mod.refuse_unless_promotable(pages[sid], labels[sid], report)
        except promote_mod.PromoteError as e:
            raise ApiError({"read_only_catalog": 403, "not_a_draft": 409}.get(e.code, 422), e.code, str(e)) from None
        catalog = next(c for c in self.catalogs.catalogs if c.label == labels[sid])
        return pages[sid], catalog, report, rows

    def promote_compare(self, sid: str, body) -> dict:
        """The comparison table of a draft page's facts with a report, and what promoting would write; writes nothing."""
        page, catalog, report, rows = self._promotion(sid, body, {"report"})
        diffs = promote_mod.differences(rows)
        doc = report["doc"]
        return {"sensor": sid, "catalog": catalog.label, "report": {"path": report["path"], "date": doc["date"], "device": doc["device"], "driver": doc["driver"], "pass": doc["pass"]},
                "rows": rows, "counts": {k: sum(r["status"] == k for r in rows) for k in (promote_mod.AGREE, promote_mod.DIFFER, promote_mod.NOT_REPORTED, promote_mod.NOT_CHECKABLE)},
                "differences": diffs, "would_write": {"folder": str(catalog.sensors / sid), "check": promote_mod.check_file_name(report), "page": "sensor.json"}}

    def promote(self, sid: str, body) -> dict:
        """Make a draft page verified: the report is copied into the page's own folder as `check-<date>.json` and `sensor.json` gets `status: verified` and `verified`
        {at, by, check} (and `differences` when the person accepted facts the device reported differently), nothing else changed. The Workshop runs no git: it says where
        to commit. A page that is not a draft, in a catalog that is not the person's, or with a report that did not pass, is refused and nothing is written."""
        page, catalog, report, rows = self._promotion(sid, body, {"report", "by", "accept_differences"})
        by = body.get("by")
        if not (isinstance(by, str) and by.strip()):
            raise ApiError(400, "bad_request", "by is the name of the person promoting the page: it is written into the page")
        diffs = promote_mod.differences(rows)
        if diffs and body.get("accept_differences") is not True:
            raise ApiError(409, "differences", f"{len(diffs)} fact(s) differ from what the device reported ({', '.join(d['fact'] for d in diffs)}): correct them with evidence, or promote with accept_differences "
                           "to record them in the page's verified block; the Workshop never edits a fact")
        folder = catalog.sensors / sid
        page_file, check_name = folder / "sensor.json", promote_mod.check_file_name(report)
        verified = {"at": report["doc"]["date"], "by": by.strip(), "check": check_name, **({"differences": diffs} if diffs else {})}
        with self._write_lock:
            try:
                new_text = promote_mod.promoted_text(page_file.read_text(), verified)
                sensorpage.validate_sensor(json.loads(new_text), str(page_file))
            except (promote_mod.PromoteError, ValueError, OSError) as e:
                raise ApiError(422, getattr(e, "code", "invalid_page"), str(e)) from None
            kept = folder / check_name
            if kept.exists() and kept.read_bytes() != report["bytes"]:
                raise ApiError(409, "check_exists", f"{kept} is already there and is another report: move it away or give the report another date")
            if not kept.exists():
                desk.atomic_write(kept, report["bytes"])  # before the page that names it: a verified page never points at a file that is not there
            desk.atomic_write(page_file, new_text.encode())
        return {"promoted": True, "sensor": sid, "catalog": catalog.label, "verified": verified, "written": [str(kept), str(page_file)],
                "next": f"commit this change in {catalog.folder}", "page": self.sensor(sid)}

    # ---- the units ----
    def _read_units(self) -> dict:
        try:
            raw = json.loads(self.units_file.read_text())
        except (OSError, json.JSONDecodeError) as e:
            raise ApiError(500, "units_unreadable", f"{self.units_file}: {e}") from None
        if not isinstance(raw, dict):
            raise ApiError(500, "units_unreadable", f"{self.units_file}: the file must be an object of label: unit")
        return raw

    def _unit_rows(self, pages: dict) -> list:
        """Every unit of the file, validated alone against the schema and against the catalog; one that fails is listed with its reasons."""
        rows = []
        for label, u in self._read_units().items():
            problems = []
            sid = u.get("sensor") if isinstance(u, dict) else None
            if isinstance(sid, str) and sid not in pages:
                problems.append(f"unit {label!r} names sensor {sid!r}, which has no page (the pages are {sorted(pages)})")
            try:
                units.validate_units({label: u})
            except ValueError as e:
                problems.append(str(e))
            page = pages.get(sid)
            d = u if isinstance(u, dict) else {}
            kind, text = where_of(d.get("where"))
            status = d.get("status")
            rows.append({
                "label": label, "sensor": sid, "sensor_name": page and page["name"], "maker": page and page["maker"],
                "sensor_status": page and page["status"], "sensor_badge": page and PAGE_BADGE[page["status"]],
                "kinds": kinds_of(page) if page else [], "where_kind": kind, "where": text, "since": d.get("since"), "status": status,
                "badge": "alert" if problems else STATUS_BADGE.get(status, "unknown"), "serial": d.get("serial"), "firmware": d.get("firmware"),
                "problems": problems, "_record": u})
        return rows

    # ---- the Live column: a background check of the readers ----
    def live_check(self) -> None:
        """Ask every reader once (the probe /drivers and /discover use, and each reader's calibration) and keep the answer with the time it was got."""
        probes = self._probes()
        calibrations = {p["name"]: self._calibration(p["name"]) for p in probes if p["reachable"] and p["devices"]}
        with self._live_lock:
            self._live = {"probes": probes, "calibrations": calibrations, "at": time.monotonic(), "wall": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}

    def start_live(self) -> None:
        """Begin checking the readers every `live_every` seconds, the first check at once. With no reader there is nothing to ask and no thread."""
        if not self.readers or self.live_every is None or (self._live_thread is not None and self._live_thread.is_alive()):
            return
        self._live_stop.clear()
        self._live_thread = threading.Thread(target=self._live_loop, name="workshop-live", daemon=True)
        self._live_thread.start()

    def _live_loop(self) -> None:
        while not self._live_stop.is_set():
            try:
                self.live_check()
            except Exception:  # a reader that answers nonsense must not end the check: the next round asks again
                log.exception("the live check of the readers failed")
            self._live_stop.wait(self.live_every)

    def stop_live(self) -> None:
        self._live_stop.set()
        thread = self._live_thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():  # a SIGTERM can land between Thread() and start(): then there is nothing to join
            thread.join(timeout=10)  # a round in flight ends within the seam's connection timeouts

    @staticmethod
    def _port_match(record, page, probes):
        """`(probe, device, port's telemetry)` of the reader that has a unit with no serial, or None. A LEGO sensor has none, so its unit is the one the operator names by `where {robot, port}`
        and confirms by the label on it (RFC-0042, "Unit confirmation"): the reader named for the robot, whose gate device has a stream of the page's kind on that port (ADR-0042's
        amendment of 2026-12-23). A unit with a serial is never matched this way."""
        view = legoview.view_of(page) if isinstance(page, dict) else None
        where = record.get("where") if isinstance(record, dict) else None
        if view is None or (isinstance(record, dict) and record.get("serial")) or not (isinstance(where, dict) and isinstance(where.get("robot"), str) and isinstance(where.get("port"), str)):
            return None
        for p in probes:
            if not p["reachable"] or p["name"] != where["robot"]:
                continue
            info = ((p.get("telemetry") or {}).get("ports") or {}).get(where["port"])
            for d in p["devices"]:
                if (d.get("identity") or {}).get("maker") == "LEGO" and (d.get("link") or {}).get("kind") == "gate" and isinstance(info, dict) and info.get("kind") == legoview.WORD[view]:
                    return p, d, info
        return None

    def _live_of(self, row: dict, snap: dict | None, pages: dict | None = None) -> str | None:
        """`live` (its reader has its serial now), `stale` (it has it, and the record differs from the device: stale_check), `offline` (no answering reader has
        it and one did not answer), `no_reader` (none has it, or the unit names no serial), `None` (the readers have not been checked yet)."""
        if not self.readers:
            return "no_reader"
        if snap is None:
            return None
        serial = row["serial"]
        record = row["_record"] if isinstance(row["_record"], dict) else {}
        if not serial and self._port_match(record, (pages or {}).get(row["sensor"]), snap["probes"]):
            return "live"
        for p in snap["probes"]:
            for d in p["devices"] if p["reachable"] else []:
                ident = d.get("identity") or {}
                if serial and ident.get("serial") == serial:
                    sha, none = snap["calibrations"].get(p["name"], (None, False))
                    return "stale" if stale_check(record, ident, sha, none)["stale"] else "live"
        return "offline" if serial and not all(p["reachable"] for p in snap["probes"]) else "no_reader"

    def _live_state(self, rows: list) -> tuple[dict, str | None, float | None]:
        """({label: live}, checked_at, seconds since) of the units against the readers' last check; none is made here."""
        with self._live_lock:
            snap = self._live
        pages, _ = self._pages()
        return ({r["label"]: self._live_of(r, snap, pages) for r in rows}, snap and snap["wall"], snap and round(time.monotonic() - snap["at"], 1))

    def units_list(self, query: dict | None = None) -> dict:
        """The units, filtered by `q` (a word of the label, sensor, maker, serial or place), the facets `kind`, `maker`, `where` (its kind), `status` and `live` (the readers' last check, never asked here), and `sensor`
        (a sensor page's id); ordered by `sort` and `dir`; and paged by `limit` (20, 50 or 100) and `offset` when either is given, else all of them. `facets` count every
        unit; `facets_matching` count each facet with the OTHER filters applied, so a choice shows what choosing it gives, and a value that would give none is there with 0."""
        q = query or {}
        sort, direction = q.get("sort"), q.get("dir") or "asc"
        if sort is not None and sort not in UNIT_SORTS:
            raise ApiError(400, "bad_request", f"sort is one of {', '.join(UNIT_SORTS)}, not {sort!r}")
        if direction not in ("asc", "desc"):
            raise ApiError(400, "bad_request", f"dir is asc or desc, not {direction!r}")
        paged = "limit" in q or "offset" in q
        limit = _choice(q, "limit", 20, (20, 50, 100)) if paged else None
        offset = _whole(q, "offset")
        pages, _ = self._pages()
        rows = self._unit_rows(pages)
        live, checked_at, age = self._live_state(rows)
        for r in rows:
            r["live"], r["checked_at"] = live[r["label"]], checked_at
            r["pictures"] = self._picture_urls(pages.get(r["sensor"]))
            r["picture_ground"] = self._picture_ground(pages.get(r["sensor"]))
        facets = {"kind": {}, "maker": {}, "where": {}, "status": {}, "live": {}}
        for r in rows:
            for k in r["kinds"]:
                facets["kind"][k] = facets["kind"].get(k, 0) + 1
            for f, v in (("maker", r["maker"]), ("where", r["where_kind"]), ("status", r["status"]), ("live", r["live"])):
                if v is not None:
                    facets[f][v] = facets[f].get(v, 0) + 1
        words = (q.get("q") or "").lower().split()
        tests = {
            "q": lambda r: all(w in " ".join(str(r[k] or "") for k in ("label", "sensor", "sensor_name", "maker", "serial", "where")).lower() for w in words),
            "sensor": lambda r: not q.get("sensor") or q["sensor"] == r["sensor"],
            "kind": lambda r: not q.get("kind") or q["kind"] in r["kinds"],
            "maker": lambda r: not q.get("maker") or q["maker"] == r["maker"],
            "where": lambda r: not q.get("where") or q["where"] == r["where_kind"],
            "status": lambda r: not q.get("status") or (bool(r["problems"]) if q["status"] == "problem" else q["status"] == r["status"]),
            "live": lambda r: not q.get("live") or q["live"] == r["live"],
        }
        keep = lambda r, skip=None: all(t(r) for n, t in tests.items() if n != skip)  # noqa: E731
        matching = {k: {v: 0 for v in vs} for k, vs in facets.items()}
        matching["status"]["problem"] = 0
        for r in rows:
            for f, values in (("kind", r["kinds"]), ("maker", [r["maker"]]), ("where", [r["where_kind"]]), ("status", [r["status"], *(["problem"] if r["problems"] else [])]), ("live", [r["live"]])):
                if keep(r, f):
                    for v in values:
                        if v is not None:
                            matching[f][v] += 1
        found = [r for r in rows if keep(r)]
        if sort is not None:
            found = _ordered(found, UNIT_SORTS[sort], direction == "desc")
        shown = found if limit is None else found[offset:offset + limit]
        return {"units": [{k: v for k, v in r.items() if k != "_record"} for r in shown], "total": len(rows), "matched": len(found), "limit": limit, "offset": offset,
                "page": 1 if limit is None else offset // limit + 1, "pages": 1 if limit is None else max(1, -(-len(found) // limit)),
                "facets": {k: dict(sorted(v.items())) for k, v in facets.items()}, "facets_matching": {k: dict(sorted(v.items())) for k, v in matching.items()},
                "kind_words": {k: {"short": v["short"], "icon": v["icon"]} for k, v in sensorpage.KIND_TABLE.items()}, "checked_at": checked_at, "checked_age_s": age}

    def picture(self, sid: str, name: str) -> Path:
        """The file of a picture the page names: the name must be one the page lists and one plain file name, and the file must stay in the page's folder
        (a link that points out of it is not followed), so a path in the request reaches nothing."""
        pages, _, labels = self._read()
        page = pages.get(sid)
        folder = page and self.catalogs.folder_of(labels[sid], sid)
        if not (page and sensorpage.PICTURE_FILE.fullmatch(name) and any(p["file"] == name for p in page["pictures"])):
            raise ApiError(404, "not_found", f"sensor page {sid!r} has no picture {name!r}")
        target = (folder / name).resolve()
        if target.parent != folder.resolve() or not target.is_file():
            raise ApiError(404, "not_found", f"sensor page {sid!r} has no picture {name!r}")
        return target

    def recognition(self, sid: str) -> dict:
        """GET /api/v1/sensors/{id}/recognition: what a model recognised in this camera's pictures, and how big a thing looks to it from a distance."""
        pages, _ = self._pages()
        if sid not in pages:
            raise ApiError(404, "not_found", f"no sensor page {sid!r}")
        return recognition.of(self.sensors, pages[sid], lambda name: f"api/v1/recognition/{urllib.parse.quote(name)}")

    def recognition_picture(self, name: str) -> Path:
        f = recognition.picture(self.sensors, name)
        if f is None:
            raise ApiError(404, "not_found", f"no recognition picture {name!r}")
        return f

    def _picture_urls(self, page: dict | None) -> list:
        return [f"api/v1/sensors/{urllib.parse.quote(page['id'])}/pictures/{urllib.parse.quote(p['file'])}" for p in page["pictures"]] if page else []

    @staticmethod
    def _picture_ground(page: dict | None) -> str | None:
        """How the first picture sits on a tile (sensorpage.PICTURE_GROUNDS), `cut` when its page does not say; None for a page with no picture."""
        return page["pictures"][0].get("ground", "cut") if page and page["pictures"] else None

    def unit(self, label: str) -> dict:
        pages, _ = self._pages()
        for r in self._unit_rows(pages):
            if r["label"] == label:
                record = r.pop("_record")
                rec = record if isinstance(record, dict) else {}
                history = [{"at": h.get("at"), "where": where_of(h.get("where"))[1], "by": h.get("by")} for h in _list(rec.get("history")) if isinstance(h, dict)]
                calibration = [{"name": n, "value": c.get("value"), "evidence": len(_list(c.get("evidence")))}
                               for n, c in _dict(rec.get("calibration")).items() if isinstance(c, dict)]
                out = {"unit": r, "record": record, "history": history, "calibration": calibration}
                tools = self.models.tools(r["kinds"]) if self.models is not None else None
                if tools is not None:
                    out["model_tools"] = tools   # present only when the machine is configured and the unit has a colour stream (RFC-0055 section 1)
                return out
        raise ApiError(404, "not_found", f"no unit {label!r} in {self.units_file}")

    # ---- the model tools (RFC-0055, W1a): none of these routes exists on a machine that is not configured ----
    def _desk(self, rest: str, label: str) -> "modelask.ModelDesk":
        if self.models is None:
            raise ApiError(404, "not_found", f"no such API route /api/v1/units/{label}/model/{rest}")
        tools = self.models.tools(self.unit(label)["unit"]["kinds"])
        if tools is None:
            raise ApiError(404, "not_found", f"{label} has no colour stream, so it has no model tools")
        return self.models

    def _desked(self, fn):
        try:
            return fn()
        except modelask.DeskError as e:
            raise ApiError(e.status, e.code, e.message) from None

    def model_hold(self, label: str, body) -> dict:
        """POST /api/v1/units/{label}/model/frames: hold the frame the page uploaded (`modelask.ModelDesk.hold`). The server decides the origin: the reader that has the unit says what device it is,
        and a fake one is `422 not_a_real_frame` (or origin `sim` where the installation allows test frames)."""
        desk = self._desk("frames", label)
        live = self.live(label)
        if not live.get("reader"):
            raise ApiError(409, "no_live_view", live.get("why") or "no reader has this unit")
        fake = modelask.is_fake_device(((live["reader"].get("device") or {}).get("identity")))
        return self._desked(lambda: desk.hold(label, body, "detections" in self.unit(label)["unit"]["kinds"], fake))

    def model_ask(self, label: str, body) -> dict:
        """POST /api/v1/units/{label}/model/ask: one call to the gateway on a held frame (`modelask.ModelDesk.ask`)."""
        desk = self._desk("ask", label)
        return self._desked(lambda: desk.ask(label, body))

    def model_find3d(self, label: str, body) -> dict:
        """POST /api/v1/units/{label}/model/find3d: the model's point for one label, the depth under it and its position (`modelask.ModelDesk.find3d`). The reader is asked for what it says about its
        depth and its colour intrinsics only after the held frame has passed its own checks. A unit with no depth stream has no such route."""
        desk = self._desk("find3d", label)
        if "depth_image" not in self.unit(label)["unit"]["kinds"]:
            raise ApiError(404, "not_found", f"{label} has no depth stream, so it cannot find a point in 3D")
        return self._desked(lambda: desk.find3d(label, body, lambda: self._camera_facts(label)))

    def _camera_facts(self, label: str) -> dict:
        """What the unit's reader says about its depth and its colour lens, for Find in 3D: `device.capabilities`' `align.depth_to_color` (`device` or `host` says depth is aligned to the colour image;
        absent says nothing), `calibration.read`'s colour intrinsics, and `streams.list`'s offered sizes and rates (the rate sets how far apart in time a depth and a colour frame may be: one frame
        interval of the slower stream, else modelask.PAIR_GAP_NO_RATE_S, and the answer says which). Raises DeskError 409 `no_live_view` or 502 `reader_unreachable`."""
        live = self.live(label)
        if not live.get("reader"):
            raise modelask.DeskError(409, "no_live_view", live.get("why") or "no reader has this unit")
        name = live["reader"]["name"]
        try:
            got = seam.ask(self.readers[name], ("device.capabilities", "calibration.read", "streams.list"))
        except (seam.SeamError, KeyError) as e:
            raise modelask.DeskError(502, "reader_unreachable", f"the reader {name} could not be asked for its depth alignment and calibration: {e}") from None
        caps = got["device.capabilities"] if isinstance(got["device.capabilities"], dict) else {}
        aligned = caps.get("align.depth_to_color") in ("device", "host")
        offered = {m.get("name"): m for m in ((got["streams.list"] or {}).get("offered") or []) if isinstance(m, dict)}
        rates = [(n, offered[n].get("fps")) for n in ("depth", "color") if n in offered and isinstance(offered[n].get("fps"), (int, float)) and offered[n]["fps"] > 0]
        if len(rates) == 2:
            gap, how = max(1.0 / f for _, f in rates), "the reader's rate: " + ", ".join(f"{n} {f:g} fps" for n, f in rates)
        else:
            gap, how = modelask.PAIR_GAP_NO_RATE_S, "the reader gave no rate for both streams, so 100 ms is assumed"
        size = lambda n: (offered[n].get("width"), offered[n].get("height")) if n in offered else None  # noqa: E731
        return {"aligned": aligned, "intrinsics": modelask.color_intrinsics(got["calibration.read"]), "pair_interval_s": gap, "pair_interval_from": how,
                "depth_size": size("depth"), "color_size": size("color"),
                "why": None if aligned else f"the reader {name} does not say this camera's depth is aligned to its colour image (it declares no `align.depth_to_color`), so a colour pixel's depth cannot be read at the same index"}

    def unit_answer(self, label: str) -> dict:
        """`unit`, plus, for a unit that offers Find in 3D, `model_tools.find3d`: `{available, why}` from the reader's own statements now (the offered depth and colour sizes, whether depth is aligned,
        whether the colour intrinsics are known), so the page can say why before anything is asked. The route refuses on the same rule as a second check."""
        out = self.unit(label)
        t = out.get("model_tools")
        if t is None or "find3d" not in t["tools"]:
            return out
        try:
            f = self._camera_facts(label)
            why = None
            if not (f["depth_size"] and f["color_size"]):
                why = ("no_streams", "the reader offers no depth stream and colour stream together")
            else:
                why = modelask.find3d_refusal(f["depth_size"], f["color_size"], f)
            find = {"available": why is None, "code": None if why is None else why[0], "why": None if why is None else why[1]}
        except modelask.DeskError as e:
            find = {"available": False, "code": e.code, "why": e.message}
        return {**out, "model_tools": {**t, "find3d": find}}

    # ---- Label (RFC-0056, W1c): the same gates as every model route, and a data folder to keep the datasets in ----
    def _label_desk(self, rest: str, label: str) -> "modelask.ModelDesk":
        desk = self._desk(rest, label)
        if desk.datasets is None:
            raise ApiError(404, "not_found", f"no such API route /api/v1/units/{label}/model/{rest}: this Workshop has no writable data folder to keep datasets in")
        return desk

    def model_label(self, label: str, body) -> dict:
        """POST /api/v1/units/{label}/model/labels: a person's decisions on a held frame, saved into a dataset's draft (`modelask.ModelDesk.label`)."""
        desk = self._label_desk("labels", label)
        return self._desked(lambda: desk.label(label, body))

    def model_datasets(self, label: str) -> dict:
        desk = self._label_desk("datasets", label)
        return desk.datasets.listing()

    def model_dataset(self, label: str, name: str) -> dict:
        desk = self._label_desk(f"datasets/{name}", label)
        return self._desked(lambda: desk.dataset_call(desk.datasets.get, name))

    def model_freeze(self, label: str, name: str) -> dict:
        desk = self._label_desk(f"datasets/{name}/freeze", label)
        return self._desked(lambda: desk.dataset_call(desk.datasets.freeze, name))

    def model_export(self, label: str, name: str, query: dict) -> tuple:
        """GET .../datasets/{name}/export?rev=N&format=coco|yolo: (the zip's bytes, its file name)."""
        desk = self._label_desk(f"datasets/{name}/export", label)
        return self._desked(lambda: desk.dataset_call(desk.datasets.export, name, query.get("rev"), query.get("format")))

    def model_calls(self, label: str, query: dict) -> dict:
        desk = self._desk("calls", label)
        return desk.calls_on(label, query.get("frame"))

    def model_call(self, label: str, call_id: str) -> dict:
        desk = self._desk("calls", label)
        return self._desked(lambda: desk.call(label, call_id))

    def depth_error(self, label: str, query: dict) -> dict:
        """GET /api/v1/units/{label}/depth-error?width=PX&dd=PX: the depth view's numbers of a stereo unit (`depthview.build`): the error model of the stereo lesson, nominal and, when the
        unit's saved calibration can give them, calibrated; the maker's useful range; the bench rows. `width` is the depth stream's width in pixels (required), `dd` the disparity error
        in pixels (the lesson's assumed value by default). A unit of another sensor is `{available: false, why}`, a 200, so a page can ask every unit without a failed request."""
        pages, _ = self._pages()
        row = next((r for r in self._unit_rows(pages) if r["label"] == label), None)
        if row is None:
            raise ApiError(404, "not_found", f"no unit {label!r} in {self.units_file}")
        try:
            width = float(query.get("width", ""))
        except ValueError:
            width = float("nan")
        if not (width == width and 1 <= width <= 16384 and width == int(width)):
            raise ApiError(400, "bad_request", f"width is the depth stream's width in pixels (a whole number from 1 to 16384), not {query.get('width')!r}")
        dd = None
        if "dd" in query:
            try:
                dd = float(query["dd"])
            except ValueError:
                dd = float("nan")
            if not (dd == dd and 0 < dd <= 64):
                raise ApiError(400, "bad_request", f"dd is the disparity error in pixels (above 0, at most 64), not {query['dd']!r}")
        page = pages.get(row["sensor"])
        try:
            lessons, _, constants = self._lessons()
        except ApiError:
            return {"available": False, "unit": label, "sensor": row["sensor"], "why": "the Workshop has no lessons folder (--lessons): the error model is the stereo lesson's"}
        lesson = lessons.get(depthview.LESSON)
        if page is None or lesson is None or row["sensor"] not in lesson["sensors"]:
            return {"available": False, "unit": label, "sensor": row["sensor"], "why": "the stereo lesson does not cover this unit's sensor: only a stereo camera's unit has an error model"}
        if dd is None:
            dd = lesson["inputs"][depthview.DD_DEFAULT_NAME]["value"]
        try:
            return depthview.build(lesson, page, constants, row["_record"], self.units_file.parent, label, int(width), dd)
        except lesson_mod.LessonError as e:
            raise ApiError(422, "lesson_unresolved", str(e)) from None

    def scan_view(self, label: str, query: dict) -> dict:
        """GET /api/v1/units/{label}/scan-view?rate_hz=HZ&points=N: the scan view's numbers of a lidar unit (`scanview.build`): the point spacing the rings carry, the blind range, the along-beam
        against the across-beam error with where they cross and the three zoom distances, and the spin rate against the maker's. `rate_hz` is the scan stream's rate from the reader's stats and
        `points` the points of a scan when the reader gives them; both are optional. A unit of another sensor is `{available: false, why}`, a 200, so a page can ask every unit."""
        pages, _ = self._pages()
        row = next((r for r in self._unit_rows(pages) if r["label"] == label), None)
        if row is None:
            raise ApiError(404, "not_found", f"no unit {label!r} in {self.units_file}")
        rate = None
        if "rate_hz" in query:
            try:
                rate = float(query["rate_hz"])
            except ValueError:
                rate = float("nan")
            if not (rate == rate and 0 < rate <= 100):
                raise ApiError(400, "bad_request", f"rate_hz is the scan's rate in hertz (above 0, at most 100), not {query['rate_hz']!r}")
        points = None
        if "points" in query:
            try:
                points = int(query["points"])
            except ValueError:
                points = 0
            if not 1 <= points <= 100000:
                raise ApiError(400, "bad_request", f"points is the points of one scan (a whole number from 1 to 100000), not {query['points']!r}")
        page = pages.get(row["sensor"])
        try:
            lessons, _, constants = self._lessons()
        except ApiError:
            return {"available": False, "unit": label, "sensor": row["sensor"], "why": "the Workshop has no lessons folder (--lessons): the scan view's numbers are the scanning-lidar lesson's"}
        lesson = lessons.get(scanview.LESSON)
        if page is None or lesson is None or row["sensor"] not in lesson["sensors"]:
            return {"available": False, "unit": label, "sensor": row["sensor"], "why": "the scanning-lidar lesson does not cover this unit's sensor: only a scanning lidar's unit has a scan view"}
        try:
            return scanview.build(lesson, page, constants, label, rate, points)
        except lesson_mod.LessonError as e:
            raise ApiError(422, "lesson_unresolved", str(e)) from None

    def tof_view(self, label: str, query: dict) -> dict:
        """GET /api/v1/units/{label}/tof-view?zones=D0,...,D63&row=N&aspect=W/H: the zone view's numbers of a time-of-flight unit (`tofview.build`): each zone's footprint, the range now against the
        maker's figures and the zone grid over the image of the camera recorded on the unit. `zones` is the 64 distances in mm of the latest frame, row by row (0 for none); `row` (0 to 7) the row
        to draw (the nearest zone's by default); `aspect` (above 0) the camera image's width over its height (16 / 9 by default). All optional. A unit of another sensor is `{available: false, why}`, a 200."""
        pages, row = self._unit_row(label)
        zones = row_index = None
        if "zones" in query:
            try:
                zones = tofview.parse_zones(query["zones"])
            except ValueError as e:
                raise ApiError(400, "bad_request", str(e)) from None
        if "row" in query:
            try:
                row_index = int(query["row"])
            except ValueError:
                row_index = -1
            if not 0 <= row_index <= 7:
                raise ApiError(400, "bad_request", f"row is a row of the 8 x 8 grid, from 0 to 7, not {query['row']!r}")
        aspect = 16 / 9
        if "aspect" in query:
            try:
                aspect = float(query["aspect"])
            except ValueError:
                aspect = 0.0
            if not (aspect == aspect and 0.05 <= aspect <= 20):
                raise ApiError(400, "bad_request", f"aspect is the image's width over its height (from 0.05 to 20), not {query['aspect']!r}")
        page = pages.get(row["sensor"])
        try:
            lessons, _, constants = self._lessons()
        except ApiError:
            return {"available": False, "unit": label, "sensor": row["sensor"], "why": "the Workshop has no lessons folder (--lessons): the zone view's numbers are the tof-zones lesson's"}
        lesson = lessons.get(tofview.LESSON)
        if page is None or lesson is None or row["sensor"] not in lesson["sensors"] or row["sensor"] != "tof":
            return {"available": False, "unit": label, "sensor": row["sensor"], "why": "the tof-zones lesson's zone view is for a time-of-flight unit: this unit's sensor is not one"}
        try:
            return tofview.build(lesson, page, constants, row["_record"], pages, self._unit_rows(pages), label, zones, row_index, aspect)
        except lesson_mod.LessonError as e:
            raise ApiError(422, "lesson_unresolved", str(e)) from None

    def imu_view(self, label: str, query: dict, body=None) -> dict:
        """GET or POST /api/v1/units/{label}/imu-view: the inertial view's numbers of a unit (`imuview.build`). Without samples: the lesson's assumed bias and its errors, the maker's fused figures, and what
        each panel needs. POST `{samples: [[t, wx, wy, wz, ax, ay, az (, qx, qy, qz, qw)], ...], bias_dps?}` (the window of the unit's imu stream the operator marked as still, in seconds, rad/s and m/s2,
        2 to 6000 samples) adds the integrated angles, the bias and noise, the gravity check, the saturation and the orientation beside the raw integration. `bias_dps` (above 0, at most 100), also
        `?bias_dps=` on a GET, is the assumed bias. Nothing is kept. A unit of another sensor is `{available: false, why}`, a 200."""
        pages, row = self._unit_row(label)
        samples = None
        bias = None
        raw = query.get("bias_dps")
        if body is not None:
            if not isinstance(body, dict) or "samples" not in body or set(body) - {"samples", "bias_dps"}:
                raise ApiError(400, "bad_request", "the body is {samples: [[t, wx, wy, wz, ax, ay, az], ...], bias_dps?}")
            try:
                samples = imuview.parse_samples(body["samples"])
            except ValueError as e:
                raise ApiError(400, "bad_request", str(e)) from None
            raw = body.get("bias_dps", raw)
        if raw is not None:
            try:
                bias = float(raw) if not isinstance(raw, bool) else float("nan")
            except (TypeError, ValueError):
                bias = float("nan")
            if not (bias == bias and 0 < bias <= 100):
                raise ApiError(400, "bad_request", f"bias_dps is the assumed gyro bias in degrees a second (above 0, at most 100), not {raw!r}")
        page = pages.get(row["sensor"])
        try:
            lessons, _, constants = self._lessons()
        except ApiError:
            return {"available": False, "unit": label, "sensor": row["sensor"], "why": "the Workshop has no lessons folder (--lessons): the inertial view's numbers are the inertial lesson's"}
        lesson = lessons.get(imuview.LESSON)
        if page is None or lesson is None or row["sensor"] not in lesson["sensors"]:
            return {"available": False, "unit": label, "sensor": row["sensor"], "why": "the inertial lesson does not cover this unit's sensor: only an inertial unit has an inertial view"}
        try:
            return imuview.build(lesson, page, constants, label, samples, bias)
        except lesson_mod.LessonError as e:
            raise ApiError(422, "lesson_unresolved", str(e)) from None

    def detections_view(self, label: str, body=None) -> dict:
        """GET or POST /api/v1/units/{label}/detections-view: the detections view's numbers of an OAK unit (`detectionsview.build`). Without a body: the lesson's own figures (the expected width at 1,
        2 and 4 m, the maker's claim, the assumed box-edge error). POST `{width, fx?, threshold?, object_m?, boxes?, history?, model_px?, dw_px?}` (the colour image's width in pixels, the device's focal
        length, the camera's threshold, the operator's width in metres for each class, the latest boxes in the image's pixels, the window's messages and the model's input size) adds each box's expected
        width, its two distance readings and their errors, its margin, the flicker and the model's picture scale. Nothing is kept. A unit of another sensor is `{available: false, why}`, a 200."""
        pages, row = self._unit_row(label)
        try:
            req = detectionsview.parse_request(body)
        except ValueError as e:
            raise ApiError(400, "bad_request", str(e)) from None
        page = pages.get(row["sensor"])
        try:
            lessons, _, constants = self._lessons()
        except ApiError:
            return {"available": False, "unit": label, "sensor": row["sensor"], "why": "the Workshop has no lessons folder (--lessons): the detections view's numbers are the detections lesson's"}
        lesson = lessons.get(detectionsview.LESSON)
        if page is None or lesson is None or row["sensor"] not in lesson["sensors"]:
            return {"available": False, "unit": label, "sensor": row["sensor"], "why": "the detections lesson does not cover this unit's sensor: only an on-camera detector's unit has a detections view"}
        try:
            return detectionsview.build(lesson, page, constants, label, req)
        except lesson_mod.LessonError as e:
            raise ApiError(422, "lesson_unresolved", str(e)) from None

    def camera_view(self, label: str, query: dict) -> dict:
        """GET /api/v1/units/{label}/camera-view?width=PX&fx=PX&exposure_us=US&speed_mps=V&distance_m=Z: the colour image view's numbers of a camera unit (`cameraview.build`): the patch of scene
        one pixel covers (per metre of depth, and at `distance_m`) and the motion blur from the frame's exposure time and an assumed speed. `width` is the colour stream's width in pixels
        (required); `fx` the device's focal length at that width; `exposure_us` the latest frame's exposure time, which the blur needs. A unit of another sensor is `{available: false, why}`, a 200."""
        pages, row = self._unit_row(label)
        try:
            req = cameraview.parse_query(query)
        except ValueError as e:
            raise ApiError(400, "bad_request", str(e)) from None
        page = pages.get(row["sensor"])
        try:
            lessons, _, constants = self._lessons()
        except ApiError:
            return {"available": False, "unit": label, "sensor": row["sensor"], "why": "the Workshop has no lessons folder (--lessons): the camera view's numbers are the camera-image lesson's"}
        lesson = lessons.get(cameraview.LESSON)
        if page is None or lesson is None or row["sensor"] not in lesson["sensors"]:
            return {"available": False, "unit": label, "sensor": row["sensor"], "why": "the camera-image lesson does not cover this unit's sensor: only a colour camera's unit has a camera view"}
        try:
            return cameraview.build(lesson, page, constants, label, req)
        except lesson_mod.LessonError as e:
            raise ApiError(422, "lesson_unresolved", str(e)) from None

    # ---- what a unit measured, kept apart from its maker's facts (the operator's answer 7 of 2026-12-23) ----
    def _unit_row(self, label: str):
        pages, _ = self._pages()
        row = next((r for r in self._unit_rows(pages) if r["label"] == label), None)
        if row is None:
            raise ApiError(404, "not_found", f"no unit {label!r} in {self.units_file}")
        return pages, row

    def measured_facts(self, sid: str, query: dict) -> dict:
        """GET /api/v1/sensors/{id}/measured?unit=LABEL: `{sensor, wanted, facts}`: what is worth measuring on this model, each `not measured` until a fact is kept, and every fact kept (of one unit with `unit`),
        newest last. Kept in the state folder beside the pages, never in one."""
        pages, _ = self._pages()
        if sid not in pages:
            raise ApiError(404, "not_found", f"no sensor page {sid!r} (the pages are {sorted(pages)})")
        try:
            return measured_mod.listing(self.state, sid, pages[sid], query.get("unit"))
        except (OSError, ValueError) as e:
            raise ApiError(500, "measured_unreadable", str(e)) from None

    def keep_measured(self, label: str, body) -> dict:
        """POST /api/v1/units/{label}/measured: keeps the stream's numbers (`{from: stream, width, height, rate_hz, valid_pct, conditions?}`) or the camera ruler's result (`{from: ruler, ruler_mm, distance_mm, x1, y1,
        x2, y2, width, height, conditions?}`, computed here) as measured facts of this unit, with the date and the conditions. `201 {kept}`."""
        pages, row = self._unit_row(label)
        if self.state is None:
            raise ApiError(503, "no_state_folder", "the Workshop was started without --state: measured facts have nowhere to be kept")
        sid = row["sensor"]
        if not measured_mod.wanted(sid):
            raise ApiError(422, "nothing_to_measure", f"the page {sid!r} names nothing to keep as a measured fact")
        try:
            new = measured_mod.keep(body, sid, label, row["_record"])
        except ValueError as e:
            raise ApiError(400, "bad_request", str(e)) from None
        except KeyError as e:
            raise ApiError(422, "nothing_to_measure", f"the page {sid!r} does not list {e.args[0]} to measure") from None
        when = measured_mod.stamp()
        with self._write_lock:
            try:
                have = measured_mod.load(self.state, sid)   # as they are: an entry that is not a fact is kept in the file, not dropped by a keep
            except (OSError, ValueError) as e:
                raise ApiError(500, "measured_unreadable", str(e)) from None
            if len(have) + len(new) > measured_mod.FACTS_MAX:
                raise ApiError(400, "too_many_facts", f"the file of {sid!r} holds {len(have)} entries and takes at most {measured_mod.FACTS_MAX}: this keep would add {len(new)}, so nothing was kept")
            new = [{**f, "date": when} for f in new]
            target = measured_mod.path(self.state, sid)
            target.parent.mkdir(parents=True, exist_ok=True)
            desk.atomic_write(target, (json.dumps({"measured_version": measured_mod.VERSION, "sensor": sid, "facts": [*have, *new]}, indent=1) + "\n").encode())
        return {"unit": label, "kept": [{**f, "label": measured_mod.label_of(f["key"]), **measured_mod._basis(f["key"])} for f in new]}

    def measure_plan(self, label: str) -> dict:
        """GET /api/v1/units/{label}/measure: the LiDAR bench and the smallest-object plan of a unit whose page has things to measure; every result `not measured` (no bench exists yet)."""
        pages, row = self._unit_row(label)
        if not measured_mod.wanted(row["sensor"]):
            return {"available": False, "unit": label, "sensor": row["sensor"], "why": "this unit's page names nothing to measure"}
        return {"available": True, "unit": label, "sensor": row["sensor"], **measured_mod.plan()}

    def camera_ruler(self, label: str, query: dict) -> dict:
        """GET /api/v1/units/{label}/camera-ruler?ruler_mm&distance_mm&x1&y1&x2&y2&width&height: the main camera's field of view and pixel footprint from a ruler of known width at a taped distance and the two
        points marked on a real image (`measured.ruler`). Writes nothing."""
        pages, row = self._unit_row(label)
        if not any(w["key"] == "main_camera_hfov_deg" for w in measured_mod.wanted(row["sensor"])):
            return {"available": False, "unit": label, "sensor": row["sensor"], "why": "this unit's page names no main camera to measure"}
        try:
            q = {k: float(v) for k, v in query.items() if k in ("ruler_mm", "distance_mm", "x1", "y1", "x2", "y2", "width", "height")}
        except ValueError:
            raise ApiError(400, "bad_request", "ruler_mm, distance_mm, x1, y1, x2, y2, width and height are numbers") from None
        try:
            return {"available": True, "unit": label, "sensor": row["sensor"], **measured_mod.ruler(q)}
        except ValueError as e:
            raise ApiError(400, "bad_request", str(e)) from None

    # ---- a unit, live (V4b) ----
    def _link(self, name: str) -> seam.ReaderLink:
        if name not in self._links:
            raise ApiError(404, "not_found", f"no reader {name!r} (the readers are {sorted(self._links)})")
        return self._links[name]

    def rpc(self, name: str, request) -> dict:
        """One JSON-RPC request of a page to a reader, over the Workshop's own connection, which holds the controller for it: the page
        cannot reach a reader's TCP seam itself. Only the reads, `stats.region` and the controller's methods pass (seam.READS, CONTROLS)."""
        link = self._link(name)
        if not isinstance(request, dict) or not isinstance(request.get("method"), str):
            raise ApiError(400, "bad_request", "a JSON-RPC request object with a method is required")
        params = request.get("params")
        if params is not None and not isinstance(params, dict):
            raise ApiError(400, "bad_request", "params must be an object")
        if request["method"] in RUN_METHODS:
            params = self._with_run(request["method"], params)
        try:
            reply = link.call(request["method"], params)
        except seam.SeamError as e:
            raise ApiError(502, "reader_unreachable", f"the reader {name} could not be reached: {e}") from None
        return {"jsonrpc": "2.0", "id": request.get("id"), **{k: v for k, v in reply.items() if k in ("result", "error")}}

    def _with_run(self, method: str, params: dict | None) -> dict:
        """`record.start` and `snapshot` open a run (RFC-0042's amendment of 2026-12-22): the page names the unit (`unit`, its label) and the preset it applied (`preset`,
        a saved preset's sha256), and the Workshop builds the run header, which the reader, the run's one writer, is given as `run`. A page never gives a header, and
        the note is the header's, not a parameter beside it."""
        params = dict(params or {})
        if "run" in params:
            raise ApiError(400, "bad_request", f"a page does not give {method} a `run`: it names the `unit` and the Workshop builds the header")
        label = params.pop("unit", None)
        if not isinstance(label, str) or not label:
            raise ApiError(400, "bad_request", f"{method} needs `unit`, the label of the unit it records: a recording is a run of that unit")
        mine = self.unit(label)
        sensor = mine["unit"]["sensor"]
        note = params.pop("note", "")
        if not isinstance(note, str):
            raise ApiError(400, "bad_request", "note must be text")
        sha = params.pop("preset", None)
        preset = None
        if sha is not None:
            found = next((p for p in self.presets()["presets"] if p["sha256"] == sha), None) if isinstance(sha, str) else None
            if found is None:
                raise ApiError(422, "invalid_preset", f"no saved preset {str(sha)[:12]!r}: save it first, or record without one")
            preset = {"name": found["note"] or sha[:12], "sha256": sha}
        self._require_observatory_knows_alive()
        prov = provenance.for_unit(label, mine["record"], [c.sensors for c in self.catalogs.catalogs])
        return {**params, "run": runheader.build(label, sensor, "snapshot" if method == "snapshot" else "explore", note, preset, provenance=prov)}

    def _require_observatory_knows_alive(self) -> None:
        """A reader that writes runs writes `alive` records (the heartbeat, runfile.mcapio.HEARTBEAT_S), and an Observatory older than that counts each as a rejected
        record. So before a `run` is handed to a reader, this machine's Observatory (the installation's `observatory`) must list `alive` among the record kinds its
        health gives (`record_kinds`; an older one has no such field). Asked at each Record and Snapshot, not cached: the Observatory may be deployed between two."""
        if self.observatory is None:
            raise ApiError(409, "no_observatory", "no Observatory named: set `observatory` (a URL, e.g. http://127.0.0.1:8070) in the installation file; a recording is a run, "
                                                  "and the Workshop cannot tell that the Observatory would read its heartbeat records")
        try:
            with urllib.request.urlopen(f"{self.observatory}/api/v1/health", timeout=5) as r:
                health = json.load(r)
            if not isinstance(health, dict):
                raise ValueError("its health is not an object")
        except (OSError, ValueError, urllib.error.URLError) as e:
            raise ApiError(502, "observatory_unreachable", f"the Observatory at {self.observatory} did not answer its health, so the Workshop cannot tell that it would read the "
                                                           f"heartbeat records: {e}") from None
        kinds = health.get("record_kinds")
        if not isinstance(kinds, list) or "alive" not in kinds:
            raise ApiError(409, "observatory_older", f"the Observatory at {self.observatory} is older than this Workshop: it would count each heartbeat as a broken record; deploy it first")

    # ---- the unit's runs, through the Observatory's API (RFC-0042 A4): never the data folder ----
    def unit_runs(self, label: str, role: str = "explore") -> dict:
        """The runs of one unit, `GET <observatory>/api/v1/runs?robot=stand&unit=<label>&role=<role>`, each with `href`, the Observatory's page for it. With no
        Observatory named, no runs and `why`; one that does not answer is a 502."""
        if role not in RUN_ROLES:
            raise ApiError(400, "bad_request", f"role is one of {', '.join(RUN_ROLES)}, not {role!r}")
        self.unit(label)
        if self.observatory is None:
            return {"label": label, "role": role, "observatory": None, "runs": [],
                    "why": "no Observatory named: set `observatory` (a URL, e.g. http://127.0.0.1:8070) in the installation file, which is where the runs of a unit are listed from"}
        runs = self._observed("runs?" + urllib.parse.urlencode({"robot": runheader.STAND, "unit": label, "role": role}), list)
        out = [{**r, "href": self._run_href(r.get("key")), "path": self._run_path(r.get("key"))} for r in runs if isinstance(r, dict)]
        return {"label": label, "role": role, "observatory": self.observatory, "runs": out, "why": None}

    def _observed(self, path: str, shape: type):
        """The Observatory's answer to `GET /api/v1/<path>`, a JSON value of `shape`; 502 when it gives none."""
        try:
            with urllib.request.urlopen(f"{self.observatory}/api/v1/{path}", timeout=5) as r:
                got = json.load(r)
            if not isinstance(got, shape):
                raise ValueError(f"it did not answer a {shape.__name__}")
        except (OSError, ValueError) as e:      # HTTPError and URLError are OSErrors; a body that is not JSON is a ValueError
            if isinstance(e, urllib.error.HTTPError):
                e.close()       # an error answer holds its connection until it is read or closed
            raise ApiError(502, "observatory_unreachable", f"the Observatory at {self.observatory} did not give the runs: {e}") from None
        return got

    def sensor_width(self, sid: str) -> dict:
        """GET /api/v1/sensors/{id}/width: the newest bench sessions that measured how wide this sensor senses, of the simulated one (`<id>-sim`) and of each unit of the model: what each session's run
        says, read through the Observatory. A bearing is a pair, the last at which the target was read and the first at which it was not; nothing is worked out of it here."""
        if sid not in self._read()[0]:
            raise ApiError(404, "not_found", f"no sensor page {sid!r}")
        if self.observatory is None:
            return {"sensor": sid, "sessions": [], "why": "no Observatory is named in the installation file, and a bench session is a run read from it"}
        sessions = []
        for unit in (f"{sid}-sim", *(u["label"] for u in self._unit_rows(self._read()[0]) if u["sensor"] == sid)):
            for run in self._observed("runs?" + urllib.parse.urlencode({"unit": unit, "limit": WIDTH_RUNS}), list):
                key = run.get("key") if isinstance(run, dict) else None
                if self._run_path(key) is None:
                    continue
                full = self._observed("runs/" + urllib.parse.quote(key), dict)
                said = full.get("session")
                if isinstance(said, dict) and said.get("measures") == "width" and isinstance(said.get("width"), list):
                    sessions.append({"key": key, "unit": unit, "href": self._run_href(key), "path": self._run_path(key), "at_ns": full.get("started_at_ns"), "robot": key.split("/")[0],
                                     **{k: said.get(k) for k in ("mode", "bench", "target_is", "width", "notes")}})
                    break
        return {"sensor": sid, "sessions": sessions, "why": None}

    def _run_path(self, key) -> str | None:
        """The Observatory's page for a run, relative to the Observatory's root: scene and key in the hash, as Mission Control's links and the Observatory's own pages have them."""
        try:
            scene = keys.split_key(key)[1]
        except ValueError:
            return None
        return f"web/three/#scene={scene}&run={urllib.parse.quote(key, safe='')}&view=top"

    def _run_href(self, key) -> str | None:
        path = self._run_path(key)
        return None if path is None else f"{self.observatory}/{path}"

    def _calibration(self, name: str) -> tuple[str | None, bool]:
        """(sha256, none): the reader's calibration hash, and whether the device has no calibration at all (the reader's calibration is empty, so its hash is that of
        nothing and says nothing); (None, False) when the reader could not say."""
        try:
            a = seam.ask(self.readers[name], ("calibration.read",))["calibration.read"] or {}
        except seam.SeamError:
            return None, False
        if a.get("calibration") == {}:
            return None, True
        return a.get("sha256"), False

    def _ws_url(self, name: str, device: dict) -> str | None:
        port = self.ws_ports.get(name) or device.get("ws_port")
        return f"ws://{self.readers[name][0]}:{port}" if port else None

    def _recordings_url(self, name: str) -> str | None:
        port = self.recordings_ports.get(name)
        return f"http://{self.readers[name][0]}:{port}/" if port else None

    def live(self, label: str) -> dict:
        """The reader that has this unit, matched by serial, with the stale check of the unit against that device; or why no reader has it.
        A stale unit is still live: the check never blocks the view."""
        record = self.unit(label)["record"]
        serial = record.get("serial") if isinstance(record, dict) else None
        seen = []
        probes = self._probes()
        pages, _ = self._pages()
        page = pages.get(record.get("sensor")) if isinstance(record, dict) else None
        found = self._port_match(record, page, probes)
        if found:
            p, d, info = found
            return {"label": label, "reader": {"name": p["name"], "ws": self._ws_url(p["name"], d), "rpc": f"api/v1/readers/{p['name']}/rpc", "recordings": self._recordings_url(p["name"]),
                                               "ws_public": self.ws_public.get(p["name"]), "recordings_public": self.recordings_public.get(p["name"]), "device": d,
                                               "stream": info.get("stream"), "matched_by": "port"},
                    "why": None, "state": "live", "stale": None}
        for p in probes:
            if not p["reachable"]:
                seen.append(f"reader {p['name']}: {p['why']}")
                continue
            for d in p["devices"]:
                ident = d.get("identity") or {}
                if serial and ident.get("serial") == serial:
                    sha, none = self._calibration(p["name"])
                    return {"label": label, "reader": {"name": p["name"], "ws": self._ws_url(p["name"], d), "rpc": f"api/v1/readers/{p['name']}/rpc",
                                                       "recordings": self._recordings_url(p["name"]), "ws_public": self.ws_public.get(p["name"]),
                                                       "recordings_public": self.recordings_public.get(p["name"]), "device": d},
                            "why": None, "state": "stale" if (check := stale_check(record, ident, sha, none))["stale"] else "live", "stale": check}
            seen.append(f"reader {p['name']} has {', '.join(str((d.get('identity') or {}).get('serial')) for d in p['devices']) or 'no device'}")
        if not serial and legoview.view_of(page or {}):
            where = record.get("where") if isinstance(record, dict) else None
            word = legoview.WORD[legoview.view_of(page)]
            why = (f"no reader named {where.get('robot')!r} has {'an' if word[0] in 'aeiou' else 'a'} {word} stream on port {where.get('port')!r}: a LEGO sensor has no serial, so its unit is found by its robot and port (the units file's `where`)"
                   if isinstance(where, dict) and isinstance(where.get("robot"), str) and isinstance(where.get("port"), str) else
                   "a LEGO sensor has no serial, so its unit is found by its robot and port: the unit's `where` names no robot and port")
        elif not serial:
            why = "the unit record has no serial, so no device can be matched to it"
        elif not self.readers:
            why = "no reader configured (name it under `readers` in the installation file)"
        else:
            why = f"no reader has a device with serial {serial}: " + "; ".join(seen)
        # the Live column's words (_live_of), and `unplugged` for a unit no reader has where every reader answered and one has no device at all
        state = ("no_reader" if not serial or not probes else "offline" if not all(p["reachable"] for p in probes)
                 else "unplugged" if any(not p["devices"] for p in probes) else "no_reader")
        return {"label": label, "reader": None, "why": why, "state": state, "stale": None}

    def _lego_page(self, label: str) -> dict:
        """The page of the unit `label` when it has a LEGO view (legoview.view_of); 404 `no_view` saying why when it has none."""
        record = self.unit(label)["record"]
        pages, _ = self._pages()
        page = pages.get(record.get("sensor")) if isinstance(record, dict) else None
        if page is None or legoview.view_of(page) is None:
            raise ApiError(404, "no_view", f"unit {label!r} has no LEGO view: its sensor page {record.get('sensor') if isinstance(record, dict) else None!r} does not name the `lego` driver on a range, colour or touch stream")
        return page

    def lego_view(self, label: str) -> dict:
        """What the unit's page gives its LEGO view (legoview.spec): the page's facts, each with its mark."""
        return legoview.spec(self._lego_page(label))

    def lego_view_compute(self, label: str, body) -> dict:
        """The view's numbers from the browser's window of readings (legoview.compute); 400 saying what is wrong with the body."""
        page = self._lego_page(label)
        try:
            return legoview.compute(page, body)
        except ValueError as e:
            raise ApiError(400, "bad_request", str(e)) from None

    def _available_modes(self, name: str) -> dict | None:
        try:
            return (seam.ask(self.readers[name], ("streams.list",))["streams.list"] or {}).get("available")
        except seam.SeamError:
            return None

    # ---- plug it in (RFC-0046 section 3.5) ----
    def discover(self) -> dict:
        """Every configured reader's devices against the units file and the catalog: the four offers. It writes nothing; accepting an offer is a
        POST of the operator's own, and no offer touches a robot profile or a sensor page."""
        pages, _, labels = self._read()
        rows = self._unit_rows(pages)
        by_serial = {r["serial"]: r for r in rows if r["serial"]}
        probes = self._probes()
        offers = []
        for p in probes:
            for d in p["devices"] if p["reachable"] else []:
                ident = d.get("identity") or {}
                base = {"reader": p["name"], "device": d, **({"found_by": d["found_by"], "found_by_kind": found_by_kind(d["found_by"])} if d.get("found_by") else {})}
                row = by_serial.get(ident.get("serial"))
                if row is not None:
                    sha, none = self._calibration(p["name"])
                    offers.append({**base, "offer": "known_unit", "unit": row["label"], "stale": stale_check(row["_record"], ident, sha, none),
                                   "sensor": {"id": row["sensor"], "name": row["sensor_name"], "pictures": self._picture_urls(pages.get(row["sensor"])),
                                              "picture_ground": self._picture_ground(pages.get(row["sensor"])), "kinds": kinds_of(pages[row["sensor"]]) if row["sensor"] in pages else []},
                                   "summary": f"{row['label']} is in the inventory; nothing to add"})
                    continue
                page = next((pg for pg in pages.values() if model_matches(pg, ident)), None)
                if page is not None:
                    sha, _ = self._calibration(p["name"])
                    offers.append({**base, "offer": "new_unit", "sensor": {"catalog": labels[page["id"]], "id": page["id"], "name": page["name"], "status": page["status"], "badge": PAGE_BADGE[page["status"]],
                                              "pictures": self._picture_urls(page), "picture_ground": self._picture_ground(page), "kinds": kinds_of(page)},
                                   "draft": draft_unit(page, p["name"], d, sha, self._available_modes(p["name"])),
                                   "needs": ["label", "where"], "summary": f"a new {page['name']}: give it a label and say where it is"})
                    continue
                offers.append({**base, "offer": "new_model", "agent": False,
                               "summary": f"{ident.get('maker')} {ident.get('model')} is read by the reader's driver and has no catalog page", "links": NEW_MODEL_LINKS,
                               "catalog": self._private_path(),
                               "steps": [f"Add {self._private_sensors()}/<id>/sensor.json for this model, in your private catalog (RFC-0043 section 3.2), each fact with a quote and a link to the maker's document.",
                                         f"Give it `driver` (the reader's driver) and `match.model` \"{ident.get('model')}\" so a device is recognised as it.",
                                         "Plug it in again: the Workshop will then offer the unit.",
                                         "Not built in this step: the Workshop drafts no page and calls no agent; the steps are the manual way (RFC-0046 section 3.5 describes the agent's)."]})
        if not offers:
            listed = []  # the drivers each running reader has installed and the kinds they read, from the reader (`drivers.list`): what a person who says a sensor is plugged in sees
            for p in probes:
                found, why = self._drivers_of(p)
                listed.append({"reader": p["name"], "drivers": found or [], "why": why})
            how = "Start a reader with the camera plugged in: outpost-sensor serve --device DRIVER --name NAME --control-port CONTROL --ws-port WS --recordings-port RECORDINGS; then name the reader under `readers` in the installation file (runfile.installation, $OUTPOST_INSTALLATION or --installation): {\"readers\": {\"NAME\": {\"control\": CONTROL, \"ws\": WS, \"recordings\": RECORDINGS}}}."
            offers.append({"offer": "nothing", "readers": [{k: p[k] for k in ("name", "address", "reachable", "why")} for p in probes], "how": how,
                           "drivers": listed, "summary": "no reader sees a device" if probes else "no reader is configured"})
        counts = {o: sum(1 for x in offers if x["offer"] == o) for o in ("known_unit", "new_unit", "new_model", "nothing")}
        counts["devices"] = counts["known_unit"] + counts["new_unit"] + counts["new_model"]
        counts["stale"] = sum(1 for x in offers if x["offer"] == "known_unit" and x["stale"]["stale"])
        return {"offers": offers, "counts": counts, "readers": [{k: p[k] for k in ("name", "address", "reachable", "why")} | {"devices": len(p["devices"])} for p in probes],
                "checked_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "readers_answered": sum(1 for p in probes if p["reachable"]), "readers_total": len(probes)}

    def _private_path(self) -> str | None:
        p = self.catalogs.private
        return str(p.folder) if p else None

    def _private_sensors(self) -> str:
        p = self.catalogs.private
        return str(p.sensors) if p else "sensors"

    def _calibration_file(self, reader: str) -> tuple[str, bytes]:
        """(sha256, bytes) of the reader's calibration file (`calibration.file`, a read): the file the factory calibration is kept as. The bytes must hash to the
        sha256 the reader named."""
        try:
            reply = self._link(reader).call("calibration.file")
        except seam.SeamError as e:
            raise ApiError(502, "reader_unreachable", f"the reader {reader} could not be reached for its calibration file: {e}") from None
        if "error" in reply:
            raise ApiError(502, "reader_error", f"the reader {reader} could not give its calibration file: {reply['error'].get('message', reply['error'])}")
        try:
            r = reply["result"]
            data = base64.b64decode(r["data"], validate=True)
            sha = r["sha256"]
        except (KeyError, ValueError, TypeError) as e:
            raise ApiError(502, "reader_error", f"the reader {reader} gave a calibration file the Workshop cannot read: {e}") from None
        if desk.sha256_hex(data) != sha:
            raise ApiError(502, "reader_error", f"the reader {reader}'s calibration file does not hash to the sha256 it named")
        return sha, data

    def add_unit(self, body) -> dict:
        """Accept a new unit: the Workshop's one write besides presets. The record is checked with the units schema and the catalog, a label or
        serial already in the file is refused, a history entry (at, where, by the operator) is appended, and the file is replaced atomically. With `reader`
        (the offer's), the factory calibration is saved beside the units file as the reader's file, named by its sha256 (RFC-0046 section 3.5), and the record
        points at it; a device whose calibration is no longer the one the record names (the offer is old) is refused, nothing written."""
        if not (isinstance(body, dict) and set(body) - {"reader"} == {"label", "unit"} and isinstance(body["label"], str) and isinstance(body["unit"], dict)):
            raise ApiError(400, "bad_request", "the body is {label, unit, reader?}: a label and the unit's record")
        label, record = body["label"].strip(), dict(body["unit"])
        saved = None
        if body.get("reader") is not None and isinstance(record.get("factory_calibration"), dict):  # a device with no calibration gives the offer none, so no file is saved
            sha, data = self._calibration_file(body["reader"])
            named = (record.get("factory_calibration") or {}).get("sha256") if isinstance(record.get("factory_calibration"), dict) else None
            if named != sha:
                raise ApiError(409, "calibration_changed", f"the device's calibration is {sha[:12]}, not {str(named)[:12]} as the offer said: look again")
            record["factory_calibration"] = {**record["factory_calibration"], "file": desk.calibration_file_name(sha)}
            saved = (self.units_file.parent / desk.calibration_file_name(sha), data)
        pages, _ = self._pages()
        with self._write_lock:
            existing = self._read_units()
            if label in existing:
                raise ApiError(409, "duplicate_label", f"there is already a unit {label!r} in {self.units_file}")
            serial = record.get("serial")
            twin = next((k for k, u in existing.items() if serial and isinstance(u, dict) and u.get("serial") == serial), None)
            if twin is not None:
                raise ApiError(409, "duplicate_serial", f"unit {twin!r} already has serial {serial!r}: one device is one unit")
            if "where" in record:
                record["history"] = [*(record.get("history") if isinstance(record.get("history"), list) else []), {"at": today(), "where": record["where"], "by": "operator"}]
            try:
                units.validate_units({label: record}, "unit", sensor_ids=set(pages))
            except ValueError as e:
                raise ApiError(422, "invalid_unit", str(e)) from None
            if saved is not None and not saved[0].exists():
                desk.atomic_write(*saved)  # before the record that names it: a unit never points at a file that is not there
            desk.atomic_write(self.units_file, desk.units_bytes({**existing, label: record}))
        return self.unit(label)

    def record_from_device(self, label: str, body) -> dict:
        """The unit page's "Re-record from the device": the live reader's firmware and calibration hash replace the record's (a calibration that
        was redone on the device, a firmware that was updated), and a history entry keeps the old values and says who and when. The operator's own
        act, like adding a unit; it writes the units file only, never a profile or a sensor page."""
        if body != {}:
            raise ApiError(400, "bad_request", "the body is {}: the values come from the device, not from the page")
        live = self.live(label)  # asks the reader now; a unit no reader has is refused with the reason
        if live["reader"] is None:
            raise ApiError(409, "no_reader", f"nothing to record from: {live['why']}")
        name = live["reader"]["name"]
        checks = {c["name"]: c for c in live["stale"]["checks"]}
        now = {"firmware": checks["firmware"]["device"], "calibration": checks["calibration"]["device"]}
        with self._write_lock:
            existing = self._read_units()
            if label not in existing:
                raise ApiError(404, "not_found", f"no unit {label!r} in {self.units_file}")
            record = copy.deepcopy(existing[label])
            was_factory = record.get("factory_calibration") if isinstance(record.get("factory_calibration"), dict) else {}
            was = {"firmware": record.get("firmware"), "calibration": was_factory.get("sha256")}
            changes = [{"name": k, "was": was[k], "now": now[k]} for k in ("firmware", "calibration") if now[k] is not None and now[k] != was[k]]
            if not changes:
                raise ApiError(409, "nothing_differs", f"the device's firmware and calibration are what the record of {label} says: nothing to record")
            for c in changes:
                if c["name"] == "firmware":
                    record["firmware"] = c["now"]
                else:
                    record["factory_calibration"] = {"file": f"reader {name}: calibration.read (re-recorded; the hash only, no file was saved)",
                                                     "sha256": c["now"], "read_at": today()}
            kept = "; ".join(f"{c['name']} {c['was']} -> {c['now']}" for c in changes)
            old_file = was_factory.get("file")
            by = f"operator: re-recorded from the device ({kept}" + (f"; the factory calibration was {old_file}" if old_file and any(c["name"] == "calibration" for c in changes) else "") + ")"
            record["history"] = [*(record.get("history") if isinstance(record.get("history"), list) else []), {"at": today(), "where": record["where"], "by": by}]
            pages, _ = self._pages()
            try:
                units.validate_units({label: record}, "unit", sensor_ids=set(pages))
            except ValueError as e:
                raise ApiError(422, "invalid_unit", str(e)) from None
            desk.atomic_write(self.units_file, desk.units_bytes({**existing, label: record}))
        return {**self.unit(label), "recorded": changes}

    # ---- presets: settings saved by checksum, in the state folder, never in a profile ----
    # ---- worlds people make (RFC-0063) ----
    def made_worlds(self) -> "madeworlds.Worlds":
        if self.state is None:
            raise ApiError(503, "no_state_folder", "the Workshop was started without --state: worlds have nowhere to be kept")
        if self._made_worlds is None:
            self._made_worlds = madeworlds.Worlds(self.state / "worlds")
        return self._made_worlds

    def world_asks(self) -> "worldasks.Asks":
        worlds = self.made_worlds()
        if self._asks is None:
            self._asks = worldasks.Asks(worlds, self.state / "world-asks", *self.designer)
        return self._asks

    def world_plan(self, wid: str, version: str | None) -> bytes:
        """GET /api/v1/worlds/{id}/plan.svg[?version=]: the world from straight above."""
        try:
            return self.made_worlds().plan(wid, version).encode()
        except madeworlds.Refusal as e:
            raise ApiError(e.status, e.code, e.message) from None

    def worlds_get(self, rest: list, query: dict) -> dict:
        """GET /api/v1/worlds[?robot=], /worlds/asks[?world=], /worlds/asks/{id}[/scene], /worlds/examples[/{id}], /worlds/things, /worlds/scenes/{the world file's id} and /worlds/{id}[?version=&robot=]."""
        w = self.made_worlds()
        try:
            if rest == []:
                return w.list(query.get("robot"))
            if rest == ["examples"]:
                return w.examples()
            if rest == ["things"]:
                return recognition.things(self.sensors, lambda name: f"api/v1/recognition/{urllib.parse.quote(name)}")
            if rest == ["asks"]:
                return self.world_asks().list(query.get("world"))
            if len(rest) == 2 and rest[0] == "asks":
                return self.world_asks().read(rest[1])
            if len(rest) == 3 and rest[0] == "asks" and rest[2] == "scene":
                return self.world_asks().scene(rest[1])
            if len(rest) == 2 and rest[0] == "examples":
                return w.example(rest[1])
            if len(rest) == 2 and rest[0] == "scenes":
                return w.by_scene(rest[1])
            if len(rest) == 1:
                return w.read(rest[0], query.get("version"), query.get("robot"))
        except madeworlds.Refusal as e:
            raise ApiError(e.status, e.code, e.message) from None
        raise ApiError(404, "not_found", f"no such API route /api/v1/worlds/{'/'.join(rest)}")

    def worlds_post(self, rest: list, body, clients: list) -> tuple[int, dict]:
        """POST /api/v1/worlds (a description, an example or a copy), /worlds/{id}/steps, /back, /name, /away. A change names the version it was made on (`base`): 409 when the world has moved on."""
        if len(clients) > 1 or (clients and not projects_mod.CLIENT.fullmatch(clients[0])):
            raise ApiError(400, "bad_request", "X-Client names who a write is from, once, in 1 to 40 letters, digits and . _ -")
        try:
            if rest == ["asks"]:
                return 202, self.world_asks().start(body, clients[0] if clients else "")
            if len(rest) == 3 and rest[0] == "asks" and rest[2] == "reply":
                return 200, self.world_asks().reply(rest[1], body)
            if len(rest) == 3 and rest[0] == "asks" and rest[2] == "stop":
                return 200, self.world_asks().stop(rest[1])
            return self.made_worlds().write(rest, body, clients[0] if clients else None)
        except madeworlds.Refusal as e:
            raise ApiError(e.status, e.code, e.message) from None

    # ---- training projects (RFC-0059, P1): a record only ----
    PROJECT_WRITES = {"attempts": "add_attempt", "refs": "attach_ref", "outcome": "record_outcome", "scores": "record_scores", "rooms": "record_rooms", "practice": "practice", "draft": "draft_conclusion", "conclude": "conclude",
                      "goal": "edit_goal", "goal/lock": "lock_goal", "goal/amend": "amend_goal"}

    def _projects(self) -> "projects_mod.ProjectStore":
        if self.state is None:
            raise ApiError(503, "no_state_folder", "the Workshop was started without --state: projects have nowhere to be kept")
        return projects_mod.ProjectStore(self.state / "projects", self.project_clock)

    def projects_list(self) -> dict:
        try:
            out = self._projects().list()
        except OSError as e:
            raise ApiError(500, "projects_unreadable", str(e)) from None
        for p in out["projects"]:
            p["picture"] = self._robot_picture_url(p["robot"])
        return {**out, "score_drives": True}        # a score may carry each drive (projects.parse_drives); `outpost-runner project scores` asks before it sends them

    def project_drives(self, pid: str, set_name: str, scene: str) -> dict:
        """GET /api/v1/projects/{id}/drives?set=&scene=: the drives behind one room's counts, by run: `{path, href}` of the Observatory's page, or null for one this Observatory does not have. Asked
        for the room a person opened, never for a whole set."""
        p = self.project(pid)
        runs = [d["run"] for s in (*p.get("baseline_scores", ()), *(s for a in p.get("attempts", ()) for s in a["scores"])) if s["set"] == set_name
                for x in s["by_scene"] or () if x["scene"] == scene for d in x.get("drives", ())]
        if self.observatory is None:
            return {"set": set_name, "scene": scene, "runs": {}, "why": "no Observatory is named in the installation file"}
        here = set()
        for robot, filed in sorted({tuple(keys.split_key(r)[:2]) for r in runs}):
            here |= {r.get("key") for r in self._observed("runs?" + urllib.parse.urlencode({"robot": robot, "scene": filed}), list) if isinstance(r, dict)}
        return {"set": set_name, "scene": scene, "runs": {r: {"path": self._run_path(r), "href": self._run_href(r)} if r in here else None for r in runs}, "why": None}

    def _robot_picture_url(self, robot: str | None) -> str | None:
        return f"api/v1/robots/{urllib.parse.quote(robot, safe='')}/picture" if robot in self.robot_pictures else None

    def robot_picture(self, robot: str) -> Path:
        """GET /api/v1/robots/{name}/picture: only a robot this machine's installation registers with a picture; the name is looked up, never joined to a path."""
        p = self.robot_pictures.get(robot)
        if p is None or not Path(p).is_file():
            raise ApiError(404, "not_found", f"no picture of a robot {robot!r} here")
        return Path(p)

    def project(self, pid: str) -> dict:
        try:
            return self._projects().read(pid)
        except projects_mod.ProjectError as e:
            raise ApiError(e.status, e.code, e.message) from None
        except OSError as e:
            raise ApiError(500, "projects_unreadable", str(e)) from None

    def trainers(self) -> tuple:
        """The places that can train, as the installation names them now."""
        try:
            return tuple(self._trainers()) if self._trainers is not None else ()
        except ValueError as e:      # InstallationError is one; its words can hold a host or a login name, so they go to the log and not to a page
            log.warning("the installation file cannot be read for its trainers: %s", e)
            raise ApiError(409, "installation_unreadable", "the installation file cannot be read, so the machines that can train are not known: the Workshop's log on the host says why") from None

    def trainers_list(self) -> dict:
        """GET /api/v1/trainers: a name, a kind and what it has. Never a host, a user, a key file or an owner."""
        return {"trainers": launch_mod.trainers_view(self.trainers())}

    def _launch(self, store, pid: str, step: str, body, client) -> dict:
        """POST /projects/{id}/launch/check `{attempt, job, parent_job?}` answers the checked job and writes nothing. POST /projects/{id}/launch `{attempt, job, parent_job?, request_id, goal_sha256,
        confirm: true}` keeps the request Mission Control made of it; the job's id is worked out here from the job, never taken from the page."""
        final = step == "launch"
        b = projects_mod._only(body, {"attempt", "job", "parent_job"} | ({"request_id", "goal_sha256", "confirm"} if final else set()), {"attempt", "job"} | ({"request_id", "goal_sha256"} if final else set()), "a launch")
        p = store.read(pid)
        if not p["chain"]["ok"] or not p.get("goal"):
            raise ApiError(409, "chain_broken", "this project's history is broken: nothing is launched from it")
        attempt = projects_mod.parse_target(b["attempt"])
        got = launch_mod.check(p, attempt, b["job"], b.get("parent_job"), self.trainers())
        if not final:
            return got
        event = {"attempt": attempt, "request_id": b["request_id"], "job_id": got["job_id"], "trainer": got["trainer"]["name"], "trainer_kind": got["trainer"]["kind"], "goal_sha256": b["goal_sha256"],
                 "changed": None if got["differences"] is None else [d["part"] for d in got["differences"]], "confirm": b.get("confirm")}
        return store.write(pid, "launch", event, client)

    def project_post(self, rest: list, body, clients: list) -> tuple[int, dict]:
        """POST /api/v1/projects (create), /projects/{id}/attempts, /refs, /outcome, /scores, /rooms, /goal, /goal/lock, /goal/amend, /draft, /conclude, /launch/check and /launch. A write names who it is from in one `X-Client`
        header (`clients`: every value the request had); lock, amend, conclude and launch carry `confirm: true`. `201` for a create and an attempt, else `200`; the answer is the project as `GET` gives it."""
        store = self._projects()
        if len(clients) > 1:
            raise ApiError(400, "bad_request", "X-Client may be given once")
        client = clients[0] if clients else None
        try:
            if rest == []:
                return 201, store.create(body, client)
            if len(rest) >= 2 and "/".join(rest[1:]) in ("launch", "launch/check"):
                return 200, self._launch(store, rest[0], "/".join(rest[1:]), body, client)
            if len(rest) >= 2 and "/".join(rest[1:]) in self.PROJECT_WRITES:
                kind = self.PROJECT_WRITES["/".join(rest[1:])]
                return (201 if kind == "add_attempt" else 200), store.write(rest[0], kind, body, client)
        except projects_mod.ProjectError as e:
            raise ApiError(e.status, e.code, e.message) from None
        except OSError as e:
            raise ApiError(500, "projects_unwritable", str(e)) from None
        if len(rest) == 1:
            raise ApiError(405, "method_not_allowed", f"/api/v1/projects/{rest[0]} is not a POST route")
        raise ApiError(404, "not_found", f"no such API route /api/v1/projects/{'/'.join(rest)}")

    def _presets_dir(self) -> Path:
        if self.state is None:
            raise ApiError(503, "no_state_folder", "the Workshop was started without --state: presets have nowhere to be kept")
        return self.state / "presets"

    def presets(self, sensor: str | None = None) -> dict:
        folder = self._presets_dir()
        out, problems = [], []
        for f in sorted(folder.glob("*.json")) if folder.is_dir() else []:
            try:
                data = f.read_bytes()
                body = json.loads(data)
                if desk.sha256_hex(data) != f.stem:
                    raise ValueError("its bytes do not hash to its name")
                desk.check_preset(body.get("sensor"), body.get("settings"), body.get("note"))
                if body.get("maker_dump") is not None:
                    desk.check_dump_ref(body["maker_dump"])
                    kept = folder / "dumps" / desk.dump_file_name(body["maker_dump"])
                    if not kept.is_file() or desk.sha256_hex(kept.read_bytes()) != body["maker_dump"]["sha256"]:
                        raise ValueError(f"its maker's dump {body['maker_dump']['sha256'][:12]} is missing from {folder / 'dumps'} or does not hash to its name")
            except (OSError, ValueError, AttributeError) as e:
                problems.append({"file": f.name, "reason": str(e)})
                continue
            if sensor is None or body["sensor"] == sensor:
                out.append({"sha256": f.stem, "sensor": body["sensor"], "settings": body["settings"], "note": body.get("note"), "maker_dump": body.get("maker_dump")})
        return {"presets": out, "problems": problems}

    def _dump_of(self, reader: str) -> tuple[dict, bytes] | None:
        """The maker's own dump of the settings the reader's device runs with (`device.dump`, a read; the Workshop asks for the bytes, the page never hands it
        any): ({sha256, format, name, media_type}, bytes), or None when the device has none. The bytes must hash to the sha256 the reader named."""
        try:
            reply = self._link(reader).call("device.dump", {"data": True})
        except seam.SeamError as e:
            raise ApiError(502, "reader_unreachable", f"the reader {reader} could not be reached for its settings dump: {e}") from None
        if "error" in reply:
            raise ApiError(502, "reader_error", f"the reader {reader} could not give its settings dump: {reply['error'].get('message', reply['error'])}")
        r = reply.get("result") or {}
        if not r.get("available"):
            return None
        try:
            data = base64.b64decode(r["data"], validate=True)
            ref = {k: r[k] for k in ("sha256", "format", "name", "media_type")}
            desk.check_dump_ref(ref)
        except (KeyError, ValueError, TypeError) as e:
            raise ApiError(502, "reader_error", f"the reader {reader} gave a settings dump the Workshop cannot read: {e}") from None
        if desk.sha256_hex(data) != ref["sha256"]:
            raise ApiError(502, "reader_error", f"the reader {reader}'s settings dump does not hash to the sha256 it named")
        return ref, data

    def save_preset(self, body) -> tuple[bool, dict]:
        """(created, preset): the settings of one model as a file named by the sha256 of its bytes; saving the same again is not a second file. With `reader`, the
        maker's own dump of the settings that reader's device runs with (R10) is asked of it and kept beside the preset, in `dumps/`, named by its own sha256."""
        if not isinstance(body, dict) or set(body) - {"sensor", "settings", "note", "reader"}:
            raise ApiError(400, "bad_request", "the body is {sensor, settings, note?, reader?}")
        try:
            desk.check_preset(body.get("sensor"), body.get("settings"), body.get("note"))
        except ValueError as e:
            raise ApiError(422, "invalid_preset", str(e)) from None
        pages, _ = self._pages()
        if body["sensor"] not in pages:
            raise ApiError(422, "invalid_preset", f"no sensor page {body['sensor']!r}")
        folder = self._presets_dir()
        dump = self._dump_of(body["reader"]) if body.get("reader") is not None else None
        ref = dump[0] if dump else None
        data = desk.preset_bytes(body["sensor"], body["settings"], body.get("note"), ref)
        sha = desk.sha256_hex(data)
        with self._write_lock:
            folder.mkdir(parents=True, exist_ok=True)
            if dump:
                (folder / "dumps").mkdir(exist_ok=True)
                kept = folder / "dumps" / desk.dump_file_name(ref)
                if not kept.exists():
                    desk.atomic_write(kept, dump[1])
            target = folder / f"{sha}.json"
            created = not target.exists()
            if created:
                desk.atomic_write(target, data)
        return created, {"sha256": sha, "sensor": body["sensor"], "settings": body["settings"], "note": body.get("note"), "maker_dump": ref}

    def close(self) -> None:
        self.stop_live()
        for link in self._links.values():
            link.close()

    # ---- the kinds ----
    def _probes(self) -> list:
        return [seam.probe(name, addr) for name, addr in self.readers.items()]

    def drivers(self) -> dict:
        readers = self._probes()
        for p in readers:
            p["drivers"], p["drivers_why"] = self._drivers_of(p)
        answered = sum(1 for p in readers if p["reachable"])
        return {"configured": bool(readers), "readers": readers, "kind_words": {k: {"short": v["short"], "icon": v["icon"]} for k, v in sensorpage.KIND_TABLE.items()},
                "summary": {"readers": len(readers), "answered": answered, "not_answering": len(readers) - answered, "devices": sum(len(p["devices"]) for p in readers if p["reachable"])},
                "note": None if readers else "no reader configured: the drivers are the reader's, not the Workshop's; start a reader and name it under `readers` in the installation file to see them"}

    def _drivers_of(self, probe: dict):
        """(the reader's own driver list, why not): the drivers are what the reader's environment registers, asked of it with `drivers.list` (a read), never read here."""
        if not probe["reachable"]:
            return None, probe["why"]
        try:
            listed = seam.ask(self.readers[probe["name"]], ("drivers.list",))["drivers.list"]
        except seam.SeamError as e:
            return None, f"this reader did not list its drivers ({e}); an older reader has no drivers.list"
        if not isinstance(listed, list):
            return None, f"this reader answered drivers.list with {listed!r}, not a list"
        return listed, None

    def _offered_now(self, kind: str, probes: list) -> dict:
        """Which running readers offer a stream of the kind now: not the kind's maturity (that is the kind table's), what is plugged in at this moment."""
        giving = [p["name"] for p in probes if p["reachable"] and kind in p["kinds"]]
        if giving:
            return {"value": True, "why": f"reader {', '.join(giving)} offers a {kind} stream", "readers": giving}
        if not probes:
            why = "no reader configured"
        elif not any(p["reachable"] for p in probes):
            why = "no configured reader answered"
        else:
            why = f"no configured reader offers a {kind} stream"
        return {"value": None, "why": f"unknown: {why}", "readers": []}

    def _kind_drivers(self, kind: str, pages: dict, listings: list) -> dict:
        """The drivers that read a kind (RFC-0046 section 3.7): those the running readers list (`drivers.list`) with `kind` among theirs, each with whether it is
        usable there (`status`: ok, sdk missing, refused, broken) and the readers that say so, and the drivers the catalog's models of this kind name that no
        running reader lists, as `not installed in any running reader`. `listings` is [(reader, drivers or None, why)]. In-process drivers are the repository's; the
        separate-program and generic ones (RFC-0046 BYO-5, BYO-6) are not built and so are none."""
        found: dict = {}
        for reader, drivers, _ in listings:
            for d in drivers or []:
                if kind in d.get("kinds", []):
                    e = found.setdefault(d["name"], {"name": d["name"], "hardware": d.get("hardware"), "readers": [], "status": d.get("status"), "detail": d.get("detail") or ""})
                    e["readers"].append({"reader": reader, "status": d.get("status"), "detail": d.get("detail") or ""})
                    if e["status"] != "ok" and d.get("status") == "ok":
                        e["status"], e["detail"] = "ok", ""
        for page in pages.values():
            name = page.get("driver")
            if name and kind in kinds_of(page) and name not in found:
                answered = [r for r, drivers, _ in listings if drivers is not None]
                found[name] = {"name": name, "hardware": None, "readers": [], "status": "not installed" if answered else "unknown",
                               "detail": "no running reader lists it" if answered else "no reader answered, so it is not known whether it is installed"}
        return {"drivers": sorted(found.values(), key=lambda e: e["name"]),
                "drivers_why": None if any(d is not None for _, d, _ in listings) else ("no reader configured" if not listings else "no configured reader answered")}

    def kinds(self, owned: bool = False) -> dict:
        pages, problems, labels = self._read()
        rows = self._unit_rows(pages)
        probes = self._probes()
        listings = [(p["name"], *self._drivers_of(p)) for p in probes]
        out = []
        for kind in sorted(sensorpage.SENSOR_KINDS):
            mine = [r for r in rows if kind in r["kinds"]]
            of_kind = [p for p in pages.values() if kind in kinds_of(p)]
            if owned and not mine:
                continue
            table = sensorpage.KIND_TABLE[kind]
            out.append({
                "kind": kind, "short": table["short"], "icon": table["icon"], "meaning": table["meaning"], "in_runfile": table["in_runfile"],
                # the maturity is the kind table's own, set by what the repository carries for the kind: no column reads a page, so a draft raises none
                # (RFC-0046 amendment A4; a column that ever counts pages counts the verified ones)
                "maturity": table["maturity"], "offered_now": self._offered_now(kind, probes),
                "parts": {part: table[part] for part in ("message", "viewer_panel", "simulator_adapter", "benches", "conformance_test")},
                **self._kind_drivers(kind, pages, listings),
                "models": [{"catalog": labels[p["id"]], "id": p["id"], "name": p["name"], "maker": p["maker"], "driver": p.get("driver"), "stage": stage_of(p), "status": p["status"], "badge": PAGE_BADGE[p["status"]]}
                           for p in pages.values() if kind in kinds_of(p)],
                "units": [{"label": r["label"], "sensor": r["sensor"], "status": r["status"], "badge": r["badge"]} for r in mine],
                "counts": {"models": len(of_kind), "verified": sum(1 for p in of_kind if p["status"] == "verified"), "units": len(mine)}})
        return {"kinds": out, "owned_only": owned, "problems": problems}


def _list(v) -> list:
    return v if isinstance(v, list) else []


def _dict(v) -> dict:
    return v if isinstance(v, dict) else {}
