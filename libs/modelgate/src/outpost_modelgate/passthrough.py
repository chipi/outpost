"""RFC-0052 section 2.3: the record of a raw chat passthrough (`language.goals`, through the proxy).

A passthrough call has no typed request, answer, prompt template or parser. Its key is an audit key, not a replay key: a
passthrough call is never replayed and never evaluated."""

from .canon import request_sha256, sha256_hex
from .contract import call_record, call_summary
from .redact import redact
from .registry import DEFAULT_RESPONSE_CAP

SEGMENT = "language.goals"
PARSER_VERSION = "passthrough"


def passthrough_refusal(messages):
    """None, or why the proxy refuses the call: the first message must be a system message with text content."""
    if not isinstance(messages, list) or not messages or not isinstance(messages[0], dict) \
            or messages[0].get("role") != "system" or not isinstance(messages[0].get("content"), str):
        return "the first message must be a system message with text content"
    return None


def prompt_template_version(messages) -> str:
    """"sha256:" and the SHA-256 of the system message's text as sent; the value RFC-0053 calls `prompt_sha256`."""
    why = passthrough_refusal(messages)
    if why:
        raise ValueError(why)
    return "sha256:" + sha256_hex(messages[0]["content"].encode("utf-8"))


def cap_text(text: str, cap: int):
    """(text cut to `cap` UTF-8 bytes, whether it was cut)."""
    raw = text.encode("utf-8")
    if len(raw) <= cap:
        return text, False
    return raw[:cap].decode("utf-8", "ignore"), True


def passthrough_record(*, messages, settings, model, provider_model_id, response_raw="", reason=None, started_at_ns,
                       latency_ms, tokens_in=None, tokens_out=None, cost_usd=None, served_model=None, secrets=(),
                       response_cap=DEFAULT_RESPONSE_CAP):
    """The call record of a forwarded request, `reason` None when the provider answered. `settings` is every field of the
    forwarded body except `model` and `messages`. Provider text is redacted of `secrets` before it is capped."""
    version = prompt_template_version(messages)
    sha = request_sha256(segment=SEGMENT, model=model, provider_model_id=provider_model_id,
                         prompt_template_version=version, settings=settings, body={"messages": messages},
                         image_sha256=None)
    raw, truncated = cap_text(redact(response_raw, secrets), response_cap)
    summary = call_summary(mode="live", status="answer" if reason is None else "no_answer", reason=reason,
                           request_sha256=sha, image_sha256=None, latency_ms=latency_ms, tokens_in=tokens_in,
                           tokens_out=tokens_out, started_at_ns=started_at_ns)
    return call_record(summary, segment=SEGMENT, model=model, provider_model_id=provider_model_id, settings=settings,
                       prompt_template_version=version, parser_version=PARSER_VERSION,
                       request={"messages": messages, "settings": settings}, response_raw=raw, answer=None,
                       response_truncated=truncated, cost_usd=cost_usd, served_model=served_model)
