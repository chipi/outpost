"""The Workshop's Label, W1c (RFC-0056 sections 1, 2 and 6 item 1): a person's decisions on a held frame saved into a dataset's draft, frozen into numbered revisions with a sha256 of their canonical
form, and exported as COCO or YOLO. Over a fake LiteLLM on 127.0.0.1 and a fake reader's browser face, as test_model_ask.py; no model is ever called by a label route. The data folder is the test's own."""
import hashlib
import io
import json
import stat
import unittest
import urllib.error
import urllib.request
import zipfile

from outpost_modelgate import canonical_json

from test_app import Base, page, unit
from test_model_ask import FAKE, JPEG, Models

SHA = "a" * 64


def person(cls="block", x0=100, y0=50, x1=300, y1=250):
    return {"class": cls, "x0": x0, "y0": y0, "x1": x1, "y1": y1, "state": "accepted", "proposer": "person", "edited": False}


def model_box(cls="red cube", state="accepted", edited=False, alias="robot-er2", x0=211, y0=158, x1=322, y1=242, call=None):
    return {"class": cls, "x0": x0, "y0": y0, "x1": x1, "y1": y1, "state": state, "proposer": f"model:{alias}", "edited": edited, "call": call or {"request_sha256": SHA, "started_at_ns": 1798200000000000000}}


class Labels(Models):
    with_data = True

    def setUp(self):
        super().setUp()
        self.add_camera()

    def datasets(self, label="C-1"):
        return self.j(f"/api/v1/units/{label}/model/datasets")

    def save(self, frame, boxes, dataset="desk", people=True, label="C-1", **extra):
        body = {"frame": frame["frame"]["id"], "dataset": dataset, "boxes": boxes, **({"people_checked": people} if people is not None else {}), **extra}
        return self.post(f"/units/{label}/model/labels", body)

    def freeze(self, dataset="desk", label="C-1"):
        return self.post(f"/units/{label}/model/datasets/{dataset}/freeze")

    def export(self, dataset="desk", rev=1, fmt="coco", label="C-1"):
        status, headers, raw = self.get(f"/api/v1/units/{label}/model/datasets/{dataset}/export?rev={rev}&format={fmt}")
        return status, headers, raw

    def zip_of(self, raw):
        return zipfile.ZipFile(io.BytesIO(raw))

    def folder(self, dataset="desk"):
        return self.data / "datasets" / dataset


class Offered(Labels):
    def test_label_is_offered_with_a_data_folder(self):
        tools = self.j("/api/v1/units/C-1")[1]["model_tools"]
        self.assertEqual(tools["tools"], ["compare", "label"])
        self.assertEqual(self.datasets(), (200, {"datasets": []}))


ROUTES = [("POST", "/units/C-1/model/labels"), ("GET", "/units/C-1/model/datasets"), ("GET", "/units/C-1/model/datasets/desk"), ("POST", "/units/C-1/model/datasets/desk/freeze"),
          ("GET", "/units/C-1/model/datasets/desk/export?rev=1&format=coco")]


def assert_all_404(tc, base):
    for method, path in ROUTES:
        req = urllib.request.Request(base + "/api/v1" + path, data=b"{}" if method == "POST" else None, headers={"Content-Type": "application/json"}, method=method)
        with tc.assertRaises(urllib.error.HTTPError, msg=path) as cm:
            urllib.request.urlopen(req)
        tc.assertEqual((cm.exception.code, json.loads(cm.exception.read())["error"]["code"]), (404, "not_found"), path)


class Absent(Base):
    def test_not_configured_means_every_label_route_is_the_404_of_an_unknown_path(self):
        self.put_page(page("cam", provides=[{"kind": "image", "id": "colour"}]))
        self.put_units({"C-1": unit("cam")})
        self.assertNotIn("model_tools", self.j("/api/v1/units/C-1")[1])
        assert_all_404(self, self.base)


