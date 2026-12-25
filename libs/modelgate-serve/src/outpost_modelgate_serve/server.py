"""The proxy's HTTP server (RFC-0052 section 2.2's wire table, section 2.3's record). Standard library `http.server`, one thread for each request.

Order of a call: route, authorization (a missing or wrong token is 401, no call, no record), size (413), the body, the alias (`refused`), the forward, the
record, the reply. A reply to a call that passed authorization and has a hashable body carries the three X-Outpost headers and one ledger record."""

import hmac
import json
import re
import socket
import sys
import threading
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
_DRAIN_UNAUTHORISED = 64 * 1024     # a caller without the token is not read for long: past this the connection is closed
REQUEST_TIMEOUT_S = 15              # the longest silence between two reads of the request, before and after authorization
REQUEST_DEADLINE_S = 15             # the longest the whole request (line, headers, body) may take to arrive: a byte every few seconds holds no slot past it
MAX_CONCURRENT = 32
# the body fields the proxy forwards besides `model` and `messages`; anything else (fallbacks, api_base, api_key, metadata, models) would steer LiteLLM past the
# alias or put a credential in the ledger, so it is refused
SETTINGS = ("temperature", "max_tokens", "top_p", "response_format", "seed", "stop")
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
    if served is not None:      # provider text: a lone surrogate would make the ledger's write fail after the call was billed
        served = served.encode("utf-8", "backslashreplace").decode("utf-8")
    return _count(usage, "prompt_tokens"), _count(usage, "completion_tokens"), cost, served


class Proxy:
    def __init__(self, config, ledger: Ledger, token: str, clock_ns=time.time_ns):
        self.config, self.ledger, self.token, self.clock_ns = config, ledger, token, clock_ns
        self.url = config.base_url.rstrip("/") + "/chat/completions"      # base_url ends where the route begins, as outpost_modelgate's registry has it
        self._busy = 0
        self._idle = threading.Condition()
        self.closing = False

    def authorised(self, header) -> bool:
        if not isinstance(header, str) or not header.startswith("Bearer "):
            return False
        return hmac.compare_digest(header[len("Bearer "):].encode("utf-8", "replace"), self.token.encode())

    def begin_shutdown(self) -> None:
        """From now on a call that has not started is answered 503 and never forwarded; the ledger may close once `drain` returns."""
        with self._idle:
            self.closing = True

    def drain(self, timeout: float) -> bool:
        """Wait for the calls in flight to finish (their records written), at most `timeout` s; whether none is left."""
        end = time.monotonic() + timeout
        with self._idle:
            while self._busy:
                left = end - time.monotonic()
                if left <= 0:
                    return False
                self._idle.wait(left)
        return True

    def handle_call(self, body: dict):
        """(status, body bytes, headers) for an authorised call whose body is a JSON object."""
        with self._idle:
            if self.closing:
                return 503, error_doc("unavailable", "the proxy is shutting down"), {}
            self._busy += 1
        try:
            return self._handle_call(body)
        finally:
            with self._idle:
                self._busy -= 1
                self._idle.notify_all()

    def _record(self, messages, settings, started_ns, latency_ms, raw, failure, usage, secrets):
        cfg = self.config
        tin, tout, cost, served = usage
        return passthrough_record(messages=messages, settings=settings, model=cfg.alias, provider_model_id=cfg.provider_model_id,
                                  response_raw=raw.decode("utf-8", "replace") if failure is None else "",
                                  reason=failure.reason if failure else None, started_at_ns=started_ns, latency_ms=latency_ms, tokens_in=tin,
                                  tokens_out=tout, cost_usd=cost, served_model=served, secrets=secrets)

    def _handle_call(self, body: dict):
        cfg = self.config
        messages = body.get("messages")
        why = passthrough_refusal(messages)
        if why:
            return 400, error_doc("refused", why), {}
        extra = sorted(k for k in body if k not in SETTINGS and k not in ("model", "messages", "stream"))
        if extra:       # named by key only: a value may be a credential
            return 400, error_doc("refused", f"fields the proxy does not forward: {', '.join(repr(k)[:_NAME_SHOWN] for k in extra)}"), {}
        settings = {k: body[k] for k in SETTINGS if k in body}
        started_ns, t0 = self.clock_ns(), time.monotonic()
        secrets = [self.token]
        # the record and its hashes are built before anything is sent: a body that cannot be hashed (a lone surrogate, NaN) is refused here, unforwarded and unbilled
        try:
            self._record(messages, settings, started_ns, 0, b"", None, (None,) * 4, secrets)
            forwarded = json.dumps({**settings, "model": cfg.provider_model_id, "messages": messages}, allow_nan=False).encode()
        except (TypeError, ValueError):
            return 400, error_doc("refused", "the request cannot be recorded: a value in it has no canonical JSON form"), {}
        key, raw, meta, failure = None, b"", {}, None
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
            try:
                status, raw, meta = post_json(self.url, {"Authorization": f"Bearer {key}"}, forwarded, cfg.provider_timeout_s)
                if not 200 <= status < 300:
                    failure = failure_for_status(status, raw, secrets)
            except CallFailure as f:
                failure = f
            except Exception as e:      # whatever the transport raised is a no-answer, not a dropped record; the type only, never its text
                failure = CallFailure("unavailable", f"transport failed: {type(e).__name__}")
        latency_ms = int((time.monotonic() - t0) * 1000)
        usage = _usage(raw, meta) if failure is None else (None,) * 4
        record = self._record(messages, settings, started_ns, latency_ms, raw, failure, usage, secrets)
        headers = {"X-Outpost-Request-Sha256": record["request_sha256"], "X-Outpost-Prompt-Sha256": record["prompt_template_version"],
                   "X-Outpost-Call-Status": record["status"]}
        try:
            self.ledger.write(record)
        except Exception as e:     # the call is spent; the reply still goes. The type only: nothing of the record or the folder's text
            print(f"modelgate: the ledger write failed: {type(e).__name__}", file=sys.stderr, flush=True)
        if failure is None:
            return 200, raw, headers
        return STATUS[failure.reason], error_doc(failure.reason, redact(failure.detail, secrets)), headers


