"""Where `mission-control serve` and `token` keep the store when --state is not given (mission_control.cli.state_folder, ADR-0043): --state or
$MISSION_CONTROL_STATE first, else <data>/state/control from the installation; never a `state` folder in the working directory, which is where it was.
Run: cd apps/mission-control && uv run python tests/test_state_folder.py"""

import contextlib
import io
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from common import check, finish
from mission_control import cli
from runfile import installation

tmp = Path(tempfile.mkdtemp(prefix="state-folder-", dir=os.environ.get("TMPDIR")))
lab = tmp / "lab.json"
lab.write_text(json.dumps({"installation": 1, "data": str(tmp / "data")}))
bare = tmp / "bare.json"
bare.write_text(json.dumps({"installation": 1}))


def state(installation_file: Path, given=None):
    os.environ[installation.ENV] = str(installation_file)
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        return cli.state_folder(SimpleNamespace(state=given)), err.getvalue()


got, _ = state(lab)
check("no --state: <data>/state/control from the installation", got == tmp / "data/state/control", got)
got, _ = state(lab, tmp / "given")
check("--state wins", got == tmp / "given", got)
got, said = state(bare)
check("an installation naming no `data`: no folder, and the message says what to give", got is None and "--state" in said and "MISSION_CONTROL_STATE" in said and "`data`" in said, said)
got, said = state(tmp / "absent.json")
check("no installation file: the same, no relative `state`", got is None and "--state" in said, (got, said))
finish("state folder")
