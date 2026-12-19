#!/usr/bin/env python3
"""Writes the systemd units of the nightly and the host service from their templates (scripts/nightly/*.service.in), with this checkout's path in them
(ADR-0043: no unit names a path of one machine). It only writes files, into --out: it never copies into ~/.config/systemd/user unasked, never runs
systemctl, never enables or restarts anything. The operator installs what it wrote:

    python3 scripts/nightly/render_units.py --out ~/.config/systemd/user --pollen-dir /work/pollen
    systemctl --user daemon-reload     # then restart the unit, when the operator says

--nightly-dir names the nightly's output folder in the unit; left out, the unit names none and nightly-sim.sh asks the installation's layout
(<data>/state/nightly). The timer has no path and is written as it is."""

import argparse
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
UNITS = ("outpost-nightly.service", "outpost-host.service")
TIMER = "outpost-nightly.timer"


def render(template: str, repo: Path, pollen_dir: str, nightly_dir: str | None) -> str:
    text = template.replace("@REPO@", str(repo)).replace("@POLLEN_DIR@", pollen_dir)
    if nightly_dir:
        return text.replace("@NIGHTLY_DIR_LINE@", f"Environment=NIGHTLY_DIR={nightly_dir}")
    return "".join(line for line in text.splitlines(keepends=True) if "@NIGHTLY_DIR_LINE@" not in line)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, required=True, help="the folder to write the units into (the operator's: ~/.config/systemd/user)")
    ap.add_argument("--repo", type=Path, default=REPO, help="the checkout the units run from (default: the one this script is in)")
    ap.add_argument("--pollen-dir", default=None, help="OUTPOST_POLLEN_DIR of the units (Pollen's checkouts); required for the units that name it")
    ap.add_argument("--nightly-dir", default=None, help="the nightly's output folder, written into the unit; default none (the installation's layout)")
    a = ap.parse_args(argv)
    for name in UNITS:
        template = (HERE / (name + ".in")).read_text()
        if "@POLLEN_DIR@" in template and not a.pollen_dir:
            print(f"render_units: {name} names Pollen's folder: give --pollen-dir", file=sys.stderr)
            return 2
    a.out.mkdir(parents=True, exist_ok=True)
    for name in UNITS:
        (a.out / name).write_text(render((HERE / (name + ".in")).read_text(), a.repo.resolve(), a.pollen_dir or "", a.nightly_dir))
        print(f"wrote {a.out / name}")
    shutil.copyfile(HERE / TIMER, a.out / TIMER)
    print(f"wrote {a.out / TIMER}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
