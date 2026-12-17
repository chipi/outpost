"""`GET .../streams` and `GET .../stream?topic=&t=` (VIEWER-PLATFORM-PLAN step 5b item 1, ADR-0042 decision 9): the seek path the viewer's recorded
source reads. A run's sensor channels with their schema, count and rate; the message at or before a time (or the first after it) as the bytes
that were recorded, read through the zstd-chunked file's chunk and message indexes, not by scanning it; a live file by what is on disk so far.
Run: cd apps/observatory && uv run python tests/test_stream_routes.py"""

import base64
import random
import shutil
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from mcap.reader import make_reader

from helpers import T0_NS, Checks, catalog, make_run, run_record, serve, tick, get
from observatory import seek
from runfile import keys, mcapio, schemas, sensors, sensorstats

check = Checks("STREAM_ROUTES")
RUN = "/api/v1/runs/duck/empty-floor/{}"
DEVICE_S = 1_000.0                    # the device's clock: unrelated to the log time, as the recorded messages carry it


def raw(base, path):
    """(status, body bytes, headers); HTTP errors come back as values."""
    try:
        with urllib.request.urlopen(base + path, timeout=10) as r:
            return r.status, r.read(), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers


def brief(body):
    """A /streams answer without the schemas' bytes, for a check's detail."""
    return dict(body, streams=[{k: v for k, v in x.items() if k != "schema_data_b64"} for x in body["streams"]]) if isinstance(body, dict) and "streams" in body else body


def image(i: int, rng: random.Random, size: int = 40_000) -> bytes:
    msg = schemas.message_class("CompressedImage")()
    msg.timestamp.seconds, msg.timestamp.nanos = int(DEVICE_S) + i, 123
    msg.frame_id, msg.format, msg.data = "cam", "jpeg", rng.randbytes(size)      # random bytes do not compress: the chunks fill
    return msg.SerializeToString()


def stats(i: int) -> bytes:
    msg = sensorstats.message_class()()
    msg.sensor, msg.time_ns = "cam", 5_000 + i
    s = msg.streams.add()
    s.name, s.frames, s.drops, s.rate_hz, s.fill = "color", 30 + i, i, 29.9, 0.5
    return msg.SerializeToString()


def sensor(topic, schema, data, **kw):
    return {"topic": topic, "schema": schema, "data": data, **kw}


def at_ns(t):
    return T0_NS + round(t * 1e9)


rng = random.Random(7)
SENT = []                                  # (t, log ns, bytes) of /cam/color, in the order written
STATS = []


def records(n_ticks=60):
    out = [(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]})]
    for i in range(n_ticks):
        t = 1.0 + i * 0.1
        out.append(tick(t, i * 0.01))
        data = image(i, rng)
        SENT.append((t + 0.05, at_ns(t + 0.05), data))
        out.append((t + 0.05, "sensor", sensor("/cam/color", "foxglove.CompressedImage", data, metadata={"sensor": "cam", "kind": "record"})))
        if i % 10 == 0:
            STATS.append((t + 0.06, at_ns(t + 0.06), stats(i)))
            out.append((t + 0.06, "sensor", sensor("/cam/stats", "outpost.SensorStats", STATS[-1][2])))
    return out


