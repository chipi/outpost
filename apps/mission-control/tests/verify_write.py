"""The last step of `make test-core-path ROBOT= ENV= VERIFY=1` (RFC-0046 CAT-5): after the core path's five stages and the robot's whole scenario suite passed, write the
machine-neutral summary beside the robot's registration and the environment's `verified` block (runfile.verifyrun.write).

    uv run python tests/verify_write.py --robot nxt-shooterbot --env mujoco --stages <file test_core_path.py wrote with --stages-out>

Refuses `--env real` (the operator verifies real after a goal driven on the real robot, AGENTS.md rule 6), a checkout with uncommitted changes besides the verify
files (the commit would not be what ran), and stages that are not all PASS. Writes nothing when it refuses. Prints PASS or FAIL and exits 0 or 1."""

import argparse
import datetime
import json
import sys
from pathlib import Path

from runfile import verifyrun

REPO = Path(__file__).resolve().parents[3]

ap = argparse.ArgumentParser()
ap.add_argument("--robot", required=True)
ap.add_argument("--env", required=True)
ap.add_argument("--stages", required=True, help="the file test_core_path.py wrote with --stages-out")
ap.add_argument("--out", help="a folder for the records instead of beside the registration (VERIFY_OUT=): the checkout is left as it is")
args = ap.parse_args()

try:
    given = json.loads(Path(args.stages).read_text())
    block = verifyrun.write(REPO / "robots" / args.robot / "registration.json", args.env, given["stages"], given["run_keys"],
                            commit=verifyrun.head_commit(REPO), date=datetime.date.today().isoformat(), out=args.out)
except (ValueError, OSError, KeyError) as exc:
    print(f"FAIL verify {args.robot} in {args.env}: nothing written: {exc}")
    sys.exit(1)
where = f"{args.out}/{args.robot}" if args.out else f"robots/{args.robot}"
print(f"PASS verify {args.robot} in {args.env}: {where}/{block['check']} written, environments.{args.env}.verified = {json.dumps(block)}")
