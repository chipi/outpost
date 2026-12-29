"""The Workshop app (V4a): the API of contract 1 over a temporary sensors folder and units file, the loopback and no-default-port rules, the
404s and the JSON errors, with a fake reader on the control seam. Standard library only; no camera, no browser."""
import ast
import copy
import io
import json
import os
import socketserver
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from contextlib import redirect_stderr
from pathlib import Path

from outpost_workshop import api, cli, seam
from outpost_workshop.server import WorkshopServer

HERE = Path(__file__).resolve().parent
REPO_SENSORS = HERE.parents[2] / "sensors"


def page(pid="tst", kind="range", **over):
    p = {"sensor_version": 1, "revision": 1, "id": pid, "name": f"Test {pid}", "maker": "Maker", "status": "draft", "provides": [{"kind": kind, "id": "r"}],
         "documents": [{"title": "T", "kind": "datasheet", "url": "https://x", "read_at": "2026-12-16", "archive": False}],
         "facts": {"f": {"value": 1, "unit": "m", "source": "https://x", "quote": "one", "read_at": "2026-12-16", "official": True}},
         "pictures": [], "sim": {}, "settings": {"navigator": {}, "driver": {}}}
    p.update(over)
    return p


def unit(sensor="tst", **over):
    u = {"sensor": sensor, "serial": "1", "hardware_revision": None, "firmware": None, "where": {"desk": "mine"}, "since": "2026-12-15",
         "acquired": None, "status": "ok", "history": [{"at": "2026-12-15", "where": {"desk": "mine"}, "by": "operator"}],
         "calibration": {"offset_m": {"value": 0.01, "evidence": []}}, "notes": ""}
    u.update(over)
    return u


class FakeReader(socketserver.ThreadingTCPServer):
    """Answers the three read methods of the control seam, as libs/sensor/CONTRACT.md says."""
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, kinds=("depth_image",)):
        class H(socketserver.StreamRequestHandler):
            def handle(h):
                for line in h.rfile:
                    req = json.loads(line)
                    result = {"hello": {"protocol": "outpost-sensor", "contract": 1, "version": "0.1.0"},
                              "devices.list": [{"identity": {"maker": "Fake", "model": "Fake cam", "serial": "F1", "firmware": "1"}, "link": {}, "name": "cam", "ws_port": 9}],
                              "streams.list": {"offered": [{"name": k, "kind": k, "width": 1, "height": 1, "fps": 1, "encoding": "x"} for k in kinds], "active": []}}.get(req["method"])
                    reply = {"result": result} if result is not None else {"error": {"code": -32601, "message": f"no method {req['method']!r}"}}  # an older reader
                    h.wfile.write(json.dumps({"jsonrpc": "2.0", "id": req["id"], **reply}).encode() + b"\n")
        super().__init__(("127.0.0.1", 0), H)
        threading.Thread(target=self.serve_forever, args=(0.01,), daemon=True).start()

    @property
    def port(self):
        return self.server_address[1]


class Base(unittest.TestCase):
    readers = None

    def setUp(self):
        d = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.sensors, self.units_file = self.root / "sensors", self.root / "units.json"
        self.sensors.mkdir()
        self.put_page(page("tst"))
        self.units_file.write_text(json.dumps({"T-1": unit("tst")}))
        self.start()

    def start(self, readers=None):
        self.server = WorkshopServer(0, api.Workshop(self.sensors, self.units_file, readers))
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        self.base = f"http://127.0.0.1:{self.server.port}"

    def put_page(self, raw, folder=None):
        (self.sensors / (folder or raw["id"])).mkdir(exist_ok=True)
        (self.sensors / (folder or raw["id"]) / "sensor.json").write_text(json.dumps(raw))

    def put_units(self, raw):
        self.units_file.write_text(raw if isinstance(raw, str) else json.dumps(raw))

    def get(self, path, headers=None):
        req = urllib.request.Request(self.base + path, headers=headers or {})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def j(self, path):
        status, _, body = self.get(path)
        return status, json.loads(body)


class Sensors(Base):
    def test_catalog_entry_has_what_the_page_names(self):
        self.put_page(page("tst", driver="fake", match={"model": "Fake", "usb": {"vid": "1234"}}))
        status, body = self.j("/api/v1/sensors")
        self.assertEqual(status, 200)
        (s,) = body["sensors"]
        self.assertEqual({k: s[k] for k in ("id", "name", "maker", "kinds", "driver", "match")},
                         {"id": "tst", "name": "Test tst", "maker": "Maker", "kinds": ["range"], "driver": "fake", "match": {"model": "Fake", "usb": {"vid": "1234"}}})
        self.assertEqual(s["stage"], {"n": 1, "name": "listed", "of": 8})

    def test_a_third_page_appears_with_no_code_change_and_no_restart(self):
        self.put_page(page("one"))
        self.put_page(page("two", kind="gyro"))
        self.assertEqual({s["id"] for s in self.j("/api/v1/sensors")[1]["sensors"]}, {"tst", "one", "two"})
        self.assertEqual(self.j("/api/v1/sensors/two")[1]["kinds"], ["gyro"])

    def test_sensor_is_the_page_as_validated_with_its_units(self):
        status, body = self.j("/api/v1/sensors/tst")
        self.assertEqual(status, 200)
        self.assertEqual(body["sensor"], page("tst"))
        self.assertEqual(body["units"], ["T-1"])
        self.assertEqual(body["stage"]["name"], "listed")

    def test_the_sensor_answer_counts_what_its_tabs_say(self):
        self.put_page(page("cnt", facts={"a": page()["facts"]["f"], "b": {**page()["facts"]["f"], "value": "Maker", "unit": None, "term": "identity.maker"}},
                           documents=page()["documents"] * 3, settings={"navigator": {"x": {"value": 0.1, "evidence": [], "why": "fitted"}, "y": {"value": None, "evidence": [], "why": "not set"}}, "driver": {}}))
        counts = self.j("/api/v1/sensors/cnt")[1]["counts"]
        self.assertEqual(counts, {"facts": 2, "facts_checkable": 1, "documents": 3, "settings": 2, "settings_set": 1})
        self.assertEqual(self.j("/api/v1/sensors/tst")[1]["kind_words"], {"range": {"short": "range", "icon": api.sensorpage.KIND_TABLE["range"]["icon"]}})
        self.assertEqual(self.j("/api/v1/sensors/tst")[1]["counts"], {"facts": 1, "facts_checkable": 0, "documents": 1, "settings": 0, "settings_set": 0})

    def test_unknown_sensor_is_a_404_naming_the_pages(self):
        status, body = self.j("/api/v1/sensors/nope")
        self.assertEqual((status, body["error"]["code"]), (404, "not_found"))
        self.assertIn("tst", body["error"]["message"])

    def test_a_bad_page_is_reported_not_dropped_and_does_not_hide_the_others(self):
        bad = page("bad")
        del bad["facts"]
        self.put_page(bad)
        self.put_page(page("other"), folder="wrong-folder")
        body = self.j("/api/v1/sensors")[1]
        self.assertEqual([s["id"] for s in body["sensors"]], ["tst"])
        self.assertEqual(sorted(p["folder"] for p in body["problems"]), ["bad", "wrong-folder"])
        self.assertIn("facts", next(p for p in body["problems"] if p["folder"] == "bad")["reason"])
        status, one = self.j("/api/v1/sensors/bad")
        self.assertEqual(status, 404)
        self.assertIn("refused", one["error"]["message"])

    def test_the_benches_folder_is_not_a_model(self):
        (self.sensors / "benches" / "range").mkdir(parents=True)
        self.assertEqual(self.j("/api/v1/sensors")[1]["problems"], [])

    def test_the_repositorys_own_pages_are_served(self):
        server = WorkshopServer(0, api.Workshop(REPO_SENSORS, self.units_file))
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(server.shutdown)
        with urllib.request.urlopen(f"http://127.0.0.1:{server.port}/api/v1/sensors") as r:
            self.assertEqual({s["id"] for s in json.load(r)["sensors"]}, {p.name for p in REPO_SENSORS.iterdir() if p.is_dir() and p.name != "benches"})


