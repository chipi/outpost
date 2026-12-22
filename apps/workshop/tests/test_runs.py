"""RFC-0042's amendment of 2026-12-22, step 8: Record and Snapshot build the run header (the Workshop gives the key, the stand, the unit and its
sensor, the role, the note and the preset; the reader is the one writer), and the unit's runs are read through the Observatory's API, never a folder.
A fake reader on the control seam keeps what it was asked; a stand-in Observatory keeps the requests it got. Standard library only."""
import http.server
import json
import re
import threading
import unittest
import urllib.error
import urllib.request

from runfile import keys, sensors

from test_desk import Desk
from test_app import page, unit
from test_recordings import RecFake

KEY = re.compile(r"stand/unmapped/[a-z0-9_-]+-\d{8}t\d{6}z(-snap)?")
SHA = "c" * 64


class StandInObservatory(http.server.ThreadingHTTPServer):
    """GET /api/v1/runs only: answers `runs` for any query and keeps the paths it was asked."""
    daemon_threads = True

    def __init__(self, runs=None, status=200):
        self.paths, self.runs, self.status = [], runs if runs is not None else [], status
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                outer.paths.append(self.path)
                body = json.dumps(outer.runs if outer.status == 200 else {"error": "boom"}).encode()
                self.send_response(outer.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        super().__init__(("127.0.0.1", 0), H)
        threading.Thread(target=self.serve_forever, args=(0.01,), daemon=True).start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}"


class Header(Desk):
    def setUp(self):
        super().setUp()
        self.put_page(page("tst", driver="fake", match={"model": "FakeCam"}))
        self.put_units({"OAK 1": unit("tst", serial="SER-1"), "T-2": unit("tst", serial="OTHER")})
        self.fake = RecFake()
        self.start_with(self.fake, state=self.root / "state")

    def sent(self):
        return self.rpc("r1", "record.start", streams=["depth"], decimate_hz=5, unit="OAK 1", note="a wall")[1]["result"]["params"]

    def test_record_gives_the_reader_the_run_header_and_nothing_the_page_chose(self):
        got = self.sent()
        run = got.pop("run")
        self.assertEqual(got, {"streams": ["depth"], "decimate_hz": 5})   # no `unit`, and no `note` beside `run`: the note is the run's
        self.assertRegex(run["key"], KEY)
        self.assertTrue(run["key"].startswith("stand/unmapped/oak-1-"))
        keys.split_key(run["key"])
        self.assertEqual({k: run[k] for k in ("robot", "scene", "kind")}, {"robot": {"name": sensors.STAND}, "scene": "unmapped", "kind": "bench"})
        self.assertEqual(run["session"], {"role": "explore", "bench": None, "note": "a wall", "units": [{"label": "OAK 1", "sensor": "tst"}], "preset": None})
        self.assertEqual(set(run), {"key", "robot", "scene", "kind", "session"})

    def test_a_snapshot_is_a_run_of_role_snapshot_with_a_snap_key(self):
        run = self.rpc("r1", "snapshot", streams=["depth"], unit="OAK 1")[1]["result"]["params"]["run"]
        self.assertRegex(run["key"], KEY)
        self.assertTrue(run["key"].endswith("-snap"))
        self.assertEqual((run["session"]["role"], run["session"]["note"]), ("snapshot", ""))

    def test_the_key_is_the_labels_safe_lower_case_form(self):
        self.put_units({"Ünit /Ä 3!": unit("tst", serial="SER-1")})
        run = self.rpc("r1", "record.start", streams=["depth"], unit="Ünit /Ä 3!")[1]["result"]["params"]["run"]
        self.assertRegex(run["key"], KEY)
        keys.split_key(run["key"])
        self.assertEqual(run["session"]["units"][0]["label"], "Ünit /Ä 3!")   # the label as the operator wrote it is kept in `session`

    def test_an_applied_preset_is_named_by_its_sha_and_one_that_is_not_saved_is_refused(self):
        status, p = self.post("/api/v1/presets", {"sensor": "tst", "settings": {"x.level": 2.0}, "note": "bright"})
        run = self.rpc("r1", "record.start", streams=["depth"], unit="OAK 1", preset=p["sha256"])[1]["result"]["params"]["run"]
        self.assertEqual(run["session"]["preset"], {"name": "bright", "sha256": p["sha256"]})
        status, body = self.rpc("r1", "record.start", streams=["depth"], unit="OAK 1", preset=SHA)
        self.assertEqual(status, 422)
        self.assertIn(SHA[:12], body["error"]["message"])

    def test_a_record_or_snapshot_without_a_known_unit_is_refused_and_a_page_cannot_hand_in_a_header(self):
        n = len(self.fake.methods())
        self.assertEqual(self.rpc("r1", "record.start", streams=["depth"])[0], 400)
        self.assertEqual(self.rpc("r1", "snapshot", streams=["depth"], unit="nobody")[0], 404)
        self.assertEqual(self.rpc("r1", "record.start", streams=["depth"], unit="OAK 1", run={"key": "x/y/z"})[0], 400)
        self.assertEqual(self.rpc("r1", "record.start", streams=["depth"], unit=3)[0], 400)
        self.assertEqual(len(self.fake.methods()), n)   # none reached the reader


