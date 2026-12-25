"""RFC-0052 section 4: a sealed cache is call records keyed by `request_sha256`, and its identity is one SHA-256 over the
records sorted by key. Replay answers only from one. How a cache is stored is not designed here (open question 4): the
caller keeps the records and hands them in."""

import copy

from .canon import canonical_json, record_request_sha256, sha256_hex


class CacheError(Exception):
    pass


class SealedCache:
    def __init__(self, records, expected_sha256=None):
        """`records` are live call records that gave an answer. Refused: any other record, a record whose key does not
        recompute from itself, two records of one key, and an identity that is not `expected_sha256` (the profile's full hash)."""
        by_key = {}
        for r in records:
            if r["status"] != "answer" or r["mode"] != "live":
                raise CacheError("only a live call that gave an answer goes into a sealed cache")
            if record_request_sha256(r) != r["request_sha256"]:
                raise CacheError(f"record {r['request_sha256']} does not recompute to its key")
            if r["request_sha256"] in by_key:
                raise CacheError(f"two records hold the key {r['request_sha256']}")
            by_key[r["request_sha256"]] = r
        self._records = by_key
        self.sha256 = sha256_hex(canonical_json([by_key[k] for k in sorted(by_key)]))
        if expected_sha256 is not None and expected_sha256 != self.sha256:
            raise CacheError(f"the cache's identity is {self.sha256}, not the {expected_sha256} asked for")

    @property
    def short(self) -> str:
        """The `remote@<sha8>` suffix."""
        return self.sha256[:8]

    def lookup(self, key):
        """A copy of the recorded result ({"items": ...} or {"proposal": ...}), or None."""
        r = self._records.get(key)
        if r is None:
            return None
        return {k: copy.deepcopy(r["answer"][k]) for k in ("items", "proposal") if k in r["answer"]}

    def __len__(self):
        return len(self._records)
