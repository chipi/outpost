"""nxt-web's gate socket (RFC-0033 gap 4, RFC-0003 §2.1, RFC-0017): the robot's interface as JSON-RPC 2.0, one object per line, over
TCP, in the gate's protocol (`robotgate.PROTOCOL`). The HTTP API stays beside it for nxt-web's own page; both front the same
Controller, so there is one lock, one deadman and one STOP, and a lease taken over one transport refuses the other.

A lease belongs to the connection that acquired it and ends with it (RFC-0017 §3.4): the connection holds the lease's session id, as the
HTTP client does, so the rules are the lease's own. The server, the lease and the error table are outpost_gate's, the same the EV3's
gate serves with; a refusal the lease means is -32000 with `data {gate: <code>, protocol}`, as robotgate's GateError says it.

| method | lease | answers |
| --- | --- | --- |
| `hello {client}` | no | `{name, version, protocol}` |
| `gate.who` | no | `{protocol, holder, lease_id, since?, expires_in_s?}` |
| `gate.acquire`, `gate.takeover` | | `{protocol, lease_id, expires_in_s}` |
| `gate.keepalive` | yes | the same |
| `gate.release` | yes | `{protocol, ok}` |
| `robot.move {left, right}` | yes | `{ok}`: the tracks in percent, -100 to 100 |
| `robot.stop` | no | `{ok, confirmed, errors}` |
| `robot.state` | no | what `/api/status` gives |
| `robot.health` | no | `{ok, error, battery_mv, link, link_detail}` |
| `robot.record.start`, `robot.record.stop` | no | `{ok, recording, already?}` |
| `robot.diagnostics` | no | what `/api/diagnostics` gives |"""

from importlib import metadata

from outpost_gate import Conn, UnknownMethod, gate_method, hello

NAME = "nxt-web"


def _version() -> str:
    try:
        return metadata.version("nxt-web")
    except metadata.PackageNotFoundError:
        return "0"


class Gate:
    """The robot's methods, over a Controller; hello and gate.* are outpost_gate's. One per server (`Server.attach`); `call` is what
    `outpost_gate.answer` runs for a connection."""

    def __init__(self, controller):
        self.c = controller

    def disconnect(self, session: str | None) -> None:
        self.c.lock.disconnect(session)

    def call(self, conn: Conn, method: str, params: dict):
        c = self.c
        if method == "hello":
            return hello(conn, params, NAME, _version())
        if method.startswith("gate."):
            return gate_method(c.lock, conn, method, c.event)
        if method == "robot.move":
            c.lock.check(conn.session, method)
            c.drive(int(params.get("left", 0)), int(params.get("right", 0)))
            return {"ok": True}
        if method == "robot.stop":
            return self._stop(conn)
        if method == "robot.state":
            return c.status()
        if method == "robot.health":
            st = c.status()
            return {"ok": bool(st["connected"]), "error": st.get("error"), "battery_mv": st.get("battery_mv"),
                    "link": st.get("link"), "link_detail": st.get("link_detail")}
        if method == "robot.record.start":
            already = c.recorder.recording is not None       # whoever started it stops it: Mission Control only ends its own
            name = c.recorder.start()["name"]
            c.event("record start")
            return {"ok": True, "already": already, "recording": name}
        if method == "robot.record.stop":
            done = c.recorder.stop()
            c.event("record stop")
            return {"ok": True, "recording": done and done["name"]}
        if method == "robot.diagnostics":
            return c.diagnostics()
        raise UnknownMethod(method)

    def _stop(self, conn: Conn) -> dict:
        """STOP is never refused: it ends the lease, and a brick that does not answer is `confirmed: false` with the reason."""
        errors = []
        try:
            self.c.stop(conn.name)
        except Exception as exc:                                   # noqa: BLE001 - the lease is ended; say what the brick did
            errors.append(f"{type(exc).__name__}: {exc}")
        self.c.event("stop", ok=not errors, client=conn.name, **({"error": errors[0]} if errors else {}))
        return {"ok": True, "confirmed": not errors, "errors": errors}