class NoDataFolder(Models):
    """The gateway is configured and no data folder is there (the deployed container mounts none): Compare works, Label is not offered, and its routes are the 404 of an unknown path."""

    def test_no_label_without_a_data_folder(self):
        self.add_camera()
        self.assertEqual(self.j("/api/v1/units/C-1")[1]["model_tools"]["tools"], ["compare"])
        assert_all_404(self, self.base)
        self.assertFalse((self.data / "datasets").exists())

    def test_a_data_folder_that_is_not_a_folder_is_no_data_folder(self):
        from outpost_workshop import modelask
        desk = modelask.ModelDesk(self.provider.url, self.key_file, {"robot-er2": "yx1000"}, self.root / "state", datasets=self.root / "nowhere" / "datasets")
        self.assertIsNone(desk.datasets)
        self.assertEqual(desk.tools(["image"])["tools"], ["compare"])


    def test_a_mount_parent_is_not_a_data_folder(self):
        """The container mounts `<data>/state/workshop` and nothing else of <data>, so Docker makes <data> and <data>/state as folders, which a deploy running as root can write in:
        that is no data folder (it has no runs/, which a deploy and every recording make), and the datasets made there would go with the container."""
        from outpost_workshop import modelask
        (self.root / "mounted" / "state" / "workshop").mkdir(parents=True)
        desk = modelask.ModelDesk(self.provider.url, self.key_file, {"robot-er2": "yx1000"}, self.root / "state", datasets=self.root / "mounted" / "datasets")
        self.assertIsNone(desk.datasets)
        (self.root / "mounted" / "runs").mkdir()
        desk = modelask.ModelDesk(self.provider.url, self.key_file, {"robot-er2": "yx1000"}, self.root / "state", datasets=self.root / "mounted" / "datasets")
        self.assertIsNotNone(desk.datasets)


    def test_a_writable_data_folder_with_no_runs_says_why_label_is_off(self):
        from outpost_workshop.datasets import Datasets
        data = self.root / "fresh"
        data.mkdir()
        why = Datasets.off_reason(data / "datasets")
        self.assertIn("Label is off", why)
        self.assertIn(f"mkdir {data / 'runs'}", why)
        (data / "runs").mkdir()
        self.assertIsNone(Datasets.off_reason(data / "datasets"))
        self.assertIsNone(Datasets.off_reason(self.root / "nowhere" / "datasets"), "no data folder at all is the deployed container's normal case: nothing to say")


class Remote(Labels):
    def test_every_label_route_refuses_a_forwarded_request_token_or_not(self):
        f = self.hold()
        self.assertEqual(self.save(f, [person()])[0], 201)
        self.freeze()
        fwd = {"X-Forwarded-Host": "lab.example.org", "X-Workshop-Token": "x" * 20}
        for method, path in [("POST", "/units/C-1/model/labels"), ("GET", "/units/C-1/model/datasets"), ("GET", "/units/C-1/model/datasets/desk"), ("POST", "/units/C-1/model/datasets/desk/freeze"),
                             ("GET", "/units/C-1/model/datasets/desk/export?rev=1&format=coco")]:
            req = urllib.request.Request(self.base + "/api/v1" + path, data=b"{}" if method == "POST" else None, headers={"Content-Type": "application/json", **fwd}, method=method)
            with self.assertRaises(urllib.error.HTTPError, msg=path) as cm:
                urllib.request.urlopen(req)
            self.assertEqual((cm.exception.code, json.loads(cm.exception.read())["error"]["code"]), (403, "remote_model_calls_off"), path)
        self.assertEqual(len(self.datasets()[1]["datasets"][0]["revisions"]), 1, "a refused freeze made nothing")