class Status(Base):
    """RFC-0046 amendment A4: the status of a model's page is in every answer that names the model, and a draft is never `ok`."""

    def setUp(self):
        super().setUp()
        self.put_page(page("drf"))
        self.put_page(page("ver", status="verified", verified={"at": "2026-12-18", "by": "operator", "check": "check.txt"}))
        (self.sensors / "ver" / "check.txt").write_text("range: ok\n")
        self.put_page(page("ret", status="retired"))

    def test_the_sensor_list_and_the_page_carry_the_status_and_a_draft_is_not_ok(self):
        by = {s["id"]: s for s in self.j("/api/v1/sensors")[1]["sensors"]}
        self.assertEqual({k: (v["status"], v["badge"]) for k, v in by.items()},
                         {"tst": ("draft", "unknown"), "drf": ("draft", "unknown"), "ver": ("verified", "ok"), "ret": ("retired", "neutral")})
        body = self.j("/api/v1/sensors/drf")[1]
        self.assertEqual((body["status"], body["badge"], body["sensor"]["status"]), ("draft", "unknown", "draft"))
        self.assertEqual(self.j("/api/v1/sensors/ver")[1]["sensor"]["verified"]["check"], "check.txt")

    def test_a_verified_page_whose_check_file_is_missing_is_refused_not_shown_as_verified(self):
        (self.sensors / "ver" / "check.txt").unlink()
        body = self.j("/api/v1/sensors")[1]
        self.assertNotIn("ver", {s["id"] for s in body["sensors"]})
        self.assertIn("check.txt", body["problems"][0]["reason"])

    def test_the_kinds_name_each_model_with_its_status_and_the_maturity_does_not_move_with_it(self):
        before = {k["kind"]: k["maturity"] for k in self.j("/api/v1/kinds")[1]["kinds"]}
        by = {k["kind"]: k for k in self.j("/api/v1/kinds")[1]["kinds"]}
        self.assertEqual({m["id"]: (m["status"], m["badge"]) for m in by["range"]["models"]},
                         {"tst": ("draft", "unknown"), "drf": ("draft", "unknown"), "ver": ("verified", "ok"), "ret": ("retired", "neutral")})
        self.assertEqual(before["range"], api.sensorpage.KIND_TABLE["range"]["maturity"])
        for sid in ("drf", "ver", "ret", "tst"):  # drafts and a verified page come and go: not one column of one kind changes
            (self.sensors / sid / "sensor.json").unlink()
            (self.sensors / sid / "check.txt").unlink(missing_ok=True)
            (self.sensors / sid).rmdir()
        after = {k["kind"]: k["maturity"] for k in self.j("/api/v1/kinds")[1]["kinds"]}
        self.assertEqual(before, after)

    def test_a_unit_row_names_its_models_status(self):
        self.put_units({"T-1": unit("tst"), "V-1": unit("ver", serial="2")})
        by = {u["label"]: u for u in self.j("/api/v1/units")[1]["units"]}
        self.assertEqual((by["T-1"]["sensor_status"], by["T-1"]["sensor_badge"]), ("draft", "unknown"))
        self.assertEqual((by["V-1"]["sensor_status"], by["V-1"]["sensor_badge"]), ("verified", "ok"))
        self.put_units({"G-1": unit("gone")})
        row = self.j("/api/v1/units")[1]["units"][0]
        self.assertEqual((row["sensor_status"], row["sensor_badge"]), (None, None))


class Units(Base):
    def test_units_and_one_unit(self):
        status, body = self.j("/api/v1/units")
        self.assertEqual(status, 200)
        (u,) = body["units"]
        self.assertEqual((u["label"], u["sensor_name"], u["maker"], u["kinds"], u["where"], u["badge"], u["problems"]),
                         ("T-1", "Test tst", "Maker", ["range"], "desk: mine", "ok", []))
        status, one = self.j("/api/v1/units/T-1")
        self.assertEqual(one["record"], unit("tst"))
        self.assertEqual(one["history"], [{"at": "2026-12-15", "where": "desk: mine", "by": "operator"}])
        self.assertEqual(one["calibration"], [{"name": "offset_m", "value": 0.01, "evidence": 0}])

    def test_a_unit_naming_a_removed_sensor_is_listed_with_the_reason(self):
        self.put_units({"T-1": unit("tst"), "GONE-1": unit("removed")})
        rows = {u["label"]: u for u in self.j("/api/v1/units")[1]["units"]}
        self.assertEqual(set(rows), {"T-1", "GONE-1"})
        gone = rows["GONE-1"]
        self.assertEqual((gone["sensor"], gone["sensor_name"], gone["badge"]), ("removed", None, "alert"))
        self.assertTrue(any("'removed'" in p and "no page" in p for p in gone["problems"]), gone["problems"])
        self.assertEqual(rows["T-1"]["problems"], [])
        self.assertEqual(self.j("/api/v1/units/GONE-1")[1]["unit"]["problems"], gone["problems"])
        self.assertEqual(self.j("/api/v1/sensors/tst")[1]["units"], ["T-1"])

    def test_removing_the_page_from_the_folder_marks_its_unit(self):
        (self.sensors / "tst" / "sensor.json").unlink()
        (self.sensors / "tst").rmdir()
        self.assertEqual(self.j("/api/v1/units/T-1")[1]["unit"]["badge"], "alert")

    def test_a_unit_that_fails_the_schema_is_listed_with_the_reason_beside_valid_ones(self):
        broken = unit("tst", status="melting")
        self.put_units({"T-1": unit("tst"), "B-1": broken, "C-1": "not an object"})
        rows = {u["label"]: u for u in self.j("/api/v1/units")[1]["units"]}
        self.assertEqual(set(rows), {"T-1", "B-1", "C-1"})
        self.assertTrue(any("status" in p for p in rows["B-1"]["problems"]))
        self.assertTrue(rows["C-1"]["problems"])
        self.assertEqual(rows["T-1"]["problems"], [])

    def test_search_and_facets(self):
        self.put_page(page("cam", kind="depth_image", maker="Other"))
        self.put_units({"T-1": unit("tst"), "CAM-1": unit("cam", where="on_order", status="unsure", serial="XYZ9")})
        body = self.j("/api/v1/units")[1]
        self.assertEqual(body["facets"], {"kind": {"depth_image": 1, "range": 1}, "maker": {"Maker": 1, "Other": 1}, "where": {"desk": 1, "on_order": 1}, "status": {"ok": 1, "unsure": 1}, "live": {"no_reader": 2}})
        labels = lambda q: [u["label"] for u in self.j("/api/v1/units?" + q)[1]["units"]]
        self.assertEqual(labels("q=xyz9"), ["CAM-1"])
        self.assertEqual(labels("kind=range"), ["T-1"])
        self.assertEqual(labels("where=on_order"), ["CAM-1"])
        self.assertEqual(labels("status=unsure&q=cam"), ["CAM-1"])
        self.assertEqual(labels("q=nothing"), [])
        self.assertEqual(self.j("/api/v1/units?q=nothing")[1]["total"], 2)

    def test_a_label_with_a_slash_or_a_space_is_one_segment(self):
        self.put_units({"A/B 1": unit("tst")})
        self.assertEqual(self.j("/api/v1/units/A%2FB%201")[1]["unit"]["label"], "A/B 1")

    def test_unknown_unit_404(self):
        status, body = self.j("/api/v1/units/NOPE")
        self.assertEqual((status, body["error"]["code"]), (404, "not_found"))

    def test_an_unreadable_units_file_is_a_json_error_with_its_code(self):
        self.put_units("{not json")
        status, body = self.j("/api/v1/units")
        self.assertEqual((status, body["error"]["code"]), (500, "units_unreadable"))
        self.put_units("[]")
        self.assertEqual(self.j("/api/v1/units/X")[1]["error"]["code"], "units_unreadable")
        self.units_file.unlink()
        self.assertEqual(self.j("/api/v1/kinds")[1]["error"]["code"], "units_unreadable")


