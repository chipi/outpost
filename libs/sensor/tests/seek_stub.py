"""A stand-in for the Observatory's seek API (step 5b of VIEWER-PLATFORM-PLAN, agreed with the robotics lab 2026-12-17), for the viewer's page test: the real path
is the robotics lab's and is not built, so the viewer's run source is built and tested against this. It serves, from MCAP files the test made, at one origin:
the viewer's page (`/`, the import map of `outpost-sensor view`'s page), the viewer's library (`/lib/...`, as `view` serves it), and the API under `/api/v1/`:

  GET /api/v1/runs/{robot}/{scene}/{run}/streams
      -> {"run", "live", "start_ns", "end_ns", "streams": [{"topic", "schema_name", "schema_encoding", "schema_data_b64", "message_encoding", "metadata", "count", "rate_hz"}],
          "parts": [the run record's parts, in the shape runfile's truthcopy writes them, or []]}
  GET /api/v1/runs/{robot}/{scene}/{run}/stream?topic=T&t=NS[&after=1][&after_index=N]
      -> the message at or before NS: of the messages tied at the latest log time, the FIRST; or the first after NS with after=1; or, with after_index=N, the message of
         index N+1 (t is still checked). Bytes as recorded, application/octet-stream, X-Log-Time-Ns, X-Publish-Time-Ns and X-Index; 204 when there is none.
  A message's index is its position in its topic, 0-based, ordered by log time then file order (the base is this stub's assumption, for the robotics lab to confirm).
  Stream answers carry Access-Control-Expose-Headers: X-Log-Time-Ns, X-Publish-Time-Ns, X-Index.

Strict where the real server is (apps/observatory, seek.py, 620cc92d), so a page that is not careful fails here: a `t` or an `after_index` that is not digits is
400 (a `t` outside [start_ns, end_ns] is not: before the first message it finds none, 204; after the last, the last), a run key
that is not three parts is 404, a topic the run does not hold is 400 (404 is for an unknown run only). A live run (`live=True`) grows: each read of /streams reveals one more `step_s` of the file, or up to its next message when that is further, and the last read says
`live: false`. Every request is written down in `log`, with its Range header if it had one (a page that reads a recording by byte ranges is a failure of the test).
Standard library and the `mcap` package (the test's venv has it)."""

import base64
import bisect
import http.server
import json
import threading
import time
import urllib.parse
from pathlib import Path

from mcap.reader import make_reader

WEB = Path(__file__).resolve().parents[2] / "web"
# what /lib/ serves, as `outpost-sensor view` does (its LIB_ALLOWED)
LIB_ALLOWED = ("tokens.css", "ui.css", "fonts", "viewer", "stage", "vendor/three.module.js", "vendor/three.core.js", "vendor/controls", "vendor/npm")
LIB_SUFFIXES = (".js", ".mjs", ".css", ".json", ".woff2", ".woff", ".png", ".svg", ".jpg", ".webp")
TYPES = {".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".json": "application/json",
         ".woff2": "font/woff2", ".woff": "font/woff"}

EXPOSED = "X-Log-Time-Ns, X-Publish-Time-Ns, X-Index"

PAGE = """<!doctype html>
<html lang="en" data-density="regular">
<head>
<meta charset="utf-8">
<title>Viewer: a run</title>
<base href="./">
<link rel="icon" href="data:,">
<script type="importmap">
{"imports": {"three": "./lib/vendor/three.module.js", "three/addons/": "./lib/vendor/", "/npm/": "./lib/vendor/npm/"}}
</script>
<link rel="stylesheet" href="lib/tokens.css">
<link rel="stylesheet" href="lib/fonts/fonts.css">
<link rel="stylesheet" href="lib/ui.css">
</head>
<body>
<main><div id="app"></div></main>
<script type="module">
import { mount, run } from './lib/viewer/viewer.js';
const q = new URLSearchParams(location.search);
window.viewer = mount(document.getElementById('app'), { source: run('api/v1', q.get('run'), Number(q.get('t') || 0)) });
</script>
</body>
</html>
"""


