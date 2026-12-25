"""Every environment variable the code a navigator runs reads (libs/navcore, libs/runfile, robots/*/src) is on `runfile.childenv`'s list, or is excluded here with a reason (RFC-0053 2.4 step 3, the
operator's order of 2026-12-25). A static read of `os.environ` and `os.getenv` with the syntax tree, so a variable a navigator reads that the allowlist drops fails here, in CI, without a simulator;
a new read that is on neither list fails too, until someone says which. What this does not show: that a listed name is read by a *navigator* and not by another program that shares the
library (the exclusions say which they believe), nor a name read through a computed key (those are listed by their source text, so they cannot hide).
Run: cd libs/runfile && uv run python tests/test_navigator_env_reads.py"""

import ast
import unittest
from pathlib import Path

from runfile import childenv

REPO = Path(__file__).resolve().parents[3]
ROOTS = [REPO / "libs" / "navcore", REPO / "libs" / "runfile", *sorted((REPO / "robots").glob("*/src"))]

# a name read in this code that the navigator's environment does not carry, and why that is right
EXCLUDED = {
    "OUTPOST_INSTALLATION": "never a navigator's (ADR-0022, the operator's decision i): runfile.installation is the host service's and the tools'; FORBIDDEN_MODULES keeps a navigator from importing it",
    "OUTPOST_SCRATCH": "runfile.scratch is the runner's and the tests' (privatehost, evaluation_run): no navigator code calls it; listed only if a run shows one does (RFC-0053 Q10)",
    "OUTPOST_TRUTH_TOKEN": "the nxt-web brick program's (the truth server's own token, `outpost_brick.web`); a navigator never has it (ADR-0022), the gate program is started by the host service with its own",
    "OUTPOST_GATE_DATA": "the NXT's brick program's settings folder (`outpost_brick.config`), a gate program started by the host service, not a navigator (RFC-0053 2.1, to confirm)",
    "OUTPOST_DATA_OWNER": "the NXT's brick program's recorder (`outpost_brick.recorder`), not a navigator",
    "OUTPOST_FAKE_RANGE_CM": "a test hook of the NXT's brick program (`outpost_brick.robot`), not a navigator",
    "DUCK_SIM_SCENE": "`duck.record`, the duck's recording command, run by hand or by the host service's driver with its own environment, not the duck's navigator",
    "unresolved:libs/runfile/src/runfile/env.py:prefix + name": "the Observatory's OBSERVATORY_<NAME> settings (`runfile.env`): the Observatory's and the tools', read through its API by everything else",
}


def reads() -> dict:
    """{name read or `unresolved:<file>:<source>`: [the files that read it]} over ROOTS."""
    found: dict = {}
    for root in ROOTS:
        for path in sorted(root.rglob("*.py")):
            rel = path.relative_to(REPO).as_posix()
            if "/tests/" in rel or "/.venv/" in rel or path.name == "childenv.py":
                continue
            tree = ast.parse(path.read_text(), rel)
            consts = {t.id: n.value.value for n in ast.walk(tree) if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)
                      for t in n.targets if isinstance(t, ast.Name)}
            for node in ast.walk(tree):
                key = _key_of(node)
                if key is None:
                    continue
                name = key.value if isinstance(key, ast.Constant) and isinstance(key.value, str) else consts.get(key.id) if isinstance(key, ast.Name) else None
                found.setdefault(name or f"unresolved:{rel}:{ast.unparse(key)}", []).append(rel)
    return found


def _is_environ(node) -> bool:
    return isinstance(node, ast.Attribute) and node.attr == "environ" and isinstance(node.value, ast.Name) and node.value.id == "os"


def _key_of(node):
    """The key expression of a read of os.environ (`.get`, `.pop`, `[...]`, `in`) or of os.getenv, else None."""
    if isinstance(node, ast.Call) and node.args:
        f = node.func
        if isinstance(f, ast.Attribute) and ((f.attr in ("get", "pop", "setdefault") and _is_environ(f.value)) or (f.attr == "getenv" and isinstance(f.value, ast.Name) and f.value.id == "os")):
            return node.args[0]
    if isinstance(node, ast.Subscript) and _is_environ(node.value):
        return node.slice
    if isinstance(node, ast.Compare) and len(node.comparators) == 1 and _is_environ(node.comparators[0]) and isinstance(node.ops[0], (ast.In, ast.NotIn)):
        return node.left
    return None


class NavigatorEnvReads(unittest.TestCase):
    found = reads()

    def test_the_scan_sees_the_names_the_rfc_listed(self):
        for name in ("OUTPOST_EXIT_WITH_PARENT", "OUTPOST_SITES", "OUTPOST_SCRATCH", "OUTPOST_INSTALLATION"):
            self.assertIn(name, self.found, f"the scan no longer finds {name}: it would not find a new read either")

    def test_every_name_read_is_inherited_or_excluded_with_a_reason(self):
        for name, files in sorted(self.found.items()):
            inherited = childenv.allowed(name) and not childenv.SECRET.search(name)
            self.assertTrue(inherited or name in EXCLUDED,
                            f"{name} is read in {sorted(set(files))} and a navigator would not have it: add it to runfile.childenv with a reason, or to EXCLUDED here with one")

    def test_no_exclusion_is_stale_or_hides_an_inherited_name(self):
        for name, why in EXCLUDED.items():
            self.assertTrue(why.strip())
            self.assertIn(name, self.found, f"{name} is excluded but no code reads it any more: remove the exclusion")
            self.assertFalse(childenv.allowed(name) and not childenv.SECRET.search(name), f"{name} is excluded and also inherited: one of the two lists is wrong")

    def test_a_listed_outpost_name_is_read_somewhere(self):
        read = set(self.found)
        for name in childenv.OUTPOST:
            self.assertIn(name, read, f"{name} is allowlisted and no code under ROOTS reads it: remove it (RFC-0053 2.4 step 3)")


if __name__ == "__main__":
    unittest.main()
