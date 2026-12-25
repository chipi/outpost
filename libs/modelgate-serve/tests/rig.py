"""The proxy and its fake LiteLLM on 127.0.0.1, in a scratch folder: what every test of this unit runs against."""

import http.client
import json
import os
import shutil
import tempfile
import threading
from pathlib import Path

from outpost_modelgate_serve import config as cfg
from outpost_modelgate_serve.server import build
from outpost_modelgate_serve.standin import FakeLiteLLM

KEY = "sk-canary-key-for-the-proxy-tests-zq9x"
TOKEN = "canary-token-for-the-proxy-tests-wv7k"
SYSTEM = "You turn a request for a robot into goals, as JSON only."


def chat(user="go to the kitchen", **extra):
    return {"model": "goals", "temperature": 0, "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}], **extra}


def secret(path: Path, value: str, mode=0o600):
    path.write_text(value + "\n")
    os.chmod(path, mode)


class Rig:
    def __init__(self, respond=None, provider_timeout_s=5.0, client_timeout_s=8.0, folder=None, key_mode=0o600, max_concurrent=32):
        self.dir = Path(folder or tempfile.mkdtemp(prefix="modelgate-serve-"))
        self.own = folder is None
        secret(self.dir / "key", KEY, key_mode)
        secret(self.dir / "token", TOKEN)
        self.fake = FakeLiteLLM(KEY, respond, provider_timeout_s).start()
        self.config = cfg.parse({"listen_host": "127.0.0.1", "listen_port": 0, "base_url": self.fake.base_url, "alias": "goals",
                                 "provider_model_id": "provider-goals", "key_file": str(self.dir / "key"), "token_file": str(self.dir / "token"),
                                 "ledger_dir": str(self.dir / "ledger"), "provider_timeout_s": provider_timeout_s, "client_timeout_s": client_timeout_s})
        self.srv, self.proxy = build(self.config, TOKEN, max_concurrent)
        self.port = self.srv.server_address[1]
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()

    def call(self, method, path, body=None, token=TOKEN, headers=None, raw=None):
        """(status, headers dict, body bytes)."""
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        h = dict(headers or {})
        if token is not None:
            h["Authorization"] = f"Bearer {token}"
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        if data is not None:
            h["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=h)
        r = conn.getresponse()
        out = (r.status, {k.lower(): v for k, v in r.getheaders()}, r.read())
        conn.close()
        return out

    def chat(self, body=None, **kw):
        return self.call("POST", "/v1/chat/completions", body if body is not None else chat(), **kw)

    def ledger_files(self):
        return sorted((self.dir / "ledger").glob("*.mcap"))

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.fake.stop()
        self.proxy.ledger.close()
        if self.own:
            shutil.rmtree(self.dir, ignore_errors=True)
