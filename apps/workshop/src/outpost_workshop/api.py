"""What the Workshop's API answers (contract 1, apps/workshop/CONTRACT.md): plain functions from the sensors folder, the units file and the
configured readers to JSON-ready values. Everything is read at the request, so a page added to the folder shows without a restart; nothing
here is stored, and a page never recomputes any of it (ADR-0005)."""
import copy
import json
import threading
from importlib import metadata
from pathlib import Path

from . import desk, seam, sensorpage, units
from .desk import draft_unit, model_matches, stale_check, today

CONTRACT = 1
# RFC-0042 section 3.4: the eight onboarding stages. Only the first can be reached today: the rest need sessions, adapters and benches.
STAGES = ("listed", "modelled", "sensitivity", "live baseline", "fitted", "confirmed", "settings", "in use")
STATUS_BADGE = {"ok": "ok", "unsure": "warn", "broken": "error"}  # a unit's status as the shared status vocabulary (libs/web/status.js)
DRIVER_GROUP = "outpost_sensor.drivers"
OWN_DISTRIBUTION = "outpost-sensor"
RECORDED_WHY = "a reader records a unit's streams to its own recordings folder (listed on the unit's page), but a recording is not yet a session (V5b), so no kind counts as recorded"
SIMULATED_WHY = "no simulator adapter for any sensor kind yet (RFC-0042 section 3.6 describes libs/sensorsim; it does not exist)"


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


