"""Everything a navigator is told, kept as it arrived (RFC-0067 section 4.1): one row for each message on the sockets it listens to, in `inputs.jsonl`. Off unless a program calls `keep`.

A row is `{"i", "t", "link", "kind", "msg"}`: a running number, the program's clock when the message was read and before anything used it, which socket, `call`, `stream` or `note`, and the line itself as it
came. A call also has `method`, `params` and `asked`, the time it was sent; one that got no answer has `failed` in place of `msg`. The first row says what the program is (`about`). Only the sockets named to `keep` are kept: the stepped clock's own is not one of them.

The rows are written behind the program (`runfile.behind`). A failure costs the file and never the drive: it is kept in `error`, said once, and nothing more is written. Standard library only."""

from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

from .behind import Behind

_kept = None


class Told:
    def __init__(self, path, links: dict, about: dict, now=time.monotonic):
        self._names = {str(p): name for name, p in links.items()}
        self._now, self._lock, self._n = now, threading.Lock(), 0
        self.error = None
        self._f = Behind(open(path, "w", encoding="utf-8"))
        self._row({"kind": "about", "about": about})

    def now(self) -> float | None:
        try:
            return self._now()
        except Exception as e:      # noqa: BLE001 - the drive goes on without the file
            self._failed(e)
            return None

    def heard(self, path, kind: str, line, **more) -> None:
        name = self._names.get(str(path))
        if name is not None and self.error is None:
            self._row({"link": name, "kind": kind, **more}, line)

    def note(self, what: str, **more) -> None:
        if self.error is None:
            self._row({"kind": "note", "what": what, **more})

    def _row(self, head: dict, line=None) -> None:
        try:
            if isinstance(line, bytes):
                line = line.decode()
            tail = f', "msg": {line.strip()}}}\n' if line is not None else "}\n"
            t = self._now()
            with self._lock:
                self._f.write(json.dumps({"i": self._n, "t": t, **head})[:-1] + tail)
                self._n += 1
        except Exception as e:      # noqa: BLE001 - the drive goes on without the file
            self._failed(e)

    def _failed(self, e: Exception) -> None:
        if self.error is None:
            self.error = e
            print(f"inputs.jsonl: not written any more ({type(e).__name__}: {e}); the drive goes on", file=sys.stderr)

    def flush(self) -> None:
        try:
            self._f.flush()
        except (OSError, ValueError) as e:
            self._failed(e)

    def close(self) -> None:
        try:
            self._f.close()
        except (OSError, ValueError) as e:
            self._failed(e)


def keep(path, links: dict, about: dict, now=time.monotonic) -> Told:
    """From here on every message on the sockets of `links` ({name: path}) is kept in `path`, until `stop`."""
    global _kept
    stop()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    _kept = Told(path, links, about, now)
    return _kept


def kept() -> Told | None:
    return _kept


def note(what: str, **more) -> None:
    """What the program itself did at this moment and a playback has to do again; nothing when nothing is kept."""
    if _kept is not None:
        _kept.note(what, **more)


def stop() -> None:
    global _kept
    was, _kept = _kept, None
    if was is not None:
        was.close()
