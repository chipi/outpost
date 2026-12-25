"""The model gateway (RFC-0052, ADR-0044). Standard library only; imports nothing of the lab.

The key-file helper is outpost_modelgate.keyfile, for a caller to import: the call path never uses it."""

from .cache import CacheError, SealedCache
from .canon import canonical_json, record_request_sha256, request_sha256
from .contract import CONTRACT_VERSION, REASONS, check_answer, validate_request
from .gateway import Gateway
from .passthrough import passthrough_record, passthrough_refusal, prompt_template_version
from .redact import redact
from .registry import ModelEntry, Registry
from .transport import failure_for_status

__all__ = ["CONTRACT_VERSION", "REASONS", "CacheError", "Gateway", "ModelEntry", "Registry",
           "SealedCache", "canonical_json", "check_answer", "failure_for_status", "passthrough_record",
           "passthrough_refusal", "prompt_template_version", "record_request_sha256", "redact",
           "request_sha256", "validate_request"]
