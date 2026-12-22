"""RFC-0042's amendment of 2026-12-22, step 8: Record and Snapshot build the run header (the Workshop gives the key, the stand, the unit and its
sensor, the role, the note and the preset; the reader is the one writer), and the unit's runs are read through the Observatory's API, never a folder.
A fake reader on the control seam keeps what it was asked; a stand-in Observatory keeps the requests it got. Standard library only."""
import json
import re
import unittest
import urllib.error
import urllib.request

from runfile import keys, mcapio, provenance, sensors, validate

from test_desk import Desk, StandInObservatory
from test_app import page, unit
from test_recordings import RecFake

KEY = re.compile(r"stand/unmapped/[a-z0-9_-]+-\d{8}t\d{6}z(-snap)?")
SHA = "c" * 64


class Header(Desk):
    def setUp(self):
        super().setUp()
        self.put_page(page("tst", driver="fake", match={"model": "FakeCam"}))
        self.put_units({"OAK 1": unit("tst", serial="SER-1"), "T-2": unit("tst", serial="OTHER")})
        self.fake = RecFake()
        self.obs = self.new_observatory()
        self.start_with(self.fake, state=self.root / "state", observatory=self.obs.url)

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
        self.assertEqual(set(run), {"key", "robot", "scene", "kind", "session", "provenance"})

    def test_the_header_names_the_page_and_the_unit_it_stood_on_as_stored(self):
        """RFC-0043 section 3.4 (integration step e): the Workshop knows the unit and its page, so the provenance is the header's, and the reader writes it as given."""
        run = self.sent()["run"]
        page_file = self.sensors / "tst" / "sensor.json"
        record = json.loads(self.units_file.read_text())["OAK 1"]
        self.assertEqual(run["provenance"], {"sensors": [{"id": "tst", "revision": 1, "blob": provenance.blob_id(page_file)}],
                                             "units": [{"label": "OAK 1", "sensor": "tst", "serial": "SER-1", "hardware_revision": None, "firmware": None,
                                                        "sha256": provenance.record_sha256(record)}]})
        self.assertEqual(validate.check(0.0, "run", {**mcapio.new_run(run["key"], run["robot"], run["scene"], "bench", 1, provenance=run["provenance"]),
                                                     "session": run["session"]}, 0.0), None)

    def test_a_snapshot_has_it_too_and_a_page_edit_changes_the_blob(self):
        before = self.rpc("r1", "snapshot", streams=["depth"], unit="OAK 1")[1]["result"]["params"]["run"]["provenance"]["sensors"][0]["blob"]
        self.put_page(page("tst", driver="fake", match={"model": "FakeCam"}, revision=2))
        after = self.rpc("r1", "snapshot", streams=["depth"], unit="OAK 1")[1]["result"]["params"]["run"]["provenance"]["sensors"][0]
        self.assertNotEqual(after["blob"], before)
        self.assertEqual(after["revision"], 2)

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


class Precondition(Desk):
    """A machine's reader writes runs only once that machine's Observatory knows the `alive` record (its health lists it): an older one counts each heartbeat as a
    rejected record. The Workshop asks before it hands the reader a `run`, and the reader is not asked when the answer is no."""
    def setUp(self):
        super().setUp()
        self.put_page(page("tst", driver="fake", match={"model": "FakeCam"}))
        self.put_units({"OAK 1": unit("tst", serial="SER-1")})
        self.fake = RecFake()

    def refused(self, method, observatory, code, *words):
        self.start_with(self.fake, state=self.root / "state", observatory=observatory)
        status, body = self.rpc("r1", method, streams=["depth"], unit="OAK 1")
        self.assertEqual((status, body["error"]["code"]), (409 if code != "observatory_unreachable" else 502, code))
        for w in words:
            self.assertIn(w, body["error"]["message"])
        self.assertEqual(self.fake.methods(), [])   # the reader was not asked: not even for the controller

    def test_an_observatory_without_alive_refuses_record_and_snapshot_and_names_what_to_do(self):
        o = self.new_observatory(kinds=["run", "tick", "end"])
        self.start_with(self.fake, state=self.root / "state", observatory=o.url)
        for method in ("record.start", "snapshot"):
            status, body = self.rpc("r1", method, streams=["depth"], unit="OAK 1")
            self.assertEqual((status, body["error"]["code"]), (409, "observatory_older"))
            self.assertEqual(body["error"]["message"], f"the Observatory at {o.url} is older than this Workshop: it would count each heartbeat as a broken record; deploy it first")
        self.assertEqual(self.fake.methods(), [])
        self.assertEqual(o.paths, ["/api/v1/health"] * 2)

    def test_an_observatory_whose_health_has_no_record_kinds_at_all_is_older_still(self):
        self.refused("record.start", self.new_observatory(kinds=None).url, "observatory_older", "older than this Workshop")

    def test_a_new_observatory_lets_both_through_to_the_reader_with_the_run(self):
        o = self.new_observatory()
        self.start_with(self.fake, state=self.root / "state", observatory=o.url + "/")
        for method in ("record.start", "snapshot"):
            status, body = self.rpc("r1", method, streams=["depth"], unit="OAK 1")
            self.assertEqual(status, 200)
            self.assertIn("run", body["result"]["params"])
        self.assertIn("record.start", self.fake.methods())

    def test_no_observatory_named_refuses_and_says_where_to_name_it(self):
        self.refused("record.start", None, "no_observatory", "no Observatory named", "`observatory`")

    def test_an_observatory_nobody_listens_on_refuses_and_says_so(self):
        o = StandInObservatory()
        url = o.url
        o.shutdown()
        o.server_close()
        self.refused("snapshot", url, "observatory_unreachable", url, "did not answer")

    def test_a_health_that_is_not_json_is_unreachable_not_a_crash(self):
        o = self.new_observatory(health_status=500)
        self.refused("record.start", o.url, "observatory_unreachable", o.url)

    def test_a_request_the_workshop_would_refuse_anyway_does_not_ask_the_observatory(self):
        o = self.new_observatory()
        self.start_with(self.fake, state=self.root / "state", observatory=o.url)
        self.assertEqual(self.rpc("r1", "record.start", streams=["depth"])[0], 400)
        self.assertEqual(o.paths, [])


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