class Workshop:
    def __init__(self, sensors: Path, units_file: Path, readers: dict | None = None, state: Path | None = None, ws_ports: dict | None = None):
        self.sensors, self.units_file, self.readers = Path(sensors), Path(units_file), dict(readers or {})
        self.state = Path(state) if state is not None else None  # presets only; the units file is --units
        self.ws_ports = dict(ws_ports or {})  # the readers' browser faces, from --reader NAME=HOST:PORT/WSPORT
        self._links = {name: seam.ReaderLink(addr) for name, addr in self.readers.items()}
        self._write_lock = threading.Lock()

    # ---- the catalog ----
    def _summary(self, page: dict) -> dict:
        return {"id": page["id"], "name": page["name"], "maker": page["maker"], "kinds": kinds_of(page), "driver": page.get("driver"),
                "match": page.get("match"), "stage": stage_of(page), "revision": page["revision"], "facts": len(page["facts"])}

    def sensors_list(self) -> dict:
        pages, problems = load_pages(self.sensors)
        return {"sensors": [self._summary(p) for p in pages.values()], "problems": problems}

    def sensor(self, sid: str) -> dict:
        pages, problems = load_pages(self.sensors)
        if sid not in pages:
            why = next((p["reason"] for p in problems if p["folder"] == sid), None)
            raise ApiError(404, "not_found", f"no sensor page {sid!r}" + (f": its page is refused: {why}" if why else f" (the pages are {sorted(pages)})"))
        rows = [u["label"] for u in self._unit_rows(pages) if u["sensor"] == sid]
        return {"sensor": pages[sid], "stage": stage_of(pages[sid]), "kinds": kinds_of(pages[sid]), "units": rows}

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
                "kinds": kinds_of(page) if page else [], "where_kind": kind, "where": text, "since": d.get("since"), "status": status,
                "badge": "alert" if problems else STATUS_BADGE.get(status, "unknown"), "serial": d.get("serial"), "firmware": d.get("firmware"),
                "problems": problems, "_record": u})
        return rows

    def units_list(self, query: dict | None = None) -> dict:
        """The units, filtered by `q` (a word of the label, sensor, maker, serial or place) and the facets `kind`, `maker`, `where` (its kind)
        and `status`; the facet counts are over all the units, so a facet that would empty the list still shows what it would hold."""
        q = query or {}
        pages, _ = load_pages(self.sensors)
        rows = self._unit_rows(pages)
        facets = {"kind": {}, "maker": {}, "where": {}, "status": {}}
        for r in rows:
            for k in r["kinds"]:
                facets["kind"][k] = facets["kind"].get(k, 0) + 1
            for f, v in (("maker", r["maker"]), ("where", r["where_kind"]), ("status", r["status"])):
                if v is not None:
                    facets[f][v] = facets[f].get(v, 0) + 1
        words = (q.get("q") or "").lower().split()

        def keep(r):
            hay = " ".join(str(r[k] or "") for k in ("label", "sensor", "sensor_name", "maker", "serial", "where")).lower()
            return (all(w in hay for w in words) and (not q.get("kind") or q["kind"] in r["kinds"]) and (not q.get("maker") or q["maker"] == r["maker"])
                    and (not q.get("where") or q["where"] == r["where_kind"]) and (not q.get("status") or q["status"] == r["status"]))

        shown = [{k: v for k, v in r.items() if k != "_record"} for r in rows if keep(r)]
        return {"units": shown, "total": len(rows), "facets": {k: dict(sorted(v.items())) for k, v in facets.items()}}

    def unit(self, label: str) -> dict:
        pages, _ = load_pages(self.sensors)
        for r in self._unit_rows(pages):
            if r["label"] == label:
                record = r.pop("_record")
                rec = record if isinstance(record, dict) else {}
                history = [{"at": h.get("at"), "where": where_of(h.get("where"))[1], "by": h.get("by")} for h in _list(rec.get("history")) if isinstance(h, dict)]
                calibration = [{"name": n, "value": c.get("value"), "evidence": len(_list(c.get("evidence")))}
                               for n, c in _dict(rec.get("calibration")).items() if isinstance(c, dict)]
                return {"unit": r, "record": record, "history": history, "calibration": calibration}
        raise ApiError(404, "not_found", f"no unit {label!r} in {self.units_file}")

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
        try:
            reply = link.call(request["method"], params)
        except seam.SeamError as e:
            raise ApiError(502, "reader_unreachable", f"the reader {name} could not be reached: {e}") from None
        return {"jsonrpc": "2.0", "id": request.get("id"), **{k: v for k, v in reply.items() if k in ("result", "error")}}

    def recording(self, name: str, file: str, range_header: str | None) -> tuple[int, dict, int, object]:
        """(status, headers, length, chunks) of a reader's recording, or of the byte range asked for: the viewer's file source reads it by ranges.
        The bytes come through the reader's `record.read`, a piece at a time, so the Workshop never opens a reader's disk, never holds a whole
        recording, and a page can write nothing here."""
        self._link(name)
        try:
            size, rng, length, chunks = seam.open_recording(self.readers[name], file, range_header)
            lead = next(chunks, b"")  # the first piece is read before the status line, so a reader that fails is still a 502
        except seam.RangeNotSatisfiable as e:
            return 416, {"Content-Range": f"bytes */{e.size}"}, 0, (b for b in ())
        except LookupError as e:
            raise ApiError(404, "not_found", f"{file}: {e}") from None
        except seam.SeamError as e:
            raise ApiError(502, "reader_unreachable", f"the reader {name} could not be reached: {e}") from None
        headers = {"Accept-Ranges": "bytes"}
        if rng:
            headers["Content-Range"] = f"bytes {rng[0]}-{rng[1]}/{size}"

        def body():
            try:
                yield lead
                yield from chunks
            finally:
                chunks.close()  # the reader's connection, when the client goes away mid-way too

        return (206 if rng else 200), headers, length, body()

    def _calibration_hash(self, name: str) -> str | None:
        try:
            return (seam.ask(self.readers[name], ("calibration.read",))["calibration.read"] or {}).get("sha256")
        except seam.SeamError:
            return None

    def _ws_url(self, name: str, device: dict) -> str | None:
        port = self.ws_ports.get(name) or device.get("ws_port")
        return f"ws://{self.readers[name][0]}:{port}" if port else None

    def live(self, label: str) -> dict:
        """The reader that has this unit, matched by serial, with the stale check of the unit against that device; or why no reader has it.
        A stale unit is still live: the check never blocks the view."""
        record = self.unit(label)["record"]
        serial = record.get("serial") if isinstance(record, dict) else None
        seen = []
        for p in self._probes():
            if not p["reachable"]:
                seen.append(f"reader {p['name']}: {p['why']}")
                continue
            for d in p["devices"]:
                ident = d.get("identity") or {}
                if serial and ident.get("serial") == serial:
                    sha = self._calibration_hash(p["name"])
                    return {"label": label, "reader": {"name": p["name"], "ws": self._ws_url(p["name"], d), "rpc": f"/api/v1/readers/{p['name']}/rpc",
                                                       "recordings": f"/api/v1/readers/{p['name']}/recordings", "device": d},
                            "why": None, "stale": stale_check(record, ident, sha)}
            seen.append(f"reader {p['name']} has {', '.join(str((d.get('identity') or {}).get('serial')) for d in p['devices']) or 'no device'}")
        if not serial:
            why = "the unit record has no serial, so no device can be matched to it"
        elif not self.readers:
            why = "no reader configured (start the Workshop with --reader NAME=HOST:PORT/WSPORT)"
        else:
            why = f"no reader has a device with serial {serial}: " + "; ".join(seen)
        return {"label": label, "reader": None, "why": why, "stale": None}

    # ---- plug it in (RFC-0046 section 3.5) ----
    def discover(self) -> dict:
        """Every configured reader's devices against the units file and the catalog: the four offers. It writes nothing; accepting an offer is a
        POST of the operator's own, and no offer touches a robot profile or a sensor page."""
        pages, _ = load_pages(self.sensors)
        rows = self._unit_rows(pages)
        by_serial = {r["serial"]: r for r in rows if r["serial"]}
        probes = self._probes()
        offers = []
        for p in probes:
            for d in p["devices"] if p["reachable"] else []:
                ident = d.get("identity") or {}
                base = {"reader": p["name"], "device": d}
                row = by_serial.get(ident.get("serial"))
                if row is not None:
                    sha = self._calibration_hash(p["name"])
                    offers.append({**base, "offer": "known_unit", "unit": row["label"], "stale": stale_check(row["_record"], ident, sha),
                                   "summary": f"{row['label']} is in the inventory; nothing to add"})
                    continue
                page = next((pg for pg in pages.values() if model_matches(pg, ident)), None)
                if page is not None:
                    sha = self._calibration_hash(p["name"])
                    offers.append({**base, "offer": "new_unit", "sensor": {"id": page["id"], "name": page["name"]}, "draft": draft_unit(page, p["name"], d, sha),
                                   "needs": ["label", "where"], "summary": f"a new {page['name']}: give it a label and say where it is"})
                    continue
                offers.append({**base, "offer": "new_model", "agent": False,
                               "summary": f"{ident.get('maker')} {ident.get('model')} is read by an installed driver and has no catalog page",
                               "steps": ["Add sensors/<id>/sensor.json for this model (RFC-0043 section 3.2), each fact with a quote and a link to the maker's document.",
                                         f"Give it `driver` (the reader's driver) and `match.model` \"{ident.get('model')}\" so a device is recognised as it.",
                                         "Plug it in again: the Workshop will then offer the unit.",
                                         "Not built in this step: the Workshop drafts no page and calls no agent; the steps are the manual way (RFC-0046 section 3.5 describes the agent's)."]})
        if not offers:
            installed = self._installed()
            how = "Start a reader with the camera plugged in: outpost-sensor serve --device DRIVER --name NAME --control-port CONTROL --ws-port WS; then start the Workshop with --reader NAME=127.0.0.1:CONTROL/WS."
            offers.append({"offer": "nothing", "readers": [{k: p[k] for k in ("name", "address", "reachable", "why")} for p in probes], "installed": installed, "how": how,
                           "summary": "no reader sees a device" if probes else "no reader is configured"})
        return {"offers": offers, "readers": [{k: p[k] for k in ("name", "address", "reachable", "why")} | {"devices": len(p["devices"])} for p in probes]}

    def add_unit(self, body) -> dict:
        """Accept a new unit: the Workshop's one write besides presets. The record is checked with the units schema and the catalog, a label or
        serial already in the file is refused, a history entry (at, where, by the operator) is appended, and the file is replaced atomically."""
        if not (isinstance(body, dict) and set(body) == {"label", "unit"} and isinstance(body["label"], str) and isinstance(body["unit"], dict)):
            raise ApiError(400, "bad_request", "the body is {label, unit}: a label and the unit's record")
        label, record = body["label"].strip(), dict(body["unit"])
        pages, _ = load_pages(self.sensors)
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
            pages, _ = load_pages(self.sensors)
            try:
                units.validate_units({label: record}, "unit", sensor_ids=set(pages))
            except ValueError as e:
                raise ApiError(422, "invalid_unit", str(e)) from None
            desk.atomic_write(self.units_file, desk.units_bytes({**existing, label: record}))
        return {**self.unit(label), "recorded": changes}

    # ---- presets: settings saved by checksum, in the state folder, never in a profile ----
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
            except (OSError, ValueError, AttributeError) as e:
                problems.append({"file": f.name, "reason": str(e)})
                continue
            if sensor is None or body["sensor"] == sensor:
                out.append({"sha256": f.stem, "sensor": body["sensor"], "settings": body["settings"], "note": body.get("note")})
        return {"presets": out, "problems": problems}

    def save_preset(self, body) -> tuple[bool, dict]:
        """(created, preset): the settings of one model as a file named by the sha256 of its bytes; saving the same again is not a second file."""
        if not isinstance(body, dict) or set(body) - {"sensor", "settings", "note"}:
            raise ApiError(400, "bad_request", "the body is {sensor, settings, note?}")
        try:
            desk.check_preset(body.get("sensor"), body.get("settings"), body.get("note"))
        except ValueError as e:
            raise ApiError(422, "invalid_preset", str(e)) from None
        pages, _ = load_pages(self.sensors)
        if body["sensor"] not in pages:
            raise ApiError(422, "invalid_preset", f"no sensor page {body['sensor']!r}")
        data = desk.preset_bytes(body["sensor"], body["settings"], body.get("note"))
        sha = desk.sha256_hex(data)
        folder = self._presets_dir()
        with self._write_lock:
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / f"{sha}.json"
            created = not target.exists()
            if created:
                desk.atomic_write(target, data)
        return created, {"sha256": sha, "sensor": body["sensor"], "settings": body["settings"], "note": body.get("note")}

    def close(self) -> None:
        for link in self._links.values():
            link.close()

    # ---- the kinds ----
    def _installed(self) -> dict:
        """The drivers the `outpost-sensor` distribution registers, from its entry points: names only. A driver's kinds are declared in its
        class, and loading it would import outpost_sensor, which the Workshop does not do."""
        try:
            eps = [ep for ep in metadata.entry_points(group=DRIVER_GROUP)
                   if (getattr(getattr(ep, "dist", None), "name", "") or "").lower().replace("_", "-") == OWN_DISTRIBUTION]
        except Exception as e:  # a broken metadata folder is an environment fault, not an answer
            return {"installed": None, "drivers": [], "why": f"the installed packages could not be read: {e}"}
        if not eps:
            return {"installed": False, "drivers": [], "why": f"the {OWN_DISTRIBUTION} distribution is not installed in the Workshop's environment (it need not be: a reader is a separate program)"}
        return {"installed": True, "drivers": sorted(ep.name for ep in eps), "why": None}

    def _probes(self) -> list:
        return [seam.probe(name, addr) for name, addr in self.readers.items()]

    def drivers(self) -> dict:
        readers = self._probes()
        return {"configured": bool(readers), "note": None if readers else "no reader configured (start the Workshop with --reader NAME=HOST:PORT)",
                "readers": readers, "installed": self._installed()}

    def _live(self, kind: str, probes: list, installed: dict) -> dict:
        giving = [p["name"] for p in probes if p["reachable"] and kind in p["kinds"]]
        if giving:
            return {"value": True, "why": f"reader {', '.join(giving)} offers a {kind} stream"}
        if not probes:
            why = "no reader configured"
        elif not any(p["reachable"] for p in probes):
            why = "no configured reader answered"
        else:
            why = f"no configured reader offers a {kind} stream"
        if installed["installed"]:
            why += f"; the installed drivers ({', '.join(installed['drivers'])}) declare their kinds in code, which the Workshop does not import"
        return {"value": None, "why": f"unknown: {why}"}

    def _benched(self, kind: str) -> dict:
        folder = self.sensors / "benches" / kind
        if folder.is_dir() and any(folder.glob("*.json")):
            return {"value": True, "why": f"{folder.name}: bench files in {folder}"}
        return {"value": False, "why": f"no bench file in {folder}"}

    def kinds(self, owned: bool = False) -> dict:
        pages, problems = load_pages(self.sensors)
        rows = self._unit_rows(pages)
        probes = self._probes()
        installed = self._installed()
        out = []
        for kind in sorted(sensorpage.SENSOR_KINDS):
            mine = [r for r in rows if kind in r["kinds"]]
            if owned and not mine:
                continue
            out.append({
                "kind": kind,
                "maturity": {"live": self._live(kind, probes, installed), "recorded": {"value": False, "why": RECORDED_WHY},
                             "simulated": {"value": False, "why": SIMULATED_WHY}, "benched": self._benched(kind)},
                "models": [{"id": p["id"], "name": p["name"], "maker": p["maker"], "driver": p.get("driver"), "stage": stage_of(p)} for p in pages.values() if kind in kinds_of(p)],
                "units": [{"label": r["label"], "sensor": r["sensor"], "status": r["status"], "badge": r["badge"]} for r in mine]})
        return {"kinds": out, "owned_only": owned, "problems": problems}


def _list(v) -> list:
    return v if isinstance(v, list) else []


def _dict(v) -> dict:
    return v if isinstance(v, dict) else {}
