"""One HTTP POST by urllib, and what its failures mean (RFC-0052 section 1.1).

No redirect is followed and no proxy variable is honoured: a redirect would carry the key's header to another host, and an
ambient proxy would route it through one. The gateway talks to its provider directly."""

import http.client
import json
import re
import threading
import time
import urllib.error
import urllib.request

from .redact import redact

MAX_RESPONSE_BYTES = 8 * 1024 * 1024
_EXCERPT_CHARS = 200
# the only response headers read, and only for their values: no header is ever stored whole
LITELLM_HEADERS = ("x-litellm-response-cost", "x-litellm-key-spend", "x-litellm-key-max-budget", "x-litellm-model-name")


class CallFailure(Exception):
    """A call that gave no answer: a reason from the closed list, and a sentence for `detail`."""

    def __init__(self, reason, detail):
        super().__init__(detail)
        self.reason = reason
        self.detail = detail


class ParseFailure(Exception):
    """The model answered and the adapter could not read it; `raw` is what it said."""

    def __init__(self, detail, raw=""):
        super().__init__(detail)
        self.detail = detail
        self.raw = raw


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


def _read(resp, deadline):
    chunks, size = [], 0
    read = getattr(resp, "read1", resp.read)
    while True:
        chunk = read(65536)
        if time.monotonic() > deadline:
            raise CallFailure("timeout", "the response did not finish within the timeout")
        if not chunk:
            return b"".join(chunks)
        size += len(chunk)
        if size > MAX_RESPONSE_BYTES:
            raise CallFailure("unavailable", f"the response is larger than {MAX_RESPONSE_BYTES} bytes")
        chunks.append(chunk)


def _post(url, headers, body, timeout, deadline):
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", **headers}, method="POST")
    try:
        try:
            resp = _OPENER.open(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            resp = e
        with resp:
            data = _read(resp, deadline)
            return resp.status, data, {h: resp.headers[h] for h in LITELLM_HEADERS if resp.headers.get(h) is not None}
    except CallFailure:
        raise
    except TimeoutError:
        raise CallFailure("timeout", f"no answer in {timeout:g} s") from None
    except urllib.error.URLError as e:
        if isinstance(e.reason, TimeoutError):
            raise CallFailure("timeout", f"no answer in {timeout:g} s") from None
        raise CallFailure("unavailable", f"connection failed: {type(e.reason).__name__}") from None
    except (OSError, http.client.HTTPException) as e:
        raise CallFailure("unavailable", f"transport failed: {type(e).__name__}") from None


def post_json(url, headers, body: bytes, timeout):
    """(HTTP status, body bytes, the LITELLM_HEADERS present, lower-cased). Raises CallFailure for a transport failure or a
    timeout; a non-2xx status is returned.

    `timeout` is a deadline for the whole call, headers and body: the socket timeout is per operation, so a server that sends
    a byte every few seconds would never trip it. The request runs in a daemon thread that the caller stops waiting for at the
    deadline; the thread ends when its socket does."""
    deadline = time.monotonic() + timeout
    box = {}

    def work():
        try:
            box["ok"] = _post(url, headers, body, timeout, deadline)
        except BaseException as e:  # handed to the caller's thread
            box["err"] = e

    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(timeout)
    if t.is_alive():
        raise CallFailure("timeout", f"no answer in {timeout:g} s")
    if "err" in box:
        raise box["err"]
    return box["ok"]


def is_budget_reply(status, text) -> bool:
    """Whether a non-2xx reply means the key is at its cap. Seen 2026-12-25 from the homelab's LiteLLM: HTTP 429 with
    {"error": {"type": "budget_exceeded", "message": "Budget has been exceeded! Key=... Current cost: .., Max budget: .."}}.
    The status is not read (a plain 429 is a rate limit); the type and the message are. Older recalled shapes (400,
    "ExceededBudget") still match. This is the one place to change if the reply changes."""
    try:
        err = json.loads(text).get("error")
    except (ValueError, AttributeError, RecursionError):
        return False
    if not isinstance(err, dict):
        return False
    return err.get("type") == "budget_exceeded" or bool(re.search(
        r"exceeded.?budget|budget.?exceeded|over budget|budget has been exceeded", str(err.get("message", "")), re.IGNORECASE))


def failure_for_status(status, body: bytes, secrets=()) -> CallFailure:
    """A non-2xx reply as a failure: `over_budget` for LiteLLM's budget reply, else `unavailable` with the status.

    The text is redacted before the excerpt is cut, so a cut cannot leave half a key that no rule matches."""
    text = body.decode("utf-8", "replace")
    if is_budget_reply(status, text):
        return CallFailure("over_budget", f"HTTP {status} from the provider: the key is at its budget cap")
    excerpt = " ".join(redact(text, secrets).split())[:_EXCERPT_CHARS]
    return CallFailure("unavailable", f"HTTP {status} from the provider" + (f": {excerpt}" if excerpt else ""))
