"""The remote entrance (ADR-0042 decisions 4 and 5, the amendment of 2026-12-23): what lets a browser on another machine reach the reader's two browser-facing ports, the
Foxglove WebSocket and the recordings server, and nothing more.

The reader stays on loopback. A TLS terminator (Caddy, `deploy/caddy/`) on the same machine takes the browser's `wss://` and `https://` and passes them to those loopback ports;
it is a terminator of TLS and does nothing else. Everything this module decides is therefore decided on the request's own headers, not on where the connection came from: the
terminator's connection is from 127.0.0.1 too.

- **Local**: the Host is this reader's own loopback address and the request carries no forwarding header (`X-Forwarded-*`, `Forwarded`, `Via`, `X-Real-IP`, which a terminator adds). It is
  answered as before, with or without a token set, with one addition: an Origin it carries must be a loopback page's (403 `bad_origin`); a tool that sends none passes.
- **Remote**: anything else. It needs, in this order, a Host that is one of the reader's allowed hosts (the DNS-rebinding check), an Origin, when the request has one, whose host is a loopback
  one or an allowed host (the cross-site check a browser's WebSocket needs: it sends its page's Origin and no other protection applies), and the token.

The token is the reader's environment's `OUTPOST_SENSOR_TOKEN` (the pattern of ADR-0040 decision 11: never an argument, never in a file, never printed) and is in
never inherited by a navigator (`runfile.childenv.inherit` is an allowlist and the name matches its secret pattern), so no navigator's process has it. A browser cannot set a WebSocket's headers, so the token travels as the query parameter `token`, on both ports: the
viewer already sends it so (libs/web/viewer/CONTRACT.md) and Lichtblick and Foxglove can be given a URL and nothing else. The cost is that a URL with a query is what a proxy's access log
writes; the Caddyfile in `deploy/caddy/` drops `token` from the log. With no token set there is no remote entrance: nothing here changes a request."""

import hmac
import os
import re
from collections.abc import Iterable, Mapping
from urllib.parse import urlsplit

from outpost_sensor.net import require_loopback

TOKEN_ENV = "OUTPOST_SENSOR_TOKEN"
TOKEN = re.compile(r"[A-Za-z0-9._~-]{16,128}")  # URL-safe as it stands, so it needs no escaping in a query; 16 characters is at least 95 bits when random
FORWARDED = ("x-forwarded-for", "x-forwarded-host", "x-forwarded-proto", "x-forwarded-port", "forwarded", "via", "x-real-ip")
HOST = re.compile(r"[a-z0-9]([a-z0-9.-]*[a-z0-9])?(:[0-9]{1,5})?")

# (status, code, message): what a refusal says; a refusal never says which of the token's characters were wrong
Refusal = tuple[int, str, str]


def read_token(environ: Mapping[str, str] | None = None) -> str | None:
    """The token of this process's environment, or None when it is unset or empty. ValueError, naming the variable and never its value, when it is not 16 to 128 of A-Z a-z 0-9 . _ ~ -."""
    value = (os.environ if environ is None else environ).get(TOKEN_ENV)
    if not value:
        return None
    if not TOKEN.fullmatch(value):
        raise ValueError(f"{TOKEN_ENV} must be 16 to 128 characters of letters, digits and . _ ~ - (it is {len(value)} long, or has another character)")
    return value


def check_host(text: str) -> str:
    """One allowed host, as a browser writes it: a lower-case name, with its port when it is not the scheme's default (`reader.example.net`, `lab.example.net:8445`)."""
    host = text.strip().lower()
    if not HOST.fullmatch(host) or host.startswith(("127.", "localhost")):
        raise ValueError(f"--allow-host {text!r} is a public host name, like reader.example.net or lab.example.net:8445 (loopback is always allowed and is not listed)")
    return host


class Entrance:
    def __init__(self, token: str | None, hosts: Iterable[str] = ()):
        if token is not None and not TOKEN.fullmatch(token):
            raise ValueError(f"the token must be 16 to 128 characters of letters, digits and . _ ~ - ({TOKEN_ENV})")
        self.hosts = frozenset(check_host(h) for h in hosts)
        self.token = token
        if token is None and self.hosts:
            raise ValueError(f"allowed hosts without {TOKEN_ENV}: no remote request could pass, so the reader would say it is reachable and be reachable by no one")
        # a token and no host is allowed: the variable may come from the environment of whatever started the reader, which names no host; every remote request is then refused `bad_host`

    @classmethod
    def from_env(cls, hosts: Iterable[str] = (), environ: Mapping[str, str] | None = None) -> "Entrance | None":
        """None when no token is set and no host is named: the reader keeps to loopback, as it always has."""
        token = read_token(environ)
        hosts = list(hosts)
        return None if token is None and not hosts else cls(token, hosts)

    def is_local(self, headers: Mapping[str, str], port: int) -> bool:
        """`headers` has lower-case names. Local: this reader's own loopback Host and no forwarding header."""
        return headers.get("host") in {f"127.0.0.1:{port}", f"localhost:{port}"} and not any(h in headers for h in FORWARDED)

    def origin_allowed(self, origin: str | None, loopback_only: bool = False) -> bool:
        if not origin:
            return False
        try:
            parts = urlsplit(origin)
            if parts.scheme not in ("http", "https") or parts.path.strip("/") or parts.query or not parts.hostname:
                return False
            try:
                require_loopback(parts.hostname)
                return True
            except ValueError:
                return not loopback_only and parts.netloc.lower() in self.hosts
        except ValueError:
            return False

    def judge(self, headers: Mapping[str, str], port: int, token: str | None, need_token: bool = True) -> Refusal | None:
        """None: let it through. Else the refusal. `token` is the request's `token` query parameter. A CORS preflight (`need_token` false) carries no credentials by the browser's own rule and
        is answered on the Host and the Origin alone; it gives nothing but the methods and headers a page may use."""
        if self.is_local(headers, port):
            # a browser sends its page's Origin: a page on the web may not reach the loopback port; a tool sends none and passes (the hostile page the CONTRACT once listed as open)
            origin = headers.get("origin")
            if origin is not None and not self.origin_allowed(origin, loopback_only=True):
                return 403, "bad_origin", "the Origin of a request to this reader's loopback address must be a loopback page's"
            return None
        if (headers.get("host") or "").lower() not in self.hosts:
            return 403, "bad_host", "the Host of a remote request must be one of the reader's allowed hosts"
        origin = headers.get("origin")
        if origin is not None and not self.origin_allowed(origin):
            return 403, "bad_origin", "the Origin of a remote request must be a loopback page or one of the reader's allowed hosts"
        if need_token and not (self.token and token and hmac.compare_digest(token.encode(), self.token.encode())):
            return 401, "unauthorized", "a remote request carries the reader's token as the query parameter `token`"
        return None


def query_token(target: str) -> str | None:
    """The `token` query parameter of a request target (`/?token=...`), the last one when repeated; None when absent."""
    values = [v for k, v in (kv.partition("=")[::2] for kv in urlsplit(target).query.split("&")) if k == "token"]
    return None if not values else values[-1]


def without_token(target: str) -> str:
    """The request target with the `token` parameter removed, so the reader's own server never sees it."""
    parts = urlsplit(target)
    kept = [kv for kv in parts.query.split("&") if kv and kv.partition("=")[0] != "token"]
    return parts.path + ("?" + "&".join(kept) if kept else "")
