"""The gate in front of the Foxglove WebSocket server (ADR-0042's amendment of 2026-12-23). The SDK's server (foxglove-sdk 0.33.0) has no hook for a token or an Origin check, so when a
reader has a remote entrance (`entrance.Entrance`) the SDK's server is on a loopback port of its own and this listens on the reader's `--ws-port`: it reads one request head, asks the
entrance, and either answers it with a refusal (401, 403) or passes the connection through to the SDK's server byte for byte and gets out of the way. It reads no WebSocket frame and
holds no stream: after the handshake it is two socket copies, the same bytes the page would have had from the SDK.

It is the reader's own door, not an app forwarding a stream (ADR-0042 decision 5): nothing but the reader's own server is behind it, on this machine."""

import json
import logging
import socket
import threading
import time
from urllib.parse import urlsplit

from outpost_sensor.entrance import Entrance, query_token, without_token
from outpost_sensor.net import LOOPBACK

log = logging.getLogger("outpost_sensor")
MAX_HEAD = 16 * 1024
HEAD_DEADLINE_S = 10.0   # for the whole request head, not for each read: a client that sends a byte at a time is closed at this
MAX_UNCHECKED = 32      # connections whose head has not been judged yet; past it a new one is closed at once
REASONS = {400: "Bad Request", 401: "Unauthorized", 403: "Forbidden", 405: "Method Not Allowed", 426: "Upgrade Required", 431: "Request Header Fields Too Large", 502: "Bad Gateway"}


def refuse(conn: socket.socket, status: int, code: str, message: str) -> None:
    body = json.dumps({"error": {"code": code, "message": message}}).encode()
    try:
        conn.sendall((f"HTTP/1.1 {status} {REASONS.get(status, 'Error')}\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\nCache-Control: no-store\r\n"
                      "Connection: close\r\n\r\n").encode() + body)
    except OSError:
        pass


def is_probe(target: str, headers: dict) -> bool:
    """A page's question whether its token is the reader's: a plain GET (no Upgrade) with `probe=token`."""
    return "upgrade" not in headers and "probe=token" in urlsplit(target).query.split("&")


def answer_probe(conn: socket.socket, headers: dict, refusal) -> None:
    """A browser cannot read the status of a WebSocket's refused opening (it sees a failed connection, the same as a dropped network), so a page that was refused asks here, where the answer is a
    200 it may read: `{"token": "refused" | "accepted"}`. Only a wrong or missing token is answered so; a bad Host or Origin (403) is refused as ever, with no CORS header."""
    if refusal is not None and refusal[0] != 401:
        return refuse(conn, *refusal)
    body = json.dumps({"token": "accepted" if refusal is None else "refused"}).encode()
    origin = headers.get("origin")
    cors = f"Access-Control-Allow-Origin: {origin}\r\nVary: Origin\r\n" if origin else ""
    try:
        conn.sendall((f"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\nCache-Control: no-store\r\n{cors}Connection: close\r\n\r\n").encode() + body)
    except OSError:
        pass


def read_head(conn: socket.socket) -> tuple[bytes, bytes]:
    """(the request head up to and including the blank line, whatever followed it); ValueError for a head that never ends or is too long."""
    buf = b""
    deadline = time.monotonic() + HEAD_DEADLINE_S
    while b"\r\n\r\n" not in buf:
        left = deadline - time.monotonic()
        if left <= 0:
            raise ValueError("the request head did not end in time")
        conn.settimeout(left)
        chunk = conn.recv(4096)
        if not chunk:
            raise ValueError("closed before the request ended")
        buf += chunk
        if len(buf) > MAX_HEAD:
            raise OverflowError("request head too long")
    head, _, rest = buf.partition(b"\r\n\r\n")
    return head + b"\r\n\r\n", rest


def parse(head: bytes) -> tuple[str, str, dict]:
    """(method, target, headers with lower-case names; ValueError for a repeated header)."""
    lines = head.decode("latin-1").split("\r\n")
    parts = lines[0].split(" ")
    if len(parts) != 3 or not parts[2].startswith("HTTP/1."):
        raise ValueError("not an HTTP/1.x request line")
    headers = {}
    for line in lines[1:]:
        if line:
            name, sep, value = line.partition(":")
            if not sep:
                raise ValueError("a header line with no colon")
            name = name.strip().lower()
            if name in headers:
                raise ValueError(f"the header {name} is repeated")  # one request, one reading of it: the entrance and the SDK's server must not see different ones
            headers[name] = value.strip()
    return parts[0], parts[1], headers