class Save(Labels):
    def test_a_saved_frame_has_the_entry_of_rfc_0056_and_the_pages_bytes(self):
        f = self.hold()
        status, body = self.save(f, [person("block"), model_box("disc", edited=True), model_box("ghost", state="rejected", x0=1, y0=2, x1=30, y1=40)])
        self.assertEqual(status, 201, body)
        e = body["frame"]
        self.assertEqual(list(e), ["sha256", "unit", "stream", "width", "height", "encoding", "color_order", "captured_at_ns", "people_checked", "recording", "split", "device_detections", "boxes", "rejected"])
        self.assertEqual((e["sha256"], e["unit"], e["stream"], e["width"], e["height"], e["encoding"], e["recording"], e["split"]), (hashlib.sha256(JPEG).hexdigest(), "C-1", "color", 640, 480, "jpeg", None, None))
        self.assertEqual((e["captured_at_ns"], e["people_checked"]["by"]), (1798199998000000000, "operator"))
        a, b = e["boxes"]
        self.assertEqual(list(a), ["class", "x0", "y0", "x1", "y1", "proposer", "edited", "confirmed_by", "confirmed_at"])
        self.assertEqual((a["class"], a["proposer"], a["edited"], a["confirmed_by"]), ("block", "person", False, "operator"))
        self.assertEqual(list(b), ["class", "x0", "y0", "x1", "y1", "proposer", "call", "edited", "confirmed_by", "confirmed_at"])
        self.assertEqual((b["proposer"], b["call"], b["edited"]), ("model:robot-er2", {"request_sha256": SHA, "started_at_ns": 1798200000000000000}, True))
        (r,) = e["rejected"]
        self.assertEqual(list(r), ["class", "x0", "y0", "x1", "y1", "proposer", "call", "edited", "rejected_by", "rejected_at"])
        self.assertEqual((r["class"], r["rejected_by"]), ("ghost", "operator"))
        self.assertEqual((body["replaced"], body["draft"]), (False, {"frames": 1, "accepted": 2, "rejected": 1, "classes": {"block": 1, "disc": 1}}))
        saved = self.folder() / "frames" / f"{e['sha256']}.jpg"
        self.assertEqual(saved.read_bytes(), JPEG, "the bytes the page uploaded, unchanged")
        self.assertEqual(stat.S_IMODE(saved.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.folder().stat().st_mode), 0o700)
        self.assertEqual(json.loads((self.folder() / "draft.json").read_text())["frames"][0], e)

    def test_device_detections_are_what_the_page_uploaded_and_never_invented(self):
        e = self.save(self.hold(), [person()])[1]["frame"]
        dd = e["device_detections"]
        self.assertEqual((dd["model_sha256"], dd["threshold"]), (None, None), "the page did not name the model and the reader's threshold is not the page's")
        self.assertEqual([b["label"] for b in dd["boxes"]], ["block", "disc"])
        self.assertEqual(dd["boxes"][0], {"label": "block", "confidence": 0.9, "distance_m": 0.58, "x0": 211.0, "y0": 158.0, "x1": 322.0, "y1": 242.0})
        named = self.save(self.hold(camera_model_sha256="b" * 64, jpeg=JPEG + b"\x00"), [person()])[1]["frame"]
        self.assertEqual(named["device_detections"]["model_sha256"], "b" * 64)
        unseen = self.save(self.hold(boxes=None, jpeg=JPEG + b"\x00\x00"), [person()])[1]["frame"]
        self.assertIsNone(unseen["device_detections"], "boxes the page had not seen are null, never an empty list")
        self.assertEqual(self.post("/units/C-1/model/frames", self.upload(camera_model_sha256="nope"))[1]["error"]["code"], "bad_request")

    def test_saving_a_frame_again_is_a_relabel_in_place(self):
        f = self.hold()
        self.save(f, [person("block")])
        self.save(self.hold(jpeg=JPEG + b"\x00"), [person("disc")])
        status, body = self.save(f, [person("cube", 10, 10, 20, 20)])
        self.assertEqual((status, body["replaced"], body["draft"]["frames"], body["draft"]["classes"]), (201, True, 2, {"disc": 1, "cube": 1}))
        draft = json.loads((self.folder() / "draft.json").read_text())["frames"]
        self.assertEqual([x["boxes"][0]["class"] for x in draft], ["cube", "disc"], "the entry kept its place")

    def test_the_tick_is_sent_again_and_a_missing_or_false_one_saves_nothing(self):
        f = self.hold()
        for people in (None, False, "true", 1):
            status, body = self.save(f, [person()], people=people)
            self.assertEqual((status, body["error"]["code"]), (409, "people_not_confirmed"), people)
        self.assertFalse(self.folder().exists(), "nothing was written")
        self.assertEqual(self.save(f, [person()])[0], 201)

    def test_nothing_accepted_is_422_and_saves_nothing(self):
        f = self.hold()
        for boxes in ([], [model_box(state="rejected")]):
            status, body = self.save(f, boxes)
            self.assertEqual((status, body["error"]["code"]), (422, "nothing_accepted"), boxes)
        self.assertFalse(self.folder().exists())
        self.assertEqual(self.datasets()[1], {"datasets": []})

    def test_an_unknown_or_expired_frame_is_404(self):
        for frame in ("C-1-0-0", None, 7):
            status, body = self.post("/units/C-1/model/labels", {"frame": frame, "dataset": "desk", "people_checked": True, "boxes": [person()]})
            self.assertEqual((status, body["error"]["code"]), (404, "no_such_frame"), frame)
        f = self.hold()
        self.assertEqual(self.post("/units/C-1/model/labels", {"frame": f["frame"]["id"], "dataset": "desk", "people_checked": True, "boxes": [person()]})[0], 201)

    def test_bad_bodies(self):
        f = self.hold()
        good = person()
        cases = [("desk/../x", [good]), ("Desk", [good]), ("", [good]), (None, [good]), ("-x", [good]), ("desk", None), ("desk", "boxes"), ("desk", [1]),
                 ("desk", [{**good, "class": " "}]), ("desk", [{**good, "class": 3}]), ("desk", [{**good, "x1": 641}]), ("desk", [{**good, "x1": good["x0"]}]), ("desk", [{**good, "y0": -1}]),
                 ("desk", [{**good, "x0": "1"}]), ("desk", [{**good, "x0": True}]), ("desk", [{**good, "state": "maybe"}]), ("desk", [{**good, "edited": "yes"}]),
                 ("desk", [{**good, "edited": True}]), ("desk", [{**good, "call": {"request_sha256": SHA, "started_at_ns": 1}}]), ("desk", [{**good, "state": "rejected"}]),
                 ("desk", [{**good, "proposer": "robot"}]), ("desk", [{**good, "proposer": "model:nope", "call": {"request_sha256": SHA, "started_at_ns": 1}}]),
                 ("desk", [{**model_box(), "call": None}]), ("desk", [{**model_box(), "call": {"request_sha256": "xyz", "started_at_ns": 1}}]),
                 ("desk", [good] * 201)]
        for name, boxes in cases:
            status, body = self.post("/units/C-1/model/labels", {"frame": f["frame"]["id"], "dataset": name, "people_checked": True, "boxes": boxes})
            self.assertEqual((status, body["error"]["code"]), (400, "bad_request"), (name, str(boxes)[:80]))
        self.assertEqual(self.post("/units/C-1/model/labels", [])[1]["error"]["code"], "bad_request")
        self.assertFalse(self.folder().exists())

    def test_a_held_out_target_is_blind_and_a_label_is_refused_there(self):
        f = self.hold()
        status, body = self.save(f, [person()], dataset="heldout/sealed")
        self.assertEqual((status, body["error"]["code"]), (409, "blind_set"))
        self.assertFalse((self.data / "heldout").exists() or (self.data / "datasets" / "heldout").exists(), "this Workshop has no way to make a held-out set")