tmp = Path(tempfile.mkdtemp(prefix="stream-routes-"))
try:
    data = tmp / "data"
    (data / "scenes").mkdir(parents=True)
    make_run(data, "duck/empty-floor/sens", records())
    make_run(data, "duck/empty-floor/plain", [(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]}), tick(1.0, 0.0), tick(1.1, 0.1)])
    final = keys.run_dir(data, "duck/empty-floor/sens") / mcapio.FINAL
    with open(final, "rb") as fh:
        summary = make_reader(fh).get_summary()
    chunk_cid = next(c.id for c in summary.channels.values() if c.topic == "/cam/color")
    chunks = [c for c in summary.chunk_indexes if chunk_cid in c.message_index_offsets]
    check("the fixture is zstd-chunked in several chunks, as the store writes a run", len(chunks) >= 3
          and {c.compression for c in chunks} == {"zstd"}, [(c.compression, c.message_start_time, c.message_end_time) for c in chunks])

    cat = catalog(data)
    httpd, base = serve(cat, follow=False)

    # ---- the listing ------------------------------------------------------------------------------------------------------------------
    code, body, _ = get(base, RUN.format("sens") + "/streams")
    by = {s["topic"]: s for s in body["streams"]} if code == 200 else {}
    check("streams: 200, the run's key, not live, one entry per sensor channel and nothing else (the ticks' channels are not listed)",
          code == 200 and body["run"] == "duck/empty-floor/sens" and body["live"] is False and sorted(by) == ["/cam/color", "/cam/stats"], brief(body))
    color = by.get("/cam/color", {})
    sch = next(c for c in summary.channels.values() if c.topic == "/cam/color")
    want_schema = summary.schemas[sch.schema_id]
    check("streams: the schema is the file's own (name, encoding, data as base64) and the channel's encoding and metadata",
          color.get("schema_name") == "foxglove.CompressedImage" and color.get("schema_encoding") == "protobuf"
          and base64.b64decode(color.get("schema_data_b64", "")) == want_schema.data and color.get("message_encoding") == "protobuf"
          and color.get("metadata") == {"sensor": "cam", "kind": "record"}, {k: v for k, v in color.items() if k != "schema_data_b64"})
    check("streams: the stats channel carries outpost.SensorStats", by["/cam/stats"]["schema_name"] == "outpost.SensorStats"
          and by["/cam/stats"]["schema_encoding"] == "protobuf")
    check("streams: count is the messages of the channel, rate_hz is count - 1 over its own span",
          color.get("count") == 60 and abs(color.get("rate_hz", 0) - 10.0) < 0.01 and by["/cam/stats"]["count"] == 6, (color.get("count"), color.get("rate_hz")))
    stats_ns = summary.statistics
    check("streams: start_ns and end_ns are the run's first and last log time (the file's statistics)",
          body["start_ns"] == stats_ns.message_start_time and body["end_ns"] == stats_ns.message_end_time and body["start_ns"] <= SENT[0][1]
          and body["end_ns"] >= SENT[-1][1], (body["start_ns"], body["end_ns"]))
    code, body, _ = get(base, RUN.format("plain") + "/streams")
    check("streams: a run with no sensor channel has streams [] (still start_ns, end_ns)", code == 200 and body["streams"] == [] and body["live"] is False
          and body["end_ns"] > body["start_ns"], brief(body))

    # ---- at or before ------------------------------------------------------------------------------------------------------------------
    def stream(t, topic="/cam/color", after=False, run="sens", after_index=None):
        return raw(base, RUN.format(run) + f"/stream?topic={topic}" + ("" if t is None else f"&t={t}") + ("&after=1" if after else "")
                   + ("" if after_index is None else f"&after_index={after_index}"))

    code, b, h = stream(SENT[10][1])
    check("stream: the message at exactly t is returned as recorded, with its log and publish time (the same here) and as octet-stream",
          code == 200 and b == SENT[10][2] and h["Content-Type"] == "application/octet-stream" and h["X-Log-Time-Ns"] == str(SENT[10][1])
          and h["X-Publish-Time-Ns"] == str(SENT[10][1]) and h["X-Index"] == "10"
          and h["Access-Control-Expose-Headers"] == "X-Log-Time-Ns, X-Publish-Time-Ns, X-Index", (code, h["X-Log-Time-Ns"] if code == 200 else b))
    code, b, h = stream(SENT[10][1] + 1)
    check("stream: one nanosecond later it is still that message (at or before)", code == 200 and b == SENT[10][2] and h["X-Log-Time-Ns"] == str(SENT[10][1]))
    code, b, h = stream(SENT[11][1] - 1)
    check("stream: one nanosecond before the next it is still the earlier one", code == 200 and b == SENT[10][2])
    code, b, h = stream(SENT[0][1] - 1)
    check("stream: before the first message there is none: 204 with no body and no Content-Length (a 404 is a console error in a page)",
          code == 204 and b == b"" and h["Content-Length"] is None and h["Access-Control-Expose-Headers"] == "X-Log-Time-Ns, X-Publish-Time-Ns, X-Index", (code, dict(h)))
    code, b, h = stream(SENT[-1][1] + 10**12)
    check("stream: long after the last, it is the last", code == 200 and b == SENT[-1][2])
    msg = schemas.message_class("CompressedImage")()
    msg.ParseFromString(stream(SENT[3][1])[1])
    check("stream: the bytes decode as the CompressedImage that was recorded, the device's own clock in it untouched",
          msg.frame_id == "cam" and msg.format == "jpeg" and msg.timestamp.seconds == int(DEVICE_S) + 3 and msg.timestamp.nanos == 123
          and msg.data == schemas.message_class("CompressedImage").FromString(SENT[3][2]).data)
    code, b, _ = stream(STATS[2][1] + 5, topic="/cam/stats")
    got = sensorstats.decode(b)
    check("stream: a /cam/stats message decodes as the SensorStats that was recorded", code == 200 and b == STATS[2][2] and got["sensor"] == "cam"
          and got["streams"][0]["name"] == "color" and got["streams"][0]["frames"] == 50 and got["streams"][0]["fill"] == 0.5, got)

    # ---- chunk boundaries: the message at the edge of every chunk, and the one before it, whichever chunk it is in -------------------------
    ok_before = ok_after = True
    detail = []
    for k in range(len(SENT)):
        t = SENT[k][1]
        for probe, want_at, want_after in ((t - 1, k - 1, k), (t, k, k + 1), (t + 1, k, k + 1)):
            cb, bb, hb = stream(probe)
            ca, ba, ha = stream(probe, after=True)
            ci, bi, hi = stream(SENT[k][1], after_index=k - 1) if k else (200, SENT[0][2], {"X-Index": "0"})
            if cb == 200 and hb["X-Index"] != str(want_at) or ca == 200 and ha["X-Index"] != str(want_after) or bi != SENT[k][2] or hi["X-Index"] != str(k):
                ok_before = False
                detail.append(("index", k, probe - t))
            if (bb if cb == 200 else None) != (SENT[want_at][2] if want_at >= 0 else None):
                ok_before = False
                detail.append(("before", k, probe - t))
            if (ba if ca == 200 else None) != (SENT[want_after][2] if want_after < len(SENT) else None):
                ok_after = False
                detail.append(("after", k, probe - t))
    check("every message, and a nanosecond either side of it, answers at-or-before as the list says (across all chunk boundaries)", ok_before, detail[:4])
    check("... and answers `after=1` as the first message strictly after (204 past the last), and every X-Index is the message's place (after_index = the one before it)", ok_after, detail[:4])
    edges = [c.message_start_time for c in chunks[1:]]
    first_of_chunk = [next(i for i, s in enumerate(SENT) if s[1] >= e) for e in edges]
    check("the fixture's chunk boundaries fall inside the run's messages, so the loop above crossed them", edges and all(0 < i < len(SENT) for i in first_of_chunk),
          first_of_chunk)
    code, b, h = stream(SENT[-1][1], after=True)
    check("after: past the last message there is none (204)", code == 204 and b == b"")
    code, b, h = stream(None, after_index=len(SENT) - 1)
    check("after_index: past the last message there is none (204); from 0 it is the second", code == 204
          and stream(None, after_index=0)[2]["X-Index"] == "1")
    code, b, h = stream(SENT[5][1], after_index=7)
    check("after_index decides: with t beside it the index is what counts, and without t it is enough", code == 200 and b == SENT[8][2] and h["X-Index"] == "8")
    code, b, h = stream(0, after=True)
    check("after: from before everything it is the first message", code == 200 and b == SENT[0][2] and h["X-Log-Time-Ns"] == str(SENT[0][1]))

    # ---- the cache: a request reads a chunk, not the file --------------------------------------------------------------------------------
    sk = httpd.RequestHandlerClass.seeker
    sk.clear()
    before = dict(sk.stats)
    stream(SENT[30][1] + 1)
    one = {k: sk.stats[k] - before[k] for k in before}
    check("a first request for a topic builds its index once and decompresses one chunk", one["index_builds"] == 1 and one["chunks_read"] == 1, one)
    stream(SENT[31][1] + 1)
    stream(SENT[30][1] + 1)
    two = {k: sk.stats[k] - before[k] for k in before}
    check("the next messages of the same chunk come from the cache: no new index, no new chunk", two["index_builds"] == 1 and two["chunks_read"] == 1
          and two["chunk_hits"] >= 2, two)
    sk.chunk_budget = 1
    sk.clear()
    n0 = sk.stats["chunks_read"]
    stream(SENT[30][1])
    stream(SENT[30][1])
    check("the chunk cache is bounded: with no room, a chunk is read again", sk.stats["chunks_read"] - n0 == 2, sk.stats["chunks_read"] - n0)
    sk.chunk_budget = seek.Seeker(cat.cache_bytes).chunk_budget

    # ---- ties: the reader writes several messages at one log time (an image stream's calibration, once per tick) ---------------------------------
    def cal(i):
        m = schemas.message_class("CameraCalibration")()
        m.frame_id, m.width, m.height = f"cam-{i}", 640, 400
        return m.SerializeToString()

    tied = [cal(i) for i in range(4)]
    make_run(data, "duck/empty-floor/tie", [(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]}),
                                            (1.0, "sensor", sensor("/cam/calibration", "foxglove.CameraCalibration", tied[0])),
                                            (1.0, "sensor", sensor("/cam/calibration", "foxglove.CameraCalibration", tied[1])),
                                            (1.0, "sensor", sensor("/cam/calibration", "foxglove.CameraCalibration", tied[2])),
                                            (2.0, "sensor", sensor("/cam/calibration", "foxglove.CameraCalibration", tied[3])),
                                            (3.0, "sensor", sensor("/cam/calibration", "foxglove.CameraCalibration", b"x" + tied[0])),
                                            (3.0, "sensor", sensor("/cam/calibration", "foxglove.CameraCalibration", b"y" + tied[0]))])
    cat.scan()
    CAL = "/cam/calibration"
    c1, b1, h1 = stream(at_ns(1.0), CAL, run="tie")
    c2, b2, h2 = stream(at_ns(1.0) + 5, CAL, run="tie")
    check("ties: at or before t is the FIRST message (lowest X-Index) of the latest log time at or before t, whether t is the time or after it",
          (b1, h1["X-Index"], b2, h2["X-Index"]) == (tied[0], "0", tied[0], "0"), (h1["X-Index"], h2["X-Index"]))
    got, i, c, h = [], None, 200, h1
    while True:
        c, b, h = stream(at_ns(1.0), CAL, run="tie", after_index=h["X-Index"]) if got else (c1, b1, h1)
        if c != 200 or h["X-Log-Time-Ns"] != str(at_ns(1.0)):
            break
        got.append((int(h["X-Index"]), b))
    check("ties: stepping after_index while X-Log-Time-Ns is unchanged reads every tied message, in file order, and stops on the next time",
          got == [(0, tied[0]), (1, tied[1]), (2, tied[2])] and c == 200 and h["X-Log-Time-Ns"] == str(at_ns(2.0)) and b == tied[3] and h["X-Index"] == "3", (got, c))
    c3, b3, h3 = stream(at_ns(1.0), CAL, run="tie", after=True)
    c4, b4, h4 = stream(at_ns(1.0) - 1, CAL, run="tie", after=True)
    check("ties: after=1 is the first message with a log time greater than t (past all the ties), and from before them it is the first of them",
          (b3, h3["X-Index"], b4, h4["X-Index"]) == (tied[3], "3", tied[0], "0"), (h3["X-Index"], h4["X-Index"]))
    c5, b5, h5 = stream(at_ns(3.0) + 1, CAL, run="tie")
    c6, b6, h6 = stream(None, CAL, run="tie", after_index=h5["X-Index"])
    c7, b7, _ = stream(None, CAL, run="tie", after_index=6)
    check("ties at the end: at or before is the first of the last pair, after_index reaches the second, and past it there is 204",
          (h5["X-Index"], b5, h6["X-Index"], b6, c7, b7) == ("4", b"x" + tied[0], "5", b"y" + tied[0], 204, b""), (h5["X-Index"], h6["X-Index"], c7))
    c8, b8, h8 = stream(at_ns(3.0), CAL, run="tie", after=True)
    check("ties at the end: after=1 from the last time is 204", c8 == 204)

    # ---- the run record's parts ----------------------------------------------------------------------------------------------------------------
    part = {"program": "outpost-sensor", "version": "0.1.0", "host": "test", "sensor": "cam", "device": {"maker": "Luxonis", "model": "OAK-D"}, "link": "USB 3.0", "recording": "cam.mcap", "rate_hz": 10.0}
    make_run(data, "duck/empty-floor/parted", [(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]}),
                                               (1.0, "sensor", sensor("/cam/color", "foxglove.CompressedImage", b"a"))], parts=[part])
    cat.scan()
    code, body, _ = get(base, RUN.format("parted") + "/streams")
    plain = get(base, RUN.format("plain") + "/streams")[1]
    check("streams: the run record's parts are carried as written, [] for a run with none", code == 200 and body["parts"] == [part] and plain["parts"] == [], (body.get("parts"), plain.get("parts")))

    # ---- 400 and 404 -------------------------------------------------------------------------------------------------------------------------
    S = RUN.format("sens")
    for what, path in (("a topic that is not a sensor channel (the belief's)", S + "/stream?topic=/belief/pose&t=1"),
                       ("the old duck depth channel (a table's, not a sensor channel)", S + "/stream?topic=/depth/raw&t=1"),
                       ("a sensor channel the run does not have", S + "/stream?topic=/cam/depth&t=1"),
                       ("no topic", S + "/stream?t=1"),
                       ("no t and no after_index", S + "/stream?topic=/cam/color"),
                       ("an after_index that is not a number", S + "/stream?topic=/cam/color&after_index=x"),
                       ("a negative after_index", S + "/stream?topic=/cam/color&after_index=-1"),
                       ("after and after_index together", S + "/stream?topic=/cam/color&t=1&after=1&after_index=1"),
                       ("a bad t beside an after_index", S + "/stream?topic=/cam/color&t=abc&after_index=1"),
                       ("a t that is not a number", S + "/stream?topic=/cam/color&t=abc"),
                       ("a t with a fraction", S + "/stream?topic=/cam/color&t=1.5"),
                       ("a negative t", S + "/stream?topic=/cam/color&t=-1"),
                       ("after that is not 0 or 1", S + "/stream?topic=/cam/color&t=1&after=maybe"),
                       ("a run without sensor channels", RUN.format("plain") + "/stream?topic=/cam/color&t=1"),
                       ("an uppercase robot", "/api/v1/runs/Duck/empty-floor/sens/streams"),
                       ("a dot in the scene", "/api/v1/runs/duck/empty.floor/sens/stream?topic=/cam/color&t=1"),
                       ("an encoded slash in the run", "/api/v1/runs/duck/empty-floor/se%2Fns/streams")):
        code, body, _ = get(base, path)
        check(f"400 for {what}", code == 400 and "error" in body, (code, body))
    for what, path in (("a run that does not exist (streams)", "/api/v1/runs/duck/empty-floor/nope/streams"),
                       ("a run that does not exist (stream)", "/api/v1/runs/duck/empty-floor/nope/stream?topic=/cam/color&t=1"),
                       ("an unknown sub-route", S + "/streamz")):
        code, body, _ = get(base, path)
        check(f"404 for {what}", code == 404 and "error" in body, (code, body))
    code, body, _ = get(base, S + "/streams?junk=1")
    check("an extra query parameter is ignored", code == 200)
    httpd.shutdown()

    # ---- a live file: what is on disk so far -----------------------------------------------------------------------------------------------
    live_key = "duck/empty-floor/livesens"
    rec = mcapio.Recorder(keys.run_dir(data, live_key), run_record(live_key))
    rec.add(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]})
    rng = random.Random(9)
    sent = []

    def put(t, topic="/cam/color", schema="foxglove.CompressedImage"):
        d = image(len(sent), rng, 2000)
        if topic == "/cam/color":
            sent.append((at_ns(t), d))
        rec.add(t, "sensor", sensor(topic, schema, d))

    for i in range(5):
        rec.add(1.0 + i * 0.1, "tick", tick(1.0 + i * 0.1, 0.0)[2])
        put(1.0 + i * 0.1 + 0.05)
    cat = catalog(data)
    httpd, base = serve(cat, follow=False)
    L = RUN.format("livesens")
    code, body, _ = get(base, L + "/streams")
    check("live: streams says live, lists what is on disk so far, end_ns the latest record", code == 200 and body["live"] is True
          and [s["topic"] for s in body["streams"]] == ["/cam/color"] and body["streams"][0]["count"] == 5 and body["end_ns"] == sent[-1][0], brief(body))
    check("live: the live file is what is read (no run.mcap yet)", not (keys.run_dir(data, live_key) / mcapio.FINAL).exists()
          and (keys.run_dir(data, live_key) / mcapio.LIVE).exists())
    code, b, h = raw(base, L + f"/stream?topic=/cam/color&t={sent[2][0] + 1}")
    check("live: a message at or before t, as recorded", code == 200 and b == sent[2][1] and h["X-Log-Time-Ns"] == str(sent[2][0]))
    rec.add(2.0, "tick", tick(2.0, 0.0)[2])
    put(2.05)
    put(2.06, "/cam/stats", "outpost.SensorStats")
    rec.flush()
    code, b, _ = raw(base, L + "/stream?topic=/cam/color&t=" + str(sent[-1][0]))
    code2, body, _ = get(base, L + "/streams")
    check("live: a record written after the first request is found by the next (the scan resumes where it stopped)", code == 200 and b == sent[-1][1]
          and body["end_ns"] == at_ns(2.06) and {s["topic"]: s["count"] for s in body["streams"]} == {"/cam/color": 6, "/cam/stats": 1}, brief(body))
    code, b, _ = raw(base, L + f"/stream?topic=/cam/color&t={sent[4][0]}&after=1")
    check("live: `after` finds the newest message", code == 200 and b == sent[5][1])
    live_file = keys.run_dir(data, live_key) / mcapio.LIVE
    with open(live_file, "ab") as fh:
        fh.write(b"\x05\xff\x00\x00\x00\x00\x00\x00\x00ab")                     # a record cut off in the middle, as a writer's flush may leave one
    code, body, _ = get(base, L + "/streams")
    code3, b, _ = raw(base, L + "/stream?topic=/cam/color&t=" + str(sent[-1][0]))
    check("live: a record that is not whole yet is not read, and does not fail the request", code == 200 and code3 == 200 and b == sent[-1][1]
          and body["end_ns"] == at_ns(2.06), (code, code3))
    with open(live_file, "r+b") as fh:
        fh.truncate(live_file.stat().st_size - 11)
    rec.close()
    cat.follow_once()
    cat.scan()
    code, body, _ = get(base, L + "/streams")
    check("closed: the compacted file answers the same (not live), with an index now", code == 200 and body["live"] is False
          and {s["topic"]: s["count"] for s in body["streams"]} == {"/cam/color": 6, "/cam/stats": 1}, brief(body))
    code, b, h = raw(base, L + f"/stream?topic=/cam/color&t={sent[1][0]}")
    check("closed: and the same message as recorded", code == 200 and b == sent[1][1] and h["X-Log-Time-Ns"] == str(sent[1][0]))
    httpd.shutdown()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

check.done()