class WsGate:
    def __init__(self, entrance: Entrance, upstream_port: int, port: int, host: str = LOOPBACK):
        self.entrance, self.upstream_port = entrance, upstream_port
        self._listener = socket.socket()
        self._listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._listener.bind((host, port))
        self._listener.listen(32)
        self.port = self._listener.getsockname()[1]
        self._closing = threading.Event()
        self._unchecked = 0
        self._conns: set[socket.socket] = set()
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._accept, name=f"ws-gate-{self.port}", daemon=True)
        self._thread.start()

    def _accept(self) -> None:
        while not self._closing.is_set():
            try:
                conn, _ = self._listener.accept()
            except OSError:
                return
            with self._lock:
                full = self._unchecked >= MAX_UNCHECKED
                if not full:
                    self._unchecked += 1
            if full:
                conn.close()
                continue
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _track(self, *socks: socket.socket) -> None:
        with self._lock:
            self._conns.update(socks)

    def _judged(self, counted: list) -> None:
        """The connection's head has been judged (or it ended): it no longer counts against MAX_UNCHECKED."""
        if counted:
            counted.clear()
            with self._lock:
                self._unchecked -= 1

    def _serve(self, conn: socket.socket) -> None:
        self._track(conn)
        up = None
        counted = [True]
        try:
            try:
                head, rest = read_head(conn)
                method, target, headers = parse(head)
            except OverflowError:
                return refuse(conn, 431, "head_too_long", "the request head is too long")
            except (ValueError, OSError):
                return refuse(conn, 400, "bad_request", "not an HTTP request")
            finally:
                self._judged(counted)
            if method != "GET":
                return refuse(conn, 405, "method_not_allowed", "this port is a WebSocket: GET with an Upgrade")
            refusal = self.entrance.judge(headers, self.port, query_token(target))
            if is_probe(target, headers):
                return answer_probe(conn, headers, refusal)
            if refusal is not None:
                return refuse(conn, *refusal)
            if not (headers.get("upgrade", "").lower() == "websocket" and "upgrade" in {t.strip() for t in headers.get("connection", "").lower().split(",")}):
                return refuse(conn, 426, "upgrade_required", "this port is a WebSocket: GET with Upgrade: websocket and Connection: Upgrade")
            if rest:
                return refuse(conn, 400, "bad_request", "nothing may follow a WebSocket's opening request until it is answered")
            try:
                up = socket.create_connection((LOOPBACK, self.upstream_port), timeout=5)
            except OSError:
                return refuse(conn, 502, "unavailable", "the reader's browser face is not answering")
            self._track(up)
            first, _, tail = head.partition(b"\r\n")
            line = first.decode("latin-1").split(" ")
            line[1] = without_token(target)
            up.sendall(" ".join(line).encode("latin-1") + b"\r\n" + tail)
            try:  # only a real 101 from the SDK's server is passed on: anything else is the server's own page, not for this client
                answer, extra = read_head(up)
            except (ValueError, OSError, OverflowError):
                return refuse(conn, 502, "unavailable", "the reader's browser face did not answer the opening")
            if answer.split(b" ", 2)[1:2] != [b"101"]:
                return refuse(conn, 502, "unavailable", "the reader's browser face did not accept the opening")
            conn.sendall(answer + extra)
            conn.settimeout(None)
            up.settimeout(None)
            t = threading.Thread(target=self._copy, args=(up, conn), daemon=True)
            t.start()
            self._copy(conn, up)
            t.join(timeout=2)
        except OSError:
            pass
        finally:
            self._judged(counted)
            for s in (conn, up):
                if s is not None:
                    try:
                        s.close()
                    except OSError:
                        pass
            with self._lock:
                self._conns.discard(conn)
                self._conns.discard(up)

    @staticmethod
    def _copy(src: socket.socket, dst: socket.socket) -> None:
        try:
            while data := src.recv(65536):
                dst.sendall(data)
        except OSError:
            pass
        finally:
            try:
                dst.shutdown(socket.SHUT_WR)
            except OSError:
                pass

    def close(self) -> None:
        self._closing.set()
        try:
            self._listener.close()
        except OSError:
            pass
        with self._lock:
            conns, self._conns = list(self._conns), set()
        for s in conns:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                s.close()
            except OSError:
                pass
