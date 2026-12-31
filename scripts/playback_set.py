#!/usr/bin/env python3
"""Play the listed recordings (datasets/playback-recordings.json) through this checkout's position code: RFC-0067 4.5.

    scripts/playback_set.py [--robot R] [--set NAME --as old|new --data DATA] [--installation FILE]

Each file is checked against its sha256 first; a missing or changed one ends the run. Without --installation, a scratch one is made that names this checkout's robots.
A line per drive says how far this code's positions lie from the drive's own (`apart`: 0 with the code that drove) and from the truth. It judges nothing.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
LIST = REPO / "datasets" / "playback-recordings.json"


def wrong(folder: Path, item: dict) -> list[str]:
    """What is not as listed in one drive's folder."""
    out = []
    for name, sha in item["files"].items():
        path = folder / item["robot"] / item["drive"] / name
        if not path.is_file():
            out.append(f"{path} is not there")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != sha:
            out.append(f"{path} is not the file that was listed")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--robot", help="this robot's recordings only")
    ap.add_argument("--list", type=Path, default=LIST)
    ap.add_argument("--set", help="keep the answers in this set, for the Observatory's /drives")
    ap.add_argument("--as", dest="side", choices=("old", "new"))
    ap.add_argument("--data", type=Path, help="with --set: the data folder the Observatory reads")
    ap.add_argument("--installation", type=Path)
    args = ap.parse_args()
    if len({bool(args.set), bool(args.side), bool(args.data)}) != 1:
        ap.error("--set, --as and --data go together")
    listed = json.loads(args.list.read_text())
    folder, items = Path(listed["folder"]), [i for i in listed["items"] if args.robot in (None, i["robot"])]
    bad = [w for i in items for w in wrong(folder, i)]
    if bad or not items:
        print("playback set:", "; ".join(bad) or f"no recording of {args.robot}", file=sys.stderr)
        return 1
    failed = 0
    with tempfile.TemporaryDirectory(prefix="playback-set-") as tmp:
        inst = args.installation or Path(tmp) / "installation.json"
        if args.installation is None:
            robots = {r: {"registration": str(REPO / "robots" / r / "registration.json")} for r in sorted({i["robot"] for i in items})}
            inst.write_text(json.dumps({"installation": 1, "data": f"{tmp}/data", "index": f"{tmp}/index.sqlite", "state": f"{tmp}/state", "robots": robots}))
        for i in items:
            cmd = [str(REPO / "libs/runner/.venv/bin/outpost-runner"), "playback", str(folder / i["robot"] / i["drive"]), "--position", "--robot", i["robot"]]
            if args.set:
                cmd += ["--set", args.set, "--as", args.side, "--data", str(args.data)]
            done = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, "OUTPOST_INSTALLATION": str(inst)})
            if done.returncode:
                failed += 1
                print(f"{i['robot']:14}{i['drive']:22}FAILED {done.stderr.strip()[-300:]}")
                continue
            r = json.loads(done.stdout)
            print(f"{i['robot']:14}{i['drive']:22}apart {r['apart']['m']['max']:.3f} m, answered otherwise {r['apart']['answered_otherwise']}, error {json.dumps(r.get('error_m'))}", flush=True)
    print(f"{len(items) - failed} of {len(items)} played")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
