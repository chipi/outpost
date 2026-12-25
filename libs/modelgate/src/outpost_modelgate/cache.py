"""RFC-0052 section 4: a sealed cache is call records keyed by `request_sha256`, and its identity is one SHA-256 over the
records sorted by key. Replay answers only from one. How a cache is stored is not designed here (open question 4): the
caller keeps the records and hands them in."""

import copy

from .canon import canonical_json, record_request_sha256, sha256_hex
from .contract import SUMMARY_KEYS, check_answer


class CacheError(Exception):
    pass


def _checked(r):
    """The record's own key, or why it cannot be sealed (CacheError)."""
    try:
        if r["status"] != "answer" or r["mode"] != "live":
            raise CacheError("only a live call that gave an answer goes into a sealed cache")
        if record_request_sha256(r) != r["request_sha256"]:
            raise CacheError(f"record {r['request_sha256']} does not recompute to its key")
        doc = dict(r["answer"], call={k: r[k] for k in SUMMARY_KEYS})
        why = check_answer(doc, r["request"]["frame"])
        if why:
            raise CacheError(f"record {r['request_sha256']} holds an answer that is not valid: {why}")
        return r["request_sha256"]
    except (KeyError, TypeError, AttributeError, ValueError):
        raise CacheError("a record is missing a field the cache needs, or one is of the wrong type") from None


class SealedCache:
    def __init__(self, records, expected_sha256=None):
        """`records` are live call records that gave an answer. Refused: any other record, a record whose key does not
        recompute from itself, an answer that fails check_answer, and an identity that is not `expected_sha256` (the profile's
        full hash). Re-asking a frame is normal, so records of one key are kept as the earliest by `started_at_ns` (then by
        their canonical text, so the choice is the same in any order); how many were dropped is `duplicates`."""
        by_key, self.duplicates = {}, 0
        for r in records:
            key = _checked(r)
            if key in by_key:
                self.duplicates += 1
                if (r["started_at_ns"], canonical_json(r)) >= (by_key[key]["started_at_ns"], canonical_json(by_key[key])):
                    continue
            by_key[key] = r
        self._records = by_key
        self.sha256 = sha256_hex(canonical_json([by_key[k] for k in sorted(by_key)]))
        if expected_sha256 is not None and expected_sha256 != self.sha256:
            raise CacheError(f"the cache's identity is {self.sha256}, not the {expected_sha256} asked for")

    @property
    def short(self) -> str:
        """The `remote@<sha8>` suffix."""
        return self.sha256[:8]

    def lookup(self, key):
        """A deep copy of the recorded result ({"items": ...} or {"proposal": ...}), or None."""
        r = self._records.get(key)
        if r is None:
            return None
        return {k: copy.deepcopy(r["answer"][k]) for k in ("items", "proposal") if k in r["answer"]}

    def __len__(self):
        return len(self._records)