def part_entry(m, recording):
    """One of the run record's `parts`, from a recording's `outpost.recording` metadata: the shape of runfile's truthcopy `_part_entries` (read as text, not imported),
    a key with no value left out."""
    device = {k: m[f"unit.{k}"] for k in ("maker", "model", "serial", "firmware", "hardware_revision", "sdk") if m.get(f"unit.{k}")}
    rate = m.get("decimate_hz")
    entry = {"program": "outpost-sensor", "version": m.get("reader.version"), "host": m.get("host.os"), "sensor": m.get("sensor"), "recording": recording,
             "device": device or None, "link": m.get("link.usb_speed"), "calibration_sha256": m.get("calibration.sha256"), "settings_sha256": m.get("settings_dump.sha256"),
             "rate_hz": None if rate in (None, "", "full") else float(rate), "streams": json.loads(m["streams"]) if m.get("streams") else None}
    return {k: v for k, v in entry.items() if v is not None}


class Run:
    def __init__(self, path, live=False, step_s=1.0, delay_s=0.0, parts=None, lead_ns=0):
        with open(path, "rb") as f:
            reader = make_reader(f)
            summary = reader.get_summary()
            # lead_ns: the run began this long before its first sensor message (the real start_ns is the whole run's, not the sensors')
            self.start, self.end = summary.statistics.message_start_time - lead_ns, summary.statistics.message_end_time
            self.channels = {c.topic: (c, summary.schemas[c.schema_id]) for c in summary.channels.values()}
            self.times = {t: [] for t in self.channels}
            self.data = {t: [] for t in self.channels}
            for _, channel, message in reader.iter_messages():
                self.times[channel.topic].append((message.log_time, message.publish_time))
                self.data[channel.topic].append(message.data)
            for topic in self.times:   # the index: log time, then file order (sorted() is stable)
                order = sorted(range(len(self.times[topic])), key=lambda i: self.times[topic][i][0])
                self.times[topic] = [self.times[topic][i] for i in order]
                self.data[topic] = [self.data[topic][i] for i in order]
            meta = {m.name: dict(m.metadata) for m in reader.iter_metadata()}
        self.parts = [part_entry(meta["outpost.recording"], Path(path).name)] if "outpost.recording" in meta else []
        if parts is not None:   # a run whose record has none, or others
            self.parts = parts
        self.live, self.step_s, self.delay_s = live, step_s, delay_s   # delay_s: how long an answer to /streams takes, so a page can be seen waiting for it
        self._logs, self._shown = sorted(t for times in self.times.values() for t, _ in times), self.start
        self._lock = threading.Lock()

    @property
    def horizon(self):
        """The latest log time visible now: the whole file, or for a live run the start and one `step_s` for each read of /streams so far. A read that would show
        nothing new goes on to the next message: a gap in the recording is not a run that stopped growing."""
        return self.end if not self.live else self._shown

    @property
    def growing(self):
        return self.live and self.horizon < self.end

    def visible(self, topic):
        h = self.horizon
        return bisect.bisect_right([t for t, _ in self.times[topic]], h)

    def listing(self, key):
        with self._lock:
            if self.live:
                before, self._shown = self._shown, min(self.end, self._shown + int(self.step_s * 1e9))
                if (n := bisect.bisect_right(self._logs, before)) < len(self._logs):
                    self._shown = max(self._shown, self._logs[n])
            h = self.horizon
            streams = []
            for topic, (channel, schema) in self.channels.items():
                n = bisect.bisect_right([t for t, _ in self.times[topic]], h)
                logs = [t for t, _ in self.times[topic][:n]]
                span = (logs[-1] - logs[0]) / 1e9 if n > 1 else 0.0
                streams.append({"topic": topic, "schema_name": schema.name, "schema_encoding": schema.encoding, "schema_data_b64": base64.b64encode(schema.data).decode(),
                                "message_encoding": channel.message_encoding, "metadata": dict(channel.metadata), "count": n, "rate_hz": (n - 1) / span if span else 0.0})
            end = self.seen_end() if self.live else self.end
            return {"run": key, "live": self.growing, "start_ns": self.start, "end_ns": end, "streams": streams, "parts": self.parts}, end

    def message(self, topic, t, after, after_index=None):
        """(log_ns, publish_ns, bytes, index) or None; bounded by what is visible now. At or before t: the first of the messages tied at the latest log time."""
        with self._lock:
            logs = [x for x, _ in self.times[topic]][: self.visible(topic)]
            if after_index is not None:
                i = after_index + 1
            elif after:
                i = bisect.bisect_right(logs, t)
            else:
                i = bisect.bisect_right(logs, t) - 1
                if i >= 0:
                    i = bisect.bisect_left(logs, logs[i])
            if i < 0 or i >= len(logs):
                return None
            return self.times[topic][i][0], self.times[topic][i][1], self.data[topic][i], i

    def seen_end(self):
        h = self.horizon
        ends = [self.times[t][self.visible(t) - 1][0] for t in self.times if self.visible(t)]
        return max(ends) if ends else h