class SimFrame(Labels):
    allow_test_frames = True
    device = FAKE

    def test_a_test_frame_needs_the_tick_too(self):
        # RFC-0056 section 5: no frame is saved without the tick; the sim origin that waives Compare's tick does not waive this one
        f = self.hold()
        self.assertEqual(f["frame"]["origin"], "sim")
        self.assertEqual(self.save(f, [person()], people=False)[1]["error"]["code"], "people_not_confirmed")
        self.assertEqual(self.save(f, [person()])[0], 201)


class BlindAsk(Labels):
    def test_blind_set_refuses_an_ask_and_sends_nothing(self):
        f = self.hold()
        before = len(self.provider.requests)
        for target in ("heldout/sealed", "heldout/", "heldout"):
            status, body = self.ask(f, dataset=target)
            self.assertEqual((status, body["error"]["code"]), (409, "blind_set"), target)
        self.assertEqual(len(self.provider.requests), before, "nothing was sent")
        self.assertEqual(self.j(f"/api/v1/units/C-1/model/calls?frame={f['frame']['id']}")[1]["calls"], [], "nothing was recorded")
        self.assertEqual(self.ask(f, dataset="desk")[0], 200, "an ask aimed at an ordinary dataset is the ask it was")
        self.assertEqual(self.ask(f)[0], 200)

    def test_blind_set_refuses_before_the_frame_is_looked_up(self):
        status, body = self.post("/units/C-1/model/ask", {"frame": "nope", "dataset": "heldout/x", "segment": "vision.point", "labels": ["a"], "people_checked": True})
        self.assertEqual((status, body["error"]["code"]), (409, "blind_set"))


