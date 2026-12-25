"""The proxy's one JSON file. Paths only for the key and the token: a value of either in the file is a mistake the loader cannot see, so no key of this file
holds one by name (`key_file`, `token_file`), and a file with a key it does not define is refused."""

import json
import os
from dataclasses import dataclass
from pathlib import Path

from outpost_modelgate.registry import check_base_url

KEYS = ("listen_host", "listen_port", "base_url", "alias", "provider_model_id", "key_file", "token_file", "ledger_dir", "provider_timeout_s",
        "client_timeout_s")
REQUIRED = ("base_url", "alias", "key_file", "token_file", "ledger_dir", "client_timeout_s")
DEFAULTS = {"listen_host": "127.0.0.1", "listen_port": 4010, "provider_timeout_s": 25}      # Mission Control's LLM_TIMEOUT_S is 30
MAX_BODY_BYTES = 1024 * 1024
# the margin between the proxy's give-up and Mission Control's: the proxy's 504 has to arrive before the client's own timeout fires
MIN_MARGIN_S = 1.0


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    listen_host: str
    listen_port: int
    base_url: str
    alias: str
    provider_model_id: str
    key_file: Path
    token_file: Path
    ledger_dir: Path
    provider_timeout_s: float
    client_timeout_s: float


def _num(doc, key):
    v = doc[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
        raise ConfigError(f"{key} must be a positive number")
    return float(v)


def parse(doc) -> Config:
    if not isinstance(doc, dict):
        raise ConfigError("the config must be a JSON object")
    missing = [k for k in REQUIRED if k not in doc]
    if missing:
        raise ConfigError(f"the config lacks {', '.join(missing)}")
    extra = sorted(set(doc) - set(KEYS))
    if extra:
        raise ConfigError(f"the config has keys it does not define: {', '.join(extra)}")
    doc = {**DEFAULTS, **doc}
    for k in ("listen_host", "base_url", "alias", "provider_model_id", "key_file", "token_file", "ledger_dir"):
        if k in doc and (not isinstance(doc[k], str) or not doc[k]):
            raise ConfigError(f"{k} must be a non-empty string")
    port = doc["listen_port"]
    if isinstance(port, bool) or not isinstance(port, int) or not 0 <= port <= 65535:
        raise ConfigError("listen_port must be an integer from 0 to 65535")
    try:
        check_base_url(doc["base_url"])
    except ValueError as e:
        raise ConfigError(str(e)) from None
    for k in ("key_file", "token_file", "ledger_dir"):
        if not os.path.isabs(doc[k]):
            raise ConfigError(f"{k} must be an absolute path")
    provider, client = _num(doc, "provider_timeout_s"), _num(doc, "client_timeout_s")
    if provider > client - MIN_MARGIN_S:
        raise ConfigError(f"provider_timeout_s ({provider:g}) must be at least {MIN_MARGIN_S:g} s below client_timeout_s ({client:g}): "
                          "the proxy's 504 has to arrive before Mission Control gives up on a call the proxy still bills")
    return Config(doc["listen_host"], port, doc["base_url"], doc["alias"], doc.get("provider_model_id", doc["alias"]), Path(doc["key_file"]),
                  Path(doc["token_file"]), Path(doc["ledger_dir"]), provider, client)


def load(path) -> Config:
    try:
        doc = json.loads(Path(path).read_text())
    except (OSError, ValueError) as e:
        raise ConfigError(f"cannot read the config {path}: {e}") from None
    return parse(doc)
