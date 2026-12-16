"""The brick program cannot import robotgate or runfile (it runs on the brick with the standard library only), so the shared server it carries
(outpost_gate.core, vendored) copies the gate's protocol number, the lease length and the JSON-RPC error codes. This holds the copies, in the brick
program and in the library, to robotgate and runfile, so they cannot drift.
Needs robotgate and runfile: runs in robots/nxt-shooterbot's venv (make sync-gate).
Run: make test-gate ROBOT=ev3-base"""

import outpost_gate
import robotgate
from runfile import jsonrpc

from ev3test import check, ev3_gate, finish

check("PROTOCOL is robotgate's", ev3_gate.PROTOCOL == robotgate.PROTOCOL, (ev3_gate.PROTOCOL, robotgate.PROTOCOL))
check("LEASE_S is robotgate's LEASE_SECONDS", ev3_gate.LEASE_S == robotgate.LEASE_SECONDS, (ev3_gate.LEASE_S, robotgate.LEASE_SECONDS))
for name in ("PARSE_ERROR", "INVALID_REQUEST", "METHOD_NOT_FOUND", "INTERNAL_ERROR", "REFUSED"):
    check(f"{name} is runfile.jsonrpc's", getattr(ev3_gate, name) == getattr(jsonrpc, name), (getattr(ev3_gate, name), getattr(jsonrpc, name)))
err = ev3_gate.GateError("held", "driven by alice", holder="alice")
ref = robotgate.GateError("held", "driven by alice", holder="alice")
check("a refusal is robotgate's to_rpc, byte for byte", err.to_rpc() == ref.to_rpc(), (err.to_rpc(), ref.to_rpc()))
check("the gate's hello answer passes robotgate.check_protocol", robotgate.check_protocol({"protocol": ev3_gate.PROTOCOL}) == ev3_gate.PROTOCOL)
check("an unknown method gets the answer runfile.jsonrpc.answer gives", ev3_gate.answer(b'{"jsonrpc":"2.0","id":7,"method":"nope"}', lambda m, p: (_ for _ in ()).throw(ev3_gate.UnknownMethod(m)))
      == jsonrpc.answer(b'{"jsonrpc":"2.0","id":7,"method":"nope"}', lambda m, p: (_ for _ in ()).throw(jsonrpc.UnknownMethod(m))))
for line in (b"not json", b"[1]", b'{"id": 3}', b'{"id": 4, "method": "x", "params": [1]}'):
    check(f"a bad line {line!r} gets runfile.jsonrpc.answer's reply", ev3_gate.answer(line, lambda m, p: {}) == jsonrpc.answer(line, lambda m, p: {}))
check("outpost_gate's PROTOCOL and LEASE_S are robotgate's", outpost_gate.PROTOCOL == robotgate.PROTOCOL and outpost_gate.LEASE_S == robotgate.LEASE_SECONDS)
for name in ("PARSE_ERROR", "INVALID_REQUEST", "METHOD_NOT_FOUND", "INTERNAL_ERROR", "REFUSED"):
    check(f"outpost_gate's {name} is runfile.jsonrpc's", getattr(outpost_gate, name) == getattr(jsonrpc, name))
check("outpost_gate's refusal is robotgate's to_rpc, byte for byte", outpost_gate.GateError("held", "x", holder="a").to_rpc() == robotgate.GateError("held", "x", holder="a").to_rpc())
for line in (b"not json", b"[1]", b'{"id": 3}', b'{"id": 4, "method": "x", "params": [1]}', b'{"id": 5, "method": "x"}'):
    check(f"outpost_gate.answer gives runfile.jsonrpc.answer's reply to {line!r}", outpost_gate.answer(line, lambda m, p: {}) == jsonrpc.answer(line, lambda m, p: {}))
refusal = lambda m, p: (_ for _ in ()).throw(outpost_gate.GateError("held", "driven by a", holder="a"))     # noqa: E731
check("and a refusal the same", outpost_gate.answer(b'{"id": 6, "method": "x"}', refusal)
      == jsonrpc.answer(b'{"id": 6, "method": "x"}', lambda m, p: (_ for _ in ()).throw(robotgate.GateError("held", "driven by a", holder="a"))))
finish("test_constants")
