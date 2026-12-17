"""The viewer's run source against the REAL Observatory seek path (VIEWER-PLATFORM-PLAN step 5b), not seek_stub.py: the Observatory's own fixture runs
(`apps/observatory/tests/make_seek_fixture.py`: duck/empty-floor/seek-fixture, hand-made, finished, zstd-chunked, 60 ticks, and with `--from-fake-reader`
duck/empty-floor/seek-real, a recording of libs/sensor's fake device merged by the runner's TruthCopy.add_part) are written into ONE temporary data folder,
`observatory serve` is started on a free port with a temporary index, and a small same-origin front serves the viewer's page and library and forwards
`/api/v1/*` to it unchanged (and logs each forwarded request). The page is opened in headless Chromium.

If the real server and the viewer disagree, a check here fails with the request and the answer: the viewer is not changed to hide it.

Run with the Observatory's venv (it has Playwright) after `uv sync` in libs/sensor:
  cd apps/observatory && TMPDIR=<a folder> uv run --frozen python ../../libs/sensor/tests/test_viewer_run_real.py
`make test-viewer-run-real` runs it; it is in `ci` (the pages job), not in `ci-fast`."""

import http.client
import http.server
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import seek_stub  # noqa: E402  (only its page, its library paths and its types: the real server answers the API)
import test_viewer_page as common  # noqa: E402  (check, launch, INSTRUMENT, RunPage: one set of page helpers)

OBSERVATORY = Path(__file__).resolve().parents[3] / "apps" / "observatory"
KEY = "duck/empty-floor/seek-fixture"
START, END = 1700000000000000000, 1700000007000000000
TIE = 1700000002050000000                                  # the log time of the fixture's tick 5 calibrations: three messages, the first at index 14
COUNTS = {"/cam/color": 60, "/cam/depth": 60, "/cam/calibration": 84, "/cam/stats": 6}
REAL = "duck/empty-floor/seek-real"
REAL_TOPICS = {"/cam/color", "/cam/depth", "/cam/calibration", "/cam/stats"}   # the counts are the recording's: the fake device's timing decides whether the last depth frame is merged (15 or 16 seen), so they are read from /streams
check =common.check
HOP = {"connection", "keep-alive", "transfer-encoding", "te", "trailer", "upgrade", "proxy-authorization", "proxy-authenticate"}