class SensorsList(Base):
    """GET /sensors: q, kind, status, catalog, sort, dir, limit and offset, the units each model has, the facets and the kind words (additive, contract 1); a call with
    none of them is answered as before."""

    def setUp(self):
        super().setUp()
        self.put_page(page("cam", kind="depth_image", maker="Other", name="Camera", driver="fake"))
        self.put_page(page("zed", kind="image", maker="Maker", name="Zed", status="retired"))
        self.put_page(page("mid", kind="range", maker="Zeta", name="Middle", provides=[{"kind": "range", "id": "r"}, {"kind": "imu", "id": "i"}]))
        self.put_units({"A-1": unit("tst", serial="a1"), "A-2": unit("tst", serial="a2"), "C-1": unit("cam", serial="c1"), "G-1": unit("gone", serial="g1")})

    def ids(self, q=""):
        return [s["id"] for s in self.j("/api/v1/sensors?" + q)[1]["sensors"]]

    def test_a_call_with_none_of_the_new_parameters_lists_every_page_in_the_folders_order(self):
        body = self.j("/api/v1/sensors")[1]
        self.assertEqual(sorted(s["id"] for s in body["sensors"]), ["cam", "mid", "tst", "zed"])
        self.assertEqual((body["total"], body["matched"], body["limit"], body["pages"], body["problems"]), (4, 4, None, 1, []))

    def test_each_model_says_how_many_units_it_has_and_a_unit_of_no_page_counts_for_none(self):
        owned = {s["id"]: s["units"] for s in self.j("/api/v1/sensors")[1]["sensors"]}
        self.assertEqual(owned, {"tst": 2, "cam": 1, "zed": 0, "mid": 0})

    def test_the_list_is_still_answered_when_the_units_file_cannot_be_read(self):
        self.put_units("not json")
        body = self.j("/api/v1/sensors")
        self.assertEqual(body[0], 200)
        self.assertEqual({s["units"] for s in body[1]["sensors"]}, {None})

    def test_q_needs_every_word_in_the_name_maker_id_driver_catalog_or_kind(self):
        self.assertEqual(self.ids("q=camera"), ["cam"])
        self.assertEqual(self.ids("q=zeta+middle"), ["mid"])
        self.assertEqual(self.ids("q=fake"), ["cam"])
        self.assertEqual(self.ids("q=depth"), ["cam"])
        self.assertEqual(self.ids("q=imu"), ["mid"])
        self.assertEqual(sorted(self.ids("q=shared")), ["cam", "mid", "tst", "zed"])
        self.assertEqual(self.ids("q=camera+zeta"), [])

    def test_kind_status_and_catalog_filter_and_compose(self):
        self.assertEqual(self.ids("kind=imu"), ["mid"])
        self.assertEqual(sorted(self.ids("kind=range")), ["mid", "tst"])
        self.assertEqual(self.ids("status=retired"), ["zed"])
        self.assertEqual(self.ids("status=retired&kind=range"), [])
        self.assertEqual(self.ids("catalog=private"), [])
        self.assertEqual(len(self.ids("catalog=shared")), 4)

    def test_sort_by_each_column_and_dir_with_no_value_last_either_way(self):
        self.assertEqual(self.ids("sort=name"), ["cam", "mid", "tst", "zed"])
        self.assertEqual(self.ids("sort=name&dir=desc"), ["zed", "tst", "mid", "cam"])
        self.assertEqual(self.ids("sort=maker"), ["tst", "zed", "cam", "mid"])
        self.assertEqual(self.ids("sort=units&dir=desc"), ["tst", "cam", "mid", "zed"])
        self.assertEqual(self.ids("sort=status"), ["cam", "mid", "tst", "zed"])
        self.assertEqual(self.ids("sort=driver")[0], "cam")
        self.assertEqual(self.ids("sort=driver&dir=desc")[0], "cam")
        self.assertEqual(sorted(self.ids("sort=kind")), ["cam", "mid", "tst", "zed"])
        self.assertEqual(sorted(self.ids("sort=catalog")), ["cam", "mid", "tst", "zed"])
        self.assertEqual(sorted(self.ids("sort=stage")), ["cam", "mid", "tst", "zed"])

    def test_a_sort_or_dir_that_does_not_exist_is_a_400_naming_the_choices(self):
        for q, word in (("sort=colour", "name"), ("sort=name&dir=up", "asc")):
            status, body = self.j("/api/v1/sensors?" + q)
            self.assertEqual((status, body["error"]["code"]), (400, "bad_request"), q)
            self.assertIn(word, body["error"]["message"])

    def test_limit_and_offset_page_the_sorted_list(self):
        for i in range(25):
            self.put_page(page(f"p{i:02d}", name=f"Page {i:02d}"))
        body = self.j("/api/v1/sensors?sort=name&limit=20")[1]
        self.assertEqual((len(body["sensors"]), body["total"], body["matched"], body["limit"], body["offset"], body["page"], body["pages"]), (20, 29, 29, 20, 0, 1, 2))
        second = self.j("/api/v1/sensors?sort=name&limit=20&offset=20")[1]
        self.assertEqual((len(second["sensors"]), second["page"], second["pages"]), (9, 2, 2))
        self.assertEqual(len(self.j("/api/v1/sensors?offset=25")[1]["sensors"]), 4, "20 is the page when only an offset is given")
        self.assertEqual(self.j("/api/v1/sensors?q=nothing&limit=50")[1]["pages"], 1)
        for q in ("limit=10", "limit=abc", "offset=-1", "offset=x"):
            self.assertEqual(self.j("/api/v1/sensors?" + q)[0], 400, q)

    def test_facets_count_every_model_and_facets_matching_each_facet_with_the_other_filters_applied(self):
        body = self.j("/api/v1/sensors")[1]
        self.assertEqual(body["facets"]["status"], {"draft": 3, "retired": 1})
        self.assertEqual(body["facets"]["catalog"], {"shared": 4})
        self.assertEqual(body["facets"]["kind"], {"depth_image": 1, "image": 1, "imu": 1, "range": 2})
        fm = lambda q: self.j("/api/v1/sensors?" + q)[1]["facets_matching"]  # noqa: E731
        self.assertEqual(fm("kind=range")["status"], {"draft": 2, "retired": 0})
        self.assertEqual(fm("kind=range")["kind"], {"depth_image": 1, "image": 1, "imu": 1, "range": 2}, "a facet ignores its own filter")
        self.assertEqual(fm("status=retired")["kind"], {"depth_image": 0, "image": 1, "imu": 0, "range": 0})
        self.assertEqual(fm("q=nothing")["catalog"], {"shared": 0})

    def test_the_maker_is_a_filter_and_a_facet_counted_like_the_others(self):
        self.assertEqual(self.ids("maker=Other"), ["cam"])
        self.assertEqual(sorted(self.ids("maker=Maker")), ["tst", "zed"])
        self.assertEqual(self.ids("maker=Nobody"), [])
        body = self.j("/api/v1/sensors")[1]
        self.assertEqual(body["facets"]["maker"], {"Maker": 2, "Other": 1, "Zeta": 1})
        fm = lambda q: self.j("/api/v1/sensors?" + q)[1]["facets_matching"]  # noqa: E731
        self.assertEqual(fm("maker=Other")["maker"], {"Maker": 2, "Other": 1, "Zeta": 1}, "a facet ignores its own filter")
        self.assertEqual(fm("maker=Other")["status"], {"draft": 1, "retired": 0})
        self.assertEqual(fm("status=retired")["maker"], {"Maker": 1, "Other": 0, "Zeta": 0})

    def test_the_answer_names_each_kinds_short_word_and_icon(self):
        words = self.j("/api/v1/sensors")[1]["kind_words"]
        self.assertEqual(words["depth_image"]["short"], "depth")
        self.assertEqual(set(words), set(api.sensorpage.KIND_TABLE))