def make_handler(proxy: Proxy):
    class Handler(BaseHTTPRequestHandler):
        server_version = f"modelgate/{__version__}"
        sys_version = ""
        timeout = REQUEST_TIMEOUT_S      # every read of the request: a client that stalls, before or after authorization, is dropped

        def log_message(self, *a):
            pass

        def handle(self):
            # the per-read timeout cannot stop a client that sends a byte every few seconds; this cuts the connection at a total deadline, until the
            # request has been read (`_request_read`)
            self._deadline = threading.Timer(REQUEST_DEADLINE_S, self._cut)
            self._deadline.daemon = True
            self._deadline.start()
            try:
                super().handle()
            finally:
                self._deadline.cancel()

        def _cut(self):
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        def _request_read(self):
            self._deadline.cancel()

        def _reply(self, status, body: bytes, headers=None):
            self._request_read()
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
            try:
                while left > 0:
                    chunk = self.rfile.read(min(65536, left))
                    if not chunk:
                        return
                    left -= len(chunk)
            except OSError:
                return

        def _not_found(self):
            self._reply(404, error_doc("not_found", "no such route"))

        do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_HEAD = _not_found

        def do_GET(self):
            self._request_read()
            if self.path.split("?", 1)[0] == HEALTH_PATH:
                self._reply(200, json.dumps({"status": "ok", "version": __version__}).encode())
            else:
                self._not_found()

        def do_POST(self):
            if self.path.split("?", 1)[0] != CHAT_PATH:
                return self._not_found()
            if not proxy.authorised(self.headers.get("Authorization")):
                if re.fullmatch(r"[0-9]{1,12}", self.headers.get("Content-Length", "")):
                    self._drain(min(int(self.headers["Content-Length"]), _DRAIN_UNAUTHORISED))
                return self._reply(401, error_doc("unauthorized", "a bearer token is required"), {"WWW-Authenticate": "Bearer"})
            length = self.headers.get("Content-Length", "")
            if not re.fullmatch(r"[0-9]{1,12}", length):
                return self._reply(400, error_doc("refused", "a Content-Length is required"))
            length = int(length)
            if length > MAX_BODY_BYTES:
                self._drain(length)
                return self._reply(413, error_doc("request_too_large", f"the body is over {MAX_BODY_BYTES} bytes"))
            try:
                data = self.rfile.read(length)
            except OSError:      # the client stalled or went away
                self.close_connection = True
                return
            if len(data) < length:
                return
            self._request_read()
            try:
                body = json.loads(data)
            except (ValueError, RecursionError):
                body = None
            if not isinstance(body, dict):
                return self._reply(400, error_doc("refused", "the body is not a JSON object"))
            self._reply(*proxy.handle_call(body))

    return Handler


class CappedServer(ThreadingHTTPServer):
    """One thread for each connection, at most `max_concurrent` at once: a connection over the cap is answered 503 and closed, with no thread and no read."""

    daemon_threads = True
    request_queue_size = 64

    def __init__(self, *a, max_concurrent=MAX_CONCURRENT, **k):
        super().__init__(*a, **k)
        self._slots = threading.BoundedSemaphore(max_concurrent)

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):      # answered without reading: nothing a client sends can hold the accept thread
            body = error_doc("unavailable", "the proxy is at its concurrent-call limit")
            try:
                request.settimeout(0.1)
                request.sendall(b"HTTP/1.0 503 Service Unavailable\r\nContent-Type: application/json\r\nConnection: close\r\nContent-Length: "
                                + str(len(body)).encode() + b"\r\n\r\n" + body)
            except OSError:
                pass
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:      # the thread did not start, so nothing will release the slot
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()

    def handle_error(self, request, client_address):
        print(f"modelgate: a request handler failed: {type(sys.exc_info()[1]).__name__}", file=sys.stderr, flush=True)


def build(config, token: str, max_concurrent=MAX_CONCURRENT):
    """(the HTTP server, its Proxy): not yet serving. The ledger file is created here, one for each start."""
    proxy = Proxy(config, Ledger(config.ledger_dir), token)
    return CappedServer((config.listen_host, config.listen_port), make_handler(proxy), max_concurrent=max_concurrent), proxy