class Freeze(Labels):
    def test_a_relabel_changes_the_revisions_sha256_and_the_old_one_is_never_edited(self):
        f = self.hold()
        self.save(f, [person("block")])
        status, one = self.freeze()
        self.assertEqual((status, one["rev"], one["frames"], one["accepted"]), (201, 1, 1, 1))
        rev1 = self.folder() / "rev-1.json"
        raw1 = rev1.read_bytes()
        self.assertEqual(one["sha256"], hashlib.sha256(raw1).hexdigest())
        self.assertEqual(raw1, canonical_json(json.loads(raw1)), "the file is the canonical form: RFC-0052 section 4, the gateway library's own function")
        doc = json.loads(raw1)
        self.assertEqual((doc["dataset"], doc["rev"], len(doc["frames"])), ("desk", 1, 1))
        self.assertEqual(doc["frames"][0]["boxes"][0]["class"], "block")
        self.save(f, [person("cube")])
        status, two = self.freeze()
        self.assertEqual((status, two["rev"]), (201, 2))
        self.assertNotEqual(two["sha256"], one["sha256"], "a relabel is a new revision with another identity")
        self.assertEqual(rev1.read_bytes(), raw1, "revision 1 was not touched")
        self.assertEqual(json.loads((self.folder() / "rev-2.json").read_text())["frames"][0]["boxes"][0]["class"], "cube")
        listed = self.datasets()[1]["datasets"][0]
        self.assertEqual([(r["rev"], r["sha256"]) for r in listed["revisions"]], [(1, one["sha256"]), (2, two["sha256"])])

    def test_freezing_again_without_a_change_is_a_new_numbered_revision(self):
        self.save(self.hold(), [person()])
        a, b = self.freeze()[1], self.freeze()[1]
        self.assertEqual((a["rev"], b["rev"]), (1, 2))
        self.assertNotEqual(a["sha256"], b["sha256"], "the revision number is part of what is hashed")

    def test_an_empty_draft_cannot_be_frozen(self):
        self.folder().mkdir(parents=True)
        (self.folder() / "draft.json").write_text(json.dumps({"dataset": "desk", "frames": []}))
        status, body = self.freeze()
        self.assertEqual((status, body["error"]["code"]), (409, "empty_draft"))
        self.assertEqual(list(self.folder().glob("rev-*")), [])

    def test_an_unknown_dataset_is_404(self):
        for call in (lambda: self.freeze("nope"), lambda: self.post("/units/C-1/model/datasets/nope/freeze")):
            status, body = call()
            self.assertEqual((status, body["error"]["code"]), (404, "no_such_dataset"))
        status, body = self.j("/api/v1/units/C-1/model/datasets/nope")
        self.assertEqual((status, body["error"]["code"]), (404, "no_such_dataset"))

    def test_the_listing_and_one_dataset(self):
        f = self.hold()
        self.save(f, [person("block"), model_box("disc"), model_box("ghost", state="rejected")])
        self.save(self.hold(jpeg=JPEG + b"\x00"), [person("block")], dataset="other")
        self.freeze()
        status, body = self.datasets()
        self.assertEqual((status, [d["name"] for d in body["datasets"]]), (200, ["desk", "other"]))
        status, d = self.j("/api/v1/units/C-1/model/datasets/desk")
        self.assertEqual(status, 200)
        self.assertEqual((d["name"], d["units"], d["draft"]), ("desk", ["C-1"], {"frames": 1, "accepted": 2, "rejected": 1, "classes": {"block": 1, "disc": 1}}))
        self.assertEqual(d["frames"], [{"sha256": hashlib.sha256(JPEG).hexdigest(), "unit": "C-1", "accepted": 2, "rejected": 1}])
        self.assertEqual(d["revisions"][0]["rev"], 1)


