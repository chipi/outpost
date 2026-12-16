"""A takeover is one session after another: nxt-web's recording goes on (found by `make test-core-path ROBOT=nxt-shooterbot ENV=mujoco` with 28 busy loops of ours added, W7).
`LegoGate.who()` (the poll's) ends our recording once no connection holds: between the gate's takeover answer and the laptop's connection saying it holds
(`conn.holding = True`) nobody did, so a poll in that window stopped the recording and the laptop's session started another run. The window is held open here:
the gate has answered the takeover (the laptop is its holder, lease 2), the connection has not yet set `holding`, and the poll runs `who()`.
Run: cd apps/mission-control && uv run python tests/test_lego_record_takeover.py"""

import sys
import threading
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from common import check, finish

from mission_control import lego
from mission_control.robots import Link

rpcs = []
state = {"holder": "phone", "lease_id": 1}
window_open, release_window = threading.Event(), threading.Event()


class Reply(dict):
    """The gate's takeover answer, whose lease id is read after the gate has answered and before the connection says it holds: the wait is that window."""
    def __getitem__(self, key):
        if key == "lease_id":
            state.update(holder="laptop", lease_id=2)
            window_open.set()
            release_window.wait(10)
        return super().__getitem__(key)


class Wire:
    alive = True

    def __init__(self, client):
        self.client = client

    def call(self, method, params=None):
        if method == "gate.takeover":
            return Reply(lease_id=2, expires_in_s=20.0)
        if method == "gate.acquire":
            state.update(holder=self.client, lease_id=1)
            return {"lease_id": 1, "expires_in_s": 20.0}
        return {"ok": True}

    def close(self):
        self.alive = False


class Adapter:
    program = SimpleNamespace(records=True)
    peer = "nxt-web"

    def connect(self, client):
        return Wire(client)

    def rpc(self, method, params=None):
        rpcs.append(method)
        if method == "gate.who":
            return {"holder": state["holder"], "lease_id": state["lease_id"]}
        return {"recording": "run.csv"} if method == "robot.record.start" else {"ok": True}


gate = lego.LegoGate(Link(lambda m, p: None), Adapter())
phone, laptop = gate.open("phone"), gate.open("laptop")
gate.handle(phone, "gate.acquire")
check("the phone's session starts the recording", rpcs.count("robot.record.start") == 1 and gate.recorded == "run.csv", rpcs)
taker = threading.Thread(target=lambda: gate.handle(laptop, "gate.takeover"), daemon=True)
taker.start()
check("the gate has answered the takeover and the laptop's connection has not yet said it holds", window_open.wait(10) and not gate._conns[laptop].holding)
gate.who()                      # the poll, in that window
check("a poll in the takeover's window does not stop the recording: nobody holds only for a moment, and the laptop is the gate's holder",
      "robot.record.stop" not in rpcs and gate.recorded == "run.csv", rpcs)
release_window.set()
taker.join(10)
check("the takeover completes: the laptop holds, the phone's connection was told, still one recording started and none stopped",
      gate._conns[laptop].holding and not gate._conns[phone].holding and rpcs.count("robot.record.start") == 1 and "robot.record.stop" not in rpcs, rpcs)
gate.handle(laptop, "gate.release")
check("the last release ends the recording", rpcs.count("robot.record.stop") == 1 and gate.recorded is None, rpcs)
finish("lego_record_takeover")
