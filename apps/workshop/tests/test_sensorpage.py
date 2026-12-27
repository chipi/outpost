import ast
import copy
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from outpost_workshop import sensorpage as sp

SENSORS = Path(__file__).resolve().parents[3] / "sensors"


def page(**over):
    p = {"sensor_version": 1, "revision": 1, "id": "tst", "name": "Test", "maker": "Maker", "status": "draft",
         "provides": [{"kind": "range", "id": "range"}],
         "documents": [{"title": "T", "kind": "datasheet", "url": "https://x", "read_at": "2026-12-16", "archive": False}],
         "facts": {"f": {"value": 1, "unit": "m", "source": "https://x", "quote": "one", "read_at": "2026-12-16", "official": True}},
         "pictures": [], "sim": {},
         "settings": {"navigator": {}, "driver": {}, "sim.mujoco": {"n": {"value": None, "evidence": [], "why": "not fitted"}}}}
    p.update(over)
    return p


def write(root: Path, folder: str, raw) -> None:
    (root / folder).mkdir()
    (root / folder / "sensor.json").write_text(json.dumps(raw))


class RealPages(unittest.TestCase):
    def test_every_page_of_the_folder_validates(self):
        folders = sorted(p.name for p in SENSORS.iterdir() if p.is_dir() and p.name != "benches")
        self.assertTrue(folders)
        for sid in folders:
            self.assertEqual(sp.load_sensor(SENSORS / sid / "sensor.json")["id"], sid)

    def test_catalog_of_the_folder(self):
        # read from the folder, not listed here: a page added by a reviewed change needs no edit of this test
        self.assertEqual(set(sp.catalog(SENSORS)), {p.name for p in SENSORS.iterdir() if p.is_dir() and p.name != "benches"})

    def test_the_pages_status_is_the_repositorys_own_claim_and_a_verified_one_holds_its_check(self):
        for sid, raw in sp.catalog(SENSORS).items():
            self.assertIn(raw["status"], sp.STATUSES, sid)
            self.assertEqual("verified" in raw, raw["status"] == "verified", sid)

    def test_every_fact_has_its_source(self):
        for raw in sp.catalog(SENSORS).values():
            for name, f in raw["facts"].items():
                self.assertTrue(f["source"].startswith("https://") and f["quote"] and f["official"] is True, name)


def picture(**over):
    p = {"view": "front", "file": "tst-front.webp", "from": "https://example.org/product", "source": "https://example.org/product.webp",
         "credit": "© Maker; the manufacturer holds the copyright", "read_at": "2026-12-21"}
    p.update(over)
    return p


