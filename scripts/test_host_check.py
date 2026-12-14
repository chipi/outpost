"""Self-test of scripts/host-check's two agreements with scripts/host-setup (no Pollen checkout needed): the touches version it asks for is the
one the setup applies (both read it from the patch), and the files it allows beyond Pollen's commits include every file our patches change.

    python3 scripts/test_host_check.py"""

import importlib.machinery
import importlib.util
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name: str, file: str):
    loader = importlib.machinery.SourceFileLoader(name, str(ROOT / "scripts" / file))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    loader.exec_module(mod)
    return mod


hc, hs = load("host_check", "host-check"), load("host_setup", "host-setup")
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


setup_version = re.search(r"touches op, (v\d+)", hs.TOUCH_PATCHED).group(1)
check("host-check asks for the touches version host-setup applies", hc.touches_version() == setup_version, (hc.touches_version(), setup_version))
patches = ROOT / "robots" / "duck" / "sim" / "patches"
changed = lambda patch: re.findall(r"^\+\+\+ b/(\S+)", (patches / patch).read_text(), re.M)    # noqa: E731
odometry = changed("robotd-odometry-scale.patch")
check("the odometry patch changes files in microduck", len(odometry) >= 3, odometry)
check("host-check allows every file the odometry patch changes", all(f" M {f}" in hc.ALLOWED["microduck"] for f in odometry),
      [f for f in odometry if f" M {f}" not in hc.ALLOWED["microduck"]])
check("... and the duck-sim patch's script", " M scripts/duck-sim" in hc.ALLOWED["microduck"])
print("HOST-CHECK SELF-TEST", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