class Pictures(Base):
    """GET /sensors/{id}/pictures/{name}: a picture of a page's folder, only one the page names, and the first one's URL on the /units and /sensors rows."""

    PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 20

    def setUp(self):
        super().setUp()
        pic = lambda f: {"view": "front", "file": f, "from": "https://example.org/p", "source": f"https://example.org/{f}", "credit": "© Maker; the manufacturer holds the copyright", "read_at": "2026-12-21"}  # noqa: E731
        self.put_page(page("tst", pictures=[pic("tst-front.png"), pic("tst-back.webp"), pic("tst-top.jpg")]))
        for name, body in (("tst-front.png", self.PNG), ("tst-back.webp", b"RIFF1234WEBP"), ("tst-top.jpg", b"\xff\xd8\xff"), ("secret.png", b"not named by the page")):
            (self.sensors / "tst" / name).write_bytes(body)
        (self.sensors / "outside.png").write_bytes(b"beside the folder")

    def test_a_named_picture_is_served_with_its_type_and_the_pages_extra_files_are_not(self):
        status, headers, body = self.get("/api/v1/sensors/tst/pictures/tst-front.png")
        self.assertEqual((status, headers["Content-Type"], body), (200, "image/png", self.PNG))
        self.assertEqual(self.get("/api/v1/sensors/tst/pictures/tst-back.webp")[1]["Content-Type"], "image/webp")
        self.assertEqual(self.get("/api/v1/sensors/tst/pictures/tst-top.jpg")[1]["Content-Type"], "image/jpeg")
        self.assertEqual(self.get("/api/v1/sensors/tst/pictures/secret.png")[0], 404, "a file the page does not name is not served")

    def test_a_path_never_leaves_the_pages_folder(self):
        for path in ("..%2Foutside.png", "%2e%2e%2foutside.png", "..", "tst-front.png%2f..%2f..%2foutside.png", "%2fetc%2fpasswd", "tst-front.png%00.png", "sensor.json", ".hidden"):
            status, _, body = self.get(f"/api/v1/sensors/tst/pictures/{path}")
            self.assertEqual(status, 404, path)
            self.assertEqual(json.loads(body)["error"]["code"], "not_found")
        self.assertEqual(self.get("/api/v1/sensors/..%2f/pictures/outside.png")[0], 404)
        self.assertEqual(self.get("/api/v1/sensors/nope/pictures/tst-front.png")[0], 404)

    def test_a_symlink_that_leaves_the_folder_is_not_followed(self):
        (self.sensors / "tst" / "tst-front.png").unlink()
        (self.sensors / "tst" / "tst-front.png").symlink_to(self.sensors / "outside.png")
        self.assertEqual(self.get("/api/v1/sensors/tst/pictures/tst-front.png")[0], 404)

    def test_a_named_picture_whose_file_is_gone_is_a_404(self):
        (self.sensors / "tst" / "tst-top.jpg").unlink()
        self.assertEqual(self.get("/api/v1/sensors/tst/pictures/tst-top.jpg")[0], 404)

    def test_a_picture_is_read_with_a_get_only(self):
        req = urllib.request.Request(self.base + "/api/v1/sensors/tst/pictures/tst-front.png", data=b"{}", headers={"Content-Type": "application/json"})
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req)
        self.assertEqual(e.exception.code, 405)

    def test_the_rows_carry_the_urls_relative_to_the_workshops_root_first_one_first(self):
        want = ["api/v1/sensors/tst/pictures/tst-front.png", "api/v1/sensors/tst/pictures/tst-back.webp", "api/v1/sensors/tst/pictures/tst-top.jpg"]
        self.assertEqual(self.j("/api/v1/sensors")[1]["sensors"][0]["pictures"], want)
        self.assertEqual(self.j("/api/v1/units")[1]["units"][0]["pictures"], want)
        self.assertEqual(self.get(self.base_of(want[0]))[0], 200)
        self.assertEqual(self.j("/api/v1/sensors/tst")[1]["pictures"], want)

    def base_of(self, relative):
        return "/" + relative

    def test_a_page_without_pictures_has_an_empty_list_and_a_unit_without_a_page_too(self):
        self.put_page(page("bare"))
        self.put_units({"T-1": unit("tst"), "B-1": unit("bare"), "G-1": unit("gone")})
        rows = {u["label"]: u["pictures"] for u in self.j("/api/v1/units")[1]["units"]}
        self.assertEqual((len(rows["T-1"]), rows["B-1"], rows["G-1"]), (3, [], []))
        self.assertEqual({s["id"]: s["pictures"] for s in self.j("/api/v1/sensors")[1]["sensors"]}["bare"], [])

    def test_the_rows_say_the_first_pictures_ground_cut_when_the_page_names_none_and_null_without_a_picture(self):
        pic = {"view": "front", "file": "tst-front.png", "from": "https://example.org/p", "source": "https://example.org/f", "credit": "© Maker; the manufacturer holds the copyright", "read_at": "2026-12-21"}
        self.put_page(page("dim", pictures=[{**pic, "ground": "dark"}]))
        (self.sensors / "dim" / "tst-front.png").write_bytes(self.PNG)
        self.put_page(page("bare"))
        self.put_units({"T-1": unit("tst"), "D-1": unit("dim"), "B-1": unit("bare"), "G-1": unit("gone")})
        self.assertEqual({u["label"]: u["picture_ground"] for u in self.j("/api/v1/units")[1]["units"]}, {"T-1": "cut", "D-1": "dark", "B-1": None, "G-1": None})
        self.assertEqual({s["id"]: s["picture_ground"] for s in self.j("/api/v1/sensors")[1]["sensors"]}, {"tst": "cut", "dim": "dark", "bare": None})


class RobotPictures(Base):
    """GET /robots/{name}/picture: the picture of a robot this machine's installation registers, by its name only."""

    def start(self, readers=None):
        (self.root / "duck.png").write_bytes(Pictures.PNG)
        workshop = api.Workshop(self.sensors, self.units_file, readers, robot_pictures={"duck": self.root / "duck.png", "lost": self.root / "gone.png"})
        self.server = WorkshopServer(0, workshop)
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        self.base = f"http://127.0.0.1:{self.server.port}"

    def test_a_registered_robots_picture_is_served_with_its_type(self):
        status, headers, body = self.get("/api/v1/robots/duck/picture")
        self.assertEqual((status, headers["Content-Type"], body), (200, "image/png", Pictures.PNG))

    def test_an_unknown_robot_a_path_and_a_file_that_is_gone_are_404(self):
        for name in ("nope", "lost", "..%2funits.json", "duck.png", "%2fetc%2fpasswd"):
            with self.subTest(name):
                status, _, body = self.get(f"/api/v1/robots/{name}/picture")
                self.assertEqual((status, json.loads(body)["error"]["code"]), (404, "not_found"))


