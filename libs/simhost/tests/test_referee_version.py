"""A host service's `up` with a `profile_version` starts the robot's referee on that stored version (RFC-0044 step 6b): `--profile-version N`, beside the connector's own
`profile` (the same file); with none, the referee's command has no such flag (it reads the installation's source, as before).
Run: make test-libs, or cd libs/simhost && uv run python tests/test_referee_version.py"""

import sys
import types

from outpost_host import drivers

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


check("a job with a profile version: the referee is given it", drivers._referee_version_args(types.SimpleNamespace(profile_version=3)) == ["--profile-version", "3"])
check("a job with none: the referee is given nothing", drivers._referee_version_args(types.SimpleNamespace(profile_version=None)) == [])

print("PASS" if not failures else f"FAIL: {failures}")
sys.exit(1 if failures else 0)
