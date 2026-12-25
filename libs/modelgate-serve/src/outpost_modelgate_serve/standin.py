"""The stand-in: the proxy against a fake LiteLLM on 127.0.0.1, for the sessions that build against the proxy (Mission Control's planner, RFC-0053 part 5) and for
this unit's own tests. Nothing here reaches a network beyond loopback and no real key exists: the key is made here, and only the fake provider holds its twin.

    python -m outpost_modelgate_serve.standin --dir <state folder> [--port 4010]

writes `key`, `token`, `config.json` and `ledger/` in the folder (the key and token files mode 0600, kept if they exist so a planner.json stays valid across
restarts) and serves the real proxy on 127.0.0.1. The fake answers a chat completion with `{"goals": []}`; the last user message picks another behaviour:
`standin:over_budget`, `standin:unavailable`, `standin:timeout` (outlasts the proxy's provider timeout), `standin:slow` (answers after 2 s), `standin:echo-key` (a 401 that echoes the key)."""

import argparse
import json
import os
import secrets as _secrets
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import cli
from .config import parse

TRIGGERS = ("over_budget", "unavailable", "timeout", "slow", "echo-key")


def default_respond(key, provider_timeout_s=5.0):
    """The fake's behaviour: (path, headers, body) -> (status, body dict or bytes, extra headers, delay s)."""

    def respond(path, headers, body):
        if headers.get("Authorization") != f"Bearer {key}":
            return 401, {"error": {"message": "wrong key", "type": "auth_error"}}, {}, 0
        last = ""
        for m in reversed(body.get("messages", [])):
            if m.get("role") == "user" and isinstance(m.get("content"), str):
                last = m["content"]
                break
        if "standin:over_budget" in last:
            return 429, {"error": {"type": "budget_exceeded", "message": "Budget has been exceeded! Key=hash Current cost: 5.01, Max budget: 5.0"}}, {}, 0
        if "standin:unavailable" in last:
            return 500, {"error": {"type": "internal_error", "message": "the model is down"}}, {}, 0
        if "standin:echo-key" in last:
            return 401, {"error": {"type": "auth_error", "message": f"Incorrect API key provided: sk-...{key[-4:]} (key {key})"}}, {}, 0
        delay = provider_timeout_s + 1.0 if "standin:timeout" in last else 2.0 if "standin:slow" in last else 0
        out = {"id": "chatcmpl-standin", "object": "chat.completion", "model": body.get("model"),
               "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": '{"goals": []}'}}],
               "usage": {"prompt_tokens": 120, "completion_tokens": 8, "total_tokens": 128}}
        return 200, out, {"x-litellm-response-cost": "0.0004", "x-litellm-model-name": "standin-model"}, delay

    return respond


class FakeLiteLLM:
    """OpenAI chat/completions on 127.0.0.1. `requests` holds (path, headers, body) of every call it got."""

    def __init__(self, key, respond=None, provider_timeout_s=5.0):
        self.respond = respond or default_respond(key, provider_timeout_s)
        self.requests = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                outer.requests.append((self.path, dict(self.headers), body))
                status, payload, headers, delay = outer.respond(self.path, dict(self.headers), body)
                time.sleep(delay)
                data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
                try:
                    self.send_response(status)
                    for k, v in headers.items():
                        self.send_header(k, v)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except OSError:
                    pass

            def log_message(self, *a):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.httpd.daemon_threads = True
        self.base_url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self._t = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def start(self):
        self._t.start()
        return self

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def secret_file(path: Path, value: str) -> str:
    """The file's content, made (mode 0600, the value and a newline) if it is not there."""
    if not path.exists():
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(value + "\n")
    return path.read_text().strip()


def make_secrets(folder: Path) -> str:
    """The stand-in's key (returned) and token, in `folder`."""
    folder.mkdir(parents=True, exist_ok=True)
    secret_file(folder / "token", "standin-token-" + _secrets.token_hex(12))
    return secret_file(folder / "key", "sk-standin-" + _secrets.token_hex(12))


def write_config(folder: Path, base_url: str, host="127.0.0.1", port=4010, provider_timeout_s=5.0, client_timeout_s=8.0):
    doc = {"listen_host": host, "listen_port": port, "base_url": base_url, "alias": "goals", "provider_model_id": "standin-goals",
           "key_file": str(folder / "key"), "token_file": str(folder / "token"), "ledger_dir": str(folder / "ledger"),
           "provider_timeout_s": provider_timeout_s, "client_timeout_s": client_timeout_s}
    (folder / "config.json").write_text(json.dumps(doc, indent=2) + "\n")
    return parse(doc)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m outpost_modelgate_serve.standin")
    ap.add_argument("--dir", help="the state folder (default: $TMPDIR/modelgate-standin)")
    ap.add_argument("--port", type=int, default=4010)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args(argv)
    folder = args.dir or (os.path.join(os.environ["TMPDIR"], "modelgate-standin") if os.environ.get("TMPDIR") else None)
    if not folder:
        print("standin: give --dir, or set TMPDIR", file=sys.stderr)
        return 2
    folder = Path(folder).resolve()
    key = make_secrets(folder)
    fake = FakeLiteLLM(key, provider_timeout_s=5.0).start()
    config = write_config(folder, fake.base_url, args.host, args.port, provider_timeout_s=5.0)
    print(f"standin: fake LiteLLM at {fake.base_url}; planner.json: base_url http://{args.host}:{args.port}/v1, model {config.alias}, "
          f"token_file {config.token_file}; try a user message of standin:{'|'.join(TRIGGERS)}", flush=True)
    return cli.serve(config)


if __name__ == "__main__":
    sys.exit(main())