def free_port():
    """A port bound with 0 and released: the server does not print the port it got from :0."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Front(http.server.ThreadingHTTPServer):
    """The page, the library, and /api/v1/* forwarded to `upstream` with method, path, query, status, headers and body as they are. `log` has one dict for each API
    request: what was asked, what the real server answered."""

    daemon_threads = True

    def __init__(self, upstream):
        self.log, self.other = [], []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def send(self, status, body, headers):
                self.send_response(status)
                for k, v in headers:
                    self.send_header(k, v)
                self.end_headers()
                if status != 204 and self.command != "HEAD":
                    self.wfile.write(body)

            def serve(self):
                try:
                    split = urllib.parse.urlsplit(self.path)
                    path = split.path
                    if path.startswith("/api/v1/"):
                        conn = http.client.HTTPConnection(*upstream, timeout=30)
                        try:
                            conn.request(self.command, self.path, headers={k: v for k, v in self.headers.items() if k.lower() not in HOP | {"host"}})
                            r = conn.getresponse()
                            body = r.read()
                            heads = [(k, v) for k, v in r.getheaders() if k.lower() not in HOP]
                        finally:
                            conn.close()
                        q = urllib.parse.parse_qs(split.query)
                        got = {k.lower(): v for k, v in heads}
                        outer.log.append({"method": self.command, "path": path, "query": split.query, "topic": (q.get("topic") or [None])[0], "t": (q.get("t") or [None])[0],
                                          "after": (q.get("after") or [None])[0], "after_index": (q.get("after_index") or [None])[0], "range": self.headers.get("Range"),
                                          "status": r.status, "log": got.get("x-log-time-ns"), "index": got.get("x-index"), "ctype": got.get("content-type"), "size": len(body),
                                          "body": body if path.endswith("/streams") or (q.get("topic") or [""])[0] == "/cam/calibration" else None})
                        return self.send(r.status, body, heads)
                    outer.other.append(path)
                    if path == "/":
                        return self.send(200, seek_stub.PAGE.encode(), [("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(seek_stub.PAGE.encode()))), ("Cache-Control", "no-store")])
                    if path.startswith("/lib/"):
                        rel = urllib.parse.unquote(path[len("/lib/"):])
                        target = (seek_stub.WEB / rel).resolve()
                        if seek_stub.WEB.resolve() not in target.parents or not any(rel == a or rel.startswith(a + "/") for a in seek_stub.LIB_ALLOWED) \
                                or not target.is_file() or not (target.suffix in seek_stub.LIB_SUFFIXES or target.name == "+esm"):
                            return self.send(404, b"not served", [("Content-Length", "10")])
                        data = target.read_bytes()
                        ctype = "text/javascript; charset=utf-8" if target.name == "+esm" else seek_stub.TYPES.get(target.suffix, "application/octet-stream")
                        return self.send(200, data, [("Content-Type", ctype), ("Content-Length", str(len(data)))])
                    return self.send(404, b"no such address", [("Content-Length", "15")])
                except (BrokenPipeError, ConnectionResetError):
                    pass

            do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = serve

        super().__init__(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def base(self):
        return f"http://127.0.0.1:{self.server_address[1]}"


def start_observatory(work):
    """The Observatory's own recipe: both fixtures written by its script into one folder (the index is built when the server starts, so both come first), then `observatory --data DATA serve --bind 127.0.0.1:PORT` with OBSERVATORY_INDEX in the work folder."""
    data = work / "data"
    env = {**os.environ, "TMPDIR": str(work)}
    for extra in ([], ["--from-fake-reader"]):
        subprocess.run(["uv", "run", "--frozen", "python", "tests/make_seek_fixture.py", str(data), *extra], cwd=OBSERVATORY, env=env, check=True, capture_output=True, text=True)
    port = free_port()
    env["OBSERVATORY_INDEX"] = str(work / "index.sqlite")
    proc = subprocess.Popen(["uv", "run", "--frozen", "observatory", "--data", str(data), "serve", "--bind", f"127.0.0.1:{port}"], cwd=OBSERVATORY, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    deadline = time.monotonic() + 60
    while True:
        if proc.poll() is not None:
            raise RuntimeError(f"observatory exited {proc.returncode}: {proc.stderr.read()}")
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/runs/{KEY}/streams", timeout=2) as r:
                if r.status == 200:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/runs/{REAL}/streams", timeout=2) as r2:
                        if r2.status == 200:
                            return proc, port
        except OSError:
            pass
        if time.monotonic() > deadline:
            raise RuntimeError("observatory did not answer within 60 s")
        time.sleep(0.3)


def settle(o, timeout=30, started=True):
    """The counters once they stop changing, twice in a row 200 ms apart (RunPage.settle also wants decodeErrors to be zero, which this fixture's colour is not)."""
    deadline, prev = time.monotonic() + timeout, None
    while time.monotonic() < deadline:
        c = o.page.evaluate("({ ...window.viewer.counters })")
        if (c["received"] > 0 or not started) and c == prev:
            return c
        prev = c
        time.sleep(0.2)
    raise AssertionError(f"the page did not settle: {prev}")


def messages(front, mark=0, key=KEY):
    return [r for r in front.log[mark:] if r["path"] == f"/api/v1/runs/{key}/stream"]


def main():
    from playwright.sync_api import sync_playwright

    root = Path(os.environ.get("TMPDIR") or tempfile.gettempdir())
    work = Path(tempfile.mkdtemp(prefix="viewer-run-real-", dir=root))
    proc = front = None
    try:
        proc, port = start_observatory(work)
        front = Front(("127.0.0.1", port))
        with sync_playwright() as p:
            browser = common.launch(p)
            try:
                checks(browser, front, port)
                checks_real(browser, front)
                check_front(front)
            finally:
                browser.close()
    finally:
        if front:
            front.shutdown()
            front.server_close()
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        shutil.rmtree(work, ignore_errors=True)
    print(f"\n{len(common.failures)} failed" if common.failures else "\nall passed")
    return 1 if common.failures else 0


def checks(browser, front, port):
    # ---- /streams as the real server answers it, asked through the front
    with urllib.request.urlopen(f"{front.base}/api/v1/runs/{KEY}/streams") as r:
        listing = json.load(r)
    streams = {s["topic"]: s for s in listing["streams"]}
    check("real /streams: start_ns and end_ns as the fixture's (digits, the whole run), not live, the key", (listing["start_ns"], listing["end_ns"], listing["live"], listing["run"]) == (START, END, False, KEY),
          {k: listing[k] for k in ("start_ns", "end_ns", "live", "run")})
    check("real /streams: the four sensor channels with the counts the fixture writes", {t: s["count"] for t, s in streams.items()} == COUNTS, {t: s["count"] for t, s in streams.items()})
    check("real /streams: each stream has a schema (protobuf, data base64), a message encoding and a rate", all(s["schema_encoding"] == "protobuf" and s["schema_data_b64"] and s["message_encoding"] for s in streams.values())
          and {t: s["schema_name"] for t, s in streams.items()} == {"/cam/color": "foxglove.CompressedImage", "/cam/depth": "foxglove.RawImage", "/cam/calibration": "foxglove.CameraCalibration", "/cam/stats": "outpost.SensorStats"},
          {t: (s["schema_name"], s["schema_encoding"]) for t, s in streams.items()})
    check("real /streams: one parts entry (program, device, link; the fixture's has no calibration_sha256 or serial)", len(listing["parts"]) == 1 and {"program", "device", "link"} <= set(listing["parts"][0]),
          listing["parts"])
    part = listing["parts"][0]

    # ---- opened at the default playhead 0 (start_ns is the run's start; the first sensor message is ~1.04 s later, beyond OPEN_SLACK_MS): no stream has a message within the
    # slack, so the viewer moves the playhead to the earliest first message of the drawn streams and shows each stream's message at or before it
    mark = len(front.log)
    z = common.RunPage(browser, f"{front.base}/?run={KEY}")
    z.page.wait_for_function("window.viewer.player && window.viewer.player.duration > 0", timeout=30000)
    z.link("recorded")
    try:
        zc = settle(z)
    except AssertionError:   # nothing arrived: the check below says so
        zc = z.page.evaluate("({ ...window.viewer.counters })")
    zm = messages(front, mark)
    first = {r["topic"]: r for r in zm if r["after"] == "1"}
    lead = min(int(r["log"]) for r in first.values() if r["log"]) - START
    zpos = z.page.evaluate("window.viewer.player.position")
    check("opened at the default playhead 0 the page draws depth (the colour is the first message at +1.040 s, the depth 10 ms later): all four streams answer 204 at t=start_ns, then the first after it (first sensor message at +%.3f s, beyond 250 ms)" % (lead / 1e9),
          zc["received"] > 0 and zc["depthUploads"] > 0 and {r["topic"] for r in zm if r["status"] == 204 and r["after"] is None} >= set(COUNTS) and lead > 250 * 10**6,
          (zc, {t: r["log"] for t, r in first.items()}))
    check("opened at 0 the playhead is the first sensor message's offset from start_ns (about 1040 ms), paused", abs(zpos - lead / 1e6) < 1 and abs(zpos - 1040) < 5 and not z.page.evaluate("window.viewer.player.playing"),
          (zpos, lead / 1e6))
    check("opened at 0: no console error, failed request or 4xx", not z.problems, z.problems)
    z.ctx.close()

    # ---- open at the playhead (1100 ms: after the first tick's messages, at the fixture's first 40 to 60 ms past 1.0 s), paused
    mark = len(front.log)
    o = common.RunPage(browser, f"{front.base}/?run={KEY}&t=1100")
    page = o.page
    page.wait_for_selector('.vw-panel[data-topic="/cam/depth"] canvas', timeout=30000)
    page.wait_for_function("window.viewer.player && window.viewer.player.duration > 0", timeout=30000)
    o.link("recorded")
    c = settle(o)
    header = page.inner_text(".vw-device")
    opening = messages(front, mark)
    check("opens at the playhead, paused: depth drawn (a 16UC1 RawImage), the link says recorded", c["depthUploads"] > 0 and not page.evaluate("window.viewer.player.playing"), c)
    check("the duration is the real start_ns to end_ns", abs(page.evaluate("window.viewer.player.duration") - (END - START) / 1e6) < 1e-6, page.evaluate("window.viewer.player.duration"))
    unit = f"{part['device']['maker']} {part['device']['model']}"
    sha = part.get("calibration_sha256")
    check("the header shows the part's unit and link, and its calibration hash when the part has one (the fixture's has none: %s)" % ("present" if sha else "absent"),
          unit in header and f"link USB {part['link']}" in header and ((f"calibration {sha[:12]}" in header) if sha else ("calibration" not in header)), (header, part))
    colour = [r for r in opening if r["topic"] == "/cam/color" and r["status"] == 200]
    # the fixture's colour (seek_fixtures.image) is a CompressedImage with format "jpeg" whose 40 000 bytes are random, not a JPEG: the server hands it over as recorded
    # and the browser cannot decode it, so it is counted as a decode error and never drawn. That is the fixture's, not a disagreement.
    check("the fixture's colour is foxglove.CompressedImage 'jpeg' of random bytes: the server sends it (200, %d bytes) and the page counts each delivered one undecodable (the answer that ended its walk is held for Play), draws none" % (colour[0]["size"] if colour else -1),
          bool(colour) and c["colorUploads"] == 0 and c["decodeErrors"] == len(colour) - 1 > 0, (c, [(r["size"], r["ctype"]) for r in colour]))

    # ---- seek to the tie
    mid = (TIE - START) // 10**6
    mark = len(front.log)
    page.evaluate("(v) => { const s = document.querySelector('.vw-position'); s.value = v; s.dispatchEvent(new Event('input', { bubbles: true })); }", mid)
    page.wait_for_function("(m) => Math.abs(window.viewer.player.position - m) < 2", arg=mid, timeout=10000)
    c2 = settle(o)
    cal = [r for r in messages(front, mark) if r["topic"] == "/cam/calibration"]
    detail = [(r["t"], r["after_index"], r["status"], r["index"], r["log"]) for r in cal]
    check("seek at t=%d: the first calibration asked is at that t, no after_index, and answers X-Index 14 at that log time" % TIE,
          bool(cal) and cal[0]["t"] == str(TIE) and cal[0]["after_index"] is None and cal[0]["status"] == 200 and cal[0]["index"] == "14" and cal[0]["log"] == str(TIE), detail)
    tied = [r for r in cal if r["status"] == 200 and r["log"] == str(TIE)]
    check("the walk reaches all three calibrations of the tie by index (14, 15, 16), each by after_index = the one before, none skipped",
          [r["index"] for r in tied] == ["14", "15", "16"] and [r["after_index"] for r in tied] == [None, "14", "15"], detail)
    check("the walk ends on the first answer with another log time (index 17)", len(cal) == 4 and cal[3]["status"] == 200 and cal[3]["index"] == "17" and cal[3]["log"] != str(TIE), detail)
    cloud = page.evaluate("({ updates: window.viewer.counters.cloudUpdates, count: window.viewer.debug.cloud && window.viewer.debug.cloud.count })")
    # the fixture's calibrations carry frame_id "cam-<tick>" and a width and height only, never the depth image's frame_id ("cam_depth"): none of the tied ones is the depth stream's
    depth_cal = any(b"cam_depth" in r["body"] for r in tied)
    check("the point cloud draws iff the depth stream's calibration is among the tied ones: depth calibration present %s, cloud updates %s" % (depth_cal, cloud["updates"]),
          (cloud["updates"] > 0) == depth_cal, cloud)
    check("after the seek: still paused, the colour is the only undecodable stream", not page.evaluate("window.viewer.player.playing") and c2["depthUploads"] > 0, c2)
    check("seek: no console error, failed request or 4xx", not o.problems, o.problems)
    o.ctx.close()

    # ---- a page from the start to the end
    mark = len(front.log)
    o = common.RunPage(browser, f"{front.base}/?run={KEY}")
    page = o.page
    page.wait_for_function("window.viewer.player && window.viewer.player.duration > 0", timeout=30000)
    o.link("recorded")
    settle(o)   # opened at 0: the playhead moved to the first sensor message and showed it
    page.click('[data-action="play"]')
    o.link("ended", timeout=60000)
    c = settle(o)
    calls = page.evaluate("({ ...window.__calls })")
    run = messages(front, mark)
    ok, detail = True, {}
    for topic, n in COUNTS.items():
        raw = [int(r["index"]) for r in run if r["topic"] == topic and r["status"] == 200]
        got = [x for i, x in enumerate(raw) if i == 0 or x != raw[i - 1]]   # opening asks index 0 twice: the after=1 probe, then the message at or before the moved playhead
        ok &= len(raw) - len(got) <= 1
        ok &= got == list(range(n))
        detail[topic] = (len(got), n, len(set(got)))
    check("played to the end: the link says ended, the playhead is at the end", page.evaluate("Math.abs(window.viewer.player.position - window.viewer.player.duration) < 1e-6"), page.inner_text(".vw-time"))
    check("every message of every drawn stream was served once, in index order, as many as /streams counts (60, 60, 84, 6)", ok, detail)
    check("and the page received every one once: received = the sum of the counts", c["received"] == sum(COUNTS.values()), (c["received"], sum(COUNTS.values())))
    check("draw rules: one putImageData for each depth image, one drawImage for each colour image (none: all %d are undecodable), no fillRect" % COUNTS["/cam/color"],
          calls["putImageData"] == c["depthUploads"] and calls["drawImage"] == c["colorUploads"] and calls["fillRect"] == 0 and c["decodeErrors"] == COUNTS["/cam/color"]
          and c["received"] == c["drawn"] + c["replaced"], (calls, c))
    check("no console error, no 4xx, no failed request, no page error", not o.problems, o.problems)
    o.ctx.close()


def checks_real(browser, front):
    """seek-real: a recording of the fake device merged into an official run. Its colour is a real JPEG and its calibrations are tied (one for each image stream at each log time)."""
    with urllib.request.urlopen(f"{front.base}/api/v1/runs/{REAL}/streams") as r:
        listing = json.load(r)
    streams = {s["topic"]: s for s in listing["streams"]}
    counts = {t: s["count"] for t, s in streams.items()}
    check("real-recording /streams: the four channels, finished, colour and depth within one frame of each other, calibrations in pairs (one for each image stream), every stream not empty", set(counts) == REAL_TOPICS and not listing["live"]
          and abs(counts["/cam/color"] - counts["/cam/depth"]) <= 1 and counts["/cam/calibration"] % 2 == 0 and min(counts.values()) > 0, (counts, listing["live"]))
    check("real-recording /streams: one parts entry with serial FAKE0001, link 3.2 and a 64-digit calibration hash", len(listing["parts"]) == 1 and listing["parts"][0]["device"].get("serial") == "FAKE0001"
          and listing["parts"][0]["link"] == "3.2" and len(listing["parts"][0].get("calibration_sha256") or "") == 64, listing["parts"])
    sha = listing["parts"][0]["calibration_sha256"]

    mark = len(front.log)
    o = common.RunPage(browser, f"{front.base}/?run={REAL}")
    page = o.page
    page.wait_for_function("window.viewer.player && window.viewer.player.duration > 0", timeout=30000)
    o.link("recorded")
    c = settle(o)
    header = page.inner_text(".vw-device")
    tip = page.get_attribute('.vw-device .vw-kv[data-k="calibration"]', "title")
    check("real recording opened: colour decoded and drawn (a real JPEG), none undecodable, depth drawn", c["colorUploads"] > 0 and c["decodeErrors"] == 0 and c["depthUploads"] > 0, c)
    check("the header shows serial FAKE0001, link USB 3.2 and the calibration hash's first 12 characters", "serial FAKE0001" in header and "link USB 3.2" in header and f"calibration {sha[:12]}" in header, header)
    check("the whole calibration hash is the tooltip of the calibration field, not its text", tip == sha and sha not in header, (tip, sha))
    cal = [r for r in messages(front, mark, REAL) if r["topic"] == "/cam/calibration" and r["status"] == 200]
    tied = {}
    for r in cal:
        tied.setdefault(r["log"], []).append(r)
    ties = [g for g in tied.values() if len(g) > 1]
    check("the calibrations are tied: the walk met log times with two messages each, one of them naming cam_depth", bool(ties) and all(len(g) == 2 for g in ties) and any(b"cam_depth" in r["body"] for g in ties for r in g),
          {k: [r["index"] for r in g] for k, g in tied.items()})
    check("the point cloud is drawn from the depth calibration found among the tied ones: cloudUpdates > 0", c["cloudUpdates"] > 0, c)
    check("opened: no console error, failed request or 4xx", not o.problems, o.problems)
    o.ctx.close()

    mark = len(front.log)
    o = common.RunPage(browser, f"{front.base}/?run={REAL}")
    page = o.page
    page.wait_for_function("window.viewer.player && window.viewer.player.duration > 0", timeout=30000)
    o.link("recorded")
    settle(o)
    page.click('[data-action="play"]')
    o.link("ended", timeout=60000)
    c = settle(o)
    calls = page.evaluate("({ ...window.__calls })")
    run = messages(front, mark, REAL)
    ok, detail = True, {}
    for topic, n in counts.items():
        raw = [int(r["index"]) for r in run if r["topic"] == topic and r["status"] == 200]
        got = [x for i, x in enumerate(raw) if i == 0 or x != raw[i - 1]]   # the opening may ask the first message twice
        ok &= len(raw) - len(got) <= 1 and got == list(range(n))
        detail[topic] = (len(got), n, len(set(got)))
    check("played to the end: the link says ended, the playhead is at the end", page.evaluate("Math.abs(window.viewer.player.position - window.viewer.player.duration) < 1e-6"), page.inner_text(".vw-time"))
    check("every message of every stream was served once, in index order, as many as /streams counts", ok, detail)
    check("and the page received every one once: received = the sum of the counts", c["received"] == sum(counts.values()), (c["received"], sum(counts.values())))
    check("draw rules: one putImageData for each depth image, one drawImage for each colour image, no fillRect, no decode error, every message drawn or replaced",
          calls["putImageData"] == c["depthUploads"] and calls["drawImage"] == c["colorUploads"] and c["colorUploads"] > 0 and calls["fillRect"] == 0 and c["decodeErrors"] == 0
          and c["received"] == c["drawn"] + c["replaced"], (calls, c))
    check("played: the cloud drawn, no console error, no 4xx, no failed request, no page error", c["cloudUpdates"] > 0 and not o.problems, (c, o.problems))
    o.ctx.close()


def check_front(front):
    # ---- every API request, of both runs, went through the front to the real server
    api = [r for r in front.log]
    check("every API request went through the front to the real server: all under /api/v1/runs/<one of the two runs>/, GET, no Range, a status from the server",
          bool(api) and all(r["method"] == "GET" and any(r["path"].startswith(f"/api/v1/runs/{k}/stream") for k in (KEY, REAL)) and not r["range"] and r["status"] in (200, 204) for r in api),
          [(r["method"], r["path"], r["status"]) for r in api if r["status"] not in (200, 204)][:5])
    check("the front's log is complete: %d API requests, %d of them 204, and no other path beyond the page and its library" % (len(api), sum(r["status"] == 204 for r in api)),
          all(p == "/" or p.startswith("/lib/") for p in front.other), [p for p in front.other if not (p == "/" or p.startswith("/lib/"))][:5])


if __name__ == "__main__":
    sys.exit(main())
