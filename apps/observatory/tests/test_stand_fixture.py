"""A Workshop recording, the shape no run had before (RFC-0042's amendment of 2026-12-22, A3 and A9 step 3): `stand/unmapped/<id>`, kind `bench`, a `session`, `parts`, sensor
records only, no ticks and no signals, written by make_stand_fixture.py through runfile's Recorder as finished (run.mcap) and live (run.live.mcap, a held writer.lock).
Records what the Observatory answers for it today; the server is not changed by this test. Run: cd apps/observatory && uv run python tests/test_stand_fixture.py"""

import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from helpers import T0_NS, Checks, catalog, get, serve
from make_stand_fixture import FINISHED, LIVE, PART, SENSOR, SESSION, make_stand_fixture, records
from runfile import keys, mcapio, schemas, sensors

check = Checks("STAND_FIXTURE")
TOPICS = sorted([f"/{SENSOR}/{s}" for s in ("calibration", "color", "depth", "stats")] + [f"/iphone/{s}" for s in ("imu", "pose", "depth_confidence", "phone_status")])
RUN = "/api/v1/runs/"



def jpeg_size(data: bytes):
    """(width, height) from a baseline JPEG's SOF0 marker, or None when the bytes are not a JPEG that has one: no image library in this environment."""
    if data[:2] != b"\xff\xd8" or data[-2:] != b"\xff\xd9":
        return None
    i = 2
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            return None
        marker, n = data[i + 1], int.from_bytes(data[i + 2:i + 4], "big")
        if marker == 0xC0:
            return int.from_bytes(data[i + 7:i + 9], "big"), int.from_bytes(data[i + 5:i + 7], "big")
        i += 2 + n
    return None


colour = [schemas.message_class("CompressedImage").FromString(r["data"]) for _, _, r in records(phone=False) if r["topic"] == f"/{SENSOR}/color"]
check("the colour frames are a real JPEG (a baseline file with a frame header, 8 x 6), so the viewer's decoder takes them and counts a colour upload",
      len(colour) == 3 and all(m.format == "jpeg" and jpeg_size(m.data) == (8, 6) for m in colour), [(m.format, jpeg_size(m.data)) for m in colour])

with tempfile.TemporaryDirectory(prefix="stand-fixture-") as tmp:
    data = Path(tmp) / "data"
    got = make_stand_fixture(data)
    rec = got["recorder"]
    try:
        check("the finished run is run.mcap with no lock; the live one is run.live.mcap with a lock held by this process",
              (keys.run_dir(data, FINISHED) / mcapio.FINAL).exists() and not (keys.run_dir(data, FINISHED) / mcapio.LIVE).exists()
              and (keys.run_dir(data, LIVE) / mcapio.LIVE).exists() and not (keys.run_dir(data, LIVE) / mcapio.FINAL).exists()
              and mcapio.writer_alive(keys.run_dir(data, LIVE)))
        check("the fixture's runs carry no tick and no signals record", all(k not in ("tick", "signals") for key in (FINISHED, LIVE)
              for _, k, _ in mcapio.read(keys.run_dir(data, key))))
        cat = catalog(data)
        httpd, base = serve(cat, follow=False)

        code, body, _ = get(base, "/api/v1/runs")
        by = {r["key"]: r for r in body} if code == 200 else {}
        check("the catalog lists both runs, and GET /api/v1/runs shows them: robot stand, scene unmapped, kind bench, ended and live",
              code == 200 and set(by) >= {FINISHED, LIVE} and by[FINISHED]["status"] == "ended" and by[LIVE]["status"] == "live"
              and all(by[k]["robot"] == sensors.STAND and by[k]["scene"] == "unmapped" and by[k]["kind"] == "bench" for k in (FINISHED, LIVE)), sorted(by))
        check("a bench run's title is the same for every bench (the list's unit column is step 4's)", by[FINISHED]["title"] == by[LIVE]["title"] == "Bench, no scene", by[FINISHED]["title"])

        for key, status in ((FINISHED, "ended"), (LIVE, "live")):
            code, info, _ = get(base, RUN + key)
            check(f"{status}: the run's info answers 200 with its session and parts, 0 ticks, no verdict from a goal", code == 200 and info.get("session") == SESSION
                  and info.get("parts") == [PART] and info.get("ticks") == 0 and info.get("status") == status and info["robot"] == {"name": "stand"}, str(info)[:300])
            code, body, _ = get(base, RUN + key + "/state?t=0.3")
            check(f"{status}: a bench run's span is its sensor records' (the first at 0.2 s, the last at 0.64 s): a run with no ticks is not 0 s long",
                  abs(info.get("t0", -1) - 0.2) < 1e-6 and abs(info.get("t1", -1) - 0.64) < 1e-6, (info.get("t0"), info.get("t1")))
            check(f"{status}: /state is 409 'the run has no ticks yet' (the server's answer for a run without ticks)", code == 409 and body == {"error": "the run has no ticks yet"}, (code, body))
            code, body, _ = get(base, RUN + key + "/presence")
            check(f"{status}: /presence answers 200 with the run's span and no data spans (a run with no ticks has nothing to show in the data rows, not an error)",
                  code == 200 and not any(v.get("spans") or v.get("times") for v in body["streams"].values()) and abs(body["t1"] - 0.64) < 1e-6, (code, str(body)[:200]))
            for suffix in ("/events", "/frames", "/signals"):
                check(f"{status}: {suffix} answers 200 and empty", get(base, RUN + key + suffix)[0] == 200)
            code, body, _ = get(base, RUN + key + "/streams")
            topics = sorted(s["topic"] for s in body["streams"]) if code == 200 else []
            check(f"{status}: /streams lists the sensor channels, not the ticks'", code == 200 and topics == TOPICS and body["live"] is (status == "live"), topics)

        code, body, _ = get(base, RUN + FINISHED + "/streams")
        by_topic = {s["topic"]: s for s in body["streams"]}
        check("the finished run's channels carry their schemas and counts", by_topic[f"/{SENSOR}/depth"]["schema_name"] == "foxglove.RawImage"
              and by_topic["/iphone/imu"]["schema_name"] == "outpost.Imu" and by_topic["/iphone/phone_status"]["schema_name"] == "outpost.PhoneStatus"
              and all(s["count"] == 3 for s in body["streams"]), {t: (s["schema_name"], s["count"]) for t, s in by_topic.items()})
        for topic in TOPICS:
            try:
                with urllib.request.urlopen(f"{base}{RUN}{FINISHED}/stream?topic={topic}&t={T0_NS + 10 * 10**9}", timeout=10) as r:
                    ok = r.status == 200 and len(r.read()) > 0
            except urllib.error.HTTPError:
                ok = False
            check(f"/stream serves the last message of {topic}", ok)
        code, body, _ = get(base, RUN + LIVE + "/streams")
        check("the live run's channels are listed from the file as written so far", code == 200 and sorted(s["topic"] for s in body["streams"]) == TOPICS and body["live"] is True)
        httpd.shutdown()
    finally:
        rec.close()

check.done()
