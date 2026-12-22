"""`docker stop` sends SIGTERM to the Workshop as the container's first process; it must end with exit 0 and not be killed after the grace period (the deployed Workshop is a container, RFC-0042 amendment of 2026-12-21)."""
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class Sigterm(unittest.TestCase):
    def test_sigterm_stops_the_server_with_exit_0(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "catalog" / "sensors").mkdir(parents=True)
            (tmp / "units.json").write_text("{}\n")
            argv = [sys.executable, "-m", "outpost_workshop.cli", "serve", "--port", "0", "--units", str(tmp / "units.json"), "--state", str(tmp / "state"),
                    "--catalog", str(tmp / "catalog")]
            proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                    env={**os.environ, "OUTPOST_INSTALLATION": str(tmp / "no-installation.json")})
            try:
                while "workshop: http://" not in (proc.stdout.readline() or "workshop: http://"):
                    pass
                proc.send_signal(signal.SIGTERM)
                self.assertEqual(proc.wait(timeout=10), 0)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()

    def test_sigterm_with_a_reader_configured_stops_the_live_check_and_exits_0(self):
        import json
        import socketserver
        import threading

        class Hello(socketserver.StreamRequestHandler):
            def handle(self):
                for line in self.rfile:
                    req = json.loads(line)
                    self.wfile.write(json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"protocol": "outpost-sensor"} if req["method"] == "hello" else [] if req["method"] == "devices.list" else {"offered": []}}).encode() + b"\n")

        class Reader(socketserver.ThreadingTCPServer):
            allow_reuse_address = daemon_threads = True

        reader = Reader(("127.0.0.1", 0), Hello)
        threading.Thread(target=reader.serve_forever, args=(0.01,), daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                tmp = Path(tmp)
                (tmp / "catalog" / "sensors").mkdir(parents=True)
                (tmp / "units.json").write_text("{}\n")
                (tmp / "installation.json").write_text(json.dumps({"installation": 1, "readers": {"stand-in": {"control": reader.server_address[1]}}}))
                argv = [sys.executable, "-m", "outpost_workshop.cli", "serve", "--port", "0", "--units", str(tmp / "units.json"), "--state", str(tmp / "state"),
                        "--catalog", str(tmp / "catalog"), "--installation", str(tmp / "installation.json")]
                proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                try:
                    while "workshop: http://" not in (proc.stdout.readline() or "workshop: http://"):
                        pass
                    proc.send_signal(signal.SIGTERM)
                    code = proc.wait(timeout=10)
                    self.assertEqual(code, 0, proc.stdout.read())
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()
        finally:
            reader.shutdown()
            reader.server_close()


if __name__ == "__main__":
    unittest.main()