class UnitsList(Base):
    """GET /units: sort, dir, limit, offset, matched, facets_matching and the sensor filter (additive, contract 1); a call with none of them is answered as before."""

    def setUp(self):
        super().setUp()
        self.put_page(page("cam", kind="depth_image", maker="Other", name="Camera"))
        self.put_page(page("zed", kind="image", maker="Maker", name="Zed"))
        self.put_units({
            "B-2": unit("cam", serial="b2", where={"shelf": "left"}, since="2026-12-10", status="unsure"),
            "A-1": unit("tst", serial="a1", where={"desk": "mine"}, since="2026-12-12"),
            "C-3": unit("zed", serial="c3", where={"desk": "mine"}, since="2026-12-11", status="broken"),
            "D-4": unit("tst", serial="d4", where="on_order", since="2026-12-13"),
            "E-5": unit("gone", serial="e5", where={"desk": "mine"}, since="2026-12-14"),
        })

    def labels(self, q=""):
        return [u["label"] for u in self.j("/api/v1/units?" + q)[1]["units"]]

    def test_a_call_with_none_of_the_new_parameters_answers_as_before_in_the_files_order(self):
        body = self.j("/api/v1/units")[1]
        self.assertEqual([u["label"] for u in body["units"]], ["B-2", "A-1", "C-3", "D-4", "E-5"])
        self.assertEqual(body["total"], 5)
        self.assertEqual(body["facets"]["status"], {"broken": 1, "ok": 3, "unsure": 1})

    def test_sort_by_each_column_and_dir(self):
        self.assertEqual(self.labels("sort=label"), ["A-1", "B-2", "C-3", "D-4", "E-5"])
        self.assertEqual(self.labels("sort=label&dir=desc"), ["E-5", "D-4", "C-3", "B-2", "A-1"])
        self.assertEqual(self.labels("sort=since"), ["B-2", "C-3", "A-1", "D-4", "E-5"])
        self.assertEqual(self.labels("sort=maker&dir=desc")[:2], ["B-2", "A-1"])  # Other before Maker; the unit with no maker last
        self.assertEqual(self.labels("sort=maker&dir=desc")[-1], "E-5")
        self.assertEqual(self.labels("sort=maker&dir=asc")[-1], "E-5", "a unit with no value is last in both directions")
        self.assertEqual(self.labels("sort=kind")[:2], ["B-2", "C-3"])
        self.assertEqual(self.labels("sort=where")[0], "A-1")
        self.assertEqual(self.labels("sort=status"), ["A-1", "D-4", "B-2", "C-3", "E-5"])  # ok, ok, unsure, broken, problem
        self.assertEqual(self.labels("sort=status&dir=desc")[0], "E-5")
        self.assertEqual(sorted(self.labels("sort=live")), ["A-1", "B-2", "C-3", "D-4", "E-5"])

    def test_sensor_sort_is_the_sensors_name_and_ties_keep_the_label_order(self):
        self.assertEqual(self.labels("sort=sensor"), ["B-2", "A-1", "D-4", "C-3", "E-5"])

    def test_a_sort_or_dir_that_does_not_exist_is_a_400_naming_the_choices(self):
        for q, word in (("sort=colour", "label"), ("sort=label&dir=up", "asc")):
            status, body = self.j("/api/v1/units?" + q)
            self.assertEqual((status, body["error"]["code"]), (400, "bad_request"), q)
            self.assertIn(word, body["error"]["message"])

    def test_limit_and_offset_page_the_sorted_list_and_total_and_matched_stay_whole(self):
        body = self.j("/api/v1/units?sort=label&limit=20&offset=0")[1]
        self.assertEqual((len(body["units"]), body["total"], body["matched"], body["limit"], body["offset"]), (5, 5, 5, 20, 0))
        self.put_units({f"U-{i:03d}": unit("tst", serial=str(i)) for i in range(45)})
        body = self.j("/api/v1/units?sort=label&offset=0")[1]
        self.assertEqual((len(body["units"]), body["matched"], body["limit"]), (20, 45, 20), "20 is the page when only an offset is given")
        self.assertEqual((body["page"], body["pages"]), (1, 3), "45 units at 20 a page is three pages, drawn by the API's count")
        second = self.j("/api/v1/units?sort=label&limit=20&offset=20")[1]
        self.assertEqual((second["page"], second["pages"]), (2, 3))
        self.assertEqual(self.j("/api/v1/units?limit=50&where=nowhere")[1]["pages"], 1, "no match is one empty page")
        self.assertEqual(self.j("/api/v1/units")[1]["pages"], 1)
        self.assertEqual([u["label"] for u in second["units"]][:2], ["U-020", "U-021"])
        last = self.j("/api/v1/units?sort=label&limit=20&offset=40")[1]
        self.assertEqual([u["label"] for u in last["units"]], [f"U-{i:03d}" for i in range(40, 45)])
        self.assertEqual(len(self.j("/api/v1/units?limit=50")[1]["units"]), 45)
        self.assertEqual(self.j("/api/v1/units?limit=100&offset=50")[1]["units"], [])
        self.assertEqual(self.j("/api/v1/units?offset=44&sort=label")[1]["units"][0]["label"], "U-044")

    def test_limit_is_20_50_or_100_and_offset_a_number_not_below_0(self):
        for q in ("limit=10", "limit=abc", "limit=101", "offset=-1", "offset=x", "limit=-20"):
            status, body = self.j("/api/v1/units?" + q)
            self.assertEqual((status, body["error"]["code"]), (400, "bad_request"), q)

    def test_matched_is_the_count_after_the_filters_and_before_the_page(self):
        self.assertEqual(self.j("/api/v1/units")[1]["matched"], 5)
        self.assertEqual(self.j("/api/v1/units?where=desk")[1]["matched"], 3)
        body = self.j("/api/v1/units?where=desk&limit=20&offset=2")[1]
        self.assertEqual((body["matched"], body["total"], len(body["units"])), (3, 5, 1))
        self.assertEqual(self.j("/api/v1/units?q=nothing")[1]["matched"], 0)

    def test_the_sensor_filter_keeps_the_units_of_one_sensor_and_composes_with_the_others(self):
        self.assertEqual(self.labels("sensor=tst"), ["A-1", "D-4"])
        self.assertEqual(self.labels("sensor=tst&where=desk"), ["A-1"])
        self.assertEqual(self.labels("sensor=gone"), ["E-5"])
        self.assertEqual(self.labels("sensor=nope"), [])
        self.assertEqual(self.j("/api/v1/units?sensor=tst")[1]["facets"]["status"], {"broken": 1, "ok": 3, "unsure": 1}, "facets count every unit, as before")

    def test_facets_matching_counts_each_facet_with_the_other_filters_applied(self):
        fm = lambda q="": self.j("/api/v1/units?" + q)[1]["facets_matching"]
        self.assertEqual(fm()["where"], {"desk": 3, "on_order": 1, "shelf": 1})
        # the kind facet ignores the kind filter, so a chip shows what clicking it gives; the others narrow it
        self.assertEqual(fm("kind=range&where=desk")["kind"], {"depth_image": 0, "image": 1, "range": 1})
        self.assertEqual(fm("kind=range&where=desk")["where"], {"desk": 1, "on_order": 1, "shelf": 0})
        self.assertEqual(fm("status=ok")["maker"], {"Maker": 2, "Other": 0})
        self.assertEqual(fm("q=a-1")["status"], {"broken": 0, "ok": 1, "problem": 0, "unsure": 0})
        self.assertEqual(fm("sensor=tst")["kind"], {"depth_image": 0, "image": 0, "range": 2})

    def test_a_value_that_would_give_none_is_still_listed_with_a_count_of_0(self):
        self.assertEqual(set(self.j("/api/v1/units?q=nothing")[1]["facets_matching"]["kind"]), {"depth_image", "image", "range"})

    def test_the_problem_status_is_a_filter_and_a_count_of_units_that_have_one(self):
        self.assertEqual(self.labels("status=problem"), ["E-5"])
        self.assertEqual(self.j("/api/v1/units")[1]["facets_matching"]["status"]["problem"], 1)

    def test_the_live_word_is_a_filter_and_a_count_from_the_cached_probe(self):
        self.assertEqual(self.labels("live=no_reader"), ["B-2", "A-1", "C-3", "D-4", "E-5"])
        self.assertEqual(self.labels("live=stale"), [])
        body = self.j("/api/v1/units")[1]
        self.assertEqual(body["facets"]["live"], {"no_reader": 5})
        self.assertEqual(body["facets_matching"]["live"], {"no_reader": 5})
        self.assertEqual(self.j("/api/v1/units?live=stale&kind=range")[1]["facets_matching"]["live"], {"no_reader": 2}, "the live facet ignores its own filter and takes the others")
        self.assertEqual(self.j("/api/v1/units?kind=range")[1]["facets_matching"]["kind"], {"depth_image": 1, "image": 1, "range": 2})

    def test_the_answer_names_each_kinds_short_word_and_icon(self):
        words = self.j("/api/v1/units")[1]["kind_words"]
        self.assertEqual(words["depth_image"]["short"], "depth")
        self.assertTrue(words["scan2d"]["icon"].startswith("M"))
        self.assertEqual(set(words), set(api.sensorpage.KIND_TABLE))


