"""What the learning tests share: a check that prints PASS or FAIL, a scratch folder under TMPDIR, an installation file, and a model writer
standing in for `outpost-runner model import` (learning may not import the runner; the runner's own test uses the real one)."""

import atexit
import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from runfile import installation, modelrecord


class Checks:
    def __init__(self, label: str):
        self.label, self.failures = label, []

    def __call__(self, name, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
        if not cond:
            self.failures.append(name)

    def done(self):
        print(self.label, "FAIL " + ", ".join(self.failures) if self.failures else "PASS")
        sys.exit(1 if self.failures else 0)


def scratch(prefix: str) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix=prefix))
    atexit.register(shutil.rmtree, tmp, True)
    return tmp


KEY = "import-key-for-tests-0123456789"


def make_installation(tmp: Path, *, key: str | None = KEY, key_mode=0o600, models: Path | None = None, extra=None):
    """An installation file in `tmp` naming a data folder, an import key file (None: unset), and optionally a models folder; the loaded Installation."""
    doc = {"installation": 1, "data": str(tmp / "data")}
    if models is not None:
        doc["models"] = str(models)
    if key is not None:
        kf = tmp / "import.key"
        kf.write_text(key + "\n")
        os.chmod(kf, key_mode)
        doc["import_key_file"] = str(kf)
    doc.update(extra or {})
    p = tmp / "installation.json"
    p.write_text(json.dumps(doc))
    return installation.load(p)


def write_model(model: Path, folder: Path) -> Path:
    """The model writer a test hands the importer: what `outpost_runner.model.import_model` does, to the same record, without the runner."""
    digest = hashlib.sha256(model.read_bytes()).hexdigest()
    if model.name != f"{digest}.onnx":
        raise SystemExit(f"{model.name} is not named by its checksum")
    side = json.loads(Path(str(model) + ".json").read_text())
    record = modelrecord.for_model(digest, side["robot"], side["layer"], side.get("task"), side["policy_step_s"], side["lateral_limit"])
    modelrecord.check(record, "the record")
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(model, modelrecord.model_path(folder, digest))
    out = modelrecord.record_path(folder, digest)
    out.write_text(json.dumps(record, indent=2) + "\n")
    return out
