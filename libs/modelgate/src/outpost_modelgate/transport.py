"""One HTTP POST by urllib, and what its failures mean (RFC-0052 section 1.1).

No redirect is followed and no proxy variable is honoured: a redirect would carry the key's header to another host, and an
ambient proxy would route it through one. The gateway talks to its provider directly."""

import http.client
import json
import re
import time
import urllib.error
import urllib.request

MAX_RESPONSE_BYTES = 8 * 1024 * 1024
_EXCERPT_CHARS = 200


def is_budget_reply(status, text) -> bool:
    """Whether a non-2xx reply means the key is at its cap. UNVERIFIED until the route probe: this is a guess from LiteLLM's
    documentation as recalled (HTTP 400 with {"error": {"type": "budget_exceeded", "message": "ExceededBudget: ..."}}),
    not read from a running proxy. This is the one place to change when the real reply is seen."""
    try:
        err = json.loads(text).get("error")
    except (ValueError, AttributeError):
        return False
    if not isinstance(err, dict):
        return False
    return err.get("type") == "budget_exceeded" or bool(re.search(
        r"exceeded.?budget|budget.?exceeded|over budget|budget has been exceeded", str(err.get("message", "")), re.IGNORECASE))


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
    while True:
        if time.monotonic() > deadline:
            raise CallFailure("timeout", "the response did not finish within the timeout")
        chunk = resp.read(65536)
        if not chunk:
            return b"".join(chunks)
        size += len(chunk)
        if size > MAX_RESPONSE_BYTES:
            raise CallFailure("unavailable", "the response is larger than 8 MiB")
        chunks.append(chunk)


# the only response headers read, and only for their values: no header is ever stored whole
LITELLM_HEADERS = ("x-litellm-response-cost", "x-litellm-key-spend", "x-litellm-key-max-budget", "x-litellm-model-name")


def post_json(url, headers, body: bytes, timeout):
    """(HTTP status, body bytes, the LITELLM_HEADERS present, lower-cased). Raises CallFailure for a transport failure or a timeout; a non-2xx status is returned."""
    deadline = time.monotonic() + timeout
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


def failure_for_status(status, body: bytes) -> CallFailure:
    """A non-2xx reply as a failure: `over_budget` for LiteLLM's budget reply, else `unavailable` with the status."""
    text = body.decode("utf-8", "replace")
    if is_budget_reply(status, text):
        return CallFailure("over_budget", f"HTTP {status} from the provider: the key is at its budget cap")
    excerpt = " ".join(text.split())[:_EXCERPT_CHARS]
    return CallFailure("unavailable", f"HTTP {status} from the provider" + (f": {excerpt}" if excerpt else ""))
