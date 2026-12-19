#!/usr/bin/env python3
"""The lab's folders for the programs that are not Python of the lab: the Makefile, the nightly's script, viewers.sh. They come from the
installation file through runfile.layout (ADR-0043), so no path of one machine is written in them.

    folders.py NAME            the folder alone, one line (a Makefile `$(shell ...)`, a shell `$(...)`)
    folders.py                 every folder as NAME=value lines
    folders.py --installation FILE ...    a file other than $OUTPOST_INSTALLATION or ~/.config/outpost/installation.json

A folder the installation does not name and cannot derive (no `data`) is exit 2 with the reason on stderr and nothing on stdout: a machine with
no installation, like CI, can still run every target that does not use a folder. Standard library only."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "libs" / "runfile" / "src"))
from runfile import installation, layout  # noqa: E402

NAMES = {
    "OBSERVATORY_DATA": layout.data,
    "OBSERVATORY_STATE": layout.observatory,
    "OBSERVATORY_INDEX": layout.index,
    "OBSERVATORY_INDEX_DIR": layout.index_dir,
    "MISSION_CONTROL_STATE": layout.control,
    "DEPLOY_STATE": layout.deploy,
    "NIGHTLY_DIR": layout.nightly,
    "OUTPOST_STATE": layout.state,
}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="folders", description=__doc__.split("\n\n")[0])
    ap.add_argument("name", nargs="?", choices=sorted(NAMES), help="the folder to print; none: all of them")
    ap.add_argument("--installation", type=Path, help="the installation file (default $OUTPOST_INSTALLATION, else ~/.config/outpost/installation.json)")
    args = ap.parse_args(argv)
    try:
        inst = installation.load(args.installation, required=False)
        if inst is None:
            raise installation.NotNamed(f"{installation.where(args.installation)}: no installation file; name `data` in one (the root of the lab's folders)")
        out = {n: NAMES[n](inst) for n in ([args.name] if args.name else sorted(NAMES))}
    except (installation.NotNamed, installation.InstallationError) as exc:
        print(f"folders: {exc}", file=sys.stderr)
        return 2
    print("\n".join(str(v) for v in out.values()) if args.name else "\n".join(f"{k}={v}" for k, v in out.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
