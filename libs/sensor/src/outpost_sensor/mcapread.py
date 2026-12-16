"""A reader of the MCAP files the recorder writes, standard library only: the summary (what a listing needs) and the messages of
uncompressed chunks. The recorder writes its chunks uncompressed (recorder.COMPRESSION), so this reads exactly what it makes and
refuses a compressed chunk, saying so. It is not a general MCAP reader; Lichtblick, Foxglove and the `mcap` package are."""

import struct
from dataclasses import dataclass, field

MAGIC = b"\x89MCAP0\r\n"
FOOTER_LEN = 1 + 8 + 20 + len(MAGIC)  # the Footer record (opcode, length, 20 bytes of body) and the closing magic

OP_SCHEMA, OP_CHANNEL, OP_MESSAGE, OP_CHUNK = 0x03, 0x04, 0x05, 0x06
OP_CHUNK_INDEX, OP_METADATA, OP_STATISTICS, OP_METADATA_INDEX = 0x08, 0x0C, 0x0B, 0x0D


class McapError(Exception):
    """The file is not a finished MCAP file this reader understands."""


@dataclass
class Channel:
    id: int
    topic: str
    encoding: str
    schema_name: str = ""


@dataclass
class Summary:
    message_count: int = 0
    start_ns: int = 0
    end_ns: int = 0
    channels: dict = field(default_factory=dict)
    chunks: list = field(default_factory=list)  # (start_ns, end_ns, offset, length), in file order
    metadata: list = field(default_factory=list)  # (offset, length, name)
    message_counts: dict = field(default_factory=dict)  # channel id -> count


def _str(b: bytes, i: int) -> tuple[str, int]:
    (n,) = struct.unpack_from("<I", b, i)
    return b[i + 4 : i + 4 + n].decode(), i + 4 + n


def _map(b: bytes, i: int) -> tuple[dict, int]:
    (n,) = struct.unpack_from("<I", b, i)
    i, end, out = i + 4, i + 4 + n, {}
    while i < end:
        k, i = _str(b, i)
        v, i = _str(b, i)
        out[k] = v
    return out, end


def _records(b: bytes, start: int = 0, end: int | None = None):
    i, end = start, len(b) if end is None else end
    while i < end:
        if end - i < 9:
            raise McapError("a record is cut short")
        op, n = struct.unpack_from("<BQ", b, i)
        if i + 9 + n > end:
            raise McapError("a record is cut short")
        yield op, b[i + 9 : i + 9 + n]
        i += 9 + n


def read_summary(f) -> Summary:
    """The summary section: statistics, channels, chunk and metadata indexes. A file with none (still being written, or cut) is refused."""
    f.seek(0, 2)
    size = f.tell()
    if size < len(MAGIC) * 2 + FOOTER_LEN:
        raise McapError("too short to be an MCAP file")
    f.seek(0)
    if f.read(len(MAGIC)) != MAGIC:
        raise McapError("not an MCAP file")
    f.seek(size - FOOTER_LEN)
    tail = f.read(FOOTER_LEN)
    if tail[-len(MAGIC):] != MAGIC or tail[0] != 0x02:
        raise McapError("no footer: the file was not finished")
    summary_start = struct.unpack_from("<Q", tail, 9)[0]
    if not summary_start:
        raise McapError("no summary section")
    f.seek(summary_start)
    body = f.read(size - FOOTER_LEN - summary_start)
    s = Summary()
    schemas = {}
    for op, rec in _records(body):
        if op == OP_SCHEMA:
            (sid,) = struct.unpack_from("<H", rec, 0)
            name, _ = _str(rec, 2)
            schemas[sid] = name
        elif op == OP_CHANNEL:
            cid, sid = struct.unpack_from("<HH", rec, 0)
            topic, i = _str(rec, 4)
            encoding, _ = _str(rec, i)
            s.channels[cid] = Channel(cid, topic, encoding, schemas.get(sid, ""))
        elif op == OP_STATISTICS:
            s.message_count, _, _, _, _, _, s.start_ns, s.end_ns = struct.unpack_from("<QHIIIIQQ", rec, 0)
            m = 8 + 2 + 4 * 4 + 16
            (n,) = struct.unpack_from("<I", rec, m)
            for j in range(m + 4, m + 4 + n, 10):
                cid, count = struct.unpack_from("<HQ", rec, j)
                s.message_counts[cid] = count
        elif op == OP_CHUNK_INDEX:
            start, end, offset, length = struct.unpack_from("<QQQQ", rec, 0)
            s.chunks.append((start, end, offset, length))
        elif op == OP_METADATA_INDEX:
            offset, length = struct.unpack_from("<QQ", rec, 0)
            name, _ = _str(rec, 16)
            s.metadata.append((offset, length, name))
    return s


def read_metadata(f, offset: int, length: int) -> tuple[str, dict]:
    f.seek(offset)
    rec = f.read(length)
    for op, body in _records(rec):
        if op == OP_METADATA:
            name, i = _str(body, 0)
            return name, _map(body, i)[0]
    raise McapError("no metadata record at the index's offset")


def metadata(f, summary: Summary) -> dict:
    """{record name: {key: value}} of every metadata record."""
    out = {}
    for offset, length, _ in summary.metadata:
        name, kv = read_metadata(f, offset, length)
        out[name] = kv
    return out


def messages(f, summary: Summary):
    """(topic, log_time_ns, data) of every message, chunk by chunk in file order."""
    for _, _, offset, length in summary.chunks:
        f.seek(offset)
        for op, rec in _records(f.read(length)):
            if op != OP_CHUNK:
                continue
            compression, i = _str(rec, 28)
            if compression:
                raise McapError(f"a chunk is compressed with {compression}: this reader reads the recorder's uncompressed chunks only")
            (n,) = struct.unpack_from("<Q", rec, i)
            for mop, mrec in _records(rec, i + 8, i + 8 + n):
                if mop == OP_MESSAGE:
                    cid, _, log_time, _ = struct.unpack_from("<HIQQ", mrec, 0)
                    yield summary.channels[cid].topic, log_time, mrec[22:]
