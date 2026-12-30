"""The perception seam: the socket a navigator asks for what the model saw (RFC-0053 3.2, `runfile.perceptioncontract`, contract 2). Newline JSON-RPC 2.0 on a Unix socket of its owner's: it
starts no ask and gives no picture, and the one thing it takes is whether the robot is driving.

    hello               {name: "outpost-perception", version, contract: 2, labels, also}     labels: the vocabulary's kinds, which a detection's `kind` is one of; also: what may be asked for beside contract 2
    perception.info     {period_s, range_m, max_answer_age_s, segment, budget}
    perception.detect   the latest finished ask of the goal that is running (`Asker.served`), the same result the recording holds;
                        with {too_near: true} also the named things nearer than the camera measures, [{kind, x, y}]: a direction, never a place
    perception.pace     {moving} -> {moving}: driving (asks at the profile's moving_period_s) or standing (period_s). Standing until told, and again when the connection that said driving closes
"""

import json
import os
import socketserver
import threading
from pathlib import Path

from runfile import jsonrpc
from runfile.perceptioncontract import ALSO, PERCEPTION_CONTRACT

from outpost_perception import PROTOCOL
from outpost_perception.record import program_version


class _Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        said = []                   # a navigator that left while driving must not leave the next one at the driving pace

        def call(method, params):
            if method == "perception.pace":
                said.append(True)
            return self.server.call(method, params)

        try:
            for line in self.rfile:
                self.wfile.write((json.dumps(jsonrpc.answer(line, call)) + "\n").encode())
                self.wfile.flush()
        except OSError:
            pass                    # the navigator left
        finally:
            if said:
                self.server.asker.pace(False)


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def __init__(self, path, cfg, asker):
        self.path, self.cfg, self.asker = Path(path), cfg, asker
        self.path.unlink(missing_ok=True)       # one a killed process left
        super().__init__(str(self.path), _Handler)

    def server_bind(self) -> None:
        super().server_bind()
        os.chmod(self.path, 0o600)              # before it listens: nobody else can have connected

    def call(self, method: str, params: dict) -> dict:
        if method == "hello":
            return {"name": PROTOCOL, "version": program_version(), "contract": PERCEPTION_CONTRACT, "labels": list(self.cfg.vocabulary), "also": list(ALSO)}
        if method == "perception.info":
            c = self.cfg
            return {"period_s": c.period_s, "range_m": c.range_m, "max_answer_age_s": c.max_answer_age_s, "segment": c.segment, "budget": self.asker.budget}
        if method == "perception.detect":
            if not (params == {} or set(params) == {"too_near"} and isinstance(params["too_near"], bool)):
                raise ValueError("perception.detect takes nothing, or {too_near: true or false}")
            return self.asker.served(**params)
        if method == "perception.pace":
            if set(params) != {"moving"} or not isinstance(params["moving"], bool):
                raise ValueError("perception.pace takes {moving: true or false}")
            self.asker.pace(params["moving"])
            return {"moving": params["moving"]}
        raise jsonrpc.UnknownMethod(method)

    def start(self) -> "Server":
        threading.Thread(target=self.serve_forever, name="perception-seam", daemon=True).start()
        return self

    def stop(self) -> None:
        self.shutdown()
        self.server_close()
        self.path.unlink(missing_ok=True)