class Pictures(unittest.TestCase):
    """A picture is the maker's own product image, credited: where it was read, the image's own URL, whose it is and when it was read (additive to RFC-0043's `pictures`)."""

    def test_a_picture_with_its_source_credit_and_date_validates_and_dims_are_optional(self):
        sp.validate_sensor(page(pictures=[picture(), picture(file="b.png", dims_mm=[10, 20])]))

    def test_a_ground_is_optional_and_one_of_the_three(self):
        for ground in sp.PICTURE_GROUNDS:
            sp.validate_sensor(page(pictures=[picture(ground=ground)]))
        for bad in ("teal", "", None, ["dark"]):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "ground"):
                sp.validate_sensor(page(pictures=[picture(ground=bad)]))

    def test_each_part_of_a_picture_is_named_when_missing_or_wrong(self):
        for k in ("view", "file", "from", "source", "credit", "read_at"):
            raw = picture()
            del raw[k]
            with self.assertRaisesRegex(ValueError, rf"sensor.pictures\[0\]: {k} is required"):
                sp.validate_sensor(page(pictures=[raw]))
        for k, bad, text in (("source", "http://example.org/x.webp", "https"), ("source", "javascript:alert(1)", "https"), ("from", "data:text/html,x", "https"),
                             ("read_at", "yesterday", "read_at"), ("credit", "", "credit"), ("file", "", "file")):
            with self.subTest(k=k, bad=bad), self.assertRaisesRegex(ValueError, text):
                sp.validate_sensor(page(pictures=[picture(**{k: bad})]))

    def test_a_file_name_is_one_plain_name_never_a_path(self):
        for bad in ("../x.webp", "a/b.webp", ".hidden.webp", "x.exe", "x.svg", "x y.webp", "..", "x.webp/"):
            with self.subTest(bad), self.assertRaisesRegex(ValueError, "file"):
                sp.validate_sensor(page(pictures=[picture(file=bad)]))

    def test_load_wants_the_file_in_the_pages_folder_and_a_credit_that_names_the_copyright(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
            root = Path(d)
            write(root, "tst", page(pictures=[picture()]))
            with self.assertRaisesRegex(ValueError, r"pictures\[0\]\.file.*tst-front.webp.*not a file"):
                sp.load_sensor(root / "tst" / "sensor.json")
            (root / "tst" / "tst-front.webp").write_bytes(b"RIFF")
            self.assertEqual(sp.load_sensor(root / "tst" / "sensor.json")["pictures"][0]["file"], "tst-front.webp")

    def test_every_picture_of_the_repositorys_pages_is_credited_and_small(self):
        for sid, raw in sp.catalog(SENSORS).items():
            for pic in raw["pictures"]:
                self.assertTrue(pic["credit"].startswith("©") and "holds the copyright" in pic["credit"], (sid, pic["credit"]))
                self.assertLess((SENSORS / sid / pic["file"]).stat().st_size, 40_000, f"{sid}/{pic['file']} is a thumbnail, not a download")


class Fields(unittest.TestCase):
    def test_minimal_page_validates(self):
        sp.validate_sensor(page())

    def test_each_required_field_is_named_when_missing(self):
        for k in sp.REQUIRED:
            raw = page()
            del raw[k]
            with self.assertRaisesRegex(ValueError, rf"sensor: {k} is required"):
                sp.validate_sensor(raw)

    def test_driver_and_match_are_optional_and_validated(self):
        sp.validate_sensor(page())
        sp.validate_sensor(page(driver="uvc", match={"model": "Logi*"}))
        sp.validate_sensor(page(driver="realsense", match={"model": "RealSense D435F", "usb": {"vid": "8086", "pid": "0b07"}}))
        sp.validate_sensor(page(driver="x", match={"model": "m", "usb": {"pid": "0B07"}}))

    def test_status_is_required_and_one_of_three(self):
        raw = page()
        del raw["status"]
        with self.assertRaisesRegex(ValueError, "sensor: status is required"):
            sp.validate_sensor(raw)
        for good in ("draft", "retired"):
            sp.validate_sensor(page(status=good))
        for bad in ("Draft", "known to work", "", None, 1, ["draft"]):
            with self.subTest(bad), self.assertRaisesRegex(ValueError, r"sensor\.status must be one of draft, verified, retired"):
                sp.validate_sensor(page(status=bad))

    def test_verified_belongs_to_a_verified_page_only(self):
        ok = {"at": "2026-12-18", "by": "operator", "check": "check.txt"}
        sp.validate_sensor(page(status="verified", verified=ok))
        for status in ("draft", "retired"):
            with self.assertRaisesRegex(ValueError, r"sensor\.verified is the record of the check.*status is '%s', verified is given" % status):
                sp.validate_sensor(page(status=status, verified=ok))
        with self.assertRaisesRegex(ValueError, r"status is 'verified', verified is missing"):
            sp.validate_sensor(page(status="verified"))

    def test_verified_record_is_checked(self):
        ok = {"at": "2026-12-18", "by": "operator", "check": "check.txt"}
        for bad, message in (
            ({k: v for k, v in ok.items() if k != "check"}, r"sensor\.verified: check is required"),
            ({k: v for k, v in ok.items() if k != "at"}, r"sensor\.verified: at is required"),
            ({k: v for k, v in ok.items() if k != "by"}, r"sensor\.verified: by is required"),
            ({**ok, "at": "2026"}, r"sensor\.verified\.at"),
            ({**ok, "by": " "}, r"sensor\.verified\.by must be a non-empty string"),
            ({**ok, "check": "../check.txt"}, r"verified\.check must be a file name in the page's folder"),
            ({**ok, "check": "sub/check.txt"}, r"verified\.check must be a file name in the page's folder"),
            ({**ok, "check": "/etc/passwd"}, r"verified\.check must be a file name in the page's folder"),
            ({**ok, "check": ".."}, r"verified\.check must be a file name in the page's folder"),
            ({**ok, "serial": "123"}, r"unknown fields \['serial'\]"),
            ("check.txt", r"sensor\.verified must be an object"),
        ):
            with self.subTest(bad), self.assertRaisesRegex(ValueError, message):
                sp.validate_sensor(page(status="verified", verified=bad))

    def test_load_wants_the_check_file_in_the_pages_folder(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
            raw = page(status="verified", verified={"at": "2026-12-18", "by": "operator", "check": "check.txt"})
            write(Path(d), "tst", raw)
            with self.assertRaisesRegex(ValueError, r"verified\.check names 'check.txt', which is not a file in the page's folder"):
                sp.load_sensor(Path(d) / "tst" / "sensor.json")
            (Path(d) / "tst" / "check.txt").write_text("range: ok\n")
            self.assertEqual(sp.load_sensor(Path(d) / "tst" / "sensor.json")["status"], "verified")

    def test_bad_driver_refused(self):
        for bad in ("", "Real Sense", 3, None):
            with self.assertRaisesRegex(ValueError, "sensor.driver must be a driver id"):
                sp.validate_sensor(page(driver=bad))

    def test_match_needs_a_driver(self):
        with self.assertRaisesRegex(ValueError, "names its driver"):
            sp.validate_sensor(page(match={"model": "m"}))

    def test_bad_match_refused(self):
        for match, message in (
            ("RealSense", r"sensor\.match must be an object"),
            ({}, r"sensor\.match: model is required"),
            ({"model": " "}, r"sensor\.match\.model must be a non-empty string"),
            ({"model": "m", "extra": 1}, r"unknown fields \['extra'\]"),
            ({"model": "m", "usb": {}}, r"usb must give a vid or a pid"),
            ({"model": "m", "usb": "0B07"}, r"sensor\.match\.usb must be an object"),
            ({"model": "m", "usb": {"pid": "B07"}}, r"usb\.pid must be four hexadecimal digits"),
            ({"model": "m", "usb": {"vid": "0x8086"}}, r"usb\.vid must be four hexadecimal digits"),
            ({"model": "m", "usb": {"pid": 2823}}, r"usb\.pid must be four hexadecimal digits"),
            ({"model": "m", "usb": {"pid": "0B07", "serial": "1"}}, r"unknown fields \['serial'\]"),
        ):
            with self.subTest(match), self.assertRaisesRegex(ValueError, message):
                sp.validate_sensor(page(driver="d", match=match))

    def test_the_two_real_pages_name_their_driver_and_how_they_are_recognised(self):
        pages = sp.catalog(SENSORS)
        self.assertEqual((pages["d435"]["driver"], pages["d435"]["match"]), ("realsense", {"model": "RealSense D435F", "usb": {"pid": "0B07"}}))
        self.assertEqual((pages["oak"]["driver"], pages["oak"]["match"]), ("oak", {"model": "OAK-D-LITE-AF"}))

    def test_unknown_field_refused(self):
        with self.assertRaisesRegex(ValueError, "unknown fields"):
            sp.validate_sensor(page(colour="red"))

    def test_unknown_kind_refused(self):
        with self.assertRaisesRegex(ValueError, r"provides\[0\]\.kind: 'sonar' is not a sensor kind"):
            sp.validate_sensor(page(provides=[{"kind": "sonar", "id": "s"}]))

    def test_fact_without_source_or_quote_refused(self):
        for k in ("source", "quote", "read_at", "official"):
            raw = page()
            del raw["facts"]["f"][k]
            with self.assertRaisesRegex(ValueError, rf"facts\.f: {k} is required"):
                sp.validate_sensor(raw)

    def test_fact_with_empty_quote_or_non_url_source_refused(self):
        raw = page()
        raw["facts"]["f"]["quote"] = " "
        with self.assertRaisesRegex(ValueError, r"facts\.f\.quote"):
            sp.validate_sensor(raw)
        raw = page()
        raw["facts"]["f"]["source"] = "the datasheet"
        with self.assertRaisesRegex(ValueError, r"facts\.f\.source must be an https:// link"):
            sp.validate_sensor(raw)

    def test_a_document_url_and_a_fact_source_are_https_links_and_nothing_a_browser_would_run(self):
        for bad in ("javascript:alert(1)", "JaVaScRiPt:alert(1)", "data:text/html,x", "http://x", "ftp://x", " https://x", "//x", "https:", "https://", "the datasheet"):
            raw = page()
            raw["documents"][0]["url"] = bad
            with self.assertRaisesRegex(ValueError, r"documents\[0\]\.url must be an https:// link"):
                sp.validate_sensor(raw)
            raw = page()
            raw["facts"]["f"]["source"] = bad
            with self.assertRaisesRegex(ValueError, r"facts\.f\.source must be an https:// link"):
                sp.validate_sensor(raw)
        sp.validate_sensor(page())

    def test_bad_date_and_bare_year_refused(self):
        for bad in ("2026-13-01", "16/12/2026", "2026-02-30", "2026", 2026, None):
            raw = page()
            raw["facts"]["f"]["read_at"] = bad
            with self.assertRaisesRegex(ValueError, r"facts\.f\.read_at"):
                sp.validate_sensor(raw)

    def test_year_month_date_allowed(self):
        raw = page()
        raw["facts"]["f"]["read_at"] = "2026-12"
        sp.validate_sensor(raw)

    def test_settings_need_navigator_and_driver(self):
        raw = page()
        del raw["settings"]["driver"]
        with self.assertRaisesRegex(ValueError, r"settings: driver is required"):
            sp.validate_sensor(raw)
        raw = page()
        raw["settings"]["other"] = {}
        with self.assertRaisesRegex(ValueError, r"settings\.other"):
            sp.validate_sensor(raw)

    def test_version_and_revision(self):
        with self.assertRaisesRegex(ValueError, "sensor_version is 2"):
            sp.validate_sensor(page(sensor_version=2))
        with self.assertRaisesRegex(ValueError, "revision"):
            sp.validate_sensor(page(revision=0))

    def test_load_names_the_file(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
            raw = page()
            del raw["maker"]
            write(Path(d), "tst", raw)
            with self.assertRaisesRegex(ValueError, r"tst/sensor\.json: maker is required"):
                sp.load_sensor(Path(d) / "tst" / "sensor.json")

    def test_kinds_match_runfile(self):
        # read as text, not imported: written when the Workshop imported nothing of the repository's (it may import runfile since 2026-12-21)
        source = (Path(__file__).resolve().parents[3] / "libs/runfile/src/runfile/profile.py").read_text()
        tree = ast.parse(source)
        found = next(n.value for n in tree.body if isinstance(n, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == "SENSOR_KINDS" for t in n.targets))
        runfile_kinds = frozenset(k.value for k in found.keys) - {"perception"}   # a runfile kind with no device, page or driver (RFC-0053 c4; the operator's go, 2026-12-26)
        # the Workshop's table also holds touch and detections, which RFC-0046 section 3.2 lets it hold before runfile does
        self.assertEqual(sp.SENSOR_KINDS - {"touch", "detections"}, runfile_kinds)
        self.assertEqual(sp.SENSOR_KINDS & {"touch", "detections"}, {"touch", "detections"})
        self.assertEqual({k for k, v in sp.KIND_TABLE.items() if v["in_runfile"]}, runfile_kinds)


class Catalog(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.root = Path(self._d.name)
        self.addCleanup(self._d.cleanup)

    def test_adding_a_page_makes_it_known_with_no_code_change(self):
        write(self.root, "tst", page())
        self.assertEqual(set(sp.catalog(self.root)), {"tst"})
        write(self.root, "tst2", page(id="tst2"))
        self.assertEqual(set(sp.catalog(self.root)), {"tst", "tst2"})

    def test_a_new_page_beside_the_real_ones(self):
        for sid in ("oak", "d435"):
            shutil.copytree(SENSORS / sid, self.root / sid)  # the page and the pictures it names
        write(self.root, "newcomer", page(id="newcomer"))
        self.assertEqual(set(sp.catalog(self.root)), {"oak", "d435", "newcomer"})

    def test_folder_name_must_be_the_id(self):
        write(self.root, "other", page())
        with self.assertRaisesRegex(ValueError, r"id 'tst' differs from the folder name 'other'"):
            sp.catalog(self.root)

    def test_folder_without_a_page_refused(self):
        (self.root / "empty").mkdir()
        with self.assertRaisesRegex(ValueError, "no sensor.json"):
            sp.catalog(self.root)

    def test_a_file_beside_the_folders_is_ignored(self):
        (self.root / "README.md").write_text("x")
        write(self.root, "tst", page())
        self.assertEqual(set(sp.catalog(self.root)), {"tst"})

    def test_an_invalid_page_refuses_the_catalog(self):
        raw = copy.deepcopy(page())
        raw["provides"][0]["kind"] = "sonar"
        write(self.root, "tst", raw)
        with self.assertRaisesRegex(ValueError, "not a sensor kind"):
            sp.catalog(self.root)


if __name__ == "__main__":
    unittest.main()
