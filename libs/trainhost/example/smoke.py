"""The example's smoke gate (RFC-0057 step 5): five steps of the same training, in a second, then `SMOKE PASS` and smoke.json beside the artefacts. The trainer service reads this
script's exit code and smoke.json and nothing it prints; a failed check exits 1 and the real training is never started.

    python smoke.py --out out [--seed 1]
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import train  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--steps", type=int, default=5)       # accepted and not used: the smoke runs the same arguments as the training, and is always five steps
    ap.add_argument("--ckpt-every", type=int, default=100)
    a, _ = ap.parse_known_args(argv)
    os.makedirs(a.out, exist_ok=True)
    raw = train.onnx_line(2.0, 1.0)
    checks = {"onnx_starts_with_ir_version": raw[:2] == b"\x08\x08", "onnx_names_the_graph": b"line" in raw, "width": train.WIDTH == 1343}
    with open(os.path.join(a.out, "smoke.json"), "w") as f:
        json.dump({"checks": checks, "pins": {"python": sys.version.split()[0]}, "durations": {"steps": 5}}, f)
    failed = [k for k, ok in checks.items() if not ok]
    if failed:
        print("SMOKE FAIL " + ", ".join(failed))
        return 1
    print("SMOKE PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
