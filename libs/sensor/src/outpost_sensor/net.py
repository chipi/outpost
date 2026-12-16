"""Loopback only. The remote entrance (TLS, a token) is designed later (ADR-0042 decisions 4 and 5),
so until then both faces refuse any address that is not this machine's."""

import ipaddress

LOOPBACK = "127.0.0.1"


# `require_loopback` and `require_port` are copied in apps/workshop (seam.py, server.py), `parse_range` in view.py and seam.py: the Workshop imports nothing of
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
