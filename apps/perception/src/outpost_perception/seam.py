"""The perception seam: the socket a navigator asks for what the model saw (RFC-0053 3.2, `runfile.perceptioncontract`, contract 1). Newline JSON-RPC 2.0 on a Unix socket of its owner's, read
only: it starts no ask, controls nothing and gives no picture.

    hello               {name: "outpost-perception", version, contract: 1, labels}     labels: the vocabulary's kinds, which a detection's `kind` is one of
    perception.info     {period_s, range_m, max_answer_age_s, segment, budget}
    perception.detect   the latest finished ask of the goal that is running (`Asker.served`), the same result the recording holds
"""

import json
import os
import socketserver
import threading
from pathlib import Path

from runfile import jsonrpc
from runfile.perceptioncontract import PERCEPTION_CONTRACT

from outpost_perception import PROTOCOL
from outpost_perception.record import program_version


class _Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        try:
            for line in self.rfile:
                self.wfile.write((json.dumps(jsonrpc.answer(line, self.server.call)) + "\n").encode())
                self.wfile.flush()
        except OSError:
            pass                    # the navigator left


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
            return {"name": PROTOCOL, "version": program_version(), "contract": PERCEPTION_CONTRACT, "labels": list(self.cfg.vocabulary)}
        if method == "perception.info":
            c = self.cfg
            return {"period_s": c.period_s, "range_m": c.range_m, "max_answer_age_s": c.max_answer_age_s, "segment": c.segment, "budget": self.asker.budget}
        if method == "perception.detect":
            return self.asker.served()
        raise jsonrpc.UnknownMethod(method)

    def start(self) -> "Server":
        threading.Thread(target=self.serve_forever, name="perception-seam", daemon=True).start()
        return self

    def stop(self) -> None:
        self.shutdown()
        self.server_close()
        self.path.unlink(missing_ok=True)
