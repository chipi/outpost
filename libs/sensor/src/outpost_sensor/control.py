"""The control seam: JSON-RPC 2.0 over TCP, one JSON object per line (RFC-0033 section 3.1), on
loopback. One connection at a time holds the controller; start, stop and settings need it, reads and
a connection's own stats region do not (ADR-0042 decisions 6 and 7). Errors follow RFC-0033 section
3.2: -32700, -32600, -32601, -32603, and -32000 for a refusal, its reason in `data.code`."""

import base64
import json
import logging
import socketserver
import threading
import uuid
from importlib.metadata import version

from outpost_sensor import CONTRACT, PROTOCOL, registry
from outpost_sensor.device import DeviceError, base_kind, canonical_bytes, canonical_hash
from outpost_sensor.lease import CONTROLLER_METHODS, GateLease, LeaseRefused
from outpost_sensor.net import LOOPBACK, require_loopback, require_port
from outpost_sensor.reader import Reader, Region
from outpost_sensor.recorder import Refused
from outpost_sensor.vocabulary import VocabularyError, terms_for


log = logging.getLogger("outpost_sensor")


class RpcError(Exception):
    def __init__(self, code: int, message: str, data=None):
        super().__init__(message)
        self.code, self.data = code, data


def refusal(code: str, message: str) -> RpcError:
    return RpcError(-32000, message, {"code": code})


def _need(params: dict, key: str, kind: type):
    value = params.get(key)
    if not isinstance(value, kind) or isinstance(value, bool):
        raise RpcError(-32602, f"param {key!r} must be {kind.__name__}")
    return value


class _Session:
    """What the server knows of one connection: its id (the one its stats region is published under)."""

    def __init__(self, ident: int):
        self.id = ident


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True  # a restart does not wait out TIME_WAIT; set here, not on the standard class every other server in the process shares


