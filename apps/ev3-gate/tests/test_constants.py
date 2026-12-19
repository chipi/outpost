"""The brick program cannot import robotgate or runfile (it runs on the brick with the standard library only), so the shared server it carries
(outpost_gate.core, vendored) copies the gate's protocol number, the lease length and the JSON-RPC error codes. This holds the copies, in the brick
program and in the library, to robotgate and runfile, so they cannot drift.
Needs robotgate and runfile: runs in robots/nxt-shooterbot's venv (make sync-gate).
Run: make test-gate ROBOT=ev3-base"""

import re
from pathlib import Path

import outpost_gate
import robotgate
from runfile import jsonrpc
from runfile.profile import load_profile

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
# RFC-0044 step 4e, equal today (no code changed: the program runs on the brick without the profile, so it cannot read it): the gate's forward stop is the
# range sensor's `emergency_mm` of each EV3 profile, in both variants. A profile that moves the stop fails here until the program follows.
REPO = Path(__file__).resolve().parents[3]
for robot, sensor in (("ev3-base", "range"), ("ev3-track3r", "infrared")):
    for variant in (("sim", "real") if robot == "ev3-base" else ("real",)):
        stop_mm = load_profile(REPO / "robots" / robot / "profile.json", variant).get(f"sensors.{sensor}.emergency_mm")
        check(f"MIN_RANGE_CM times 10 is {robot}'s {variant} sensors.{sensor}.emergency_mm", stop_mm is not None and ev3_gate.MIN_RANGE_CM * 10 == stop_mm,
              (ev3_gate.MIN_RANGE_CM, stop_mm))
check("DEADMAN_S is the three EV3 profiles' control.deadman_s", all(
    ev3_gate.DEADMAN_S == load_profile(REPO / "robots" / r / "profile.json", "real").get("control.deadman_s") for r in ("ev3-base", "ev3-track3r")))
# RFC-0044 step 7, held equal (the gates run on the bricks, or beside them, without a profile): the lease constants are every profile's
# `control.lease_s`, and the runner's `--lease-s` takes robotgate's constant as its default (scripts/profile_sources.allow.json names this test).
profile_leases = {r.parent.name: load_profile(r, "real").get("control.lease_s") for r in sorted((REPO / "robots").glob("*/profile.json"))}
for const, value in (("ev3_gate.LEASE_S", ev3_gate.LEASE_S), ("outpost_gate.LEASE_S", outpost_gate.LEASE_S), ("robotgate.LEASE_SECONDS", robotgate.LEASE_SECONDS)):
    check(f"{const} is every profile's control.lease_s", bool(profile_leases) and all(value == v for v in profile_leases.values()), (value, profile_leases))
gate_py = (REPO / "libs" / "runner" / "src" / "outpost_runner" / "gate.py").read_text()
check("the runner's --lease-s defaults to robotgate's LEASE_SECONDS", re.search(r'"--lease-s",[^\n]*default=LEASE_SECONDS\b', gate_py) is not None)
finish("test_constants")
