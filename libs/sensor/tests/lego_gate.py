"""A stand-in for a LEGO robot's gate for the `lego` driver's tests: `hello`, `gate.who` and `robot.state` over TCP on loopback, the state a test sets. It records every method it
was asked, so a test can say what the driver reads and that it asks for nothing else. It is not a brick and not MuJoCo; the driver is also run against the EV3 gate program itself
(test_lego_ev3_gate.py)."""

import json
import socketserver
import threading
import time

EV3 = {"4": {"kind": "ultrasonic", "unit": "cm", "value": 123.4}, "2": {"kind": "color", "mode": "COL-REFLECT", "value": 57.0},
       "3": {"kind": "infrared", "mode": "IR-PROX", "value": 64.0}, "1": {"kind": "touch", "value": 0}}
NXT = {"4": {"kind": "ultrasonic", "value": 255}, "3": {"kind": "color", "value": 5, "label": "red"}, "1": {"kind": "touch", "value": 1}}


class StubRobotGate:
    def __init__(self, sensors=None, protocol=1, name="stub-gate", token=None, dribble_s=None):
        self.state = {"connected": True, "name": name, "sensors": dict(EV3 if sensors is None else sensors)}
        self.protocol, self.asked, self.holder = protocol, [], None
        self.token, self.dribble_s = token, dribble_s       # token: a gate bound beyond loopback (outpost_gate core.py): refuses all but `hello` and the open methods until a `hello` carries it; dribble_s: answers a byte at a time, that far apart
        outer = self

        class Handler(socketserver.StreamRequestHandler):
            authorised = False

            def handle(self):
                for line in self.rfile:
                    call = json.loads(line)
                    outer.asked.append(call["method"])
                    if outer.token and call["method"] != "hello" and not self.authorised:
                        self.wfile.write(json.dumps({"jsonrpc": "2.0", "id": call["id"], "error": {"code": -32000, "message": "unauthorized", "data": {"gate": "unauthorized"}}}).encode() + b"\n")
                        continue
                    if call["method"] == "hello":
                        given = call["params"].get("token")
                        if given is not None and outer.token and given != outer.token:
                            self.wfile.write(json.dumps({"jsonrpc": "2.0", "id": call["id"], "error": {"code": -32000, "message": "the token is wrong", "data": {"gate": "unauthorized"}}}).encode() + b"\n")
                            continue
                        self.authorised = given is not None
                        result = {"name": name, "version": "0", **({"protocol": outer.protocol} if outer.protocol is not None else {})}
                    elif call["method"] == "gate.who":
                        result = {"holder": outer.holder, "lease_id": 0, "protocol": outer.protocol}
                    elif call["method"] == "robot.state":
                        result = dict(outer.state)
                    else:
                        self.wfile.write(json.dumps({"jsonrpc": "2.0", "id": call["id"], "error": {"code": -32601, "message": "no"}}).encode() + b"\n")
                        continue
                    out = json.dumps({"jsonrpc": "2.0", "id": call["id"], "result": result}).encode() + b"\n"
                    if outer.dribble_s:
                        try:
                            for i in range(len(out)):
                                self.wfile.write(out[i:i + 1])
                                self.wfile.flush()
                                time.sleep(outer.dribble_s)
                        except OSError:
                            return      # the driver gave up and closed
                        continue
                    self.wfile.write(out)

        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.address = f"127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def set(self, port: str, **reading) -> None:
        self.state["sensors"] = {**self.state["sensors"], port: {**self.state["sensors"].get(port, {}), **reading}}

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
