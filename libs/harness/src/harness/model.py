"""The one way the harness reaches a language model (RFC-0064 section 2): the lab's model proxy, an OpenAI-compatible chat completions endpoint at a base URL that ends in /v1. It holds no
provider key, and settings that carry one are refused. Nothing here calls any address by default."""

import json
import re
import urllib.error
import urllib.request
from pathlib import Path

from .errors import PlanError

TIMEOUT_S = 30.0
SETTINGS = ("base_url", "model", "timeout_s", "token_file")


class Model:
    """A client of the model proxy. Built only from a planner.json; nothing is called until `chat` is."""

    JSON_ONLY = False       # True: the model is held to one JSON object (OpenAI's response_format), for answers long enough to lose a bracket

    def __init__(self, base_url: str, model: str, token: str | None, timeout_s: float = TIMEOUT_S):
        self.base_url, self.model, self.token, self.timeout_s = base_url.rstrip("/"), model, token, timeout_s

    def chat(self, system: str, user: dict) -> tuple:
        """(what the model answered, its text; the call's provenance)."""
        body = {"model": self.model, "temperature": 0, **({"response_format": {"type": "json_object"}} if self.JSON_ONLY else {}),
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": json.dumps(user)}]}
        headers = {"Content-Type": "application/json", **({"Authorization": f"Bearer {self.token}"} if self.token else {})}
        req = urllib.request.Request(self.base_url + "/chat/completions", data=json.dumps(body).encode(), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                sha = {k: resp.headers.get(h) for k, h in (("request_sha256", "X-Outpost-Request-Sha256"), ("prompt_sha256", "X-Outpost-Prompt-Sha256"))}
                answer, priced = json.loads(resp.read()), resp.headers.get("x-litellm-response-cost")
            content = answer["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as exc:
            kind = _error_type(exc)
            raise PlanError("planner_failed", f"the planner did not answer: {type(exc).__name__}: {exc}" + (f" (error.type {kind})" if kind else "")) from None
        except (urllib.error.URLError, TimeoutError, KeyError, IndexError, ValueError, TypeError) as exc:
            raise PlanError("planner_failed", f"the planner did not answer: {type(exc).__name__}: {exc}") from None
        return (content if isinstance(content, str) else ""), {"model": self.model, **sha, "cost_usd": cost_of(answer, priced)}


def cost_of(answer: dict, header: str | None) -> float | None:
    """What a call cost in dollars, as the reply says it (its usage, else the proxy's header); None when it does not. A free model says 0."""
    usage = answer.get("usage") if isinstance(answer.get("usage"), dict) else {}
    for said in (usage.get("cost"), header):
        try:
            cost = float(said)
        except (TypeError, ValueError):
            continue
        if 0 <= cost < float("inf"):
            return cost
    return None


def json_in(said: str):
    """The JSON object in a model's answer, whatever it wrote around it; None when there is none, ValueError when it is broken."""
    found = re.search(r"\{.*\}", said, re.S)
    return json.loads(found.group(0)) if found else None


def _error_type(exc: urllib.error.HTTPError) -> str | None:
    """`error.type` of a no-answer's body ({"error": {"type", "message"}}); the message is not read. Only a short lower-case word is kept."""
    try:
        kind = json.loads(exc.read(65536))["error"]["type"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return kind if isinstance(kind, str) and re.fullmatch(r"[a-z_]{1,40}", kind) else None


def _token(text: str) -> str:
    """The token of a token file: the whole of it, or its LITELLM_API_KEY where the file is NAME=value lines, as the homelab hands keys out."""
    named = [q.partition("=")[2].strip().strip("\"'") for q in text.splitlines() if q.strip().removeprefix("export ").startswith("LITELLM_API_KEY=")]
    return named[0] if named else text.strip()


def load(path, make=Model):
    """A `make` from planner.json: {"base_url" (ends in /v1), "model", "token_file", "timeout_s"?}. None when there is no file: the LLM is off. A file that
    holds a key (api_key, api_key_env, api_key_file or any other field) is refused: the proxy holds the provider's key, and the token is a file."""
    if path is None or not Path(path).is_file():
        return None
    cfg = json.loads(Path(path).read_text())
    if not isinstance(cfg, dict):
        raise ValueError(f"{path}: planner.json is an object")
    extra = sorted(set(cfg) - set(SETTINGS))
    if extra:
        raise ValueError(f"{path}: planner.json is {{{', '.join(SETTINGS)}}}; refused: {', '.join(extra)} (a key never goes in this file: the proxy holds the "
                         f"provider's key, and token_file names the proxy's shared token)")
    missing = [k for k in ("base_url", "model", "token_file") if not isinstance(cfg.get(k), str) or not cfg[k].strip()]
    if missing:
        raise ValueError(f"{path}: planner.json needs {', '.join(missing)}")
    if not cfg["base_url"].rstrip("/").endswith("/v1"):
        raise ValueError(f"{path}: base_url ends in /v1 (the planner posts to base_url + /chat/completions): {cfg['base_url']!r}")
    token_file = Path(cfg["token_file"]).expanduser()
    try:
        token = _token(token_file.read_text())
    except OSError as exc:
        raise ValueError(f"{path}: token_file {str(token_file)!r} is unreadable: {type(exc).__name__}") from None
    if not token:
        raise ValueError(f"{path}: token_file {str(token_file)!r} is empty")
    return make(cfg["base_url"], cfg["model"], token, float(cfg.get("timeout_s", TIMEOUT_S)))
