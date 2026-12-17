"""The seek path the viewer's recorded source reads (VIEWER-PLATFORM-PLAN step 5b item 1, ADR-0042 decision 9): a run's sensor channels, and one
message of one channel by time, as the bytes that were recorded. Read-only, and it goes nowhere near `Store`.

A finished run is zstd-chunked (the browser has no zstd): the summary's chunk indexes and each chunk's message index for the channel give every
message's (log time, chunk, offset) without decompressing anything; a request then decompresses the one chunk that holds its message. A run
still being written has no index (the live file is unchunked and has no summary): its records are walked once, headers only, and from then on
only what the file gained since the last request, so what is on disk so far is answered and a request costs the growth, not the file.

Cached per file, as the Observatory's run cache is, and bounded by the same OBSERVATORY_CACHE_MB: the per-channel indexes (an eighth of it) and
the decompressed chunks (a quarter), least recently used first. A file that changed (replaced by the compaction, a different size or time) is
read again from its start."""

import bisect
import io
import os
import struct
import threading
from collections import OrderedDict, namedtuple
from pathlib import Path

from mcap.data_stream import ReadDataStream
from mcap.opcode import Opcode
from mcap.reader import make_reader
from mcap.records import Channel, Chunk, Message, MessageIndex, Schema
from mcap.stream_reader import get_chunk_data_stream

from runfile import mcapio, sensors

ITEM_BYTES = 120                  # what one indexed message costs in memory (a tuple, two ints and the list slot), estimated
VALID_OPS = mcapio.VALID_OPS
Found = namedtuple("Found", "index log_time publish_time data")


class NotSensor(Exception):
    """The topic is not a sensor channel of this run."""


class Unreadable(Exception):
    """The file has no index to seek by (a final file without its summary), or is not an MCAP file."""


class NoFile(Exception):
    """The run has no file (any more): it was moved between the catalog's look and this one."""


class _File:
    """One file as of one signature: its sensor channels and, per channel, every message's (log time, where) in log-time order, ties in file order."""

    def __init__(self, path: Path, sig: tuple, live: bool):
        self.path, self.sig, self.live = path, sig, live
        self.lock = threading.RLock()
        self.schemas: dict = {}           # schema id -> Schema (a live file's; a final file's are taken whole from the summary)
        self.channels: dict = {}          # channel id -> Channel, sensor channels only
        self.topics: dict = {}            # topic -> {"ids": [channel ids], "items": [(log_ns, where)], "loaded": bool}
        self.start_ns = self.end_ns = None
        self.chunks: list = []            # final: the summary's chunk indexes, in file order
        self.pos = len(mcapio.MAGIC)      # live: the offset after the last record walked
        self.mem = 0

    def topic(self, topic: str) -> dict:
        if topic not in self.topics:
            raise NotSensor(topic)
        return self.topics[topic]

    def note(self, ch: Channel) -> None:
        self.channels[ch.id] = ch
        ids = self.topics.setdefault(ch.topic, {"ids": [], "items": [], "loaded": self.live}).get("ids")
        if ch.id not in ids:
            ids.append(ch.id)

    def recount(self) -> int:
        self.mem = ITEM_BYTES * sum(len(t["items"]) for t in self.topics.values())
        return self.mem


