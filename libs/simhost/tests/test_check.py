"""Self-test of outpost-host check's two agreements with outpost-host setup (no Pollen checkout needed): the touches version it asks for is the
one the setup applies (both read it from the patch), and the files it allows beyond Pollen's commits include every file our patches change.

    cd libs/simhost && uv run python tests/test_check.py"""

import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]

from outpost_host import check as hc, setup as hs
failures = []

def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)

setup_version = re.search(r"touches op, (v\d+)", hs.TOUCH_PATCHED).group(1)
check("outpost-host check asks for the touches version outpost-host setup applies", hc.touches_version() == setup_version, (hc.touches_version(), setup_version))
patches = ROOT / "robots" / "duck" / "sim" / "patches"
changed = lambda patch: re.findall(r"^\+\+\+ b/(\S+)", (patches / patch).read_text(), re.M)    # noqa: E731
odometry = changed("robotd-odometry-scale.patch")
check("the odometry patch changes files in microduck", len(odometry) >= 3, odometry)
check("outpost-host check allows every file the odometry patch changes", all(f" M {f}" in hc.ALLOWED["microduck"] for f in odometry),
      [f for f in odometry if f" M {f}" not in hc.ALLOWED["microduck"]])
check("... and the duck-sim patch's script", " M scripts/duck-sim" in hc.ALLOWED["microduck"])
check("the odometry patch carries the marker outpost-host setup looks for, once", (patches / "robotd-odometry-scale.patch").read_text().count(hs.ODOMETRY_PATCHED) == 1)
check("... and the marker of any version is in this one's, so setup can take an older one off first", hs.ODOMETRY_ANY in hs.ODOMETRY_PATCHED)
with tempfile.TemporaryDirectory() as tmp:
    lib = Path(tmp) / "odometry" / "src" / "lib.rs"
    lib.parent.mkdir(parents=True)
    for what, text, want in (("this version", f"/// {hs.ODOMETRY_PATCHED}: the distance", "PASS"), ("an older version, whose robotd ignores the settings we write", f"/// {hs.ODOMETRY_ANY}): the distance", "FAIL"),
                             ("no patch of ours", "pub struct Odometry;", "FAIL")):
        lib.write_text(text)
        got = hc.odometry_patch(Path(tmp))
        check(f"the machine check on robotd's odometry, {what}: {want}", got[0] == want and (want == "PASS" or "outpost-host setup" in got[2]), got)
print("HOST-CHECK SELF-TEST", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
