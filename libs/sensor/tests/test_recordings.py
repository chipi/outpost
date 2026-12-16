"""The reader's recordings server (ADR-0042 decision 5): GET only, byte-ranged, a finished regular file of the recordings folder and nothing else, on a
loopback port of its own; the Host and the name checked; CORS for a page on another loopback origin and for no one else."""

import http.client
import os
import tempfile
import time
import unittest
from pathlib import Path

from outpost_sensor import net
from outpost_sensor.recordings import RecordingsServer, loopback_origin

from helpers import Rpc, free_reader

ORIGIN = "http://127.0.0.1:5173"


class TestRecordingsServer(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="recordings-", dir=os.environ.get("TMPDIR")))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        self.folder = self.tmp / "rec"
        self.folder.mkdir()
        self.reader, self.control = free_reader({"recordings": self.folder})
        self.served = RecordingsServer(self.reader.recorder, 0)
        self.addCleanup(lambda: (self.served.close(), self.control.close(), self.reader.close()))
        c = Rpc(self.control.port)
        c.call("controller.acquire")
        c.call("streams.start", names=["depth"])
        self.recording = c.call("record.start", streams=["depth"])["result"]["name"]
        time.sleep(0.4)
        c.call("record.stop")
        c.close()
        self.name = self.recording
        self.data = (self.folder / self.name).read_bytes()

    def get(self, path, method="GET", headers=None, host=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.served.port, timeout=5)
        conn.putrequest(method, path, skip_host=True)
        conn.putheader("Host", host or f"127.0.0.1:{self.served.port}")
        for k, v in (headers or {}).items():
            conn.putheader(k, v)
        conn.endheaders()
        r = conn.getresponse()
        body = r.read()
        out = (r.status, dict((k.lower(), v) for k, v in r.getheaders()), body)
        conn.close()
        return out

    def test_the_whole_file_and_byte_ranges(self):
        status, h, body = self.get(f"/{self.name}")
        self.assertEqual((status, h["content-type"], h["accept-ranges"], int(h["content-length"])), (200, "application/octet-stream", "bytes", len(self.data)))
        self.assertEqual(body, self.data)
        status, h, body = self.get(f"/{self.name}", headers={"Range": "bytes=10-109"})
        self.assertEqual((status, h["content-range"], body), (206, f"bytes 10-109/{len(self.data)}", self.data[10:110]))
        status, h, body = self.get(f"/{self.name}", headers={"Range": "bytes=-37"})
        self.assertEqual((status, h["content-range"], body), (206, f"bytes {len(self.data) - 37}-{len(self.data) - 1}/{len(self.data)}", self.data[-37:]))
        status, h, body = self.get(f"/{self.name}", headers={"Range": f"bytes={len(self.data) - 5}-{len(self.data) + 500}"})
        self.assertEqual((status, body), (206, self.data[-5:]))

    def test_a_range_past_the_end_is_416_with_the_size(self):
        status, h, body = self.get(f"/{self.name}", headers={"Range": f"bytes={len(self.data)}-"})
        self.assertEqual((status, h["content-range"], body), (416, f"bytes */{len(self.data)}", b""))

    def test_only_a_recording_by_name_is_served_and_nothing_is_listed(self):
        (self.folder / "notes.txt").write_text("not a recording")
        for path in ("/", "", "/..%2Fx.mcap", "/../x.mcap", "/notes.txt", "/absent.mcap", "/a/b.mcap", "/.hidden.mcap", f"/{self.name}/", "/api/v1/readers"):
            self.assertEqual(self.get(path)[0], 404, path)
        self.assertEqual(self.get("/")[2], b"not found")  # no directory listing: nothing about the folder's contents

    def test_a_symlink_in_the_folder_is_not_served_whether_it_points_outside_or_inside(self):
        outside = self.tmp / "elsewhere.mcap"
        outside.write_bytes(self.data)
        (self.folder / "out.mcap").symlink_to(outside)
        (self.folder / "in.mcap").symlink_to(self.folder / self.name)
        for name in ("out.mcap", "in.mcap"):
            self.assertEqual(self.get(f"/{name}")[0], 404, name)
        self.assertEqual(self.get(f"/{self.name}")[0], 200)

    def test_a_recording_being_written_is_409(self):
        c = Rpc(self.control.port)
        c.call("controller.acquire")
        c.call("streams.start", names=["depth"])
        name = c.call("record.start", streams=["depth"])["result"]["name"]
        self.assertEqual(self.get(f"/{name}")[0], 409)
        c.call("record.stop")
        c.close()
        self.assertEqual(self.get(f"/{name}")[0], 200)

    def test_a_host_that_is_not_ours_is_refused(self):
        for host in ("evil.example:80", "evil.example", f"192.168.1.5:{self.served.port}", "127.0.0.1:1"):
            self.assertEqual(self.get(f"/{self.name}", host=host)[0], 403, host)
        self.assertEqual(self.get(f"/{self.name}", host=f"localhost:{self.served.port}")[0], 200)

    def test_get_only(self):
        for method in ("POST", "PUT", "DELETE", "PATCH", "HEAD"):
            status, h, _ = self.get(f"/{self.name}", method=method)
            self.assertEqual((status, h["allow"]), (405, "GET, OPTIONS"), method)
        self.assertEqual([p.name for p in self.folder.glob("*")], [self.name])  # nothing was written

    def test_cors_is_for_a_loopback_origin_only_and_never_a_star(self):
        status, h, _ = self.get(f"/{self.name}", headers={"Origin": ORIGIN, "Range": "bytes=0-9"})
        self.assertEqual((status, h["access-control-allow-origin"], h["vary"]), (206, ORIGIN, "Origin"))
        self.assertIn("Content-Range", h["access-control-expose-headers"])
        self.assertIn("Accept-Ranges", h["access-control-expose-headers"])
        status, h, _ = self.get(f"/{self.name}", headers={"Origin": "http://localhost:8080"})
        self.assertEqual(h["access-control-allow-origin"], "http://localhost:8080")
        for origin in ("https://evil.example", "http://127.0.0.1.evil.example", "http://evil.example:5173", "null", "http://192.168.1.5:80"):
            status, h, _ = self.get(f"/{self.name}", headers={"Origin": origin})
            self.assertNotIn("access-control-allow-origin", h, origin)
        status, h, _ = self.get(f"/{self.name}")
        self.assertNotIn("access-control-allow-origin", h)  # no Origin: not a cross-origin request
        status, h, _ = self.get("/absent.mcap", headers={"Origin": ORIGIN})
        self.assertEqual((status, h["access-control-allow-origin"]), (404, ORIGIN))  # a refusal is readable by the page that asked

    def test_the_preflight_allows_get_and_the_range_header_for_a_loopback_origin(self):
        status, h, _ = self.get(f"/{self.name}", method="OPTIONS", headers={"Origin": ORIGIN, "Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "range"})
        self.assertEqual((status, h["access-control-allow-origin"], h["access-control-allow-methods"], h["access-control-allow-headers"]), (204, ORIGIN, "GET", "Range"))
        self.assertEqual(self.get(f"/{self.name}", method="OPTIONS", headers={"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.get(f"/{self.name}", method="OPTIONS", headers={"Origin": ORIGIN}, host="evil.example")[0], 403)

    def test_loopback_origin(self):
        self.assertTrue(all(loopback_origin(o) for o in ("http://127.0.0.1:1", "http://localhost", "https://127.0.0.1:8443", "http://[::1]:9")))
        self.assertFalse(any(loopback_origin(o) for o in (None, "", "null", "ftp://127.0.0.1", "http://127.0.0.1/x", "http://example.com", "http://127.0.0.2.evil.com")))

    def test_it_uses_the_one_parse_range(self):
        from outpost_sensor import recordings

        self.assertIs(recordings.parse_range, net.parse_range)

    def test_a_bind_beyond_loopback_is_refused(self):
        with self.assertRaises(ValueError):
            RecordingsServer(self.reader.recorder, 0, "0.0.0.0")


if __name__ == "__main__":
    unittest.main()