class Seeker:
    def __init__(self, cache_bytes: int):
        self.index_budget = max(int(cache_bytes) // 8, 1)
        self.chunk_budget = max(int(cache_bytes) // 4, 1)
        self.lock = threading.RLock()
        self.files: OrderedDict = OrderedDict()           # str(path) -> _File, least recently used first
        self.chunks: OrderedDict = OrderedDict()          # (str(path), sig, chunk offset) -> decompressed bytes
        self.chunk_bytes = 0
        self.stats = {"files_opened": 0, "index_builds": 0, "chunks_read": 0, "chunk_hits": 0, "live_bytes_walked": 0}

    def clear(self) -> None:
        with self.lock:
            self.files.clear()
            self.chunks.clear()
            self.chunk_bytes = 0

    # ---- the file ----------------------------------------------------------------------------------------------------------------------
    def _file(self, run_dir: Path) -> _File:
        final = Path(run_dir) / mcapio.FINAL
        path = final if final.exists() else Path(run_dir) / mcapio.LIVE
        try:
            st = path.stat()
        except OSError:
            raise NoFile(str(path)) from None
        live = path.name == mcapio.LIVE
        sig = (path.name, st.st_ino) if live else (path.name, st.st_ino, st.st_size, st.st_mtime_ns)
        key = str(path)
        with self.lock:
            f = self.files.get(key)
            if f is not None and (f.sig != sig or (live and st.st_size < f.pos)):
                del self.files[key]
                f = None
            if f is None:
                f = self.files[key] = _File(path, sig, live)
                self.stats["files_opened"] += 1
                opened = True
            else:
                self.files.move_to_end(key)
                opened = False
        with f.lock:
            if opened and not live:
                self._open_final(f)
            if live:
                self._walk_live(f, st.st_size)
        self._evict(keep=key)
        return f

    def _evict(self, keep: str) -> None:
        with self.lock:
            total = sum(f.mem for f in self.files.values())
            for key in list(self.files):
                if total <= self.index_budget:
                    break
                if key != keep:
                    total -= self.files.pop(key).mem

    def _open_final(self, f: _File) -> None:
        try:
            with open(f.path, "rb") as fh:
                summary = make_reader(fh).get_summary()
        except Exception as e:
            raise Unreadable(f"{type(e).__name__}: {e}") from None
        if summary is None:
            raise Unreadable("the file has no summary (nothing to seek by)")
        for ch in summary.channels.values():
            if sensors.channel(ch.topic):
                f.schemas[ch.schema_id] = summary.schemas[ch.schema_id]
                f.note(ch)
        f.chunks = sorted(summary.chunk_indexes, key=lambda c: c.chunk_start_offset)
        st = summary.statistics
        if st is not None:
            f.start_ns, f.end_ns = st.message_start_time, st.message_end_time
        elif f.chunks:
            f.start_ns, f.end_ns = min(c.message_start_time for c in f.chunks), max(c.message_end_time for c in f.chunks)

    def _load(self, f: _File, topic: str) -> dict:
        """The topic's index: for a final file, the message index of each chunk that holds it (small records, nothing decompressed)."""
        t = f.topic(topic)
        with f.lock:
            if t["loaded"]:
                return t
            items = []
            with open(f.path, "rb") as fh:
                for ci in f.chunks:
                    for cid in t["ids"]:
                        off = ci.message_index_offsets.get(cid)
                        if off is None:
                            continue
                        fh.seek(off)
                        stream = ReadDataStream(fh)
                        if stream.read1() != Opcode.MESSAGE_INDEX:
                            raise Unreadable(f"no message index at {off}")
                        stream.read8()
                        items.extend((ts, (ci.chunk_start_offset, entry)) for ts, entry in MessageIndex.read(stream).records)
            items.sort(key=lambda x: x[0])          # stable: messages with one log time stay in file order
            t["items"], t["loaded"] = items, True
            self.stats["index_builds"] += 1
            f.recount()
        return t

    def _walk_live(self, f: _File, size: int) -> None:
        """Walk the records the file gained since the last walk (headers only; a Message's first 22 bytes), stopping at one that is not whole."""
        with f.lock, open(f.path, "rb") as fh:
            pos = f.pos
            start = pos
            if pos == len(mcapio.MAGIC) and fh.read(len(mcapio.MAGIC)) != mcapio.MAGIC:
                raise Unreadable("not an MCAP file")
            while pos + 9 <= size:
                fh.seek(pos)
                op, length = struct.unpack("<BQ", fh.read(9))
                if op == Opcode.DATA_END or op not in VALID_OPS or length > mcapio.MAX_RECORD or pos + 9 + length > size:
                    break
                if op == Opcode.MESSAGE:
                    cid, _seq, log, _pub = struct.unpack("<HIQQ", fh.read(22))
                    f.start_ns = log if f.start_ns is None else min(f.start_ns, log)
                    f.end_ns = log if f.end_ns is None else max(f.end_ns, log)
                    ch = f.channels.get(cid)
                    if ch is not None:
                        items = f.topics[ch.topic]["items"]
                        if not items or log >= items[-1][0]:
                            items.append((log, pos))
                        else:
                            bisect.insort_right(items, (log, pos), key=lambda x: x[0])
                elif op == Opcode.SCHEMA:
                    s = Schema.read(ReadDataStream(io.BytesIO(fh.read(length))))
                    f.schemas[s.id] = s
                elif op == Opcode.CHANNEL:
                    ch = Channel.read(ReadDataStream(io.BytesIO(fh.read(length))))
                    if sensors.channel(ch.topic):
                        f.note(ch)
                pos += 9 + length
            self.stats["live_bytes_walked"] += pos - start
            f.pos = pos
            f.recount()

    # ---- reading a message --------------------------------------------------------------------------------------------------------------
    def _chunk(self, f: _File, offset: int) -> bytes:
        key = (str(f.path), f.sig, offset)
        with self.lock:
            data = self.chunks.get(key)
            if data is not None:
                self.chunks.move_to_end(key)
                self.stats["chunk_hits"] += 1
                return data
        with open(f.path, "rb") as fh:
            fh.seek(offset)
            stream = ReadDataStream(fh)
            if stream.read1() != Opcode.CHUNK:
                raise Unreadable(f"no chunk at {offset}")
            stream.read8()
            inner, n = get_chunk_data_stream(Chunk.read(stream))
            data = inner.read(n)
        with self.lock:
            self.stats["chunks_read"] += 1
            self.chunks[key] = data
            self.chunk_bytes += len(data)
            while self.chunk_bytes > self.chunk_budget and self.chunks:
                self.chunk_bytes -= len(self.chunks.popitem(last=False)[1])
        return data

    def _message(self, f: _File, index: int, where) -> Found:
        if f.live:
            with open(f.path, "rb") as fh:
                fh.seek(where)
                stream = ReadDataStream(fh)
                op, length = stream.read1(), stream.read8()
                if op != Opcode.MESSAGE:
                    raise Unreadable(f"no message at {where}")
                m = Message.read(stream, length)
        else:
            offset, entry = where
            buf = io.BytesIO(self._chunk(f, offset))
            buf.seek(entry)
            stream = ReadDataStream(buf)
            op, length = stream.read1(), stream.read8()
            if op != Opcode.MESSAGE:
                raise Unreadable(f"no message at {entry} of the chunk at {offset}")
            m = Message.read(stream, length)
        return Found(index, m.log_time, m.publish_time, m.data)

    # ---- what the routes ask ------------------------------------------------------------------------------------------------------------
    def find(self, run_dir: Path, topic: str, t: int | None = None, after: bool = False, after_index: int | None = None) -> Found | None:
        """One message of `topic`, with its position in the channel (`index`: log time, then file order). By default the first message of the latest
        log time at or before `t`; with `after` the first message with a log time strictly after `t`; with `after_index` the message at index
        `after_index` + 1 (the way through messages that share a log time). None when there is none. NotSensor when the topic is not a sensor
        channel of the run."""
        f = self._file(run_dir)
        items = self._load(f, topic)["items"] if not f.live else f.topic(topic)["items"]
        with f.lock:
            if after_index is not None:
                i = after_index + 1
            elif after:
                i = bisect.bisect_right(items, t, key=lambda x: x[0])
            else:
                i = bisect.bisect_right(items, t, key=lambda x: x[0]) - 1
                if i >= 0:
                    i = bisect.bisect_left(items, items[i][0], key=lambda x: x[0])
            where = items[i][1] if 0 <= i < len(items) else None
        return None if where is None else self._message(f, i, where)

    def streams(self, run_dir: Path) -> dict:
        """{"start_ns", "end_ns", "streams": [...]}: the run's sensor channels, as the file stands now."""
        f = self._file(run_dir)
        out = []
        for topic, info in list(f.topics.items()):
            items = (self._load(f, topic) if not f.live else info)["items"]
            with f.lock:
                n, first, last = len(items), (items[0][0] if items else None), (items[-1][0] if items else None)
            ch = f.channels[info["ids"][0]]
            sc = f.schemas[ch.schema_id]
            rate = round((n - 1) / ((last - first) / 1e9), 3) if n > 1 and last > first else None
            out.append({"topic": topic, "schema_name": sc.name, "schema_encoding": sc.encoding, "schema_data": sc.data,
                        "message_encoding": ch.message_encoding, "metadata": dict(ch.metadata), "count": n, "rate_hz": rate})
        out.sort(key=lambda s: s["topic"])
        return {"live": f.live, "start_ns": f.start_ns, "end_ns": f.end_ns, "streams": out}
