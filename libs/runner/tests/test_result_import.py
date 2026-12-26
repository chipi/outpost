"""outpost-runner model import --bundle (RFC-0057 step 1): a result bundle goes through learning's import with the runner's own model writer. The CLI prints the
receipt as JSON and it is the library's receipt; without --confirm nothing is written; --confirm needs the installation's import key file (there is no
unauthenticated mode); a refusal is a non-zero exit naming the code; the written record is valid by the reader's own check. The old single-.onnx form is
test_model_import.py's. No simulator, no onnxruntime.
Run: cd libs/runner && uv run python tests/test_result_import.py"""

import atexit
import contextlib
import io
import json
import os
import shutil
import tempfile
from pathlib import Path

from learning import importer, synthetic
from outpost_runner import model
from runfile import installation, layout, modelrecord

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="result-import-"))
atexit.register(shutil.rmtree, tmp, True)
KEY = "runner-test-import-key-0123456789"


def lab(name, key=KEY):
    root = tmp / name
    root.mkdir()
    doc = {"installation": 1, "data": str(root / "data")}
    if key:
        (root / "import.key").write_text(key + "\n")
        os.chmod(root / "import.key", 0o600)
        doc["import_key_file"] = str(root / "import.key")
    (root / "installation.json").write_text(json.dumps(doc))
    return root, root / "installation.json"


def cli(argv):
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = model.main(argv)
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
            err.write(str(e.code))
    return code, out.getvalue(), err.getvalue()


root, ipath = lab("ok")
inst = installation.load(ipath)
b = synthetic.make_result(root / "b")
code, out, err = cli(["import", "--bundle", str(b.folder), "--installation", str(ipath)])
check("without --confirm the CLI is a check: exit 0, the receipt on stdout with written false, nothing created",
      code == 0 and json.loads(out)["written"] is False and not layout.training(inst).exists() and not layout.models(inst).exists(), (code, out, err))
lib = importer.import_result(b.folder, inst, write_model=model.import_model)
check("the CLI's check receipt is the library's, field for field", json.loads(out) == lib, (json.loads(out), lib))
code, out, err = cli(["import", "--bundle", str(b.folder), "--installation", str(ipath), "--confirm", "--job", b.job_id])
r = json.loads(out)
check("--confirm with the installation's key: exit 0, written true, the model in models/ with its record and provenance",
      code == 0 and r["written"] is True and all((layout.models(inst) / n).is_file() for n in r["models"]) and r["caller"] == "cli", (code, out, err))
rec = modelrecord.check(json.loads((layout.models(inst) / f"{b.sha}.onnx.json").read_text()), "the record")
check("the record is valid by the reader's own check, written by the real import_model", rec["sha256"] == b.sha and rec["robot"] == "duck", rec)
code2, out2, _ = cli(["import", "--bundle", str(b.folder), "--installation", str(ipath), "--confirm"])
check("the same bundle again: the same receipt (the CLI and the library agree)", code2 == 0 and json.loads(out2) == r == json.loads((layout.training(inst) / b.job_id / "receipt.json").read_text()), out2)
code, out, err = cli(["import", "--bundle", str(b.folder), "--installation", str(ipath), "--check-only"])
check("--check-only on a bundle already imported: written false, exit 0", code == 0 and json.loads(out)["written"] is False, out)

for label, argv, words in (("a wrong --job", ["--job", "f" * 64, "--confirm"], "wrong_job"),
                           ("both --check-only and --confirm", ["--check-only", "--confirm"], "not allowed")):
    root2, ip2 = lab("refuse-" + label.split()[-1])
    b2 = synthetic.make_result(root2 / "b")
    code, out, err = cli(["import", "--bundle", str(b2.folder), "--installation", str(ip2)] + argv)
    check(f"must fail: {label}: non-zero, saying why", code != 0 and words in (err + out), (code, err))
    check(f"   and nothing was written: {label}", not (root2 / "data").exists())

root3, ip3 = lab("nokey", key=None)
b3 = synthetic.make_result(root3 / "b")
code, out, err = cli(["import", "--bundle", str(b3.folder), "--installation", str(ip3), "--confirm"])
check("must fail: --confirm with no import_key_file in the installation exits non-zero, naming the key", code != 0 and "import_key_file" in err, (code, err))
check("   and nothing was written", not (root3 / "data").exists())
code, out, err = cli(["import", "--bundle", str(b3.folder), "--installation", str(ip3)])
check("a check needs no key", code == 0 and json.loads(out)["written"] is False, (code, err))

root4, ip4 = lab("otherkey")
(root4 / "other.key").write_text("not-the-installations-key\n")
os.chmod(root4 / "other.key", 0o600)
b4 = synthetic.make_result(root4 / "b")
code, out, err = cli(["import", "--bundle", str(b4.folder), "--installation", str(ip4), "--confirm", "--key-file", str(root4 / "other.key")])
check("must fail: --key-file holding a key other than the installation's: unauthorized", code != 0 and "unauthorized" in err, (code, err))
check("   and nothing was written", not (root4 / "data").exists())
code, out, err = cli(["import", "--bundle", str(b4.folder), "--installation", str(ip4), "--confirm", "--key-file", str(root4 / "import.key")])
check("--key-file naming the installation's own key file works", code == 0 and json.loads(out)["written"] is True, (code, err))

code, out, err = cli(["import", "--bundle", str(b4.folder / "nope"), "--installation", str(ip4)])
check("must fail: a bundle folder that does not exist", code != 0, (code, err))
code, out, err = cli(["import", str(b4.folder / "result.json"), "--bundle", str(b4.folder), "--installation", str(ip4)])
check("must fail: a model file and --bundle together", code != 0, (code, err))
check("the old form is still in the docstring and the new one beside it", "--bundle" in model.__doc__ and "outpost-runner model import <SHA256>.onnx" in model.__doc__)

print("\nRESULT IMPORT " + ("FAIL" if failures else "PASS"))
raise SystemExit(1 if failures else 0)
