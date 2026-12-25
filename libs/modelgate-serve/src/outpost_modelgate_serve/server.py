"""The proxy's HTTP server (RFC-0052 section 2.2's wire table, section 2.3's record). Standard library `http.server`, one thread for each request.

Order of a call: route, authorization (a missing or wrong token is 401, no call, no record), size (413), the body, the alias (`refused`), the forward, the
record, the reply. A reply to a call that passed authorization and has a hashable body carries the three X-Outpost headers and one ledger record."""

import hmac
import json
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from outpost_modelgate.keyfile import KeyFileError, read_key_file
from outpost_modelgate.passthrough import passthrough_record, passthrough_refusal
from outpost_modelgate.redact import redact
from outpost_modelgate.transport import CallFailure, failure_for_status, post_json

from . import __version__
from .config import MAX_BODY_BYTES
from .ledger import Ledger

CHAT_PATH = "/v1/chat/completions"
HEALTH_PATH = "/healthz"
# the status of a no-answer, by reason; parse_failure, cache_miss and goal_ended do not occur: the proxy parses nothing, never replays and has no goal
STATUS = {"refused": 400, "over_budget": 429, "timeout": 504, "unavailable": 502}
_DRAIN_MAX = 8 * 1024 * 1024
_NAME_SHOWN = 80


def error_doc(kind: str, message: str) -> bytes:
    return json.dumps({"error": {"type": kind, "message": message}}).encode()


def _count(usage, name):
    v = usage.get(name) if isinstance(usage, dict) else None
    return v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v < 2**63 else None


def _number(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, str):
        try:
            v = float(v)
        except ValueError:
            return None
    return float(v) if isinstance(v, (int, float)) and v == v and abs(v) != float("inf") else None


def _usage(raw: bytes, headers: dict):
    """(tokens_in, tokens_out, cost_usd, served_model) of a provider answer, each None when the reply gives none. The proxy parses nothing else."""
    try:
        doc = json.loads(raw)
    except (ValueError, RecursionError):
        doc = None
    doc = doc if isinstance(doc, dict) else {}
    usage = doc.get("usage") if isinstance(doc.get("usage"), dict) else {}
    cost = _number(usage.get("cost"))
    if cost is None:
        cost = _number(headers.get("x-litellm-response-cost"))
    served = headers.get("x-litellm-model-name") or (doc.get("model") if isinstance(doc.get("model"), str) else None)
    return _count(usage, "prompt_tokens"), _count(usage, "completion_tokens"), cost, served


