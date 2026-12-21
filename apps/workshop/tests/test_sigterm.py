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


if __name__ == "__main__":
    unittest.main()