class ControlServer:
    def __init__(self, reader: Reader, port: int, host: str = LOOPBACK, lease: GateLease | None = None):
        require_loopback(host)
        require_port(port)
        self.reader = reader
        self.lease = lease      # `serve --gate`: on a robot, the controller's methods need the Workshop to hold the gate's lease (lease.py); None: the desk's rule, as before
        self._controller: int | None = None
        self._lock = threading.Lock()
        self._next_id = 1
        self._sockets: set = set()
        outer = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                outer._serve(self)

        self._server = _Server((host, port), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, name="control", daemon=True)
        self._thread.start()

    @property
    def port(self) -> int:
        return self._server.server_address[1]

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        with self._lock:
            for sock in list(self._sockets):
                try:
                    sock.close()
                except OSError:
                    pass

    def _serve(self, handler) -> None:
        with self._lock:
            session = _Session(self._next_id)
            self._next_id += 1
            self._sockets.add(handler.connection)
        try:
            for line in handler.rfile:
                reply = self._answer(line, session)
                if reply is not None:
                    handler.wfile.write(json.dumps(reply, separators=(",", ":")).encode() + b"\n")
                    handler.wfile.flush()
        except OSError:
            pass
        finally:
            with self._lock:
                self._sockets.discard(handler.connection)
                if self._controller == session.id:
                    self.reader.revert_settings()  # under the lock: nobody can acquire and apply before the old values are back
                    self._controller = None
            self.reader.clear_region(session.id)

    def _answer(self, line: bytes, session: _Session):
        ident = None
        try:
            try:
                call = json.loads(line)
            except ValueError:
                raise RpcError(-32700, "not JSON") from None
            if not isinstance(call, dict) or not isinstance(call.get("method"), str):
                raise RpcError(-32600, "not a request object with a method")
            ident = call.get("id")
            params = call.get("params", {})
            if not isinstance(params, dict):
                raise RpcError(-32600, "params must be an object")
            result = self._call(call["method"], params, session)
        except RpcError as exc:
            error = {"code": exc.code, "message": str(exc)}
            if exc.data is not None:
                error["data"] = exc.data
            return {"jsonrpc": "2.0", "id": ident, "error": error}
        except DeviceError as exc:
            return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32000, "message": str(exc), "data": {"code": "device_error"}}}
        except Exception as exc:
            # what raised is for the reader's log, not for a client: a repr can carry a path or a device's own words
            ref = uuid.uuid4().hex[:8]
            log.error("control call failed (ref %s): %r", ref, exc, exc_info=True)
            return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32603, "message": f"internal error (ref {ref}; the reader's log has the detail)", "data": {"ref": ref}}}
        return None if "id" not in call else {"jsonrpc": "2.0", "id": ident, "result": result}

    def _hold(self, session: _Session) -> None:
        with self._lock:
            if self._controller != session.id:
                raise refusal("not_controller", "this call needs the controller: call controller.acquire")

    def _check_settings(self, wanted: dict) -> None:
        """Refuse -32602 naming the setting and why, before the not-built refusal: a client learns now that its call is wrong."""
        declared = {s.name: s for s in self.reader.settings}
        for name, value in wanted.items():
            if name not in declared:
                raise RpcError(-32602, f"no setting {name!r}; the device declares {sorted(declared)}", {"setting": name})
            try:
                declared[name].check(value)
            except ValueError as exc:
                raise RpcError(-32602, str(exc), {"setting": name}) from None

    def _record(self, method: str, params: dict):
        rec = self.reader.recorder
        try:
            if method == "record.status":
                return rec.status()
            if method == "record.list":
                return {"folder": str(rec.folder), "recordings": rec.list()}
            if method == "record.stop":
                return rec.stop()
            if method == "snapshot":
                return rec.snapshot(params.get("streams"), params.get("run"))
            return rec.start(params.get("streams"), params.get("max_s"), params.get("decimate_hz"), params.get("note"), params.get("run"))
        except ValueError as exc:
            raise RpcError(-32602, str(exc)) from None
        except Refused as exc:
            raise refusal(exc.code, str(exc)) from None

    def _call(self, method: str, params: dict, session: _Session):
        r = self.reader
        if self.lease is not None and method in CONTROLLER_METHODS:
            try:
                self.lease.check()
            except LeaseRefused as exc:
                raise refusal(exc.code, str(exc)) from None
        if method == "hello":
            return {"protocol": PROTOCOL, "contract": CONTRACT, "version": version("outpost-sensor")}
        if method == "devices.list":
            found_by = r.device.found_by
            return [{"identity": r.identity.to_dict(), "link": r.link.to_dict(), "name": r.name, "ws_port": r.ws_port, **({"found_by": found_by} if found_by else {})}]
        if method == "device.identity":
            return r.identity.to_dict()
        if method == "device.link":
            return r.link.to_dict()
        if method == "device.capabilities":
            return r.current_capabilities()
        if method == "device.dump":
            # the maker's own dump of the settings in force, read-only: with `data: true` its bytes (base64) as well, for a file kept beside a preset
            dump = r.current_dump()
            if dump is None:
                return {"available": False}
            return {"available": True, "format": dump.format, "name": dump.name, "media_type": dump.media_type, "sha256": dump.sha256, "size": len(dump.data),
                    **({"data": base64.b64encode(dump.data).decode()} if params.get("data") is True else {})}
        if method == "device.origins":
            return r.current_capability_origins()
        if method == "device.settings":
            return [s.to_dict() for s in r.current_settings()]
        if method == "calibration.read":
            return {"calibration": r.calibration, "sha256": r.calibration_sha256}
        if method == "calibration.file":
            # the calibration as a file (RFC-0046 section 3.5: the factory calibration saved with the unit, named by its sha256), a read, not a stream; its hash is of its bytes, so of `{}` for a device with none (`calibration.read` gives none then)
            data = canonical_bytes(r.calibration)
            return {"name": f"{r.identity.serial}-calibration.json", "media_type": "application/json", "sha256": canonical_hash(r.calibration), "size": len(data),
                    "data": base64.b64encode(data).decode()}
        if method == "streams.list":
            return {"offered": [m.to_dict() for m in r.modes.values()], "available": {n: [m.to_dict() for m in ms] for n, ms in r.available.items()},
                    "active": r.active(), "refused": dict(r.refused), "fault": r.fault, "telemetry": r.device.telemetry()}
        if method == "drivers.list":
            # the drivers this reader's own environment registers, usable or not: what a page shows instead of guessing at the reader's installation
            entries = sorted(registry.discover().values(), key=lambda e: e.name)
            return [{"name": e.name, "status": e.status, "detail": e.detail, "api": e.driver.api if e.driver else None,
                     "kinds": list(e.driver.kinds) if e.driver else [], "hardware": e.driver.hardware if e.driver else None} for e in entries]
        if method == "vocabulary.terms":
            # the meaning of every term a driver of these kinds may declare (the device's own kinds when none are named): what a page shows
            # beside a setting that names a term, read from the vocabulary and never written into a page
            kinds = params.get("kinds", sorted({base_kind(m.kind) for m in r.modes.values()}))
            if not (isinstance(kinds, list) and all(isinstance(k, str) for k in kinds)):
                raise RpcError(-32602, "param 'kinds' must be a list of kind names")
            try:
                terms = terms_for(kinds)
            except VocabularyError as exc:
                raise RpcError(-32602, str(exc)) from None
            return {name: [{"type": t.type, "meaning": t.meaning, "values": list(t.values), "unit": t.unit} for t in defs] for name, defs in terms.items()}
        if method == "stats.region":
            if params.get("clear"):
                r.clear_region(session.id)
            else:
                r.set_region(session.id, Region(_need(params, "stream", str), *(_need(params, k, int) for k in ("x0", "y0", "x1", "y1"))))
            return {"id": session.id}
        if method == "stats.hold":
            return r.hold(session.id)
        if method == "stats.release":
            r.release_hold(session.id)
            return {"held": False}
        if method == "stats.compare":
            return r.compare(session.id)
        if method == "controller.acquire":
            with self._lock:
                if self._controller not in (None, session.id):
                    raise refusal("held", "another client holds the controller")
                self._controller = session.id
            return {"controller": True}
        if method == "controller.release":
            with self._lock:
                if self._controller == session.id:
                    r.revert_settings()
                    self._controller = None
            return {"controller": False}
        if method in ("record.status", "record.list"):
            return self._record(method, params)
        if method in ("record.start", "record.stop", "snapshot"):
            self._hold(session)
            return self._record(method, params)
        if method in ("streams.start", "streams.stop", "settings.apply"):
            self._hold(session)
            if method == "streams.start":
                names = params.get("names")
                if not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names):
                    raise RpcError(-32602, "param 'names' must be a non-empty list of stream names")
                modes = params.get("modes")
                if modes is not None and not (isinstance(modes, dict) and all(isinstance(k, str) and isinstance(v, dict) for k, v in modes.items())):
                    raise RpcError(-32602, "param 'modes' must be an object of stream name to {width, height, fps, encoding?}")
                return {"active": r.start_streams(names, modes)}
            if method == "streams.stop":
                names = params.get("names")
                if names is not None and not (isinstance(names, list) and all(isinstance(n, str) for n in names)):
                    raise RpcError(-32602, "param 'names' must be a list of stream names")
                return {"active": r.stop_streams(names)}
            wanted = _need(params, "settings", dict)
            self._check_settings(wanted)
            r.apply_settings(wanted)
            return {"settings": [s.to_dict() for s in r.current_settings()]}
        raise RpcError(-32601, f"no method {method!r}")
