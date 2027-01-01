"""mission-control serve: the API on one address, the robots from files, the state in one folder.

Defaults are loopback and the folders in the environment, so nothing here is tied to a host
(RFC-0014 §3.13); to listen on the tailnet pass its address in --bind (§3.9: the tailnet is the
authentication in v1)."""

import argparse
import logging
import os
import signal
import sys
from pathlib import Path

from runfile import installation, lag, layout, parentwatch

from .api import serve
from .auth import SCOPES
from .core import MissionControl
from .planning import load_planner
from .environments import Environments, robot_configs
from .robots import ConfigError, load_robot_files
from .telemetry import sink_from_installation


def _terminate(*_):
    raise KeyboardInterrupt


def planner_from(path):
    """(the LLM planner or None, why it was refused or None). A planner.json that holds a key, or names no readable token, turns the LLM off
    and is said once: Mission Control, STOP included, must start whatever the file says (the matcher keeps working)."""
    try:
        return load_planner(path), None
    except (ValueError, OSError) as exc:
        print(f"mission-control: the LLM planner is off, planner.json refused: {exc}", file=sys.stderr, flush=True)
        return None, str(exc)


def token_scope(value) -> bool | str:
    """What a flag or MISSION_CONTROL_REQUIRE_TOKENS means: False (none), True (every call needs a token) or "actions" (only a call that is not a read does)."""
    if value is True or value is False or value is None:
        return bool(value)
    word = str(value).strip().lower()
    if word == "actions":
        return "actions"
    if word in ("1", "all", "true", "yes", "on"):
        return True
    if word in ("", "0", "false", "no", "off"):
        return False
    raise ValueError(f"MISSION_CONTROL_REQUIRE_TOKENS / --require-tokens {value!r} is not understood: use 1, all, actions, or 0 (a typo must not turn tokens off)")


def state_folder(args) -> Path | None:
    """--state, else $MISSION_CONTROL_STATE, else the installation's layout (runfile.layout: <data>/state/control); a relative `state` in the working folder is no default."""
    if args.state is not None:
        return args.state
    try:
        return layout.control(installation.load(required=False))
    except (installation.NotNamed, installation.InstallationError) as exc:
        print(f"mission-control: no state folder: give --state, set MISSION_CONTROL_STATE, or name `data` in the installation file ({exc})", file=sys.stderr)
        return None


