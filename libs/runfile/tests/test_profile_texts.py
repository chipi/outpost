"""What the registered profiles and calibrations SAY (their `measured`, `why`, `description` and `about` texts feed the checksum, so a stale
one is a wrong record): none names a module, a program or an option the repo no longer has, and every repo path a text cites exists. And the
LEGO profiles hold the battery's span the code no longer carries (W8, 2026-12-13: 6000 and 8400 mV, moved unchanged).
Run: cd libs/runfile && uv run python tests/test_profile_texts.py"""

import json
import re
from pathlib import Path

from helpers import Checks

check = Checks("PROFILE TEXTS")
REPO = Path(__file__).resolve().parents[3]
FILES = sorted([*REPO.glob("robots/*/profile.json"), *REPO.glob("robots/*/calibration/*.json")])

# a name a removed package, program or option went by; and what a robot file used to be allowed to do
STALE = ("labrunner", "duck_lab", "nxt_lab", "--sim-mujoco", "ev3-mujoco-sim", "robot file may still set", "which win)")
CITED = re.compile(r"\b(?:apps|libs|robots|scenes|scripts)/[A-Za-z0-9_./-]+\.(?:py|json|md|xml|urdf|ldr)\b")


def texts(node, where=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from texts(v, f"{where}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from texts(v, f"{where}[{i}]")
    elif isinstance(node, str):
        yield where, node


check("there are profiles to read (five; the duck's calibration/sim.json, the last flat calibration file, went in RFC-0044 step 5)",
      len([f for f in FILES if f.name == "profile.json"]) >= 5, [f.name for f in FILES])
stale, missing = [], []
for f in FILES:
    for where, text in texts(json.loads(f.read_text())):
        stale += [f"{f.relative_to(REPO)}{where}: {s}" for s in STALE if s in text]
        for cited in CITED.findall(text):
            if "since deleted" in text and "cliff_replay.py" in cited:       # said to be gone, with the commit that has it
                continue
            if not (REPO / cited).exists():
                missing.append(f"{f.relative_to(REPO)}{where}: {cited}")
check("must fail: no profile or calibration text names a removed package, program or option", not stale, stale)
check("must fail: every repo path a profile or calibration text cites exists", not missing, missing)

for robot in ("nxt-shooterbot", "ev3-base", "ev3-track3r"):
    battery = json.loads((REPO / "robots" / robot / "profile.json").read_text()).get("battery") or {}
    check(f"{robot}: the battery's span is 6000 to 8400 mV, assumed and said so",
          (battery.get("empty_mv"), battery.get("full_mv")) == (6000, 8400) and battery.get("measured", "").startswith("assumed") and battery.get("why"), battery)

check.done()
