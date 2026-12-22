"""The lease rule on a robot (ADR-0042 decision 7, its amendment of 2026-12-22 (second): a default chosen by the agent, open for the operator to change).

With `serve --gate ADDRESS` the controller's methods (not the two stops, which a goal taking the gate must never trap) are refused unless the robot's gate says its lease holder is the Workshop's client: the reader asks `gate.who` (a read,
no lease taken) before each such call, so a goal, Mission Control or a takeover holding the robot refuses a setting, a stream change, a recording or a snapshot, and the
reader never learns who "the other" is: any holder that is not the Workshop is another. A gate that cannot be asked is a refusal too (a reader that cannot see the gate cannot tell a
goal from a bench). `ADDRESS` is HOST:PORT (the LEGO gates' and connector's) or a Unix socket's path (the duck's gate). Standard library and `robotgate` (the protocol number)."""

import json
import socket
import time

from robotgate import ProtocolError, check_protocol

WORKSHOP_CLIENT = "workshop"        # the client name the Workshop's session says in its `hello` to the gate: defined here and in CONTRACT.md, nowhere else
PROBE_CLIENT = "outpost-sensor"     # the name this reader says to the gate; it asks `gate.who` and takes no lease
TIMEOUT_S = 3.0

# the control seam's methods that change what a robot's reader does (the controller's), by the gate's rule; `controller.release` is not here: letting go is never refused
# `streams.stop` and `record.stop` are not here either: a goal that takes the gate must never trap a running stream or a recording (they still need the controller)
CONTROLLER_METHODS = frozenset({"controller.acquire", "streams.start", "settings.apply", "record.start", "snapshot"})


class LeaseRefused(Exception):
    """`code` is the control seam's `data.code`: lease_held_by_other, lease_not_held or gate_unreachable."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def parse_address(address: str) -> tuple:
    """("unix", path) or ("tcp", (host, port)); ValueError saying what is wrong."""
    if not isinstance(address, str) or not address:
        raise ValueError("--gate must be HOST:PORT or a Unix socket's path")
    if "/" in address:
        return "unix", address
    host, _, port = address.rpartition(":")
    if not host or not port.isdigit() or not 0 < int(port) < 65536:
        raise ValueError(f"--gate {address!r} must be HOST:PORT (a port from 1 to 65535) or a Unix socket's path")
    return "tcp", (host, int(port))


class GateLease:
    def __init__(self, address: str, timeout: float = TIMEOUT_S, workshop: str = WORKSHOP_CLIENT):
        self.address, self.timeout, self.workshop = address, timeout, workshop
        self.kind, self.target = parse_address(address)

    def _who(self) -> dict:
        """`gate.who`'s result on a connection of its own; OSError or ValueError when the gate cannot be asked or answers what is not a gate's."""
        end = time.monotonic() + self.timeout        # one deadline for connecting, writing and reading together, not a timeout for each read

        def left() -> float:
            remaining = end - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"no answer within {self.timeout:g} s")
            return remaining

        if self.kind == "unix":
            sock = socket.socket(socket.AF_UNIX)
            sock.settimeout(left())
            sock.connect(self.target)
        else:
            sock = socket.create_connection(self.target, timeout=left())
        with sock:
            sock.settimeout(left())
            for ident, method, params in ((1, "hello", {"client": PROBE_CLIENT}), (2, "gate.who", {})):
                sock.sendall((json.dumps({"jsonrpc": "2.0", "id": ident, "method": method, "params": params}) + "\n").encode())
            replies, buffer = {}, b""
            while 2 not in replies:
                while b"\n" not in buffer:
                    sock.settimeout(left())
                    chunk = sock.recv(4096)
                    if not chunk:
                        raise ValueError("the gate closed the connection before it answered gate.who")
                    buffer += chunk
                line, _, buffer = buffer.partition(b"\n")
                reply = json.loads(line)
                if isinstance(reply, dict):
                    replies[reply.get("id")] = reply
        reply = replies[2]
        if "error" in reply:
            raise ValueError(f"gate.who was refused: {reply['error']}")
        if not isinstance(reply.get("result"), dict):
            raise ValueError(f"gate.who answered {reply!r}")
        return reply["result"]

    def check(self) -> None:
        """Returns when the gate's holder is the Workshop's client; LeaseRefused otherwise."""
        try:
            who = self._who()
            check_protocol(who, f"the gate at {self.address}")
        except (OSError, ValueError, ProtocolError) as exc:
            raise LeaseRefused("gate_unreachable", f"the gate at {self.address} cannot be asked who holds the robot ({type(exc).__name__}: {exc}); a reader that cannot see the gate refuses") from None
        holder = who.get("holder")
        if holder is None:
            raise LeaseRefused("lease_not_held", f"nobody holds the robot: the Workshop's session ({self.workshop!r}) must hold the gate's lease before it controls this reader")
        if holder != self.workshop:
            raise LeaseRefused("lease_held_by_other", f"the gate's lease is held by {holder!r}, not by the Workshop ({self.workshop!r})")
