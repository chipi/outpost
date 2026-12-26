"""Self-test of scripts/check_test_stacks.py: a Mission Control test that starts a gate, a referee, a connector or a simulator itself fails, the two files that
may (corepath.py, standin.py) and a test that only names them in a docstring or a robot's own fields pass, and the tree as it is passes. Run by `make check-boundaries`.

    python3 scripts/test_check_test_stacks.py"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_test_stacks as cts  # noqa: E402

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def run(files: dict) -> list:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp).joinpath(*cts.TESTS)
        folder.mkdir(parents=True)
        for name, text in files.items():
            (folder / name).write_text(text)
        return cts.check(Path(tmp))


PLANTED = {
    "outpost-gate": 'import subprocess\nsubprocess.Popen(["/x/.venv/bin/outpost-gate", "--robot", "duck"])\n',
    "outpost-runner referee": 'import subprocess\nsubprocess.run(["outpost-runner", "referee", "--bind", "127.0.0.1:1"])\n',
    "the gate on a fake brick": 'import subprocess\nsubprocess.Popen(["/r/.venv/bin/outpost-gate", "--robot", "nxt-shooterbot", "--fake"])\n',
    "outpost-connect": 'import os\nos.system("outpost-connect --gate 127.0.0.1:8001")\n',
    "ev3 gate program": 'import subprocess, sys\nsubprocess.Popen([sys.executable, "apps/ev3-gate/ev3_gate.py", "--port", "0"])\n',
    "the host service": 'import subprocess\nsubprocess.Popen(["uv", "run", "outpost-host", "serve"])\n',
    "the trainer service (a program)": 'import subprocess\nsubprocess.Popen(["uv", "run", "outpost-train", "serve"])\n',
    "the trainer service (a path to the program)": 'import subprocess\nsubprocess.Popen(["/x/.venv/bin/outpost-train", "serve", "--bind", "127.0.0.1:0"])\n',
    "an import of the trainer service": "import outpost_train\n",
    "an import of its service module": "from outpost_train.service import Service\n",
    "an import of a gate": "import ev3_gate\n",
    "an import of the runner": "from outpost_runner import navapi\n",
}
for what, text in PLANTED.items():
    found = run({"test_planted.py": text})
    check(f"must fail: a test that starts or imports {what}", len(found) >= 1 and "test_planted.py" in found[0], found)

check("corepath.py and standin.py may start them", run({"corepath.py": PLANTED["the host service"], "standin.py": PLANTED["outpost-gate"]}) == [])
check("a docstring or a comment that names a program runs nothing",
      run({"test_ok.py": '"""Mission Control against outpost-gate and outpost-runner referee, brought up by `outpost-host serve`."""\nimport subprocess\n# nxt-web --fake\n'
                         'subprocess.run(["git", "status"])\n'}) == [])
check("a robot's field that is called nxt-web, in a test that starts only git, is not a program", run({
    "test_ok.py": 'import subprocess\nPARTS = {"sim": ["nxt-web"], "real": ["nxt-web", "robotd-lite"]}\nsubprocess.run(["git", "rev-parse"])\n'}) == [])
check("a test that starts Mission Control and the Observatory is not a violation",
      run({"test_ok.py": 'import subprocess\nsubprocess.Popen(["uv", "run", "--frozen", "mission-control", "serve", "--port", "1"])\n'}) == [])
check("a program named in a file that starts nothing is not a violation (a name is data)", run({"test_ok.py": 'ADAPTERS = {"nxt-web": "lego", "outpost-gate": 1}\n'}) == [])

real = cts.check(Path(__file__).resolve().parents[1])
check("the tree: no Mission Control test starts a gate, a referee, a connector or a simulator itself", real == [], real)

if failures:
    print(f"FAIL test_check_test_stacks: {len(failures)} failed: {failures}")
    sys.exit(1)
print("PASS test_check_test_stacks")
