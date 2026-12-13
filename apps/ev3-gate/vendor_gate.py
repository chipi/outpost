"""Writes libs/gateserver's outpost_gate/core.py into ev3_gate.py, between its BEGIN and END marker lines: the brick runs one file, so the
gate programs' shared server is carried in it as a verbatim copy, not imported. tests/test_vendored_gate.py holds the two equal.

    python3 apps/ev3-gate/vendor_gate.py          # rewrite the block
    python3 apps/ev3-gate/vendor_gate.py --check  # exit 1 if the block differs (what the test asks)

The copy is core.py from its first `import` line to the end (the module's docstring is the library's, not the brick's)."""

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CORE = HERE.parents[1] / "libs" / "gateserver" / "src" / "outpost_gate" / "core.py"
PROGRAM = HERE / "ev3_gate.py"
BEGIN = "# BEGIN outpost_gate.core"
END = "# END outpost_gate.core"
BLOCK = re.compile(r"^" + re.escape(BEGIN) + r"[^\n]*\n(.*?)^" + re.escape(END) + r"[^\n]*\n", re.S | re.M)


def core_code(core_text: str) -> str:
    """What the brick carries: core.py from its first import line on."""
    lines = core_text.splitlines(keepends=True)
    first = next(i for i, line in enumerate(lines) if line.startswith("import "))
    return "".join(lines[first:])


def carried(program_text: str) -> str:
    """What ev3_gate.py carries between its markers."""
    found = BLOCK.search(program_text)
    if not found:
        raise ValueError("ev3_gate.py has no BEGIN/END outpost_gate.core markers")
    return found.group(1)


def rewrite(program_text: str, code: str) -> str:
    found = BLOCK.search(program_text)
    if not found:
        raise ValueError("ev3_gate.py has no BEGIN/END outpost_gate.core markers")
    return program_text[:found.start(1)] + code + program_text[found.end(1):]


def main(argv) -> int:
    code = core_code(CORE.read_text())
    text = PROGRAM.read_text()
    if "--check" in argv:
        same = carried(text) == code
        print("ev3_gate.py carries libs/gateserver's core.py" if same else "ev3_gate.py differs from libs/gateserver's core.py: run vendor_gate.py")
        return 0 if same else 1
    PROGRAM.write_text(rewrite(text, code))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
