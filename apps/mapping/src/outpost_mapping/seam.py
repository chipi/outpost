"""The socket the navigator asks (`own_map@1` is its client): newline JSON-RPC 2.0 on a Unix socket of its owner's.

    hello         {name: "outpost-mapping", version, contract, methods}
    map.status    {state: {pose: {x, y, yaw} | null, t_ns, state: "ok" | "unsure" | "lost", spread, why?}, map, events, counts, mapper}
                  `pose` is the mapper's, in its own frame (which begins where the robot stood at its first movement), at `t_ns`, the instant of the view it was found for: only with `ok` and `unsure`, and null with `lost`, whose `why` says why.
                  `map` counts up each time the whole map was put right; `spread` is the 3 by 3 covariance of x, y and yaw
    map.grid      {res_m?} -> {res_m, origin: [x, y], width, height, cells, map, t_ns, at: {pose, t_ns} | null}: `at` is the place the map was drawn round; rows from the lowest y, `#` wall, `.` free, `?` not seen, in the same frame as the pose. `res_m` is the mapper's own: the answer says it,
                  and a different one asked for is not made (the client resamples)
"""

import json
import os
import socketserver
import threading
from pathlib import Path

from runfile import jsonrpc

from outpost_mapping import CONTRACT, PROTOCOL

VERSION = "0.1.0"


class _Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        try:
            for line in self.rfile:
                self.wfile.write((json.dumps(jsonrpc.answer(line, self.server.call)) + "\n").encode())
                self.wfile.flush()
        except OSError:
            pass                    # the client left


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def __init__(self, path, mapping):
        self.path, self.mapping = Path(path), mapping
        self.path.unlink(missing_ok=True)       # one a killed process left
        super().__init__(str(self.path), _Handler)

    def server_bind(self) -> None:
        super().server_bind()
        os.chmod(self.path, 0o600)              # before it listens: nobody else can have connected

    def call(self, method: str, params: dict) -> dict:
        if method == "hello":
            return {"name": PROTOCOL, "version": VERSION, "contract": CONTRACT, "methods": ["map.status", "map.grid"]}
        if method == "map.status":
            return self.mapping.status()
        if method == "map.grid":
            return self.mapping.grid()
        raise jsonrpc.UnknownMethod(method)

    def start(self) -> "Server":
        threading.Thread(target=self.serve_forever, name="mapping-seam", daemon=True).start()
        return self

    def stop(self) -> None:
        self.shutdown()
        self.server_close()
        self.path.unlink(missing_ok=True)