def token_command(args) -> int:
    from .auth import Tokens
    from .errors import ApiError
    from .store import Store

    args.state = state_folder(args)
    if args.state is None:
        return 2
    store = Store(args.state / "mission-control.sqlite")
    tokens = Tokens(store)
    try:
        if args.action == "create":
            if not args.client:
                print("mission-control: token create needs --client NAME", file=sys.stderr)
                return 2
            if args.approver and args.scope:
                print("mission-control: an approver token has no other scope", file=sys.stderr)
                return 2
            if args.out is not None:
                try:        # the file first: a token that cannot be kept is not made
                    fd = os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                except OSError as exc:
                    print(f"mission-control: {args.out}: {exc.strerror} (a token is written to a new file, never over one)", file=sys.stderr)
                    return 2
            try:
                tid, token = tokens.create_approver(args.client) if args.approver else tokens.create(args.client, args.scope)
            except BaseException:
                if args.out is not None:        # a token that could not be made leaves no empty file behind
                    os.close(fd)
                    args.out.unlink(missing_ok=True)
                raise
            label = " (scope approver)" if args.approver else f" (scope {args.scope})" if args.scope else ""
            if args.out is not None:
                with os.fdopen(fd, "w") as f:
                    f.write(token + "\n")
                print(f"token {tid} for {args.client.strip()}{label}: written to {args.out} (mode 0600); it is not shown")
            else:
                print(f"token {tid} for {args.client.strip()}{label}: {token}")
                print("This is the only time it is shown; only its hash is kept.", file=sys.stderr)
        elif args.action == "list":
            for t in tokens.list():
                print(f"{t['id']}\t{t['client']}\t{'revoked' if t['revoked_at'] else 'active'}\t{t['scope'] or '-'}")
        else:
            if args.id is None or not args.id.isdigit():
                print("mission-control: token revoke needs the token's id", file=sys.stderr)
                return 2
            tokens.revoke(int(args.id))
            print(f"token {args.id} revoked")
    except ApiError as exc:
        print(f"mission-control: {exc}", file=sys.stderr)
        return 2
    finally:
        store.close()
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="mission-control", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="run the API")
    s.add_argument("--robots", type=Path, default=os.environ.get("MISSION_CONTROL_ROBOTS", "robots"),
                   help="folder of robot files, one <id>.json each (env MISSION_CONTROL_ROBOTS)")
    s.add_argument("--state", type=Path, default=os.environ.get("MISSION_CONTROL_STATE"),
                   help="folder for the SQLite store and the gates' logs (env MISSION_CONTROL_STATE; default <data>/state/control from the installation)")
    s.add_argument("--bind", default=os.environ.get("MISSION_CONTROL_BIND", "127.0.0.1:8060"), metavar="HOST:PORT",
                   help="where the API and its page listen (env MISSION_CONTROL_BIND); beyond loopback only on a network you trust (RFC-0014 3.9)")
    s.add_argument("--planner", type=Path, default=os.environ.get("MISSION_CONTROL_PLANNER"),
                   help="the LLM planner's settings (default planner.json beside the robot files; none: no LLM) (env MISSION_CONTROL_PLANNER)")
    s.add_argument("--require-tokens", nargs="?", const="all", choices=("all", "actions"), default=None,
                   help="a call needs a token naming its client: every call but STOP and /health ('all', or no value; env MISSION_CONTROL_REQUIRE_TOKENS=1), or only "
                   "the calls that are not reads ('actions': reading and watching stay open; env MISSION_CONTROL_REQUIRE_TOKENS=actions); make tokens with `token create`")
    t = sub.add_parser("token", help="per-client tokens (RFC-0014 section 3.9): create one (shown once), list them, revoke one")
    t.add_argument("action", choices=("create", "list", "revoke"))
    t.add_argument("id", nargs="?", help="the token's id, for revoke")
    t.add_argument("--client", help="the client the token names, for create (page, phone, an agent)")
    t.add_argument("--scope", choices=SCOPES, help="for create: a limit on the token ('no-real': it cannot run a goal, drive or calibrate on a real robot; the planner's and any agent's); none: no limit")
    t.add_argument("--approver", action="store_true", help="for create: the right to give the go for a training job (RFC-0057 step 5). Only this command grants it, never an HTTP call; a process that runs as you can run it")
    t.add_argument("--out", type=Path, help="for create: write the token to this new file (mode 0600, never overwritten) instead of printing it")
    t.add_argument("--state", type=Path, default=os.environ.get("MISSION_CONTROL_STATE"), help="the state folder of the server (env MISSION_CONTROL_STATE; default <data>/state/control from the installation)")
    m = sub.add_parser("mcp", help="the MCP server for an agent, over stdio, a client of a running API")
    m.add_argument("--token", default=os.environ.get("MISSION_CONTROL_TOKEN"), help="the token this agent's calls carry (env MISSION_CONTROL_TOKEN)")
    m.add_argument("--url", default=os.environ.get("MISSION_CONTROL_URL", "http://127.0.0.1:8060"), help="Mission Control's address (env MISSION_CONTROL_URL)")
    m.add_argument("--client", default=os.environ.get("MISSION_CONTROL_MCP_CLIENT", "mcp-agent"), help="the name the agent's calls carry")
    m.add_argument("--allow-real", action="store_true", default=os.environ.get("MISSION_CONTROL_MCP_ALLOW_REAL") == "1",
                   help="let the agent run goals on a real robot (env MISSION_CONTROL_MCP_ALLOW_REAL=1); the operator must be in the room")
    from . import site_cli
    site_cli.add_arguments(sub)
    args = p.parse_args(argv)

    if args.cmd == "site":
        return site_cli.run(args)

    if args.cmd == "mcp":
        from .mcp_server import build_server  # the MCP SDK is only needed here

        build_server(args.url, args.client, args.allow_real, args.token).run("stdio")
        return 0

    if args.cmd == "token":
        return token_command(args)

    try:
        scope = token_scope(args.require_tokens or os.environ.get("MISSION_CONTROL_REQUIRE_TOKENS"))
    except ValueError as exc:
        print(f"mission-control: {exc}", file=sys.stderr)
        return 2
    if not args.robots.is_dir():
        print(f"mission-control: no robots folder {args.robots}", file=sys.stderr)
        return 2
    try:
        inst = installation.load(required=False)
    except installation.InstallationError as exc:       # as the telemetry's reading of it: one line, and Mission Control still starts (a robot file may need none)
        print(f"mission-control: environments: off ({exc})", file=sys.stderr)
        inst = None
    try:
        configs = load_robot_files(args.robots)
        environments = Environments(inst) if inst is not None and inst.environments else None
        if environments is not None:      # a robot with entries has no robot file (ADR-0040 decision 4): the installation says where it runs
            configs += robot_configs(inst, environments, {c.robot for c in configs if c.robot})
    except ConfigError as exc:
        print(f"mission-control: {exc}", file=sys.stderr)
        return 2
    args.state = state_folder(args)
    if args.state is None:
        return 2
    lag.watch("mission-control")       # a stall of this process is said, with its time (the load stalls: the logs of one run are compared by it)
    llm, planner_refused = planner_from(args.planner or args.robots / "planner.json")
    sink = sink_from_installation()      # off with no installation file or no telemetry block; read once, so a change needs a restart
    logging.getLogger("mission_control").addHandler(sink.logging_handler())
    mc = MissionControl(configs, state_dir=args.state, planner=llm, planner_refused=planner_refused, telemetry=sink, environments=environments)
    if scope and mc.tokens.active() == 0:
        print("mission-control: tokens are required and no token exists: nobody could call anything but STOP"
              f"{' and read' if scope == 'actions' else ''}. "
              "Make one: mission-control token create --client page", file=sys.stderr)
        mc.close()
        sink.close()
        return 2
    host, _, port = args.bind.rpartition(":")
    if not port.isdigit():
        print(f"mission-control: --bind is HOST:PORT (127.0.0.1:8060), not {args.bind!r}", file=sys.stderr)
        return 2
    server = serve(mc, host or "127.0.0.1", int(port), scope)
    mc.start()
    signal.signal(signal.SIGTERM, _terminate)
    parentwatch.start_from_env(grace_s=30.0)        # a test's server ends with the test; one started by hand or by systemd is not told
    print(f"mission-control: {len(configs)} robot(s), http://{host or '127.0.0.1'}:{server.server_address[1]}/api/v1/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
        mc.close()
        sink.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
