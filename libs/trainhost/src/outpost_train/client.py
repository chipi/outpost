"""What `outpost-train check|submit|watch|cancel|fetch` call: the trainer service's API over HTTP, JSON, standard library only. The service's own token (`$OUTPOST_TRAIN_TOKEN`) goes in
`Authorization` when it is set; the approval goes in the body, never in a URL or an argument."""

import json
import os
import urllib.error
import urllib.request

CALL_S = 60.0


class ServiceError(RuntimeError):
    def __init__(self, status, code, message, extra=None):
        super().__init__(f"{code}: {message}")
        self.status, self.code, self.message, self.extra = status, code, message, extra or {}


class Client:
    def __init__(self, url: str, token: str | None = None):
        self.url = url.rstrip("/")
        self.token = token if token is not None else os.environ.get("OUTPOST_TRAIN_TOKEN")

    def call(self, method: str, path: str, body: dict | None = None) -> dict:
        req = urllib.request.Request(self.url + path, data=None if body is None else json.dumps(body).encode(), method=method,
                                     headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {self.token}"} if self.token else {})})
        try:
            with urllib.request.urlopen(req, timeout=CALL_S) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                err = json.loads(e.read())["error"]
            except (ValueError, KeyError, TypeError):
                raise ServiceError(e.code, f"http_{e.code}", str(e.reason)) from None
            raise ServiceError(e.code, err.get("code", f"http_{e.code}"), err.get("message", ""), {k: v for k, v in err.items() if k not in ("code", "message")}) from None
        except (urllib.error.URLError, OSError) as e:
            raise ServiceError(0, "unreachable", f"the trainer service at {self.url} did not answer ({getattr(e, 'reason', e)}): is `outpost-train serve` running?") from None