class Stub(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        self.runs = {}
        self.log = []   # one dict for each request, in the order they were handled
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def reply(self, status, body=b"", ctype="text/plain; charset=utf-8", headers=()):
                self.send_response(status)
                if status != 204:   # a 204 has no body and no content headers
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                for k, v in headers:
                    self.send_header(k, v)
                self.end_headers()
                if status != 204:
                    self.wfile.write(body)

            def do_GET(self):
                try:
                    outer.handle(self)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def do_POST(self):
                self.reply(405, b"read only")

            do_PUT = do_DELETE = do_POST

        super().__init__(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def base(self):
        return f"http://127.0.0.1:{self.server_address[1]}"

    def add(self, key, path, live=False, step_s=1.0, delay_s=0.0, parts=None, lead_ns=0):
        self.runs[key] = Run(path, live=live, step_s=step_s, delay_s=delay_s, parts=parts, lead_ns=lead_ns)
        return self.runs[key]

    def messages(self, key=None):
        return [r for r in self.log if r["kind"] == "message" and (key is None or r["key"] == key)]

    def handle(self, h):
        split = urllib.parse.urlsplit(h.path)
        q = urllib.parse.parse_qs(split.query)
        entry = {"path": split.path, "query": split.query, "range": h.headers.get("Range"), "kind": "other"}
        self.log.append(entry)
        path = split.path
        if path == "/":
            entry["kind"] = "page"
            return h.reply(200, PAGE.encode(), "text/html; charset=utf-8")
        if path.startswith("/lib/"):
            entry["kind"] = "lib"
            rel = urllib.parse.unquote(path[len("/lib/"):])
            target = (WEB / rel).resolve()
            if WEB.resolve() not in target.parents or not any(rel == a or rel.startswith(a + "/") for a in LIB_ALLOWED) \
                    or not target.is_file() or not (target.suffix in LIB_SUFFIXES or target.name == "+esm"):
                return h.reply(404, b"not served")
            ctype = "text/javascript; charset=utf-8" if target.name == "+esm" else TYPES.get(target.suffix, "application/octet-stream")
            return h.reply(200, target.read_bytes(), ctype)
        if not path.startswith("/api/v1/runs/"):
            return h.reply(404, b"no such address")
        parts = path[len("/api/v1/runs/"):].split("/")
        if len(parts) != 4 or parts[3] not in ("streams", "stream"):
            return h.reply(404, b"a run is robot/scene/run, then streams or stream")
        key = "/".join(parts[:3])
        run = self.runs.get(key)
        if run is None:
            return h.reply(404, f"no run {key}".encode())
        if parts[3] == "streams":
            entry.update(kind="listing", key=key)
            body, end = run.listing(key)
            time.sleep(run.delay_s)
            entry["end_ns"], entry["live"] = end, body["live"]
            return h.reply(200, json.dumps(body).encode(), "application/json")
        topic, t, after = (q.get("topic") or [""])[0], (q.get("t") or [""])[0], (q.get("after") or [""])[0] == "1"
        ai = (q.get("after_index") or [None])[0]
        entry.update(kind="message", key=key, topic=topic, after=after, after_index=None, status=None, log=None, index=None)
        if topic not in run.channels:
            entry["status"] = 400
            return h.reply(400, f"the run holds no {topic}".encode())
        # as the Observatory's seek path (620cc92d): a t outside [start_ns, end_ns] is no error; before the first message it finds none (204), after
        # the last it finds the last
        if not t.isdigit():
            entry["status"] = 400
            return h.reply(400, f"t must be a whole number of nanoseconds, got {t!r}".encode())
        if ai is not None and not ai.isdigit():
            entry["status"] = 400
            return h.reply(400, f"after_index must be a non-negative integer, got {ai!r}".encode())
        entry["t"], entry["after_index"] = int(t), None if ai is None else int(ai)
        found = run.message(topic, int(t), after, entry["after_index"])
        if found is None:
            entry["status"] = 204
            return h.reply(204, headers=[("Access-Control-Expose-Headers", EXPOSED)])
        entry["status"], entry["log"], entry["index"] = 200, found[0], found[3]
        return h.reply(200, found[2], "application/octet-stream", [("X-Log-Time-Ns", str(found[0])), ("X-Publish-Time-Ns", str(found[1])), ("X-Index", str(found[3])),
                                                                 ("Access-Control-Expose-Headers", EXPOSED)])
