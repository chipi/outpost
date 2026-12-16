"""The shared gate flags: --bind is HOST:PORT, with the host defaulting to loopback and nothing else defaulted."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from outpost_gate import args as A  # noqa: E402

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


check("127.0.0.1:8001 reads as host and port", A.parse_bind("127.0.0.1:8001") == ("127.0.0.1", 8001))
check(":0 is loopback and any free port", A.parse_bind(":0") == ("127.0.0.1", 0))
for bad in ("8001", "host:", "host:x", "host:70000", ""):
    try:
        A.parse_bind(bad)
        check(f"{bad!r} is refused", False)
    except ValueError as exc:
        check(f"{bad!r} is refused, naming the flag", "--bind" in str(exc), str(exc))
ap = A.argparse.ArgumentParser()
A.add_common(ap)
try:
    ap.parse_args(["--robot", "r"])
    check("--bind is required: no gate has a default port", False)
except SystemExit:
    check("--bind is required: no gate has a default port", True)
ns = ap.parse_args(["--robot", "r", "--bind", "127.0.0.1:1"])
check("--env is real unless said", ns.env == "real" and ns.fake is False, ns)

print("ARGS " + ("PASS" if not failures else "FAIL: " + "; ".join(failures)))
sys.exit(1 if failures else 0)