class LiveColumn(Base):
    """The Live column of /units: the readers are asked in the background, every few seconds, and a request reads the last answer (it never waits for a reader)."""

    def setUp(self):
        super().setUp()
        self.up = FakeReader()  # its one device has the serial F1 and the firmware "1"
        self.addCleanup(lambda: (self.up.shutdown(), self.up.server_close()))
        self.down = ("127.0.0.1", self.closed_port())
        self.put_units({"UP-1": unit("tst", serial="F1"), "OLD-1": unit("tst", serial="F1", firmware="0"), "NONE-1": unit("tst", serial="nobody"), "BARE-1": unit("tst", serial=None)})

    @staticmethod
    def closed_port():
        import socket

        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    def workshop(self, readers, every=0.05):
        w = api.Workshop(self.sensors, self.units_file, readers, live_every=every)
        self.addCleanup(w.close)
        return w

    def live(self, w):
        return {u["label"]: u["live"] for u in w.units_list()["units"]}

    def wait_for(self, w, want, seconds=5):
        import time

        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self.live(w) == want:
                return
            time.sleep(0.02)
        self.assertEqual(self.live(w), want)

    def test_before_the_first_check_a_unit_is_not_checked_yet_and_says_so(self):
        w = self.workshop({"up": ("127.0.0.1", self.up.port)})
        body = w.units_list()
        self.assertEqual({u["live"] for u in body["units"]}, {None})
        self.assertEqual((body["checked_at"], body["checked_age_s"]), (None, None))

    def test_a_reader_that_has_the_serial_is_live_and_a_record_that_differs_from_its_device_is_stale(self):
        w = self.workshop({"up": ("127.0.0.1", self.up.port)})
        w.live_check()
        self.assertEqual(self.live(w), {"UP-1": "live", "OLD-1": "stale", "NONE-1": "no_reader", "BARE-1": "no_reader"})
        body = w.units_list()
        self.assertRegex(body["checked_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertTrue(0 <= body["checked_age_s"] < 5)
        self.assertEqual({u["checked_at"] for u in body["units"]}, {body["checked_at"]})

    def test_the_live_filter_and_the_live_counts_follow_the_last_check(self):
        w = self.workshop({"up": ("127.0.0.1", self.up.port)})
        self.assertEqual((w.units_list()["facets"]["live"], w.units_list({"live": "live"})["units"]), ({}, []), "nothing is counted before the first check")
        w.live_check()
        body = w.units_list()
        self.assertEqual(body["facets"]["live"], {"live": 1, "stale": 1, "no_reader": 2})
        self.assertEqual(body["facets_matching"]["live"], {"live": 1, "stale": 1, "no_reader": 2})
        self.assertEqual([u["label"] for u in w.units_list({"live": "stale"})["units"]], ["OLD-1"])
        self.assertEqual([u["label"] for u in w.units_list({"live": "no_reader"})["units"]], ["NONE-1", "BARE-1"])
        narrowed = w.units_list({"live": "stale", "q": "nobody"})
        self.assertEqual((narrowed["matched"], narrowed["facets_matching"]["live"]), (0, {"live": 0, "stale": 0, "no_reader": 1}))

    def test_a_reader_that_does_not_answer_makes_a_unit_no_other_reader_has_offline_not_no_reader(self):
        w = self.workshop({"up": ("127.0.0.1", self.up.port), "down": self.down})
        w.live_check()
        self.assertEqual(self.live(w), {"UP-1": "live", "OLD-1": "stale", "NONE-1": "offline", "BARE-1": "no_reader"})

    def test_only_a_reader_that_is_down_is_offline_for_every_unit_with_a_serial(self):
        w = self.workshop({"down": self.down})
        w.live_check()
        self.assertEqual(self.live(w), {"UP-1": "offline", "OLD-1": "offline", "NONE-1": "offline", "BARE-1": "no_reader"})

    def test_with_no_reader_configured_every_unit_is_no_reader_and_nothing_is_checked(self):
        w = self.workshop({})
        self.assertEqual(set(self.live(w).values()), {"no_reader"})
        self.assertIsNone(w.units_list()["checked_at"])
        w.start_live()
        self.assertIsNone(w._live_thread, "no reader, no thread")

    def test_the_background_check_follows_a_reader_going_down_and_stops_with_the_workshop(self):
        w = self.workshop({"up": ("127.0.0.1", self.up.port)})
        w.start_live()
        self.assertTrue(w._live_thread.is_alive())
        self.wait_for(w, {"UP-1": "live", "OLD-1": "stale", "NONE-1": "no_reader", "BARE-1": "no_reader"})
        self.up.shutdown()
        self.up.server_close()
        self.wait_for(w, {"UP-1": "offline", "OLD-1": "offline", "NONE-1": "offline", "BARE-1": "no_reader"})
        thread = w._live_thread
        w.close()
        self.assertFalse(thread.is_alive())

    def test_a_request_does_not_wait_for_a_reader(self):
        import time

        w = self.workshop({"slow": ("127.0.0.1", self.closed_port())}, every=60)
        w.start_live()
        started = time.monotonic()
        w.units_list()
        self.assertLess(time.monotonic() - started, 0.5)

    def test_the_http_answer_has_it_and_the_server_starts_and_stops_the_check(self):
        w = self.workshop({"up": ("127.0.0.1", self.up.port)})
        server = WorkshopServer(0, w)
        thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close()))
        import time

        end = time.monotonic() + 5
        while time.monotonic() < end and w.units_list()["checked_at"] is None:
            time.sleep(0.02)
        req = urllib.request.urlopen(f"http://127.0.0.1:{server.port}/api/v1/units?sort=live")
        body = json.load(req)
        self.assertEqual([u["live"] for u in body["units"]][:2], ["live", "stale"])
        server.shutdown()
        server.server_close()
        self.assertFalse(w._live_thread.is_alive())


