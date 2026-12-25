"""RFC-0052 section 2.3, last bullet: provider text is redacted before it is recorded, for every segment.

A provider's or LiteLLM's error body can echo a masked key. Removed: the key's value, its masked last-four forms
(`sk-...1234`, `...1234`), any `Bearer <token>`, any `sk-` token and the value after LiteLLM's `Key Hash (Token) =`. A bare
four-character run is never removed: it would eat coordinates and ids."""

import re

MARK = "[redacted]"
_BEARER = re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{8,}")
_KEY_HASH = re.compile(r"key hash \(token\)\s*=\s*\S+", re.IGNORECASE)
_SK = re.compile(r"\bsk-[A-Za-z0-9_.\-]{4,}")


def redact(text: str, secrets=()) -> str:
    for s in sorted((s for s in secrets if s), key=len, reverse=True):
        text = text.replace(s, MARK)
        if len(s) > 4:
            text = text.replace("sk-..." + s[-4:], MARK).replace("..." + s[-4:], MARK)
    return _SK.sub(MARK, _KEY_HASH.sub(MARK, _BEARER.sub(MARK, text)))
