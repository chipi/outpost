"""Several catalogs (RFC-0046 amendment A2 and A3, CAT-3): the shared one, the private one and other people's, each model marked with its catalog; the default
private folder per platform; its creation and the refusal to create a folder that was set; one id in two catalogs refused with both named.
No test names the real documents folder: every path is under a temporary folder and the platform, environment and home are passed in."""
import io
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from outpost_workshop import api, catalogs, cli, seam
from outpost_workshop.server import WorkshopServer
from test_app import FakeReader, page, unit


class Tmp(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.home = self.root / "home"
        self.home.mkdir()


class DefaultFolder(Tmp):
    def test_macos_is_documents_outpost_catalog_in_the_home(self):
        self.assertEqual(catalogs.default_private_folder("Darwin", {}, self.home), self.home / "Documents" / "Outpost" / "catalog")

    def test_linux_takes_xdg_user_dir_first(self):
        got = catalogs.default_private_folder("Linux", {"XDG_DOCUMENTS_DIR": str(self.root / "env")}, self.home, lambda: str(self.root / "xdg"))
        self.assertEqual(got, self.root / "xdg" / "Outpost" / "catalog")

    def test_linux_without_xdg_user_dir_takes_the_environment_variable(self):
        got = catalogs.default_private_folder("Linux", {"XDG_DOCUMENTS_DIR": str(self.root / "env")}, self.home, lambda: None)
        self.assertEqual(got, self.root / "env" / "Outpost" / "catalog")

    def test_linux_with_neither_takes_documents_in_the_home(self):
        self.assertEqual(catalogs.default_private_folder("Linux", {}, self.home, lambda: None), self.home / "Documents" / "Outpost" / "catalog")

    def test_linux_xdg_user_dir_answering_the_home_names_no_documents_folder(self):
        got = catalogs.default_private_folder("Linux", {}, self.home, lambda: str(self.home))
        self.assertEqual(got, self.home / "Documents" / "Outpost" / "catalog")

    def test_windows_is_userprofile_documents_outpost_catalog(self):
        got = catalogs.default_private_folder("Windows", {"USERPROFILE": str(self.root / "profile")}, self.home)
        self.assertEqual(got, self.root / "profile" / "Documents" / "Outpost" / "catalog")

    def test_the_platform_and_the_environment_are_read_when_not_passed(self):
        with mock.patch("platform.system", return_value="Linux"), mock.patch.dict(os.environ, {"XDG_DOCUMENTS_DIR": str(self.root / "docs")}), \
                mock.patch.object(catalogs, "_xdg_user_dir", return_value=None), mock.patch("pathlib.Path.home", return_value=self.home):
            self.assertEqual(catalogs.default_private_folder(xdg_user_dir=lambda: None), self.root / "docs" / "Outpost" / "catalog")


class Creation(Tmp):
    def shared(self):
        (self.root / "shared" / "sensors").mkdir(parents=True)
        return self.root / "shared" / "sensors"

    def test_the_default_folder_is_made_with_an_empty_sensors_folder_and_a_readme(self):
        cats = catalogs.Catalogs.build(self.shared(), system="Darwin", env={}, home=self.home)
        want = self.home / "Documents" / "Outpost" / "catalog"
        self.assertFalse(want.exists())
        self.assertTrue(cats.ensure_default())
        self.assertEqual(list((want / "sensors").iterdir()), [])
        readme = (want / "README.md").read_text()
        self.assertIn("private catalog", readme)
        self.assertIn("git checkout of a private repository", " ".join(readme.split()))
        self.assertIn("Nothing in it is shared", readme)
        self.assertFalse(cats.ensure_default())  # once: a second start leaves what the person has put there

    def test_an_existing_default_folder_is_left_alone(self):
        want = self.home / "Documents" / "Outpost" / "catalog"
        want.mkdir(parents=True)
        (want / "mine.txt").write_text("x")
        cats = catalogs.Catalogs.build(self.shared(), system="Darwin", env={}, home=self.home)
        self.assertFalse(cats.ensure_default())
        self.assertEqual(sorted(p.name for p in want.iterdir()), ["mine.txt"])

    def test_a_folder_that_is_set_and_missing_is_reported_and_never_created(self):
        missing = self.root / "typo"
        cats = catalogs.Catalogs.build(self.shared(), setting=str(missing), env={}, home=self.home)
        self.assertFalse(cats.ensure_default())
        self.assertFalse(missing.exists())
        (entry,) = [c for c in cats.listing() if c["catalog"] == "private"]
        self.assertIn("does not exist", entry["error"])
        self.assertIn("does not create it", entry["error"])
        _, problems, _ = cats.read(api.load_pages)
        self.assertEqual([p["catalog"] for p in problems], ["private"])
        self.assertFalse(missing.exists())

    def test_the_override_beats_the_installations_setting_and_the_default_is_not_made(self):
        cats = catalogs.Catalogs.build(self.shared(), setting=str(self.root / "a"), override=self.root / "b", system="Darwin", env={}, home=self.home)
        self.assertEqual(cats.private.folder, self.root / "b")
        self.assertFalse(cats.ensure_default())
        self.assertFalse((self.home / "Documents").exists())

    def test_a_folder_without_sensors_is_reported_with_what_to_make(self):
        (self.root / "priv").mkdir()
        cats = catalogs.Catalogs(self.shared(), self.root / "priv")
        _, problems, _ = cats.read(api.load_pages)
        self.assertIn("has no sensors/ folder", problems[0]["reason"])


class Served(Tmp):
    """A shared, a private and another catalog, each with a page of its own, read through the API."""

    def make(self, name, *pages):
        sensors = self.root / name / "sensors"
        sensors.mkdir(parents=True)
        for p in pages:
            (sensors / p["id"]).mkdir()
            (sensors / p["id"] / "sensor.json").write_text(json.dumps(p))
        return sensors

    def serve(self, shared, private, others=(), readers=None):
        units = self.root / "units.json"
        units.write_text(json.dumps({"T-1": unit("shared-one")}))
        cats = catalogs.Catalogs(shared, private, others)
        server = WorkshopServer(0, api.Workshop(shared, units, readers, catalogs=cats))
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close()))
        self.base = f"http://127.0.0.1:{server.port}"

    def j(self, path):
        try:
            with urllib.request.urlopen(self.base + path) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    def test_three_catalogs_are_merged_each_model_with_its_catalog(self):
        shared = self.make("shared", page("shared-one"))
        private = self.make("priv", page("private-one"))
        other = self.make("theirs", page("other-one", kind="gyro"))
        self.serve(shared, private.parent, [other.parent])
        status, body = self.j("/api/v1/sensors")
        self.assertEqual(status, 200)
        self.assertEqual({s["id"]: s["catalog"] for s in body["sensors"]}, {"shared-one": "shared", "private-one": "private", "other-one": f"other:{other.parent}"})
        self.assertEqual(body["problems"], [])
        self.assertEqual(self.j("/api/v1/sensors/private-one")[1]["catalog"], "private")
        kinds = self.j("/api/v1/kinds")[1]["kinds"]
        models = {m["id"]: m["catalog"] for k in kinds for m in k["models"]}
        self.assertEqual(models["private-one"], "private")
        self.assertEqual(models["shared-one"], "shared")

    def test_a_page_added_to_the_private_catalog_shows_without_a_restart(self):
        shared = self.make("shared", page("shared-one"))
        private = self.make("priv")
        self.serve(shared, private.parent)
        self.assertEqual([s["id"] for s in self.j("/api/v1/sensors")[1]["sensors"]], ["shared-one"])
        (private / "late").mkdir()
        (private / "late" / "sensor.json").write_text(json.dumps(page("late")))
        self.assertEqual({s["id"] for s in self.j("/api/v1/sensors")[1]["sensors"]}, {"shared-one", "late"})

    def test_one_id_in_two_catalogs_is_refused_with_both_named_and_neither_listed(self):
        shared = self.make("shared", page("shared-one"), page("dup"))
        private = self.make("priv", page("dup", name="Mine"))
        self.serve(shared, private.parent)
        body = self.j("/api/v1/sensors")[1]
        self.assertEqual([s["id"] for s in body["sensors"]], ["shared-one"])
        (problem,) = body["problems"]
        for named in (str(shared / "dup" / "sensor.json"), str(private / "dup" / "sensor.json"), "(shared)", "(private)"):
            self.assertIn(named, problem["reason"])
        status, one = self.j("/api/v1/sensors/dup")
        self.assertEqual(status, 404)
        self.assertIn(str(private / "dup" / "sensor.json"), one["error"]["message"])
        self.assertIn(str(shared / "dup" / "sensor.json"), self.j("/api/v1/kinds")[1]["problems"][0]["reason"])

    def test_the_catalogs_route_gives_each_path_and_why_one_cannot_be_read(self):
        shared = self.make("shared", page("shared-one"))
        self.serve(shared, self.root / "gone", [self.make("theirs", page("o")).parent])
        status, body = self.j("/api/v1/catalogs")
        self.assertEqual(status, 200)
        by = {c["catalog"]: c for c in body["catalogs"]}
        self.assertEqual(by["private"]["path"], str(self.root / "gone"))
        self.assertIn("does not exist", by["private"]["error"])
        self.assertEqual((by["shared"]["models"], by["shared"]["error"], by["shared"]["default"]), (1, None, False))
        self.assertEqual(len(body["catalogs"]), 3)
        self.assertEqual(len(body["problems"]), 1)
        self.assertFalse((self.root / "gone").exists())

    def test_a_workshop_given_no_catalogs_reads_only_the_shared_one(self):
        shared = self.make("shared", page("shared-one"))
        units = self.root / "units.json"
        units.write_text("{}")
        w = api.Workshop(shared, units)
        self.assertEqual([c["catalog"] for c in w.catalogs_list()["catalogs"]], ["shared"])

    def test_discover_says_the_private_catalogs_path_for_a_model_with_no_page(self):
        shared = self.make("shared", page("shared-one"))
        private = self.make("priv")
        reader = FakeReader()
        self.addCleanup(lambda: (reader.shutdown(), reader.server_close()))
        self.serve(shared, private.parent, readers={"r": ("127.0.0.1", reader.port)})
        offer = next(o for o in self.j("/api/v1/discover")[1]["offers"] if o["offer"] == "new_model")
        self.assertEqual(offer["catalog"], str(private.parent))
        self.assertIn(str(private / "<id>" / "sensor.json"), offer["steps"][0])
        self.assertNotIn("sensors/<id>/sensor.json for this model (", offer["steps"][0])


