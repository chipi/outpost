"""RFC-0052 section 2.3, last bullet: provider text is redacted before it is recorded, for every segment.

A provider's or LiteLLM's error body can echo a masked key. Removed: the key's value, its last four characters, any
`Bearer <token>`, any `sk-` token (LiteLLM echoes the last four as `sk-...1234`) and the value after LiteLLM's
`Key Hash (Token) =`."""

import re

MARK = "[redacted]"
_BEARER = re.compile(r"bearer\s+[^\s\"',;]+", re.IGNORECASE)
_KEY_HASH = re.compile(r"key hash \(token\)\s*=\s*\S+", re.IGNORECASE)
_SK = re.compile(r"sk-[A-Za-z0-9_.\-]*")


def redact(text: str, secrets=()) -> str:
    for s in sorted((s for s in secrets if s), key=len, reverse=True):
        text = text.replace(s, MARK)
        if len(s) > 4:
            text = text.replace(s[-4:], MARK)
    return _SK.sub(MARK, _KEY_HASH.sub(MARK, _BEARER.sub(MARK, text)))
