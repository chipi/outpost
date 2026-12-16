"""What the Workshop's API answers (contract 1, apps/workshop/CONTRACT.md): plain functions from the sensors folder, the units file and the
configured readers to JSON-ready values. Everything is read at the request, so a page added to the folder shows without a restart; nothing
here is stored, and a page never recomputes any of it (ADR-0005)."""
import json
from importlib import metadata
from pathlib import Path

from . import seam, sensorpage, units

CONTRACT = 1
# RFC-0042 section 3.4: the eight onboarding stages. Only the first can be reached today: the rest need sessions, adapters and benches.
STAGES = ("listed", "modelled", "sensitivity", "live baseline", "fitted", "confirmed", "settings", "in use")
STATUS_BADGE = {"ok": "ok", "unsure": "warn", "broken": "error"}  # a unit's status as the shared status vocabulary (libs/web/status.js)
DRIVER_GROUP = "outpost_sensor.drivers"
OWN_DISTRIBUTION = "outpost-sensor"
RECORDED_WHY = "nothing records a stream yet (the reader's recorder is step V5a)"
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
    def __init__(self, sensors: Path, units_file: Path, readers: dict | None = None):
        self.sensors, self.units_file, self.readers = Path(sensors), Path(units_file), dict(readers or {})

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