class Proxy:
    def __init__(self, config, ledger: Ledger, token: str, clock_ns=time.time_ns):
        self.config, self.ledger, self.token, self.clock_ns = config, ledger, token, clock_ns
        self.url = config.base_url.rstrip("/") + "/chat/completions"      # base_url ends where the route begins, as outpost_modelgate's registry has it

    def authorised(self, header) -> bool:
        if not isinstance(header, str) or not header.startswith("Bearer "):
            return False
        return hmac.compare_digest(header[len("Bearer "):].encode("utf-8", "replace"), self.token.encode())

    def handle_call(self, body: dict):
        """(status, body bytes, headers) for an authorised call whose body is a JSON object."""
        cfg = self.config
        messages = body.get("messages")
        why = passthrough_refusal(messages)
        if why:
            return 400, error_doc("refused", why), {}
        settings = {k: v for k, v in body.items() if k not in ("model", "messages")}
        started_ns, t0 = self.clock_ns(), time.monotonic()
        key, secrets, status, raw, meta, failure = None, [self.token], None, b"", {}, None
        if body.get("model") != cfg.alias:
            shown = repr(body.get("model"))[:_NAME_SHOWN]
            failure = CallFailure("refused", f"model {shown} is not the model this proxy serves ({cfg.alias})")
        elif body.get("stream"):
            failure = CallFailure("refused", "stream is not supported; the proxy answers whole replies")
        else:
            try:
                key = read_key_file(cfg.key_file)
                secrets.append(key)
            except KeyFileError as e:
                failure = CallFailure("unavailable", f"the segment's key cannot be read: {e}")
        if failure is None:
            forwarded = json.dumps({**body, "model": cfg.provider_model_id}).encode()
            try:
                status, raw, meta = post_json(self.url, {"Authorization": f"Bearer {key}"}, forwarded, cfg.provider_timeout_s)
                if not 200 <= status < 300:
                    failure = failure_for_status(status, raw, secrets)
            except CallFailure as f:
                failure = f
        latency_ms = int((time.monotonic() - t0) * 1000)
        tin = tout = cost = served = None
        if failure is None:
            tin, tout, cost, served = _usage(raw, meta)
        try:
            record = passthrough_record(messages=messages, settings=settings, model=cfg.alias, provider_model_id=cfg.provider_model_id,
                                        response_raw=raw.decode("utf-8", "replace") if failure is None else "",
                                        reason=failure.reason if failure else None, started_at_ns=started_ns, latency_ms=latency_ms, tokens_in=tin,
                                        tokens_out=tout, cost_usd=cost, served_model=served, secrets=secrets)
            headers = {"X-Outpost-Request-Sha256": record["request_sha256"], "X-Outpost-Prompt-Sha256": record["prompt_template_version"],
                       "X-Outpost-Call-Status": record["status"]}
            try:
                self.ledger.write(record)
            except Exception as e:     # the call is spent; the reply still goes. The type only: nothing of the record or the folder's text
                print(f"modelgate: the ledger write failed: {type(e).__name__}", file=sys.stderr, flush=True)
        except (TypeError, ValueError):
            # settings that do not encode (a value JSON has no form for): nothing to hash, nothing recorded
            return 400, error_doc("refused", "the request cannot be recorded"), {}
        if failure is None:
            return 200, raw, headers
        return STATUS[failure.reason], error_doc(failure.reason, redact(failure.detail, secrets)), headers


def make_handler(proxy: Proxy):
    class Handler(BaseHTTPRequestHandler):
        server_version = f"modelgate/{__version__}"
        sys_version = ""

        def log_message(self, *a):
            pass

        def _reply(self, status, body: bytes, headers=None):
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.send_header("Connection", "close")
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass

        def _drain(self, n):
            """Read and drop a refused request's body (up to a limit), so the client sees the reply and not a reset."""
            left = min(n, _DRAIN_MAX)
            while left > 0:
                chunk = self.rfile.read(min(65536, left))
                if not chunk:
                    return
                left -= len(chunk)

        def _not_found(self):
            self._reply(404, error_doc("not_found", "no such route"))

        do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_HEAD = _not_found

        def do_GET(self):
            if self.path.split("?", 1)[0] == HEALTH_PATH:
                self._reply(200, json.dumps({"status": "ok", "version": __version__}).encode())
            else:
                self._not_found()

        def do_POST(self):
            if self.path.split("?", 1)[0] != CHAT_PATH:
                return self._not_found()
            if not proxy.authorised(self.headers.get("Authorization")):
                if re.fullmatch(r"[0-9]{1,12}", self.headers.get("Content-Length", "")):
                    self._drain(int(self.headers["Content-Length"]))
                return self._reply(401, error_doc("unauthorized", "a bearer token is required"), {"WWW-Authenticate": "Bearer"})
            length = self.headers.get("Content-Length", "")
            if not re.fullmatch(r"[0-9]{1,12}", length):
                return self._reply(400, error_doc("refused", "a Content-Length is required"))
            length = int(length)
            if length > MAX_BODY_BYTES:
                self._drain(length)
                return self._reply(413, error_doc("request_too_large", f"the body is over {MAX_BODY_BYTES} bytes"))
            data = self.rfile.read(length)
            try:
                body = json.loads(data)
            except (ValueError, RecursionError):
                body = None
            if not isinstance(body, dict):
                return self._reply(400, error_doc("refused", "the body is not a JSON object"))
            self._reply(*proxy.handle_call(body))

    return Handler


def build(config, token: str):
    """(the HTTP server, its Proxy): not yet serving. The ledger file is created here, one for each start."""
    proxy = Proxy(config, Ledger(config.ledger_dir), token)
    srv = ThreadingHTTPServer((config.listen_host, config.listen_port), make_handler(proxy))
    srv.daemon_threads = True
    return srv, proxy
