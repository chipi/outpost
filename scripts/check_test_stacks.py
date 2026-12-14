"""A Mission Control test never assembles its own stack (ADR-0040 decision 7, OPEN-ITEMS W4). Run by `make check-boundaries`.

    python3 scripts/check_test_stacks.py [ROOT]

Every Python file of `apps/mission-control/tests/` is read with `ast`. A robot that is simulated for real is reached through
`tests/corepath.py` (the host service and Mission Control's API); a gate on stand-in hardware for an adapter's protocol is started in
`tests/standin.py`. Those two files are the only ones allowed to start a gate, a referee (`lab-nav-server`), a connector or a simulator.
In any other test file a failure is:

- an import of a module that is a stack's own (`ev3_gate`, `ev3_sim`, `outpost_host`, `outpost_runner`, `outpost_connect`, `simhost`, ...);
- a file that starts a process (`subprocess.*`, `os.system`, `os.exec*`, `os.spawn*`, `asyncio.create_subprocess_*`) and names one of
  those programs (`lab-gate`, `lab-nav-server`, `lab-up`, `lego-connect`, `outpost-host`, `ev3_gate.py`, `ev3_sim.py`, a path ending in `/nxt-web`
  or `/duck-sim`, `NXT_WEB`) or one of their stand-in flags (`--fake`, `--sim`) in a string. Docstrings and comments are not strings that run.

It is a lint for honest code, not a wall: a program named by a computed string is not seen."""

import ast
import re
import sys
from pathlib import Path

TESTS = ("apps", "mission-control", "tests")
ALLOWED = {"corepath.py", "standin.py"}
STACK_MODULES = {"ev3_gate", "ev3_sim", "ev3_sim_mujoco", "nxt_lab", "outpost_brick", "outpost_host", "outpost_runner", "outpost_connect", "outpost_gate", "outpost_mujoco",
                 "legoconnect", "simhost", "labrunner", "duck"}
SPAWN = {"subprocess": {"Popen", "run", "call", "check_call", "check_output", "getoutput", "getstatusoutput"},
         "os": {"system", "popen", "execv", "execve", "execvp", "execvpe", "execl", "execle", "execlp", "execlpe", "spawnv", "spawnve", "spawnvp", "spawnvpe",
                "spawnl", "spawnle", "spawnlp", "spawnlpe", "posix_spawn", "posix_spawnp"},
         "asyncio": {"create_subprocess_exec", "create_subprocess_shell"}}
PROGRAM = re.compile(r"\b(lab-gate|lab-nav-server|lab-up|lego-connect|outpost-connect|outpost-host)\b|(^|/)(ev3_gate|ev3_sim)\.py$|/(nxt-web|duck-sim)$|^NXT_WEB$|^--(fake|sim)$")


def _docstrings(tree: ast.AST) -> set:
    """The ids of the string nodes that are a bare expression (a docstring or a stray comment string), which run nothing."""
    return {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)}


def _spawns(tree: ast.AST) -> list:
    """The lines of the calls that start a process."""
    imported = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and n.module in SPAWN:
            for a in n.names:
                if a.name in SPAWN[n.module]:
                    imported[a.asname or a.name] = n.module
    lines = []
    for n in ast.walk(tree):
        if not isinstance(n, ast.Call):
            continue
        f = n.func
        if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.attr in SPAWN.get(f.value.id, ()):
            lines.append(n.lineno)
        elif isinstance(f, ast.Name) and f.id in imported:
            lines.append(n.lineno)
    return lines


def problems_in(path: Path, text: str | None = None) -> list:
    tree = ast.parse(text if text is not None else path.read_text(), filename=str(path))
    out = []
    for n in ast.walk(tree):
        names = []
        if isinstance(n, ast.Import):
            names = [a.name.split(".")[0] for a in n.names]
        elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
            names = [n.module.split(".")[0]]
        for name in names:
            if name in STACK_MODULES:
                out.append((n.lineno, f"imports {name}, a stack's own module"))
    spawns = _spawns(tree)
    if spawns:
        skip = _docstrings(tree)
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip and PROGRAM.search(n.value):
                out.append((n.lineno, f"starts processes (line {spawns[0]}) and names {n.value!r}, a gate, a referee, a connector or a simulator program"))
    return sorted(out)


def check(root: Path) -> list:
    folder = root.joinpath(*TESTS)
    problems = []
    for path in sorted(folder.glob("*.py")):
        if path.name in ALLOWED:
            continue
        for line, why in problems_in(path):
            problems.append(f"{path.relative_to(root)}:{line}: {why}: a Mission Control test reaches a simulated robot through tests/corepath.py, "
                            f"and a stand-in gate through tests/standin.py (ADR-0040 decision 7)")
    return problems


def main() -> int:
    root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
    problems = check(root)
    for line in problems:
        print("FAIL " + line)
    print("test stacks", "FAIL" if problems else "PASS")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
