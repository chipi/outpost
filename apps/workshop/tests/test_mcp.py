"""The Workshop's MCP server (src/outpost_workshop/mcp_server.py): read only, a client of the HTTP API through an allow-list of GET routes, no path of its own
(RFC-0042 seam 21; the operator's decision of 2026-12-23: inventory, units, sensors and lessons, no write tools). A real Workshop over a temporary sensors folder, a
units file and the repository's lessons; every tool through the MCP client (in-process), once over stdio (`outpost-workshop mcp`), and the must-fail checks: no
tool reaches a non-GET route or a route outside the list."""
import asyncio
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from mcp.client import Client
from mcp.client.stdio import StdioServerParameters
from outpost_workshop import api
from outpost_workshop.mcp_server import ALLOWED, Api, Refused, build_server
from outpost_workshop.server import WorkshopServer

from test_app import page, unit

REPO = Path(__file__).resolve().parents[3]


async def tool(c, name, /, **args):
    r = await c.call_tool(name, args)
    text = r.content[0].text if r.content else ""
    try:
        return r.is_error, json.loads(text)
    except json.JSONDecodeError:
        return r.is_error, text


class Spy(BaseHTTPRequestHandler):
    """An upstream that records every request it gets: what the server calls, whatever the tool."""
    seen: list = []

    def log_message(self, *a):
        pass

    def _h(self):
        Spy.seen.append((self.command, self.path))
        body = b'{"ok": true}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = do_PUT = do_DELETE = _h


