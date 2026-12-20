"""The phone simulator (phone_sim.py) as a program, for a page test that puts a real reader and a real Workshop in front of it. Run with the sensor's venv; prints
`phone: 127.0.0.1:PORT` and serves until SIGTERM or SIGINT. The one argument is the pose's tracking state (default `normal`)."""

import signal
import sys
import threading

from phone_sim import PhoneSim

tracking = sys.argv[1] if len(sys.argv) > 1 else "normal"
done = threading.Event()
for sig in (signal.SIGTERM, signal.SIGINT):
    signal.signal(sig, lambda *_: done.set())
with PhoneSim(tracking=tracking) as sim:
    print(f"phone: 127.0.0.1:{sim.port}", flush=True)
    done.wait()
