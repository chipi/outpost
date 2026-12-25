"""RFC-0052 section 6: which model is registered to which segment, through which adapter, with which limits.

Every default here is proposed and unmeasured (RFC-0052 section 5)."""

import ipaddress
from dataclasses import dataclass, field
from urllib.parse import urlsplit

DEFAULT_TIMEOUT_S = {"vision": 20, "planning": 45}
DEFAULT_LONGEST_SIDE_PX = 1024
DEFAULT_MAX_BYTES = 4 * 1024 * 1024
DEFAULT_RESPONSE_CAP = 64 * 1024


_LOCAL_SUFFIXES = (".ts.net", ".local", ".lan", ".internal")


def _plain_http_ok(host: str) -> bool:
    """http carries the key in the clear, so only to a host that is not on the public internet: loopback, a private,
    link-local or tailnet address, localhost, a one-label name (`homelab`) or a lab-network suffix."""
    if host == "localhost" or "." not in host and ":" not in host:
        return True
    try:
        return not ipaddress.ip_address(host).is_global
    except ValueError:
        return host.endswith(_LOCAL_SUFFIXES)


def check_base_url(url: str):
    parts = urlsplit(url)
    if parts.scheme == "https" and parts.hostname:
        return
    if parts.scheme == "http" and parts.hostname and _plain_http_ok(parts.hostname):
        return
    raise ValueError("base_url must be https, or http to a loopback, private or lab-network host")


@dataclass(frozen=True)
class ModelEntry:
    alias: str
    provider_model_id: str
    adapter: str                  # a key of adapters.ADAPTERS; "openai" is LiteLLM
    base_url: str
    segments: tuple
    settings: dict = field(default_factory=dict)   # the provider's own parameter names, sent as given
    max_side_px: int = DEFAULT_LONGEST_SIDE_PX
    max_bytes: int = DEFAULT_MAX_BYTES
    timeout_s: dict = field(default_factory=dict)  # by segment family, over DEFAULT_TIMEOUT_S
    response_cap: int = DEFAULT_RESPONSE_CAP
    coords: str = "pixels"        # the model's own coordinate convention, a key of adapters.COORDS (per model, not per route)

    def __post_init__(self):
        from .adapters import ADAPTERS
        if self.adapter not in ADAPTERS:
            raise ValueError(f"{self.alias}: adapter must be one of {', '.join(ADAPTERS)}")
        check_base_url(self.base_url)
        if self.coords not in ("pixels", "xy1000", "yx1000"):
            raise ValueError(f"{self.alias}: coords must be pixels, xy1000 or yx1000")

    def timeout_for(self, segment: str) -> float:
        family = segment.split(".")[0]
        return self.timeout_s.get(family, DEFAULT_TIMEOUT_S[family])


class Registry:
    def __init__(self, entries, defaults):
        """`defaults` maps a segment name to the alias a request without `model` uses."""
        self.entries = {e.alias: e for e in entries}
        self.defaults = dict(defaults)

    def resolve(self, segment: str, alias=None):
        """(entry, None), or (None, why not)."""
        alias = alias or self.defaults.get(segment)
        if alias is None:
            return None, f"the registry has no default model for {segment}"
        entry = self.entries.get(alias)
        if entry is None:
            return None, f"model {alias} is not in the registry"
        if segment not in entry.segments:
            return None, f"model {alias} is not registered to {segment}"
        return entry, None