class Kinds(Base):
    def test_every_kind_of_the_vocabulary_with_its_models_and_units(self):
        status, body = self.j("/api/v1/kinds")
        self.assertEqual(status, 200)
        by = {k["kind"]: k for k in body["kinds"]}
        self.assertEqual(set(by), set(api.sensorpage.SENSOR_KINDS))
        self.assertEqual([m["id"] for m in by["range"]["models"]], ["tst"])
        self.assertEqual([u["label"] for u in by["range"]["units"]], ["T-1"])
        self.assertEqual(by["gyro"]["models"], [])
        for k in by.values():
            self.assertEqual(set(k["maturity"]), {"live", "recorded", "simulated", "benched"})
            for col in k["maturity"].values():
                self.assertIn(col["value"], (True, False, None))
                self.assertTrue(col["why"])
            self.assertIs(k["maturity"]["recorded"]["value"], False)
            self.assertIs(k["maturity"]["simulated"]["value"], False)

    def test_each_kind_has_its_short_word_icon_and_counts_of_models_verified_ones_and_units(self):
        self.put_page(page("v1", status="verified", verified={"at": "2026-12-20", "by": "T", "check": "check.txt", "differences": []}))
        (self.sensors / "v1" / "check.txt").write_text("{}")
        by = {k["kind"]: k for k in self.j("/api/v1/kinds")[1]["kinds"]}
        self.assertEqual((by["depth_image"]["short"], by["depth_image"]["icon"]), ("depth", api.sensorpage.KIND_TABLE["depth_image"]["icon"]))
        self.assertEqual(by["range"]["counts"], {"models": 2, "verified": 1, "units": 1})
        self.assertEqual(by["gyro"]["counts"], {"models": 0, "verified": 0, "units": 0})

    def test_owned_keeps_the_kinds_with_a_unit(self):
        self.assertEqual([k["kind"] for k in self.j("/api/v1/kinds?owned=1")[1]["kinds"]], ["range"])

    def test_the_maturity_is_the_kind_tables_and_a_reader_offering_a_stream_is_a_separate_line(self):
        by = {k["kind"]: k for k in self.j("/api/v1/kinds")[1]["kinds"]}
        self.assertEqual({v["maturity"]["live"]["value"] for k, v in by.items() if k in ("depth_image", "image", "detections", "scan2d", "imu", "odometry", "range", "colour", "touch")}, {True})
        self.assertEqual({v["maturity"]["live"]["value"] for k, v in by.items() if k not in ("depth_image", "image", "detections", "scan2d", "imu", "odometry", "range", "colour", "touch")}, {False})
        self.assertEqual(by["range"]["maturity"], api.sensorpage.KIND_TABLE["range"]["maturity"])
        self.assertEqual(by["depth_image"]["offered_now"]["value"], None)  # unknown with no reader: not the kind's maturity
        self.assertIn("no reader configured", by["range"]["offered_now"]["why"])

    def test_benched_is_the_tables_and_a_folder_of_bench_files_does_not_change_it(self):
        (self.sensors / "benches" / "colour").mkdir(parents=True)
        (self.sensors / "benches" / "colour" / "sweep.json").write_text("{}")  # the repository's test checks the table against its own folder
        by = {k["kind"]: k["maturity"]["benched"] for k in self.j("/api/v1/kinds")[1]["kinds"]}
        self.assertIs(by["colour"]["value"], False)
        self.assertEqual(by["colour"]["why"], api.sensorpage.KIND_TABLE["colour"]["maturity"]["benched"]["why"])
        self.assertIs(by["range"]["value"], True)      # the table's: the repository holds sensors/benches/range/ev3-us-distance.json
        self.assertEqual(by["range"]["why"], api.sensorpage.KIND_TABLE["range"]["maturity"]["benched"]["why"])

    def test_every_kind_has_its_meaning_and_its_parts_from_the_table_and_the_api_gives_them(self):
        by = {k["kind"]: k for k in self.j("/api/v1/kinds")[1]["kinds"]}
        self.assertEqual(set(by), set(api.sensorpage.KIND_TABLE))
        self.assertEqual(len(by), 12)
        for kind, k in by.items():
            self.assertEqual(k["meaning"], api.sensorpage.KIND_TABLE[kind]["meaning"])
            self.assertEqual(set(k["parts"]), {"message", "viewer_panel", "simulator_adapter", "benches", "conformance_test"})
            self.assertTrue(all(p["state"] in ("built", "not built") for p in k["parts"].values()), kind)
        self.assertFalse(by["touch"]["in_runfile"] or by["detections"]["in_runfile"])
        self.assertEqual(by["gyro"]["parts"]["simulator_adapter"]["state"], "not built")

    def test_the_workshops_copy_of_the_table_is_well_formed(self):
        for kind, k in api.sensorpage.KIND_TABLE.items():
            self.assertTrue(k["meaning"] and "\n" not in k["meaning"], kind)
            self.assertEqual(set(k["maturity"]), {"live", "recorded", "simulated", "benched"})


