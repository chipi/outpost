"""outpost-runner go: one goal, the robot's navigator as a payload behind this runner (RFC-0021 step 6, RFC-0022).

    uv run outpost-runner go 1.5 0.5 --out runs/go1 --data <data>     # a goal in the navigator's map
    uv run outpost-runner go 1.5 0.5 ... --gate GATE.sock --client me                    # through a gate (outpost-gate)

The format 2 run (Observatory, ADR-0014) is the record, with the truth put in by this runner."""

import argparse
import json
import sys
import time
from pathlib import Path

from outpost_runner import hostsession, partrecord, robots
from outpost_runner.cli import add_args
from runfile.catalog import default_data


def main() -> None:
    """outpost-runner go as a runner (RFC-0021 step 6): the navigator is a payload process given only the robot's sockets; this
    process has the host file and the truth, and writes the official run with the truth put in."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("x", type=float)
    ap.add_argument("y", type=float)
    ap.add_argument("--out", type=Path, help="the navigator's own files (default runs/<the run's name>)")
    ap.add_argument("--timeout", type=float, default=90.0)
    hostsession.add_args(ap)
    ap.add_argument("--gate", type=Path, help="the robot's socket: robotd's own (the host's, the default) or a gate's (outpost-gate)")
    ap.add_argument("--client", help="the name to speak to a gate as (hello, then gate.acquire): needed with a gate's socket")
    add_args(ap)
    args = ap.parse_args()
    robots.select(args.robot)
    robots.navigator_command("PAYLOAD")          # a robot with no navigator is refused before the truth sampler starts
    robots.require_apartment("outpost-runner go")           # and one with no live map, before the host service is asked for anything
    data = args.data or default_data()
    if data is None:
        ap.error("the run is the record: give --data (or OBSERVATORY_DATA)")
    # the runner's side, imported here: the navigator's module is also the payload's, which has no host and no truth
    import outpost_host
    from outpost_runner.remote import PayloadError, Remote
    from runfile import keys
    from runfile.truthcopy import TruthLog
    from outpost_host.truth import Sampler

    session = hostsession.Session(robots.get().NAME, args.environment, args.host_service)
    host = session.up(args.scene)     # brought up in the run's world through the host service, with no referee of its own: this course is it
    if not outpost_host.has_truth(host):
        sys.exit(f"outpost-runner go: {host.source} has no truth: the runner needs it for the run")
    name = args.run or time.strftime("go-%Y%m%d-%H%M%S")
    out = args.out or Path("runs") / name
    out.mkdir(parents=True, exist_ok=True)
    key = keys.make_key(robots.get().NAME, args.scene, name)
    if keys.run_dir(Path(data), key).exists():
        sys.exit(f"outpost-runner go: the run {key} exists in {data}: give another --run")
    truth_log = TruthLog(out / "truth.jsonl", behind=True)
    sampler = nav = part = None
    code = 0
    try:
        part = partrecord.begin(session)        # a reader's recording of this run (RFC-0053 1.3a): None for a robot with no reader
        sampler = Sampler(host, on_sample=lambda s: truth_log.add(s.wall_ns, s.pose, s.z, s.quat)).start()
        try:
            nav = Remote(host, out, args.scene, name, Path(data), key, truth_log, run={"kind": "go-to"},
                         robot=args.gate, client=args.client, part=part)
        except PayloadError as exc:
            print(json.dumps({"status": "refused", "why": str(exc)}))
            code = 3
            return
        print(f"Observatory run {key} -> {keys.run_dir(Path(data), key)}", file=sys.stderr)
        result = nav.go_to((args.x, args.y), args.timeout)
        print(json.dumps(result))
        if "LeaseLost" in str(result.get("why") or ""):
            code = 4
    finally:
        if sampler is not None:
            sampler.stop()
        if nav is not None:
            nav.truth_ended(truth_log.last_ns)
            nav.close()
            print(f"the official run's truth copy: {nav.copy.stats()}", file=sys.stderr)
        if part is not None:
            part.stop()             # a Remote that was never built left it held; after `close` this is a no-op
        truth_log.close()
        if code:
            sys.exit(code)


if __name__ == "__main__":
    main()
