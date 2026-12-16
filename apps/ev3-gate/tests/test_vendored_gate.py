"""The brick runs one file, so ev3_gate.py carries the gate programs' shared server (libs/gateserver's outpost_gate.core: the lease, the
JSON-RPC protocol, the error table, the socket server) as a verbatim copy between its BEGIN and END markers. This holds the copy equal to the
library's file, so the brick and nxt-web cannot serve different rules, and holds the library's file to what the copy needs (no import of the
lab's own packages). `python3 apps/ev3-gate/vendor_gate.py` rewrites the copy.
Run: make test-gate ROBOT=ev3-base"""

import ast
import sys
from pathlib import Path

from ev3test import PROGRAM, check, finish

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import vendor_gate  # noqa: E402

core = vendor_gate.CORE.read_text()
code = vendor_gate.core_code(core)
program = Path(PROGRAM).read_text()

check("ev3_gate.py has the BEGIN and END markers of the shared server", vendor_gate.BLOCK.search(program) is not None)
check("the copy in ev3_gate.py is libs/gateserver's core.py, byte for byte (python3 apps/ev3-gate/vendor_gate.py rewrites it)", vendor_gate.carried(program) == code)
check("rewriting the block from the library's file changes nothing", vendor_gate.rewrite(program, code) == program)
check("the checker sees a drifted copy", vendor_gate.carried(vendor_gate.rewrite(program, code + "# drift\n")) != code)

tree = ast.parse(core)
LAB = {"runfile", "robotgate", "outpost_gate", "outpost_mujoco", "outpost_host", "outpost_brick"}
imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} \
    | {(n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
check("the shared server imports only the standard library", not (imported & LAB), sorted(imported))
finish("test_vendored_gate")