class Discover(Base):
    def test_it_says_when_it_looked_and_how_many_readers_answered(self):
        body = self.j("/api/v1/discover")[1]
        self.assertRegex(body["checked_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual((body["readers_answered"], body["readers_total"]), (0, 0))
        up, down = FakeReader(), FakeReader()
        port = down.port
        down.shutdown()
        down.server_close()
        self.addCleanup(up.server_close)
        self.addCleanup(up.shutdown)
        self.start({"up": ("127.0.0.1", up.port), "gone": ("127.0.0.1", port)})
        body = self.j("/api/v1/discover")[1]
        self.assertEqual((body["readers_answered"], body["readers_total"]), (1, 2))
        self.assertEqual(sum(r["reachable"] for r in body["readers"]), body["readers_answered"])

    def test_found_by_kind_is_one_word_from_the_readers_own_sentence(self):
        for text, word in (("found as a candidate because its USB-serial bridge has the ids 10C4:EA60: a filter", "usb"), ("its port was named, not found by USB ids: what it is", "named"),
                           ("named by the address it was started with (--serial)", "named"), ("something a later driver says", "other")):
            self.assertEqual(api.found_by_kind(text), word, text)


class Drivers(Base):
    def test_no_reader_is_said_so(self):
        body = self.j("/api/v1/drivers")[1]
        self.assertEqual((body["configured"], body["readers"]), (False, []))
        self.assertIn("no reader configured", body["note"])
        self.assertNotIn("installed", body)  # the Workshop looks at none of its own environment: the drivers are each reader's
        self.assertIn("the drivers are the reader's", body["note"])

    def test_a_reader_is_asked_hello_and_devices(self):
        reader = FakeReader()
        self.addCleanup(reader.server_close)
        self.addCleanup(reader.shutdown)
        self.start({"desk": ("127.0.0.1", reader.port)})
        (r,) = self.j("/api/v1/drivers")[1]["readers"]
        self.assertEqual((r["name"], r["reachable"], r["hello"]["contract"], r["kinds"]), ("desk", True, 1, ["depth_image"]))
        self.assertEqual(r["devices"][0]["identity"]["serial"], "F1")
        self.assertIsNone(r["drivers"])  # this fake reader has no drivers.list: an older reader, said so and not guessed at
        self.assertIn("did not list its drivers", r["drivers_why"])

    def test_the_summary_counts_the_readers_the_ones_that_answered_and_the_ones_that_did_not(self):
        self.assertEqual(self.j("/api/v1/drivers")[1]["summary"], {"readers": 0, "answered": 0, "not_answering": 0, "devices": 0})
        up, down = FakeReader(), FakeReader()
        port = down.port
        down.shutdown()
        down.server_close()
        for r in (up,):
            self.addCleanup(r.server_close)
            self.addCleanup(r.shutdown)
        self.start({"up": ("127.0.0.1", up.port), "gone": ("127.0.0.1", port)})
        self.assertEqual(self.j("/api/v1/drivers")[1]["summary"], {"readers": 2, "answered": 1, "not_answering": 1, "devices": 1})  # the one device is the reader that answered's

    def test_a_reader_that_is_down_is_listed_unreachable_with_the_reason(self):
        reader = FakeReader()
        port = reader.port
        reader.shutdown()
        reader.server_close()
        self.start({"gone": ("127.0.0.1", port)})
        (r,) = self.j("/api/v1/drivers")[1]["readers"]
        self.assertEqual((r["name"], r["reachable"]), ("gone", False))
        self.assertTrue(r["why"])

    def test_the_kinds_have_their_short_words_and_icons_as_inventory_has_them(self):
        body = self.j("/api/v1/drivers")[1]
        self.assertEqual(body["kind_words"], self.j("/api/v1/units")[1]["kind_words"])
        self.assertTrue(all(set(w) == {"short", "icon"} for w in body["kind_words"].values()) and body["kind_words"])

    def test_the_workshop_never_imports_outpost_sensor(self):
        self.j("/api/v1/drivers")
        self.j("/api/v1/kinds")
        self.assertNotIn("outpost_sensor", sys.modules)


class Rules(Base):
    def test_loopback_only(self):
        for host in ("0.0.0.0", "192.168.1.5", "example.com"):
            with self.assertRaisesRegex(ValueError, "loopback"):
                WorkshopServer(0, api.Workshop(self.sensors, self.units_file), host)
        self.assertEqual(self.server.server_address[0], "127.0.0.1")

    def test_no_default_port(self):
        for bad in (None, -1, 70000, "80", True):
            with self.assertRaises(ValueError):
                WorkshopServer(bad, api.Workshop(self.sensors, self.units_file))
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as e:
            cli.main(["serve", "--units", str(self.units_file)])
        self.assertEqual(e.exception.code, 2)

    def test_port_zero_prints_the_chosen_one(self):
        self.assertGreater(self.server.port, 0)

    def test_the_command_refuses_a_non_loopback_host_and_missing_inputs(self):
        for argv in (["--host", "0.0.0.0", "--units", str(self.units_file), "--sensors", str(self.sensors), "--state", str(self.root / "st")],
                     ["--units", str(self.root / "nope.json"), "--sensors", str(self.sensors), "--state", str(self.root / "st")],
                     ["--units", str(self.units_file), "--sensors", str(self.root / "nope"), "--state", str(self.root / "st")],
                     ["--units", str(self.units_file), "--sensors", str(self.sensors), "--state", str(self.units_file)],
                     ["--units", str(self.units_file), "--sensors", str(self.sensors), "--state", str(self.root / "st"), "--reader", "r=127.0.0.1:4"],
                     ["--units", str(self.units_file), "--sensors", str(self.sensors), "--state", str(self.root / "st"), "--installation", str(self.root / "nope.json")]):
            err = io.StringIO()
            with redirect_stderr(err):
                self.assertEqual(cli.main(["serve", "--port", "0", *argv]), 2, argv)
            self.assertIn("outpost-workshop:", err.getvalue())

    def test_the_old_reader_flag_is_refused_and_says_where_readers_come_from(self):
        err = io.StringIO()
        with redirect_stderr(err):
            code = cli.main(["serve", "--port", "0", "--units", str(self.units_file), "--sensors", str(self.sensors), "--state", str(self.root / "st"), "--reader", "r=127.0.0.1:4/5/6"])
        self.assertEqual(code, 2)
        self.assertIn("installation file (`readers`", err.getvalue())

    def test_a_foreign_host_header_is_refused(self):
        status, _, body = self.get("/api/v1/sensors", {"Host": "evil.example:80"})
        self.assertEqual((status, json.loads(body)["error"]["code"]), (403, "bad_host"))

    def test_unknown_routes_404_in_json(self):
        for path in ("/api/v1/nope", "/api/v1", "/api/v1/sensors/a/b", "/nope", "/web/nope.js", "/web/../api.py", "/lib/evidence.js", "/lib/vendor/renderers/x.js", "/lib/tests/test_tokens.py", "/lib/viewer/nope.js", "/lib/../../../etc/passwd"):
            status, headers, body = self.get(path)
            self.assertEqual(status, 404, path)
            self.assertEqual(json.loads(body)["error"]["code"], "not_found", path)
            self.assertIn("application/json", headers["Content-Type"])

    def test_other_methods_are_405_in_json(self):
        for method, path in (("PUT", "/api/v1/units"), ("DELETE", "/api/v1/units"), ("PATCH", "/api/v1/units"), ("POST", "/api/v1/kinds"), ("POST", "/api/v1/units/T-1"),
                             ("POST", "/units/T-1")):
            req = urllib.request.Request(self.base + path, method=method, data=b"{}", headers={"Content-Type": "application/json"})
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(req)
            self.assertEqual(e.exception.code, 405)
            self.assertEqual(json.loads(e.exception.read())["error"]["code"], "method_not_allowed")

    def test_an_internal_fault_is_a_json_500_with_an_id(self):
        self.server.workshop.drivers = lambda: 1 / 0
        with self.assertLogs("outpost_workshop", "ERROR"):
            status, body = self.j("/api/v1/drivers")
        self.assertEqual((status, body["error"]["code"]), (500, "internal"))
        self.assertRegex(body["error"]["message"], r"log id [0-9a-f]{8}")

    def test_the_contract_number_is_a_header(self):
        self.assertEqual(self.get("/api/v1/sensors")[1]["X-Workshop-Contract"], "1")

    def test_pages_and_their_files_are_served_and_libs_web_only_by_allowlist(self):
        for path, needle in (("/", b"inventory.js"), ("/sensors", b"sensors.js"), ("/sensors/d435", b"sensor.js"), ("/units/T-1", b"unit.js"), ("/drivers", b"drivers.js"), ("/learn", b"learn.js")):
            status, headers, body = self.get(path)
            self.assertEqual(status, 200, path)
            self.assertIn(needle, body)
            self.assertIn(b'href="lib/tokens.css"', body)
        for path in ("/web/common.js", "/web/style.css", "/lib/tokens.css", "/lib/ui.css", "/lib/status.js", "/lib/brand.js", "/lib/provenance.js", "/lib/fonts/fonts.css"):
            self.assertEqual(self.get(path)[0], 200, path)

    def test_lib_serves_the_extensions_a_page_needs_and_not_the_readmes_and_licences_beside_them(self):
        for path in ("/lib/vendor/npm/README.md", "/lib/vendor/npm/LICENSE-protobufjs.txt", "/lib/viewer/CONTRACT.md", "/lib/viewer/standalone.html", "/lib/fonts/OFL-IBMPlex.txt"):
            self.assertEqual(self.get(path)[0], 404, path)
        for path in ("/lib/viewer/viewer.js", "/lib/viewer/viewer.css", "/lib/vendor/npm/protobufjs@7.5.4/ext/descriptor/+esm", "/lib/fonts/IBMPlexSans-latin.woff2"):
            self.assertEqual(self.get(path)[0], 200, path)
        self.assertEqual(self.get("/lib/fonts/IBMPlexSans-latin.woff2")[1]["Content-Type"], "font/woff2")


class Imports(unittest.TestCase):
    def test_the_app_imports_only_the_standard_library_runfile_and_itself(self):
        std = set(sys.stdlib_module_names) | {"runfile", "outpost_modelgate", "worlds"}  # runfile: the lab's installation file (integration step a; scripts/check_boundaries.py keeps its truth modules out); outpost_modelgate: the model tools' gateway (RFC-0055), which imports nothing of the lab
        for f in sorted((HERE.parent / "src" / "outpost_workshop").glob("*.py")):
            for node in ast.walk(ast.parse(f.read_text())):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) and node.level == 0 else []
                # learning: a job's rules and its refusals (RFC-0059 section 6; the operator's yes, 2026-12-28), in launch.py alone; never the approval or the import
                if f.name == "launch.py" and isinstance(node, ast.ImportFrom) and (node.module, [a.name for a in node.names]) in (("learning", ["job"]), ("learning.errors", ["Refused"])):
                    continue
                for n in names:
                    # mcp: the read-only MCP server's SDK (the operator's decision of 2026-12-23), in its one file and imported by no other
                    self.assertIn(n.split(".")[0], std | ({"mcp"} if f.name == "mcp_server.py" else set()), f"{f.name} imports {n}")


if __name__ == "__main__":
    unittest.main()