class Served(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        root = Path(cls.tmp.name)
        sensors, lessons, units = root / "sensors", root / "lessons", root / "units.json"
        sensors.mkdir()
        (sensors / "tst").mkdir()
        (sensors / "tst" / "sensor.json").write_text(json.dumps(page("tst")))
        units.write_text(json.dumps({"T-1": unit("tst")}))
        shutil.copytree(REPO / "lessons", lessons)
        for sid in ("ev3-us", "nxt-us"):  # the sensors the echo-ranging lesson covers
            shutil.copytree(REPO / "sensors" / sid, sensors / sid)
        cls.server = WorkshopServer(0, api.Workshop(sensors, units, None, lessons=lessons))
        threading.Thread(target=cls.server.serve_forever, args=(0.01,), daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.server.port}"
        cls.spy = ThreadingHTTPServer(("127.0.0.1", 0), Spy)
        cls.spy.daemon_threads = True
        threading.Thread(target=cls.spy.serve_forever, daemon=True).start()
        cls.spy_url = f"http://127.0.0.1:{cls.spy.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.spy.shutdown()
        cls.spy.server_close()
        cls.tmp.cleanup()

    def run_async(self, coro):
        return asyncio.run(coro)

    def test_the_tools_are_the_read_ones_and_each_says_what_it_does(self):
        async def go():
            async with Client(build_server(self.url)) as c:
                return (await c.list_tools()).tools
        listed = self.run_async(go())
        names = {t.name for t in listed}
        self.assertEqual(names, {"get_inventory", "get_unit", "list_sensors", "get_sensor", "list_lessons", "get_lesson", "list_projects", "get_project"})
        self.assertTrue(all(t.description for t in listed))
        self.assertFalse(any(re.search(r"post|put|delete|write|add|promote|record|preset|rpc|start|accept", n) for n in names), sorted(names))

    def test_every_tool_answers_what_the_page_reads(self):
        def page_read(route):
            import urllib.request
            with urllib.request.urlopen(f"{self.url}/api/v1{route}", timeout=30) as r:
                return json.loads(r.read())

        async def go():
            async with Client(build_server(self.url)) as c:
                return {
                    "inv": await tool(c, "get_inventory"),
                    "inv_f": await tool(c, "get_inventory", q="T-1", limit=20),
                    "unit": await tool(c, "get_unit", label="T-1"),
                    "nounit": await tool(c, "get_unit", label="nope"),
                    "sensors": await tool(c, "list_sensors"),
                    "sensor": await tool(c, "get_sensor", id="tst"),
                    "nosensor": await tool(c, "get_sensor", id="nope"),
                    "lessons": await tool(c, "list_lessons"),
                    "lesson": await tool(c, "get_lesson", id="echo-ranging"),
                    "lesson_s": await tool(c, "get_lesson", id="echo-ranging", sensor="ev3-us"),
                    "slash": await tool(c, "get_unit", label="T-1/live"),
                    "dots": await tool(c, "get_sensor", id=".."),
                }
        got = self.run_async(go())
        err, j = got["inv"]
        self.assertFalse(err, j)
        self.assertEqual([u["label"] for u in j["units"]], ["T-1"])
        self.assertEqual(j["units"], page_read("/units")["units"])
        err, j = got["inv_f"]
        self.assertFalse(err, j)
        self.assertEqual(j["limit"], 20)
        err, j = got["unit"]
        self.assertFalse(err, j)
        self.assertEqual(j, page_read("/units/T-1"))
        err, j = got["nounit"]
        self.assertTrue(err)
        self.assertIn("404", j)
        err, j = got["sensors"]
        self.assertFalse(err, j)
        self.assertEqual({s["id"] for s in j["sensors"]}, {"tst", "ev3-us", "nxt-us"})
        err, j = got["sensor"]
        self.assertFalse(err, j)
        self.assertEqual(j["sensor"]["id"], "tst")
        self.assertTrue(got["nosensor"][0])
        err, j = got["lessons"]
        self.assertFalse(err, j)
        self.assertIn("echo-ranging", [x["id"] for x in j["lessons"]])
        err, j = got["lesson"]
        self.assertFalse(err, str(j)[:300])
        self.assertEqual(j["lesson"]["id"], "echo-ranging")
        err, j = got["lesson_s"]
        self.assertFalse(err, str(j)[:300])
        self.assertEqual(j["sensor"], "ev3-us")
        self.assertTrue(got["slash"][0], "an id with a slash must not make another route (/units/T-1/live)")
        self.assertTrue(got["dots"][0])

    def test_must_fail_every_tool_aimed_at_a_spy_makes_only_gets_on_listed_routes(self):
        Spy.seen.clear()
        args = {"label": "T-1", "id": "tst", "q": "x", "kind": "range", "maker": "m", "where": "desk", "status": "ok", "live": "live", "sensor": "tst",
                "sort": "label", "dir": "asc", "limit": 20, "offset": 0, "catalog": "shared"}

        async def go():
            async with Client(build_server(self.spy_url)) as c:
                tools = (await c.list_tools()).tools
                for t in tools:
                    props = t.input_schema.get("properties", {})
                    await c.call_tool(t.name, {k: v for k, v in args.items() if k in props})
                return len(tools)
        n = self.run_async(go())
        self.assertEqual(n, 8)
        self.assertEqual(len(Spy.seen), 8, Spy.seen)
        self.assertEqual({m for m, _ in Spy.seen}, {"GET"})
        for _, p in Spy.seen:
            self.assertTrue(p.startswith("/api/v1/"), p)
            self.assertTrue(any(rx.match(p.split("?")[0].removeprefix("/api/v1")) for m, rx in ALLOWED), p)

    def test_the_allow_list_refuses_a_post_and_every_unlisted_path_without_reaching_the_network(self):
        guard = Api(self.spy_url)
        Spy.seen.clear()
        for method, path in [("POST", "/units"), ("POST", "/units/T-1/record"), ("POST", "/presets"), ("POST", "/readers/r/rpc"),
                             ("POST", "/sensors/tst/promote"), ("POST", "/sensors/tst/compare"), ("PUT", "/units/T-1"), ("DELETE", "/units/T-1"),
                             ("POST", "/units/T-1"), ("POST", "/sensors"), ("POST", "/lessons/echo-ranging"), ("get", "/units"),
                             ("GET", "/units/T-1/live"), ("GET", "/units/T-1/runs"), ("GET", "/discover"), ("GET", "/drivers"), ("GET", "/presets"),
                             ("GET", "/kinds"), ("GET", "/catalogs"), ("GET", "/sensors/tst/pictures/a.png"), ("GET", "/lessons/echo-ranging/compare"),
                             ("GET", "/readers/r/rpc"), ("GET", "/../etc/passwd"), ("GET", "/units/../discover"), ("GET", "/units/a/b"), ("GET", "/")]:
            with self.subTest(method=method, path=path):
                with self.assertRaises(Refused) as cm:
                    guard.call(method, path)
                self.assertIn("refused", str(cm.exception))
        self.assertEqual(Spy.seen, [])
        self.assertTrue(all(m == "GET" for m, _ in ALLOWED))

    def test_over_stdio_the_command_serves_the_same_tools_and_says_so_when_the_workshop_is_down(self):
        async def go():
            env = {**os.environ}
            params = StdioServerParameters(command=sys.executable, args=["-m", "outpost_workshop.cli", "mcp", "--url", self.url], env=env)
            async with Client(params) as c:
                names = {t.name for t in (await c.list_tools()).tools}
                up = await tool(c, "get_unit", label="T-1")
            down_params = StdioServerParameters(command=sys.executable, args=["-m", "outpost_workshop.cli", "mcp", "--url", "http://127.0.0.1:9"], env=env)
            async with Client(down_params) as c:
                down = await tool(c, "list_sensors")
            return names, up, down
        names, up, down = self.run_async(go())
        self.assertIn("get_inventory", names)
        self.assertFalse(up[0], up)
        self.assertEqual(up[1]["unit"]["label"], "T-1")
        self.assertTrue(down[0])
        self.assertIn("unreachable", down[1])

    def test_the_command_has_no_default_url(self):
        env = {k: v for k, v in os.environ.items() if k != "OUTPOST_WORKSHOP_URL"}
        import subprocess
        r = subprocess.run([sys.executable, "-m", "outpost_workshop.cli", "mcp"], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("--url", r.stderr)
        self.assertIn("OUTPOST_WORKSHOP_URL", r.stderr)


if __name__ == "__main__":
    unittest.main()
