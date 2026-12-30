"""A goal's recording gives the controller back before `stop` returns, so the next goal is never refused because the last one's connection is not yet seen to be gone (CI, 2026-12-30).
The program here notices a dropped connection late, as a busy machine does. Run: cd libs/runner && uv run python tests/test_part_give_back.py"""

import json
import socketserver
import sys
import threading
import time

from outpost_runner.partrecord import PartRecording, PartRefused

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


class Program(socketserver.ThreadingTCPServer):
    allow_reuse_address = daemon_threads = True
    holder, lock, late_s, mute = None, threading.Lock(), 1.0, ()


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        s = self.server
        for line in self.rfile:
            call = json.loads(line)
            method, reply = call["method"], {"result": {}}
            if method in s.mute:
                return
            with s.lock:
                if method == "controller.acquire":
                    if s.holder not in (None, self):
                        reply = {"error": {"code": -32000, "message": "another client holds the controller"}}
                    else:
                        s.holder = self
                elif method == "controller.release" and s.holder is self:
                    s.holder = None
            if method == "streams.list":
                reply = {"result": {"active": ["answers"]}}
            elif method == "record.start":
                reply = {"error": {"code": -32000, "message": "no size for a shoe"}} if call["params"].get("names") == ["shoe"] else {"result": {"path": "/a.mcap"}}
            self.wfile.write((json.dumps({"id": call["id"], **reply}) + "\n").encode())
            self.wfile.flush()

    def finish(self):
        super().finish()
        time.sleep(self.server.late_s)
        with self.server.lock:
            if self.server.holder is self:
                self.server.holder = None


def started(**kw):
    try:
        return PartRecording(at, timeout=5.0, **kw).start(), None
    except PartRefused as exc:
        return None, str(exc)


program = Program(("127.0.0.1", 0), Handler)
threading.Thread(target=program.serve_forever, daemon=True).start()
at = f"127.0.0.1:{program.server_address[1]}"

one, why = started()
check("a goal records", one is not None and one.path is not None, why)
check("... and ends cleanly", one.stop() is None)
two, why = started()
check("the next goal, at once, is not refused", two is not None, why)
if two:
    two.stop()
time.sleep(program.late_s + 0.3)
_, why = started(names=["shoe"])
check("a recording the program refuses says so", why is not None and "shoe" in why, why)
three, why = started()
check("... and leaves nothing held either", three is not None, why)
if three:
    three.stop()
time.sleep(program.late_s + 0.3)
four, _ = started()
other, why = started()
check("must fail: while one records, another is refused", other is None and "holds the controller" in (why or ""), why)
check("... and the refused one took nothing from it", program.holder is not None)
program.mute = ("record.stop",)
began = time.monotonic()
why = four.stop()
check("a program that does not answer the stop is not asked again: the reason is given at once", why is not None and "record.stop" in why and time.monotonic() - began < 2.0, why)
program.shutdown()

print("PART GIVE-BACK", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
