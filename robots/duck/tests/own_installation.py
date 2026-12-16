"""Imported first by a test that asks the robot registry which robots exist (outpost_runner.robots): this machine's installation file must not answer.
It names a file of its own, in the scratch root, that registers the duck by its registration and nothing else, and removes it at exit."""

import atexit
import json
import os
import shutil
import tempfile
from pathlib import Path

from runfile import installation
from runfile.scratch import scratch_root

_dir = Path(tempfile.mkdtemp(prefix="duck-inst-", dir=scratch_root()))
atexit.register(shutil.rmtree, _dir, True)
FILE = _dir / "installation.json"
FILE.write_text(json.dumps({"installation": 1, "robots": {"duck": {"registration": str(Path(__file__).resolve().parents[1] / "registration.json")}}}))
os.environ[installation.ENV] = str(FILE)
