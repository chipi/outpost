"""A client of the sensor reader's control seam (libs/sensor/CONTRACT.md), written from that document: JSON-RPC 2.0 over TCP, one JSON
object per line. The Workshop imports nothing of the repository's, so this speaks the wire and no more. V4a only reads: `hello`,
`devices.list`, `streams.list` need no controller, and each question opens its own short connection, so the Workshop never holds one."""
import ipaddress
import json
import re
import socket

NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")


class SeamError(Exception):
    """The reader could not be asked, or answered an error; the message says which."""


def require_loopback(host: str) -> str:
    try:
        ok = ipaddress.ip_address(host).is_loopback
    except ValueError:
        ok = host == "localhost"
    if not ok:
        raise ValueError(f"refusing {host!r}: the Workshop and the readers it asks are on loopback only (the remote entrance is not built, ADR-0042 decisions 4 and 5)")
    return host


def parse_readers(spec: str) -> dict:
    """`NAME=HOST:PORT,NAME=HOST:PORT` to {name: (host, port)}; a name twice, a port out of range or a host that is not loopback is refused."""
    out = {}
    for part in filter(None, (s.strip() for s in spec.split(","))):
        name, eq, address = part.partition("=")
        host, sep, port = address.rpartition(":")
        if not (eq and sep and NAME.match(name) and port.isdigit() and 1 <= int(port) <= 65535):
            raise ValueError(f"--reader wants NAME=HOST:PORT (a name of lower-case letters, digits and hyphens; a port from 1 to 65535), got {part!r}")
        if name in out:
            raise ValueError(f"--reader names {name!r} twice")
        out[name] = (require_loopback(host), int(port))
    return out


def ask(address, methods, timeout: float = 1.5) -> dict:
    """{method: result} for each method, over one connection. Raises SeamError."""
    answers = {}
    try:
        with socket.create_connection(address, timeout=timeout) as sock, sock.makefile("rwb") as f:
            for i, method in enumerate(methods, 1):
                f.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": method}).encode() + b"\n")
                f.flush()
                line = f.readline()
                if not line:
                    raise SeamError(f"the reader closed the connection before answering {method}")
                reply = json.loads(line)
                if "error" in reply:
                    raise SeamError(f"{method}: {reply['error'].get('message', reply['error'])}")
                answers[method] = reply.get("result")
    except (OSError, ValueError) as e:  # a refused or timed-out connection, or a line that is not JSON
        raise SeamError(f"{address[0]}:{address[1]}: {e}") from None
    return answers


def probe(name: str, address) -> dict:
    """What one reader says about itself: its hello, its devices and the kinds of the streams they offer; or why it could not be asked."""
    where = f"{address[0]}:{address[1]}"
    try:
        a = ask(address, ("hello", "devices.list", "streams.list"))
    except SeamError as e:
        return {"name": name, "address": where, "reachable": False, "why": str(e), "hello": None, "devices": [], "kinds": []}
    hello = a["hello"]
    if not (isinstance(hello, dict) and hello.get("protocol") == "outpost-sensor"):
        return {"name": name, "address": where, "reachable": False, "why": f"it did not answer hello as an outpost-sensor reader: {hello!r}", "hello": None, "devices": [], "kinds": []}
    offered = (a["streams.list"] or {}).get("offered", [])
    return {"name": name, "address": where, "reachable": True, "why": None, "hello": hello, "devices": a["devices.list"] or [],
            "kinds": sorted({s["kind"] for s in offered if isinstance(s, dict) and "kind" in s})}