class Export(Labels):
    def setUp(self):
        super().setUp()
        self.frame = self.hold()
        self.save(self.frame, [person("block", 100, 50, 300, 250), model_box("disc", x0=320, y0=120, x1=480, y1=360, edited=True), model_box("ghost", state="rejected", x0=1, y0=2, x1=30, y1=40)])
        self.save(self.hold(jpeg=JPEG + b"\x00"), [person("disc", 0, 0, 64, 48)])
        self.rev = self.freeze()[1]

    def test_coco(self):
        status, headers, raw = self.export(fmt="coco")
        self.assertEqual((status, headers["Content-Type"]), (200, "application/zip"))
        self.assertIn("desk-rev1-coco.zip", headers["Content-Disposition"])
        z = self.zip_of(raw)
        sha1, sha2 = hashlib.sha256(JPEG).hexdigest(), hashlib.sha256(JPEG + b"\x00").hexdigest()
        self.assertEqual(sorted(z.namelist()), sorted(["README.txt", "annotations.json", f"images/{sha1}.jpg", f"images/{sha2}.jpg"]))
        self.assertEqual(z.read(f"images/{sha1}.jpg"), JPEG, "the pictures are the uploaded bytes")
        coco = json.loads(z.read("annotations.json"))
        self.assertEqual(coco["info"], {"dataset": "desk", "rev": 1, "sha256": self.rev["sha256"]})
        self.assertEqual(coco["categories"], [{"id": 1, "name": "block"}, {"id": 2, "name": "disc"}], "ids in manifest order, from 1; the rejected `ghost` is no category")
        self.assertEqual(coco["images"], [{"id": 1, "file_name": f"images/{sha1}.jpg", "width": 640, "height": 480}, {"id": 2, "file_name": f"images/{sha2}.jpg", "width": 640, "height": 480}])
        self.assertEqual(coco["annotations"], [
            {"id": 1, "image_id": 1, "category_id": 1, "bbox": [100, 50, 200, 200], "area": 40000, "iscrowd": 0},
            {"id": 2, "image_id": 1, "category_id": 2, "bbox": [320, 120, 160, 240], "area": 38400, "iscrowd": 0},
            {"id": 3, "image_id": 2, "category_id": 2, "bbox": [0, 0, 64, 48], "area": 3072, "iscrowd": 0}])

    def test_yolo(self):
        status, headers, raw = self.export(fmt="yolo")
        self.assertEqual(status, 200)
        z = self.zip_of(raw)
        sha1, sha2 = hashlib.sha256(JPEG).hexdigest(), hashlib.sha256(JPEG + b"\x00").hexdigest()
        self.assertEqual(sorted(z.namelist()), sorted(["README.txt", "classes.txt", f"images/{sha1}.jpg", f"images/{sha2}.jpg", f"labels/{sha1}.txt", f"labels/{sha2}.txt"]))
        self.assertEqual(z.read("classes.txt").decode(), "block\ndisc\n")
        self.assertEqual(z.read(f"labels/{sha1}.txt").decode(), "0 0.312500 0.312500 0.312500 0.416667\n1 0.625000 0.500000 0.250000 0.500000\n")
        self.assertEqual(z.read(f"labels/{sha2}.txt").decode(), "1 0.050000 0.050000 0.100000 0.100000\n")

    def test_a_rejected_box_is_not_exported_and_is_not_a_label_and_the_readme_says_so(self):
        for fmt in ("coco", "yolo"):
            z = self.zip_of(self.export(fmt=fmt)[2])
            everything = b"".join(z.read(n) for n in z.namelist() if not n.endswith(".jpg") and n != "README.txt")
            self.assertNotIn(b"ghost", everything, fmt)
            readme = z.read("README.txt").decode()
            self.assertIn("1 rejected box was NOT exported", readme, fmt)
            self.assertIn("does not mean there is no object there", readme)
            self.assertIn(self.rev["sha256"], readme)
        self.assertEqual(self.datasets()[1]["datasets"][0]["draft"]["classes"], {"block": 1, "disc": 2}, "only accepted boxes are counted as labels")
        self.assertEqual(json.loads((self.folder() / "rev-1.json").read_text())["frames"][0]["rejected"][0]["class"], "ghost", "the negative is still in the revision")

    def test_the_same_revision_is_the_same_bytes(self):
        self.assertEqual(self.export()[2], self.export()[2])

    def test_an_export_is_of_a_frozen_revision_not_the_draft(self):
        self.save(self.hold(jpeg=JPEG + b"\x00\x00"), [person("late")])
        coco = json.loads(self.zip_of(self.export()[2]).read("annotations.json"))
        self.assertEqual(len(coco["images"]), 2)
        self.assertNotIn("late", [c["name"] for c in coco["categories"]])

    def test_export_errors(self):
        cases = [("desk", 1, "tiff", 400, "bad_request"), ("desk", 1, None, 400, "bad_request"), ("desk", "x", "coco", 400, "bad_request"), ("desk", "0", "coco", 400, "bad_request"),
                 ("desk", "01", "coco", 400, "bad_request"), ("desk", None, "coco", 400, "bad_request"), ("desk", 9, "coco", 404, "no_such_revision"), ("nope", 1, "coco", 404, "no_such_dataset")]
        for name, rev, fmt, code, err in cases:
            q = "&".join(x for x in (f"rev={rev}" if rev is not None else "", f"format={fmt}" if fmt else "") if x)
            status, _, raw = self.get(f"/api/v1/units/C-1/model/datasets/{name}/export?{q}")
            self.assertEqual((status, json.loads(raw)["error"]["code"]), (code, err), (name, rev, fmt))

    def test_a_missing_picture_is_a_500_that_says_so(self):
        (self.folder() / "frames" / f"{hashlib.sha256(JPEG).hexdigest()}.jpg").unlink()
        status, _, raw = self.export()
        self.assertEqual((status, json.loads(raw)["error"]["code"]), (500, "dataset_damaged"))