class UnitRuns(Desk):
    def setUp(self):
        super().setUp()
        self.put_page(page("tst", driver="fake", match={"model": "FakeCam"}))
        self.put_units({"OAK 1": unit("tst", serial="SER-1")})

    def obs(self, runs=None, status=200):
        o = StandInObservatory(runs, status)
        self.addCleanup(o.server_close)
        self.addCleanup(o.shutdown)
        return o

    def test_the_unit_s_runs_are_asked_of_the_observatory_by_robot_unit_and_role(self):
        o = self.obs([{"key": "stand/unmapped/oak-1-20261222t101500z", "status": "ended", "started_at_ns": 1, "unit": "OAK 1", "role": "explore"}])
        self.start(observatory=o.url + "/")
        status, body = self.j("/api/v1/units/OAK%201/runs")
        self.assertEqual(status, 200)
        self.assertEqual(o.paths, ["/api/v1/runs?robot=stand&unit=OAK+1&role=explore"])
        (r,) = body["runs"]
        self.assertEqual((r["key"], body["role"], body["observatory"], body["why"]), ("stand/unmapped/oak-1-20261222t101500z", "explore", o.url, None))
        self.assertEqual(r["path"], "web/three/#scene=unmapped&run=stand%2Funmapped%2Foak-1-20261222t101500z&view=top")   # relative to the Observatory's root, for a page served under its mount
        self.assertEqual(r["href"], f"{o.url}/web/three/#scene=unmapped&run=stand%2Funmapped%2Foak-1-20261222t101500z&view=top")

    def test_role_snapshot_asks_for_snapshots_and_another_role_is_refused(self):
        o = self.obs([])
        self.start(observatory=o.url)
        self.assertEqual(self.j("/api/v1/units/OAK%201/runs?role=snapshot")[0], 200)
        self.assertEqual(o.paths, ["/api/v1/runs?robot=stand&unit=OAK+1&role=snapshot"])
        self.assertEqual(self.j("/api/v1/units/OAK%201/runs?role=all")[0], 400)

    def test_with_no_observatory_named_the_answer_says_so(self):
        self.start()
        status, body = self.j("/api/v1/units/OAK%201/runs")
        self.assertEqual((status, body["runs"], body["observatory"]), (200, [], None))
        self.assertIn("no Observatory named", body["why"])
        self.assertIn("observatory", body["why"])   # and where to name it

    def test_an_unknown_unit_is_404_and_an_observatory_that_fails_is_a_502_that_says_which(self):
        o = self.obs(status=500)
        self.start(observatory=o.url)
        self.assertEqual(self.j("/api/v1/units/nobody/runs")[0], 404)
        status, body = self.j("/api/v1/units/OAK%201/runs")
        self.assertEqual((status, body["error"]["code"]), (502, "observatory_unreachable"))
        self.assertIn(o.url, body["error"]["message"])

    def test_an_observatory_nobody_listens_on_is_a_502(self):
        o = self.obs()
        url = o.url
        o.shutdown()
        o.server_close()
        self.start(observatory=url)
        self.assertEqual(self.j("/api/v1/units/OAK%201/runs")[0], 502)

    def test_the_installation_s_observatory_url_reaches_the_workshop(self):
        from unittest import mock
        from outpost_workshop import cli
        inst = self.root / "installation.json"
        inst.write_text(json.dumps({"installation": 1, "observatory": "http://127.0.0.1:8070"}))
        for doc, want in (({"installation": 1, "observatory": "http://127.0.0.1:8070"}, "http://127.0.0.1:8070"), ({"installation": 1}, None)):
            inst.write_text(json.dumps(doc))
            with mock.patch.object(cli, "WorkshopServer") as server:
                server.return_value.serve_forever.side_effect = KeyboardInterrupt
                server.return_value.port = 1
                cli.main(["serve", "--port", "0", "--units", str(self.units_file), "--sensors", str(self.sensors), "--state", str(self.root / "st"), "--installation", str(inst)])
            self.assertEqual(server.call_args.args[1].observatory, want)

    def test_the_workshop_opens_no_data_folder(self):
        import ast
        import pathlib
        import outpost_workshop
        banned = {"runfile.catalog", "runfile.index", "runfile.mcapio", "runfile.store"}
        for f in pathlib.Path(outpost_workshop.__file__).parent.glob("*.py"):
            for n in ast.walk(ast.parse(f.read_text())):
                mods = [n.module] if isinstance(n, ast.ImportFrom) and n.module else [a.name for a in n.names] if isinstance(n, ast.Import) else []
                self.assertFalse(banned & {m for m in mods}, f.name)


if __name__ == "__main__":
    unittest.main()
