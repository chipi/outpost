"""Self-test of CI's split (.github/workflows/ci.yml): every part of `make ci-fast` and every page target of `make ci` runs in a job, so a
test group cannot be left out by splitting, moving or adding one.

    python3 scripts/test_ci_parts.py"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CI_ONLY_HERE = {"test-floor-plan-sim", "docs-lint", "docs-build"}  # `make ci` runs these; in GitHub the docs are docs.yml's, the floor plan's simulator run is the workstation's


def problems(makefile: str, workflow: str) -> list:
    """What a job misses, one line each; [] when CI runs everything."""
    out = []
    var = {m[1]: m[2].split() for m in re.finditer(r"^(CI_FAST_\w+)\s*:=\s*(.*)$", makefile, re.M)}
    parts = var.pop("CI_FAST_PARTS", [])
    lists = {k.removeprefix("CI_FAST_"): v for k, v in var.items()}
    if not parts or sorted(parts) != sorted(lists):
        out.append(f"CI_FAST_PARTS {parts} is not the lists there are {sorted(lists)}")
    for part in lists:
        if not re.search(rf"^ci-fast-{part}: \$\(CI_FAST_{part}\)", makefile, re.M):
            out.append(f"ci-fast-{part} does not run CI_FAST_{part}")
    groups = [g for v in lists.values() for g in v]
    out += [f"{g} is in more than one part" for g in sorted({g for g in groups if groups.count(g) > 1})]
    code = "\n".join(line for line in workflow.splitlines() if not line.lstrip().startswith("#"))
    matrix = re.search(r"^\s+part: \[(.*)\]", code, re.M)
    ran = [p.strip() for p in matrix[1].split(",")] if matrix else []
    if sorted(ran) != sorted(parts):
        out.append(f"the unit job runs the parts {ran}, the Makefile has {parts}")
    if not re.search(r"^\s+make ci-fast-\$\{\{ matrix\.part \}\}", code, re.M):
        out.append("the unit job does not run make ci-fast-${{ matrix.part }}")
    whole = re.search(r"^ci: (.*?)(?: ##|$)", makefile, re.M)
    runs = " ".join(re.findall(r"^\s+(?:run: )?(make .*)$", code, re.M))
    for target in (whole[1].split() if whole else []):
        if target != "ci-fast" and target not in CI_ONLY_HERE and not re.search(rf"(?<![\w-]){re.escape(target)}(?![\w-])", runs):
            out.append(f"no job runs make {target}")
    return out


def main() -> int:
    makefile, workflow = (ROOT / "Makefile").read_text(), (ROOT / ".github/workflows/ci.yml").read_text()
    failed = []

    def check(name, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
        if not cond:
            failed.append(name)

    got = problems(makefile, workflow)
    check("CI runs every part of ci-fast and every page target", got == [], got)
    for name, m, w, word in (
        ("a part the workflow does not run", makefile, workflow.replace("part: [libraries, ", "part: ["), "the unit job runs the parts"),
        ("a list that is no part", makefile + "\nCI_FAST_more := test-new\n", workflow, "CI_FAST_PARTS"),
        ("a group in two parts", makefile.replace("CI_FAST_gates     := ", "CI_FAST_gates     := test-libs "), workflow, "test-libs is in more than one part"),
        ("a page target in no job", makefile, workflow.replace("run: make test-observatory-pages", "run: true"), "no job runs make test-observatory-pages"),
        ("a page target only in a comment", makefile, workflow.replace("        run: make test-gate-pages", "        # run: make test-gate-pages"), "no job runs make test-gate-pages"),
    ):
        got = problems(m, w)
        check(f"must fail: {name}", (m, w) != (makefile, workflow) and any(word in g for g in got), got)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