class Settings(Tmp):
    def installation(self, doc):
        p = self.root / "installation.json"
        p.write_text(json.dumps(doc))
        return p

    def settings(self, doc):
        return seam.from_installation(cli.load(self.installation({"installation": 1, **doc})))[3:]

    def test_the_installation_names_the_private_folder_and_the_others(self):
        got = self.settings({"catalog": str(self.root / "p"), "catalogs": [str(self.root / "a"), "rel"], "readers": {}})
        self.assertEqual(got, (str(self.root / "p"), [str(self.root / "a"), str(self.root / "rel")]))

    def test_neither_key_is_required(self):
        self.assertEqual(self.settings({"readers": {}}), (None, []))

    def test_a_bad_value_is_refused_naming_the_key(self):
        for doc, key in (({"catalog": 3}, "catalog"), ({"catalog": ""}, "catalog"), ({"catalogs": "x"}, "catalogs"), ({"catalogs": [1]}, "catalogs[0]")):
            with self.assertRaisesRegex(ValueError, key.replace("[", r"\[").replace("]", r"\]")):
                self.settings(doc)


class Command(Tmp):
    """`outpost-workshop serve` up to the point of serving, with a home that is a temporary folder, so nothing is made in the real documents."""

    def setUp(self):
        super().setUp()
        self.shared = self.root / "shared"
        self.shared.mkdir()
        self.units = self.root / "units.json"
        self.units.write_text("{}")

    @staticmethod
    def stop():
        class Stop:
            port = 1

            def __init__(self, *a):
                pass

            def serve_forever(self):
                raise KeyboardInterrupt

            def server_close(self):
                pass
        return Stop

    def run_cli(self, *extra, env=None):
        class Stop:
            port = 1

            def __init__(self, *a):
                pass

            def serve_forever(self):
                raise KeyboardInterrupt

            def server_close(self):
                pass

        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"HOME": str(self.home), "USERPROFILE": str(self.home), **(env or {})}), mock.patch.object(catalogs, "_xdg_user_dir", return_value=None), \
                mock.patch("pathlib.Path.home", return_value=self.home), mock.patch("platform.system", return_value="Linux"), mock.patch.object(cli, "WorkshopServer", Stop), \
                redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["serve", "--port", "0", "--units", str(self.units), "--sensors", str(self.shared), "--state", str(self.root / "st"), *extra])
        return code, out.getvalue(), err.getvalue()

    def test_started_with_no_setting_it_makes_the_default_folder_and_says_so(self):
        docs = self.root / "docs"
        code, out, err = self.run_cli(env={"XDG_DOCUMENTS_DIR": str(docs)})
        self.assertEqual((code, err), (0, ""))
        self.assertTrue((docs / "Outpost" / "catalog" / "sensors").is_dir())
        self.assertTrue((docs / "Outpost" / "catalog" / "README.md").is_file())
        self.assertIn(f"catalog: made the private catalog {docs / 'Outpost' / 'catalog'}", out)

    def test_catalog_flag_over_the_installations_setting_made_by_neither_default(self):
        inst = self.root / "installation.json"
        inst.write_text(json.dumps({"installation": 1, "catalog": str(self.root / "from-file")}))
        code, out, err = self.run_cli("--installation", str(inst), "--catalog", str(self.root / "from-flag"))
        self.assertEqual(code, 0)
        self.assertFalse((self.home / "Documents").exists())
        self.assertFalse((self.root / "from-file").exists() or (self.root / "from-flag").exists())  # set and missing: never created
        self.assertNotIn("made the private catalog", out)

    def test_with_only_data_named_the_units_file_and_the_state_are_the_layouts_and_an_empty_units_file_is_made(self):
        inst = self.root / "installation.json"
        inst.write_text(json.dumps({"installation": 1, "data": str(self.root / "data"), "catalog": str(self.root / "cat")}))
        (self.root / "cat" / "sensors").mkdir(parents=True)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"OUTPOST_INSTALLATION": str(inst)}), mock.patch.object(cli, "WorkshopServer", self.stop()), redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["serve", "--port", "0", "--sensors", str(self.shared)])
        made = self.root / "data/state/workshop/units.json"
        self.assertEqual((code, err.getvalue()), (0, ""))
        self.assertEqual(made.read_text(), "{}\n")
        self.assertIn(f"units: made an empty units file {made}", out.getvalue())

    def test_a_units_file_named_and_missing_is_refused_and_not_made(self):
        inst = self.root / "installation.json"
        inst.write_text(json.dumps({"installation": 1, "units": str(self.root / "gone/units.json")}))
        err = io.StringIO()
        with mock.patch.dict(os.environ, {"OUTPOST_INSTALLATION": str(inst)}), mock.patch.object(cli, "WorkshopServer", self.stop()), redirect_stderr(err):
            code = cli.main(["serve", "--port", "0", "--sensors", str(self.shared), "--state", str(self.root / "st")])
        self.assertEqual(code, 2)
        self.assertIn("is not a file", err.getvalue())
        self.assertFalse((self.root / "gone").exists())

    def test_a_refused_start_makes_no_folder(self):
        code, out, err = self.run_cli("--installation", str(self.root / "nope.json"))
        self.assertEqual(code, 2)
        self.assertFalse((self.home / "Documents").exists())


if __name__ == "__main__":
    unittest.main()
