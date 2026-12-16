"""Loopback only. The remote entrance (TLS, a token) is designed later (ADR-0042 decisions 4 and 5),
so until then both faces refuse any address that is not this machine's."""

import ipaddress
import re

LOOPBACK = "127.0.0.1"


# `require_loopback` and `require_port` are copied in apps/workshop (seam.py, server.py): the Workshop imports nothing of
# the repository, by design. Integration makes one copy (VIEWER-PLATFORM-PLAN step 7); libs/sensor/tests/test_copies_agree.py holds them to the same answers.
def require_loopback(host: str) -> str:
    try:
        ok = ipaddress.ip_address(host).is_loopback
    except ValueError:
        ok = host == "localhost"
    if not ok:
        raise ValueError(
            f"refusing to bind {host!r}: the sensor reader listens on loopback only "
            "(the remote entrance is not built, ADR-0042 decisions 4 and 5)"
        )
    return host


def require_port(port) -> int:
    """There is no default port: the caller names one, or 0 for a free one."""
    if not isinstance(port, int) or isinstance(port, bool) or not 0 <= port <= 65535:
        raise ValueError(f"a port is required (0 to 65535, 0 for a free one), got {port!r}")
    return port


def parse_range(header: str | None, size: int) -> tuple[int, int] | None:
    """(first, last) bytes, inclusive, of a single `Range: bytes=...`; None for no header (the whole file). ValueError when it cannot be
    satisfied. A header that is not a single byte range is ignored, as RFC 9110 lets a server do."""
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", (header or "").strip())
    if not m or not (m[1] or m[2]):
        return None
    if not m[1]:  # the last N bytes
        n = int(m[2])
        if n == 0 or size == 0:
            raise ValueError("unsatisfiable")
        return max(0, size - n), size - 1
    first = int(m[1])
    last = min(int(m[2]), size - 1) if m[2] else size - 1
    if first >= size or last < first:
        raise ValueError("unsatisfiable")
    return first, last
