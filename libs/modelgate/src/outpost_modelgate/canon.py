"""RFC-0052 section 4: the canonical JSON and the hashes. `request_sha256` is the cache key."""

import hashlib
import json
import math

from .contract import CONTRACT_VERSION


def _norm(v):
    if isinstance(v, bool) or v is None or isinstance(v, (int, str)):
        return v
    if isinstance(v, float):
        if not math.isfinite(v):
            raise ValueError("a non-finite number has no canonical form")
        return int(v) if v == int(v) else v
    if isinstance(v, (list, tuple)):
        return [_norm(x) for x in v]
    if isinstance(v, dict):
        if not all(isinstance(k, str) for k in v):
            raise ValueError("an object key must be a string")
        return {k: _norm(x) for k, x in v.items()}
    raise ValueError(f"{type(v).__name__} has no canonical form")


def canonical_json(doc) -> bytes:
    """UTF-8, keys sorted, no whitespace; an integral number has no fraction or exponent, any other its shortest round-trip form."""
    return json.dumps(_norm(doc), sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def key_doc(*, segment, model, provider_model_id, prompt_template_version, settings, body, image_sha256,
            contract_version=CONTRACT_VERSION):
    """`body` is {"query": ...}, {"task": ..., "constraints": ...} or, for a passthrough, {"messages": ...}.

    frame.id, frame.captured_at_ns, frame.people_checked and mode are not in it: the same pixels asked the same way are
    the same call. The parser version is not either: it lives in the sealed bundle."""
    doc = {"contract_version": contract_version, "segment": segment, "model": model,
           "provider_model_id": provider_model_id, "prompt_template_version": prompt_template_version,
           "settings": settings, "image_sha256": image_sha256}
    doc.update(body)
    return doc


def request_sha256(**fields) -> str:
    return sha256_hex(canonical_json(key_doc(**fields)))


def record_request_sha256(record) -> str:
    """The key, recomputed from a call record alone (it carries every input).

    A passthrough record's `request` is {messages, settings}: only the messages are the body, the settings are the key's own."""
    req = record["request"]
    body = {"messages": req["messages"]} if "messages" in req else req
    return request_sha256(segment=record["segment"], model=record["model"],
                          provider_model_id=record["provider_model_id"],
                          prompt_template_version=record["prompt_template_version"], settings=record["settings"],
                          body=body, image_sha256=record["image_sha256"], contract_version=record["contract_version"])