class Hardening(Labels):
    def test_a_revision_is_created_exclusively(self):
        import pathlib
        from unittest import mock
        self.save(self.hold(), [person()])
        (self.folder()).mkdir(parents=True, exist_ok=True)
        planted = self.folder() / "rev-1.json"
        planted.write_bytes(b"someone else's revision")
        real = pathlib.Path.exists
        # a second process made rev-1 after this one looked: the existence check cannot be what saves it
        with mock.patch.object(pathlib.Path, "exists", lambda p: False if p.name == "rev-1.json" else real(p)), mock.patch("outpost_workshop.datasets.Datasets._revs", lambda self, d: []):
            status, body = self.freeze()
        self.assertEqual((status, body["error"]["code"]), (409, "revision_exists"))
        self.assertEqual(planted.read_bytes(), b"someone else's revision")
        self.assertEqual([p.name for p in self.folder().glob(".rev-*")], [], "no temp file is left")

    def test_a_class_with_a_control_character_is_refused(self):
        f = self.hold()
        for cls in ("a\nb", "a\tb", "x\x00", "\u2028"):
            status, body = self.save(f, [person(cls)])
            self.assertEqual((status, body["error"]["code"]), (400, "bad_request"), repr(cls))
        self.assertFalse(self.folder().exists())
        self.assertEqual(self.save(f, [person("red cube")])[0], 201)

    def test_a_corrupt_draft_or_revision_is_a_coded_500_and_hides_no_other_dataset(self):
        self.save(self.hold(), [person()])
        self.save(self.hold(jpeg=JPEG + b"\x00"), [person()], dataset="good")
        self.freeze()
        (self.folder() / "draft.json").write_text("{not json")
        for call in (lambda: self.j("/api/v1/units/C-1/model/datasets/desk"), lambda: self.freeze(),
                     lambda: self.save(self.hold(jpeg=JPEG + b"\x00\x00"), [person()])):
            status, body = call()
            self.assertEqual((status, body["error"]["code"]), (500, "dataset_damaged"))
            self.assertIn("'desk'", body["error"]["message"])
        self.assertEqual((self.folder() / "draft.json").read_text(), "{not json", "a damaged draft is not overwritten")
        status, body = self.datasets()
        self.assertEqual(status, 200)
        bad, good = body["datasets"]
        self.assertEqual((bad["name"], bad["damaged"]), ("desk", True))
        self.assertEqual((good["name"], good.get("damaged"), good["draft"]["frames"]), ("good", None, 1))
        (self.folder() / "draft.json").write_text(json.dumps({"dataset": "desk", "frames": []}))
        (self.folder() / "rev-1.json").write_text("garbage")
        self.assertEqual(self.j("/api/v1/units/C-1/model/datasets/desk")[1]["error"]["code"], "dataset_damaged")
        status, _, raw = self.export()
        self.assertEqual((status, json.loads(raw)["error"]["code"]), (500, "dataset_damaged"))
        self.assertTrue(self.datasets()[1]["datasets"][0]["damaged"])

    def test_blind_is_case_and_space_insensitive(self):
        from outpost_workshop import datasets
        for t in ("heldout/x", "HeldOut/x", "  heldout/x", "HELDOUT", "heldout "):
            self.assertTrue(datasets.blind(t), t)
        for t in ("held", "desk", None, 3):
            self.assertFalse(datasets.blind(t), t)
        f = self.hold()
        self.assertEqual(self.ask(f, dataset=" HeldOut/sealed")[1]["error"]["code"], "blind_set")
        self.assertEqual(self.save(f, [person()], dataset="HELDOUT/x")[1]["error"]["code"], "blind_set")

    def test_names_are_lower_case_only(self):
        f = self.hold()
        for name in ("Desk", "DESK", "dEsk"):
            status, body = self.save(f, [person()], dataset=name)
            self.assertEqual((status, body["error"]["code"]), (400, "bad_request"), name)
        self.assertEqual(self.j("/api/v1/units/C-1/model/datasets/Desk")[1]["error"]["code"], "bad_request")
        self.assertFalse(self.folder("Desk").exists())
        self.assertEqual(self.save(f, [person()], dataset="desk-1.a_b")[0], 201)

    def test_two_saves_at_once_both_land(self):
        import threading
        frames = [self.hold(jpeg=JPEG + b"\x00" * i) for i in range(1, 7)]
        barrier, out = threading.Barrier(len(frames)), []

        def go(fr):
            barrier.wait()
            out.append(self.save(fr, [person()])[0])
        threads = [threading.Thread(target=go, args=(fr,)) for fr in frames]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(out, [201] * len(frames))
        self.assertEqual(len(json.loads((self.folder() / "draft.json").read_text())["frames"]), len(frames))

    def test_a_linked_dataset_folder_is_refused_not_followed(self):
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        (self.data / "datasets").mkdir()
        (self.data / "datasets" / "linked").symlink_to(elsewhere, target_is_directory=True)
        status, body = self.save(self.hold(), [person()], dataset="linked")
        self.assertEqual((status, body["error"]["code"]), (500, "dataset_damaged"))
        self.assertEqual(list(elsewhere.iterdir()), [], "nothing was written through the link")
        self.assertEqual(self.freeze("linked")[1]["error"]["code"], "dataset_damaged")
        self.assertEqual(self.j("/api/v1/units/C-1/model/datasets/linked")[1]["error"]["code"], "dataset_damaged")
        self.assertTrue(self.datasets()[1]["datasets"][0]["damaged"])

    def test_an_encoded_slash_and_dots_in_a_name_are_refused(self):
        for name in ("a%2Fb", "..%2Fx", "..", "%2E%2E", "a%2F..%2Fb", "%2Fetc"):
            status, _, raw = self.get(f"/api/v1/units/C-1/model/datasets/{name}")
            self.assertEqual((status, json.loads(raw)["error"]["code"]), (400, "bad_request"), name)
            status, body = self.post(f"/units/C-1/model/datasets/{name}/freeze")
            self.assertEqual((status, body["error"]["code"]), (400, "bad_request"), name)
        status, body = self.save(self.hold(), [person()], dataset="../x")
        self.assertEqual((status, body["error"]["code"]), (400, "bad_request"))
        self.assertFalse((self.data / "x").exists())


if __name__ == "__main__":
    unittest.main()
