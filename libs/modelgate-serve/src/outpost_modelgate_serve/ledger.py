"""The proxy's ledger (RFC-0052 section 2.2): one MCAP file for each start of the proxy, in a folder, the `calls` stream on `/modelgate/calls`, metadata
named as a part's (`outpost.recording`, sensor `modelgate`, kind `record`, `reader.program` `modelgate`), never a file reopened for writing.

A record is flushed and synced as it is written, and the file has no chunks, so `runfile.mcapio.PartFollower` reads the records written so far from a
file with no footer. The file holds site text (the planner's messages); the folder is the proxy's own and mode 0700."""

import os
import threading
import time
from datetime import datetime, timezone

from mcap.writer import CompressionType, Writer

from runfile import modelcallmsg, schemas, sensors

from . import __version__

SENSOR = "modelgate"
TOPIC = sensors.topic(SENSOR, "calls")
SCHEMA = "outpost.ModelCall"


class Ledger:
    def __init__(self, folder, clock_ns=time.time_ns):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        os.chmod(folder, 0o700)
        started = clock_ns()
        stamp = datetime.fromtimestamp(started / 1e9, timezone.utc).strftime("%Y%m%dT%H%M%S")
        self.path = folder / f"modelgate-{stamp}-{started % 10**9:09d}-{os.getpid()}.mcap"
        self._fh = open(self.path, "xb")       # never an existing file
        os.chmod(self.path, 0o600)
        self._lock = threading.Lock()
        self._w = Writer(self._fh, use_chunking=False, compression=CompressionType.NONE)
        self._w.start(profile="", library=f"outpost-modelgate-serve {__version__}")
        self._w.add_metadata("outpost.recording", {"sensor": SENSOR, "kind": "record", "reader.program": "modelgate", "reader.version": __version__,
                                                   "started_at_ns": str(started)})
        name, enc, data = SCHEMA, *schemas.schema_for(SCHEMA)
        self._channel = self._w.register_channel(TOPIC, "protobuf", self._w.register_schema(name, enc, data))
        self._sync()
        self.count = 0

    def _sync(self):
        self._fh.flush()
        os.fsync(self._fh.fileno())

    def write(self, record: dict) -> None:
        """One call record (outpost_modelgate.passthrough.passthrough_record's dict), logged at its completion time."""
        data = modelcallmsg.encode(record)
        done = modelcallmsg.completed_ns(record)
        with self._lock:
            self._w.add_message(self._channel, done, data, done)
            self._sync()
            self.count += 1

    def close(self) -> None:
        with self._lock:
            if not self._fh.closed:
                self._w.finish()
                self._fh.close()
