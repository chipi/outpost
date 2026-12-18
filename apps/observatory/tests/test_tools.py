"""The Observatory's verbs that run a robot's own tool (observatory.tools): `observatory record --robot R ...` runs the command R's registration
names under `tools.record`, with the arguments after it, and says what is missing when R has none. The robot's code is never imported.
Run: cd apps/observatory && uv run python tests/test_tools.py"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from helpers import Checks

from runfile import installation

check = Checks("test_tools")
tmp = Path(tempfile.mkdtemp(prefix="tools-"))
rover = tmp / "rover"
rover.mkdir()
(rover / "profile.json").write_text((Path(__file__).resolve().parents[3] / "robots/duck/profile.json").read_text())
(rover / "echo.py").write_text("import json, sys\nprint(json.dumps(sys.argv[1:]))\nsys.exit(3 if 'fail' in sys.argv else 0)\n")
(rover / "registration.json").write_text(json.dumps({
    "registration": 1, "name": "rover", "profile": "profile.json", "status": "active", "environments": {"mujoco": {"status": "draft"}}, "tools": {"record": [sys.executable, "echo.py"]}}))
inst = tmp / "installation.json"
inst.write_text(json.dumps({"installation": 1, "robots": {"rover": {"registration": str(rover / "registration.json")}}}))

def observatory(*argv):
    env = {"PATH": "/usr/bin:/bin", "OUTPOST_INSTALLATION": str(inst), "HOME": str(tmp)}
    p = subprocess.run([sys.executable, "-m", "observatory.cli", "--data", str(tmp / "data"), *argv], capture_output=True, text=True, env=env,
                       cwd=rover)
    return p.returncode, p.stdout, p.stderr

code, out, err = observatory("record", "--robot", "rover", "run-1", "--live", "--out", "x")
check("the verb runs the robot's tool with the rest of the command line, flags and all", code == 0 and json.loads(out) == ["run-1", "--live", "--out", "x"], (code, out, err))
code, out, err = observatory("record", "--robot", "rover", "fail")
check("the tool's exit status is the command's", code == 3, (code, out, err))
code, out, err = observatory("picture", "--robot", "rover")
check("a robot with no such tool is told what it has", code != 0 and "registers no picture tool" in err and "record" in err, (code, err))
code, out, err = observatory("record", "--robot", "ghost")
check("an unregistered robot is named", code != 0 and "ghost" in err, (code, err))
code, out, err = observatory("runs", "nowhere", "--surprise")
check("a flag that is no verb's is still refused", code != 0 and "unrecognized" in err, (code, err))
check.done()
