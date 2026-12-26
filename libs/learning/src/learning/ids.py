"""The identity of a job, a bundle and a file: the sha256 of the canonical JSON (outpost_modelgate's, the form RFC-0056 uses)."""

import hashlib
import re
from pathlib import Path

from outpost_modelgate.canon import canonical_json

__all__ = ["canonical_json", "doc_sha256", "file_sha256", "is_sha256"]

_HEX64 = re.compile(r"[0-9a-f]{64}")


def doc_sha256(doc) -> str:
    return hashlib.sha256(canonical_json(doc)).hexdigest()


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def is_sha256(v) -> bool:
    return isinstance(v, str) and bool(_HEX64.fullmatch(v))
